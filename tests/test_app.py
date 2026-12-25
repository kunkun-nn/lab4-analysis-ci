"""Integration tests for the Shike domain and use cases."""

from __future__ import annotations

import unittest
from datetime import timedelta
from decimal import Decimal

from shike import App, seed_demo
from shike.models import (
    ConflictError,
    InsufficientStock,
    InvalidTransition,
    OrderStatus,
    PermissionDenied,
    Role,
    ensure_transition,
    utc_now,
)


class ShikeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.app = App(":memory:")
        self.ids = seed_demo(self.app)
        self.customer = self.ids["customer"]
        self.merchant = self.ids["merchant"]
        self.rider = self.ids["rider"]
        self.rider2 = self.ids["rider2"]
        self.admin = self.ids["admin"]
        self.shop = self.ids["shop"]
        self.address = self.ids["address"]
        self.spec1 = self.ids["specs"][0]
        self.spec2 = self.ids["specs"][1]
        self.spec3 = self.ids["specs"][2]

    def tearDown(self) -> None:
        self.app.close()

    def _new_customer(self, phone: str = "13900000001") -> tuple[int, int]:
        user = self.app.auth.register_customer(phone, "test123", "测试顾客")
        address = self.app.store.create_address(
            user.user_id, "测试顾客", "139****0001", "北区 1 号楼 101",
            116.401, 39.901, True,
        )
        return user.user_id, address

    def _paid_order(self, request_id: str = "REQ-TEST-1",
                    spec_id: int | None = None, quantity: int = 1):
        self.app.cart.add_item(self.customer, spec_id or self.spec1, quantity)
        order = self.app.orders.create_order(self.customer, self.address, request_id, "")
        return self.app.orders.pay_order(order.order_id)

    def _ready_order(self, request_id: str = "REQ-TEST-1"):
        order = self._paid_order(request_id)
        self.app.orders.merchant_accept(self.merchant, order.order_id)
        return self.app.orders.merchant_ready(self.merchant, order.order_id)

    def test_role_permission(self) -> None:
        with self.assertRaises(PermissionDenied):
            self.app.catalog.create_shop(self.customer, "错误店铺", "地址", 116.4, 39.9)
        shop = self.app.catalog.create_shop(self.merchant, "第二家店", "东区", 116.41, 39.91, 3.0)
        self.assertEqual(shop.merchant_id, self.merchant)

    def test_order_idempotency_and_price_snapshot(self) -> None:
        self.app.cart.add_item(self.customer, self.spec1, 1)
        first = self.app.orders.create_order(self.customer, self.address, "REQ-IDEMPOTENT", "")
        second = self.app.orders.create_order(self.customer, self.address, "REQ-IDEMPOTENT", "")
        self.assertEqual(first.order_id, second.order_id)
        old_amount = first.amount
        self.app.catalog.change_price(self.merchant, self.spec1, "99.00")
        reloaded = self.app.orders.get(first.order_id)
        self.assertEqual(reloaded.amount, old_amount)
        items = self.app.store.list_order_items(first.order_id)
        self.assertEqual(items[0].unit_price, Decimal("22.00"))
        self.assertEqual(reloaded.status, OrderStatus.PENDING_PAYMENT)

    def test_stock_is_not_oversold(self) -> None:
        self.app.catalog.change_stock(self.merchant, self.spec1, 1)
        customer2, address2 = self._new_customer()
        self.app.cart.add_item(self.customer, self.spec1, 1)
        self.app.cart.add_item(customer2, self.spec1, 1)
        first = self.app.orders.create_order(self.customer, self.address, "REQ-STOCK-1", "")
        self.assertEqual(first.status, OrderStatus.PENDING_PAYMENT)
        with self.assertRaises(InsufficientStock):
            self.app.orders.create_order(customer2, address2, "REQ-STOCK-2", "")
        spec = self.app.store.get_spec(self.spec1)
        self.assertEqual(spec.stock, 0)

    def test_payment_callback_is_idempotent(self) -> None:
        order = self._paid_order("REQ-PAY")
        payment = self.app.store.get_active_payment(order.order_id)
        self.assertIsNotNone(payment)
        again = self.app.orders.payment_callback(payment.payment_no, True)
        self.assertEqual(again.status, OrderStatus.PENDING_ACCEPT)
        self.assertEqual(len(self.app.store.db.fetchall(
            "SELECT * FROM payments WHERE order_id=?", (order.order_id,))), 1)

    def test_merchant_reject_refunds(self) -> None:
        order = self._paid_order("REQ-REJECT")
        rejected = self.app.orders.merchant_reject(self.merchant, order.order_id, "食材售罄")
        self.assertEqual(rejected.status, OrderStatus.REFUNDING)
        refund = self.app.store.get_active_refund(order.order_id)
        self.app.refunds.callback(refund.refund_no, True)
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.REFUNDED)

    def test_delivery_exception_reassign_and_complete(self) -> None:
        order = self._ready_order("REQ-DELIVERY")
        task = self.app.delivery.dispatch(self.admin, order.order_id)
        self.app.delivery.pickup(self.rider, task.task_id)
        self.app.delivery.report_exception(self.rider, task.task_id, "联系不上顾客", "电话无人接听")
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.DELIVERY_EXCEPTION)
        new_task = self.app.delivery.reassign(self.admin, task.task_id)
        self.assertIsNotNone(new_task)
        self.app.delivery.pickup(self.rider2, new_task.task_id)
        self.app.delivery.deliver(self.rider2, new_task.task_id)
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.DELIVERED)
        count = self.app.orders.auto_complete(now=utc_now() + timedelta(minutes=31))
        self.assertGreaterEqual(count, 1)
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.COMPLETED)

    def test_timeout_unaccepted_creates_refund(self) -> None:
        order = self._paid_order("REQ-TIMEOUT")
        result = self.app.orders.timeout_unaccepted(now=utc_now() + timedelta(minutes=11))
        self.assertTrue(any(item.order_id == order.order_id for item in result))
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.REFUNDING)

    def test_invalid_state_transition(self) -> None:
        with self.assertRaises(InvalidTransition):
            ensure_transition(OrderStatus.PENDING_PAYMENT, OrderStatus.PREPARING)
        order = self._paid_order("REQ-INVALID")
        self.app.orders.merchant_accept(self.merchant, order.order_id)
        with self.assertRaises(ConflictError):
            self.app.orders.customer_cancel(self.customer, order.order_id, "不想要了")

    def test_stats_and_logs(self) -> None:
        order = self._ready_order("REQ-STATS")
        task = self.app.delivery.dispatch(self.admin, order.order_id)
        self.app.delivery.pickup(self.rider, task.task_id)
        self.app.delivery.deliver(self.rider, task.task_id)
        self.app.orders.auto_complete(now=utc_now() + timedelta(minutes=31))
        stats = self.app.stats.merchant(self.merchant, self.shop)
        self.assertGreaterEqual(stats.order_count, 1)
        self.assertGreater(stats.revenue, Decimal("0"))
        admin_stats = self.app.stats.admin(self.admin)
        self.assertGreaterEqual(admin_stats.order_count, 1)
        logs = self.app.audit.list_logs(self.admin)
        self.assertTrue(any(log.action == "ORDER_AUTO_COMPLETE" for log in logs))

    def test_cart_cannot_mix_shops(self) -> None:
        other_shop = self.app.catalog.create_shop(
            self.merchant, "另一家店", "东区", 116.42, 39.92, 3.0)
        dish = self.app.catalog.add_dish(self.merchant, other_shop.shop_id, "测试菜", "主食")
        spec = self.app.catalog.add_spec(self.merchant, dish.dish_id, "默认", "12.00", 10)
        self.app.cart.add_item(self.customer, self.spec1, 1)
        with self.assertRaises(Exception):
            self.app.cart.add_item(self.customer, spec.spec_id, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
