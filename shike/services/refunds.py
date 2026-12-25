"""Refund workflow and responsibility rules."""

from __future__ import annotations

from typing import Optional

from ..models import (
    ConflictError,
    NotFoundError,
    Order,
    OrderStatus,
    Refund,
    RefundStatus,
    Responsibility,
    Role,
    ValidationError,
    make_no,
    money,
)
from ..store import Store
from .payments import PaymentService


class RefundService:
    def __init__(self, store: Store, payments: PaymentService) -> None:
        self.store = store
        self.payments = payments

    def create_refund(self, order: Order, responsibility: Responsibility,
                      reason: str, amount: Optional[object] = None) -> Refund:
        existing = self.store.get_active_refund(order.order_id)
        if existing:
            return existing
        value = money(amount if amount is not None else order.amount)
        if value <= 0:
            raise ValidationError("退款金额必须大于 0")
        if value > order.amount:
            raise ValidationError("退款金额不能超过订单实付金额")
        if order.status != OrderStatus.REFUNDING:
            old_version = order.version
            order.transition_to(OrderStatus.REFUNDING, old_version)
            if not self.store.update_order_status(order.order_id, OrderStatus.REFUNDING,
                                                   old_version, reason):
                raise ConflictError("订单状态已变化，退款创建失败")
        refund_no = make_no("REF")
        self.store.insert_refund(refund_no, order.order_id, value, responsibility, reason)
        refund = self.store.get_refund(refund_no)
        if refund is None:
            raise NotFoundError("退款单创建失败")
        self.store.log(0, Role.ADMIN, "REFUND_CREATE", "REFUND", refund_no,
                       "", str(value), reason)
        self.store.add_outbox("RefundCreated", {
            "refund_no": refund_no, "order_no": order.order_no, "amount": str(value),
        })
        return refund

    def callback(self, refund_no: str, success: bool = True) -> Refund:
        refund = self.store.get_refund(refund_no)
        if refund is None:
            raise NotFoundError("退款单不存在")
        if refund.status == RefundStatus.REFUNDED:
            return refund
        if success:
            self.store.update_refund(refund_no, RefundStatus.REFUNDED)
            order = self.store.get_order(refund.order_id)
            if order and order.status == OrderStatus.REFUNDING:
                old_version = order.version
                order.transition_to(OrderStatus.REFUNDED, old_version)
                self.store.update_order_status(order.order_id, OrderStatus.REFUNDED,
                                               old_version, "退款成功")
            self.store.log(0, Role.ADMIN, "REFUND_SUCCESS", "REFUND", refund_no,
                           "PROCESSING", "REFUNDED", refund.reason)
            self.store.add_outbox("RefundSucceeded", {"refund_no": refund_no})
        else:
            retries = refund.retry_count + 1
            status = RefundStatus.FAILED if retries >= 3 else RefundStatus.PROCESSING
            self.store.update_refund(refund_no, status, retries)
            self.store.log(0, Role.ADMIN, "REFUND_RETRY", "REFUND", refund_no,
                           str(retries - 1), str(retries), "支付渠道退款失败")
        updated = self.store.get_refund(refund_no)
        if updated is None:
            raise NotFoundError("退款单状态更新失败")
        return updated

    def retry(self, refund_no: str) -> Refund:
        refund = self.store.get_refund(refund_no)
        if refund is None:
            raise NotFoundError("退款单不存在")
        if refund.status == RefundStatus.REFUNDED:
            return refund
        self.store.update_refund(refund_no, RefundStatus.PROCESSING, refund.retry_count)
        return self.callback(refund_no, success=True)
