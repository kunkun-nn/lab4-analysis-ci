"""Order lifecycle use cases: creation, payment, accept, cancel, timeout."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Optional

from ..models import (
    Address,
    BusinessStatus,
    ConflictError,
    InsufficientStock,
    NotFoundError,
    Order,
    OrderStatus,
    PaymentStatus,
    PermissionDenied,
    Responsibility,
    Role,
    Shop,
    ValidationError,
    cart_total,
    haversine_km,
    make_no,
    money,
    utc_now,
)
from ..store import Store
from .auth import AuthService
from .catalog import CatalogService
from .payments import PaymentService
from .refunds import RefundService


class OrderService:
    DELIVERY_FEE = Decimal("3.00")
    PACKAGING_FEE = Decimal("2.00")
    ACCEPT_TIMEOUT_MINUTES = 10
    AUTO_COMPLETE_MINUTES = 30

    def __init__(self, store: Store, auth: AuthService, catalog: CatalogService,
                 payments: PaymentService) -> None:
        self.store = store
        self.auth = auth
        self.catalog = catalog
        self.payments = payments
        self.refunds: Optional[RefundService] = None

    def set_refund_service(self, refunds: RefundService) -> None:
        self.refunds = refunds

    def _require_refund_service(self) -> RefundService:
        if self.refunds is None:
            raise RuntimeError("退款服务尚未装配")
        return self.refunds

    def get(self, order_id: int) -> Order:
        order = self.store.get_order(order_id)
        if order is None:
            raise NotFoundError("订单不存在")
        return order

    def _address(self, customer_id: int, address_id: int) -> Address:
        address = self.store.get_address(address_id)
        if address is None or address.customer_id != customer_id:
            raise NotFoundError("收货地址不存在")
        return address

    def _check_shop_delivery(self, shop: Shop, address: Address) -> None:
        if shop.business_status != BusinessStatus.OPEN:
            raise ValidationError("店铺休息中，暂不接单")
        distance = haversine_km(address.lat, address.lng, shop.lat, shop.lng)
        if distance > shop.delivery_range_km:
            raise ValidationError("收货地址超出配送范围")

    def create_order(self, customer_id: int, address_id: int, request_id: str,
                     note: str = "") -> Order:
        self.auth.require(customer_id, Role.CUSTOMER)
        if not request_id.strip():
            raise ValidationError("请求号不能为空")
        existing = self.store.get_order_by_request(request_id)
        if existing:
            return existing
        items = self.store.list_cart_items(customer_id)
        if not items:
            raise ValidationError("购物车为空")
        shop_id = items[0].shop_id
        if any(item.shop_id != shop_id for item in items):
            raise ConflictError("购物车包含多个店铺的菜品")
        shop = self.store.get_shop(shop_id)
        if shop is None:
            raise NotFoundError("店铺不存在")
        address = self._address(customer_id, address_id)
        self._check_shop_delivery(shop, address)
        for item in items:
            if item.stock < item.quantity:
                raise InsufficientStock(f"{item.dish_name} 库存不足")
        goods_amount = cart_total(items)
        amount = money(goods_amount + self.DELIVERY_FEE + self.PACKAGING_FEE)
        snapshot = f"{address.contact} {address.phone} {address.detail}"
        order_no = make_no("ORD")
        try:
            with self.store.db.transaction():
                for item in items:
                    if not self.store.deduct_stock(item.spec_id, item.quantity):
                        raise InsufficientStock(f"{item.dish_name} 库存不足")
                order_id = self.store.insert_order(
                    order_no, request_id, customer_id, shop_id, snapshot,
                    goods_amount, self.DELIVERY_FEE, self.PACKAGING_FEE, amount,
                    OrderStatus.PENDING_PAYMENT, note,
                )
                for item in items:
                    self.store.insert_order_item(
                        order_id, item.spec_id, item.dish_name, item.spec_name,
                        item.unit_price, item.quantity,
                    )
                self.store.clear_cart(customer_id)
                self.store.log(customer_id, Role.CUSTOMER, "ORDER_CREATE", "ORDER",
                               str(order_id), "", OrderStatus.PENDING_PAYMENT.value, note)
                self.store.add_outbox("OrderCreated", {"order_no": order_no})
        except sqlite3.IntegrityError:
            duplicate = self.store.get_order_by_request(request_id)
            if duplicate:
                return duplicate
            raise ConflictError("订单号或请求号冲突，请重试") from None
        order = self.store.get_order_by_request(request_id)
        if order is None:
            raise NotFoundError("订单创建失败")
        return order

    def pay_order(self, order_id: int, channel: str = "sandbox") -> Order:
        order = self.get(order_id)
        if order.status != OrderStatus.PENDING_PAYMENT:
            raise ConflictError("只有待支付订单可以支付")
        payment = self.payments.create_for_order(order, channel)
        paid = self.payments.pay_sandbox(payment.payment_no, success=True)
        return self._on_payment_success(order, paid.payment_no)

    def payment_callback(self, payment_no: str, success: bool) -> Order:
        payment = self.payments.get(payment_no)
        if payment.status == PaymentStatus.SUCCESS:
            order = self.get(payment.order_id)
            if order.status == OrderStatus.PENDING_ACCEPT:
                return order
        if success:
            self.payments.pay_sandbox(payment_no, success=True)
            order = self.get(payment.order_id)
            return self._on_payment_success(order, payment_no)
        self.payments.pay_sandbox(payment_no, success=False)
        order = self.get(payment.order_id)
        self.store.log(0, Role.ADMIN, "PAYMENT_FAILED", "PAYMENT", payment_no,
                       "CREATED", "FAILED", "")
        return order

    def _on_payment_success(self, order: Order, payment_no: str) -> Order:
        if order.status == OrderStatus.PENDING_ACCEPT:
            return order
        if order.status != OrderStatus.PENDING_PAYMENT:
            raise ConflictError("订单状态不允许支付成功")
        old_version = order.version
        order.transition_to(OrderStatus.PENDING_ACCEPT, old_version)
        if not self.store.update_order_status(order.order_id, OrderStatus.PENDING_ACCEPT,
                                               old_version, "支付成功"):
            raise ConflictError("支付回调与关单并发，订单状态已变化")
        self.store.log(0, Role.ADMIN, "PAYMENT_SUCCESS", "PAYMENT", payment_no,
                       "CREATED", "SUCCESS", order.order_no)
        self.store.add_outbox("OrderPaid", {"order_no": order.order_no,
                                            "payment_no": payment_no})
        return self.get(order.order_id)

    def _merchant_order(self, merchant_id: int, order_id: int) -> Order:
        self.auth.require(merchant_id, Role.MERCHANT)
        order = self.get(order_id)
        shop = self.store.get_shop(order.shop_id)
        if shop is None or shop.merchant_id != merchant_id:
            raise PermissionDenied("不能操作其他店铺的订单")
        return order

    def merchant_accept(self, merchant_id: int, order_id: int) -> Order:
        order = self._merchant_order(merchant_id, order_id)
        if order.status != OrderStatus.PENDING_ACCEPT:
            raise ConflictError("订单不在待接单状态")
        old_version = order.version
        order.transition_to(OrderStatus.PREPARING, old_version)
        if not self.store.update_order_status(order_id, OrderStatus.PREPARING, old_version, "商家接单"):
            raise ConflictError("订单已被其他操作处理")
        self.store.log(merchant_id, Role.MERCHANT, "ORDER_ACCEPT", "ORDER",
                       str(order_id), "PENDING_ACCEPT", "PREPARING", "")
        return self.get(order_id)

    def merchant_reject(self, merchant_id: int, order_id: int, reason: str) -> Order:
        order = self._merchant_order(merchant_id, order_id)
        if order.status != OrderStatus.PENDING_ACCEPT:
            raise ConflictError("订单不在待接单状态")
        if not reason.strip():
            raise ValidationError("拒单必须填写原因")
        self._require_refund_service().create_refund(
            order, Responsibility.MERCHANT, f"商家拒单：{reason}", order.amount)
        self.store.restore_order_stock(order_id)
        self.store.log(merchant_id, Role.MERCHANT, "ORDER_REJECT", "ORDER",
                       str(order_id), "PENDING_ACCEPT", "REFUNDING", reason)
        return self.get(order_id)

    def merchant_ready(self, merchant_id: int, order_id: int) -> Order:
        order = self._merchant_order(merchant_id, order_id)
        if order.status != OrderStatus.PREPARING:
            raise ConflictError("订单不在制作中状态")
        old_version = order.version
        order.transition_to(OrderStatus.READY_FOR_DELIVERY, old_version)
        if not self.store.update_order_status(order_id, OrderStatus.READY_FOR_DELIVERY,
                                               old_version, "制作完成"):
            raise ConflictError("订单已被其他操作处理")
        self.store.log(merchant_id, Role.MERCHANT, "ORDER_READY", "ORDER",
                       str(order_id), "PREPARING", "READY_FOR_DELIVERY", "")
        self.store.add_outbox("OrderReady", {"order_no": order.order_no})
        return self.get(order_id)

    def customer_cancel(self, customer_id: int, order_id: int, reason: str) -> Order:
        self.auth.require(customer_id, Role.CUSTOMER)
        order = self.get(order_id)
        if order.customer_id != customer_id:
            raise PermissionDenied("不能取消他人订单")
        if order.status == OrderStatus.PENDING_PAYMENT:
            old_version = order.version
            order.transition_to(OrderStatus.CANCELLED, old_version)
            if not self.store.update_order_status(order_id, OrderStatus.CANCELLED,
                                                   old_version, reason):
                raise ConflictError("订单已被其他操作处理")
            self.store.restore_order_stock(order_id)
            self.store.log(customer_id, Role.CUSTOMER, "ORDER_CANCEL", "ORDER",
                           str(order_id), "PENDING_PAYMENT", "CANCELLED", reason)
            return self.get(order_id)
        if order.status == OrderStatus.PENDING_ACCEPT:
            self._require_refund_service().create_refund(
                order, Responsibility.CUSTOMER, f"用户取消：{reason}", order.amount)
            self.store.restore_order_stock(order_id)
            self.store.log(customer_id, Role.CUSTOMER, "ORDER_CANCEL", "ORDER",
                           str(order_id), "PENDING_ACCEPT", "REFUNDING", reason)
            return self.get(order_id)
        raise ConflictError("当前状态不能直接取消，请联系商家或走售后")

    def timeout_unaccepted(self, now: Optional[datetime] = None) -> List[Order]:
        now = now or utc_now()
        result: List[Order] = []
        for order in self.store.list_orders(status=OrderStatus.PENDING_ACCEPT, limit=1000):
            age = now - order.created_at
            if age >= timedelta(minutes=self.ACCEPT_TIMEOUT_MINUTES):
                self._require_refund_service().create_refund(
                    order, Responsibility.PLATFORM, "超时未接单", order.amount)
                self.store.restore_order_stock(order.order_id)
                self.store.log(0, Role.ADMIN, "ORDER_TIMEOUT", "ORDER",
                               str(order.order_id), "PENDING_ACCEPT", "REFUNDING", "")
                result.append(self.get(order.order_id))
        return result

    def auto_complete(self, now: Optional[datetime] = None) -> int:
        now = now or utc_now()
        count = 0
        for order in self.store.list_orders(status=OrderStatus.DELIVERED, limit=1000):
            if now - order.updated_at >= timedelta(minutes=self.AUTO_COMPLETE_MINUTES):
                old_version = order.version
                order.transition_to(OrderStatus.COMPLETED, old_version)
                if self.store.update_order_status(order.order_id, OrderStatus.COMPLETED,
                                                   old_version, "超时自动完成"):
                    self.store.log(0, Role.ADMIN, "ORDER_AUTO_COMPLETE", "ORDER",
                                   str(order.order_id), "DELIVERED", "COMPLETED", "")
                    count += 1
        return count

    def customer_orders(self, customer_id: int) -> List[Order]:
        self.auth.require(customer_id, Role.CUSTOMER)
        return self.store.list_orders(customer_id=customer_id)

    def shop_orders(self, merchant_id: int, shop_id: int,
                    status: Optional[OrderStatus] = None) -> List[Order]:
        self.auth.require(merchant_id, Role.MERCHANT)
        shop = self.store.get_shop(shop_id)
        if shop is None or shop.merchant_id != merchant_id:
            raise PermissionDenied("不能查看其他店铺的订单")
        return self.store.list_orders(shop_id=shop_id, status=status)
