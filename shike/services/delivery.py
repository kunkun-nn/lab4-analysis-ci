"""Dispatch, rider actions and delivery exception handling."""

from __future__ import annotations

from typing import List, Optional

from ..models import (
    ConflictError,
    DeliveryStatus,
    DeliveryTask,
    NotFoundError,
    OrderStatus,
    PermissionDenied,
    Responsibility,
    Role,
    UserStatus,
    ValidationError,
    make_no,
)
from ..store import Store
from .auth import AuthService
from .orders import OrderService
from .refunds import RefundService


class DeliveryService:
    def __init__(self, store: Store, auth: AuthService, orders: OrderService,
                 refunds: RefundService) -> None:
        self.store = store
        self.auth = auth
        self.orders = orders
        self.refunds = refunds

    def _task(self, task_id: int) -> DeliveryTask:
        task = self.store.get_delivery_task(task_id)
        if task is None:
            raise NotFoundError("配送任务不存在")
        return task

    def _choose_rider(self, exclude: Optional[int] = None) -> int:
        riders = [u for u in self.store.list_users(Role.RIDER)
                  if u.status == UserStatus.ACTIVE]
        candidates = [u for u in riders if u.user_id != exclude]
        if not candidates:
            raise ConflictError("没有可用骑手")
        return min(candidates, key=lambda u: self.store.count_active_tasks_for_rider(u.user_id)).user_id

    def dispatch(self, admin_id: int, order_id: int) -> DeliveryTask:
        self.auth.require(admin_id, Role.ADMIN)
        order = self.orders.get(order_id)
        if order.status != OrderStatus.READY_FOR_DELIVERY:
            raise ConflictError("订单不在待配送状态")
        existing = self.store.get_active_task_for_order(order_id)
        if existing:
            return existing
        rider_id = self._choose_rider()
        task_no = make_no("DLV")
        task_id = self.store.insert_delivery_task(task_no, order_id, rider_id)
        self.store.log(admin_id, Role.ADMIN, "DELIVERY_ASSIGN", "DELIVERY",
                       str(task_id), "", DeliveryStatus.ASSIGNED.value, "")
        self.store.add_outbox("DeliveryAssigned", {"task_no": task_no,
                                                    "order_no": order.order_no})
        task = self.store.get_delivery_task(task_id)
        if task is None:
            raise NotFoundError("配送任务创建失败")
        return task

    def rider_tasks(self, rider_id: int) -> List[DeliveryTask]:
        self.auth.require(rider_id, Role.RIDER)
        return self.store.list_rider_tasks(rider_id)

    def pickup(self, rider_id: int, task_id: int) -> DeliveryTask:
        self.auth.require(rider_id, Role.RIDER)
        task = self._task(task_id)
        if task.rider_id != rider_id:
            raise PermissionDenied("不能操作他人的配送任务")
        if task.status != DeliveryStatus.ASSIGNED:
            raise ConflictError("任务不在待取餐状态")
        order = self.orders.get(task.order_id)
        if order.status not in (OrderStatus.READY_FOR_DELIVERY, OrderStatus.DELIVERING):
            raise ConflictError("订单不在待配送状态")
        if order.status == OrderStatus.READY_FOR_DELIVERY:
            old_version = order.version
            order.transition_to(OrderStatus.DELIVERING, old_version)
            if not self.store.update_order_status(order.order_id, OrderStatus.DELIVERING,
                                                   old_version, "骑手取餐"):
                raise ConflictError("订单状态已变化")
        self.store.update_delivery_task(task_id, DeliveryStatus.PICKED_UP)
        self.store.log(rider_id, Role.RIDER, "DELIVERY_PICKUP", "DELIVERY",
                       str(task_id), "ASSIGNED", "PICKED_UP", "")
        return self._task(task_id)

    def deliver(self, rider_id: int, task_id: int) -> DeliveryTask:
        self.auth.require(rider_id, Role.RIDER)
        task = self._task(task_id)
        if task.rider_id != rider_id:
            raise PermissionDenied("不能操作他人的配送任务")
        if task.status not in (DeliveryStatus.PICKED_UP, DeliveryStatus.DELIVERING):
            raise ConflictError("任务不在配送中")
        order = self.orders.get(task.order_id)
        if order.status != OrderStatus.DELIVERING:
            raise ConflictError("订单不在配送中")
        old_version = order.version
        order.transition_to(OrderStatus.DELIVERED, old_version)
        if not self.store.update_order_status(order.order_id, OrderStatus.DELIVERED,
                                               old_version, "骑手送达"):
            raise ConflictError("订单状态已变化")
        self.store.update_delivery_task(task_id, DeliveryStatus.DELIVERED)
        self.store.log(rider_id, Role.RIDER, "DELIVERY_DONE", "DELIVERY",
                       str(task_id), "DELIVERING", "DELIVERED", "")
        self.store.add_outbox("OrderDelivered", {"order_no": order.order_no})
        return self._task(task_id)

    def report_exception(self, rider_id: int, task_id: int, reason: str,
                         note: str = "") -> DeliveryTask:
        self.auth.require(rider_id, Role.RIDER)
        if not reason.strip():
            raise ValidationError("配送异常必须填写原因")
        task = self._task(task_id)
        if task.rider_id != rider_id:
            raise PermissionDenied("不能操作他人的配送任务")
        if task.status not in (DeliveryStatus.PICKED_UP, DeliveryStatus.DELIVERING):
            raise ConflictError("当前任务不能上报配送异常")
        order = self.orders.get(task.order_id)
        if order.status != OrderStatus.DELIVERING:
            raise ConflictError("订单不在配送中")
        old_version = order.version
        order.transition_to(OrderStatus.DELIVERY_EXCEPTION, old_version)
        if not self.store.update_order_status(order.order_id, OrderStatus.DELIVERY_EXCEPTION,
                                               old_version, reason):
            raise ConflictError("订单状态已变化")
        self.store.update_delivery_task(task_id, DeliveryStatus.EXCEPTION, fail_reason=reason)
        self.store.add_delivery_exception(task_id, reason, note)
        self.store.log(rider_id, Role.RIDER, "DELIVERY_EXCEPTION", "DELIVERY",
                       str(task_id), "DELIVERING", "EXCEPTION", reason)
        return self._task(task_id)

    def reassign(self, admin_id: int, task_id: int) -> Optional[DeliveryTask]:
        """Reassign once; the second failure becomes a platform refund."""
        self.auth.require(admin_id, Role.ADMIN)
        task = self._task(task_id)
        if task.status != DeliveryStatus.EXCEPTION:
            raise ConflictError("只有配送异常任务可以改派")
        previous = self.store.db.fetchone(
            "SELECT COUNT(*) AS n FROM delivery_tasks"
            " WHERE order_id=? AND fail_reason='平台改派'", (task.order_id,)
        )
        previous_reassign = int(previous["n"]) if previous else 0
        order = self.orders.get(task.order_id)
        if previous_reassign >= 1:
            self.store.update_delivery_task(task_id, DeliveryStatus.CANCELLED,
                                            fail_reason="改派后仍失败")
            self.refunds.create_refund(order, Responsibility.PLATFORM,
                                       "配送失败，改派后仍失败", order.amount)
            self.store.log(admin_id, Role.ADMIN, "DELIVERY_REFUND", "DELIVERY",
                           str(task_id), "EXCEPTION", "REFUNDING", "改派失败")
            return None
        new_rider = self._choose_rider(exclude=task.rider_id)
        self.store.update_delivery_task(task_id, DeliveryStatus.CANCELLED,
                                        fail_reason="平台改派")
        task_no = make_no("DLV")
        new_task_id = self.store.insert_delivery_task(task_no, order.order_id, new_rider)
        old_version = order.version
        order.transition_to(OrderStatus.DELIVERING, old_version)
        if not self.store.update_order_status(order.order_id, OrderStatus.DELIVERING,
                                               old_version, "平台改派"):
            raise ConflictError("订单状态已变化")
        self.store.log(admin_id, Role.ADMIN, "DELIVERY_REASSIGN", "DELIVERY",
                       str(task_id), "EXCEPTION", "DELIVERING", f"新骑手 {new_rider}")
        return self.store.get_delivery_task(new_task_id)
