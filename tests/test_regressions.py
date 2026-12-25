"""Regression tests added after Lab 4 static analysis and fuzzing."""

from __future__ import annotations

import unittest
from datetime import timedelta
from decimal import Decimal

from shike import App, seed_demo
from shike.models import (
    ConflictError,
    OrderStatus,
    PaymentStatus,
    RefundStatus,
    ValidationError,
    utc_now,
)


class RegressionTestCase(unittest.TestCase):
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
        self.spec = self.ids["specs"][0]

    def tearDown(self) -> None:
        self.app.close()

    def _stock(self) -> int:
        return self.app.store.get_spec(self.spec).stock

    def _paid_order(self, request_id: str = "REG-1"):
        self.app.cart.add_item(self.customer, self.spec, 1)
        order = self.app.orders.create_order(self.customer, self.address, request_id, "")
        return self.app.orders.pay_order(order.order_id)

    def _ready_order(self, request_id: str = "REG-READY"):
        order = self._paid_order(request_id)
        self.app.orders.merchant_accept(self.merchant, order.order_id)
        return self.app.orders.merchant_ready(self.merchant, order.order_id)

    def test_cancel_pending_payment_restores_stock(self) -> None:
        self.app.cart.add_item(self.customer, self.spec, 2)
        order = self.app.orders.create_order(self.customer, self.address, "REG-CANCEL-1", "")
        self.assertEqual(self._stock(), 38)
        cancelled = self.app.orders.customer_cancel(self.customer, order.order_id, "不想要了")
        self.assertEqual(cancelled.status, OrderStatus.CANCELLED)
        self.assertEqual(self._stock(), 40)

    def test_cancel_pending_accept_restores_stock_once(self) -> None:
        order = self._paid_order("REG-CANCEL-2")
        self.assertEqual(self._stock(), 39)
        cancelled = self.app.orders.customer_cancel(self.customer, order.order_id, "临时有事")
        self.assertEqual(cancelled.status, OrderStatus.REFUNDING)
        self.assertEqual(self._stock(), 40)
        refund = self.app.store.get_active_refund(order.order_id)
        self.app.refunds.callback(refund.refund_no, True)
        self.assertEqual(self._stock(), 40)

    def test_merchant_reject_restores_stock(self) -> None:
        order = self._paid_order("REG-REJECT")
        self.assertEqual(self._stock(), 39)
        rejected = self.app.orders.merchant_reject(self.merchant, order.order_id, "食材没了")
        self.assertEqual(rejected.status, OrderStatus.REFUNDING)
        self.assertEqual(self._stock(), 40)
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.REFUNDING)

    def test_timeout_restores_stock(self) -> None:
        order = self._paid_order("REG-TIMEOUT")
        self.app.orders.timeout_unaccepted(now=utc_now() + timedelta(minutes=11))
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.REFUNDING)
        self.assertEqual(self._stock(), 40)

    def test_repeated_cart_add_cannot_exceed_stock(self) -> None:
        self.app.catalog.change_stock(self.merchant, self.spec, 5)
        self.app.cart.add_item(self.customer, self.spec, 3)
        with self.assertRaises(ValidationError):
            self.app.cart.add_item(self.customer, self.spec, 3)
        self.assertEqual(self.app.cart.view(self.customer)[0].quantity, 3)

    def test_update_cart_quantity_zero_removes_item(self) -> None:
        self.app.cart.add_item(self.customer, self.spec, 2)
        self.app.cart.update_quantity(self.customer, self.spec, 0)
        self.assertEqual(self.app.cart.view(self.customer), [])
        with self.assertRaises(ValidationError):
            self.app.cart.update_quantity(self.customer, self.spec, 999)

    def test_disabled_rider_is_not_assigned(self) -> None:
        order = self._ready_order("REG-RIDER")
        self.app.store.db.execute(
            "UPDATE users SET status='DISABLED' WHERE user_id=?", (self.rider,)
        )
        task = self.app.delivery.dispatch(self.admin, order.order_id)
        self.assertEqual(task.rider_id, self.rider2)

    def test_duplicate_spec_returns_domain_error(self) -> None:
        dish = self.app.catalog.add_dish(self.merchant, self.shop, "测试菜", "主食")
        self.app.catalog.add_spec(self.merchant, dish.dish_id, "大份", "12.00", 5)
        with self.assertRaises(ConflictError):
            self.app.catalog.add_spec(self.merchant, dish.dish_id, "大份", "12.00", 5)

    def test_duplicate_customer_phone(self) -> None:
        self.app.auth.register_customer("13900001111", "test123", "甲")
        with self.assertRaises((ValidationError, ConflictError)):
            self.app.auth.register_customer("13900001111", "test123", "乙")

    def test_payment_failure_then_retry(self) -> None:
        self.app.cart.add_item(self.customer, self.spec, 1)
        order = self.app.orders.create_order(self.customer, self.address, "REG-PAY", "")
        payment = self.app.payments.create_for_order(order)
        failed = self.app.payments.pay_sandbox(payment.payment_no, success=False)
        self.assertEqual(failed.status, PaymentStatus.FAILED)
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.PENDING_PAYMENT)
        paid = self.app.orders.pay_order(order.order_id)
        self.assertEqual(paid.status, OrderStatus.PENDING_ACCEPT)

    def test_cancel_after_accept_is_rejected(self) -> None:
        order = self._paid_order("REG-CANCEL-3")
        self.app.orders.merchant_accept(self.merchant, order.order_id)
        with self.assertRaises(ConflictError):
            self.app.orders.customer_cancel(self.customer, order.order_id, "上了就退")

    def test_refund_retry_after_three_failures(self) -> None:
        order = self._paid_order("REG-REFUND-RETRY")
        rejected = self.app.orders.merchant_reject(self.merchant, order.order_id, "做不了")
        refund = self.app.store.get_active_refund(rejected.order_id)
        for _ in range(3):
            last = self.app.refunds.callback(refund.refund_no, False)
        self.assertEqual(last.status, RefundStatus.FAILED)
        done = self.app.refunds.retry(refund.refund_no)
        self.assertEqual(done.status, RefundStatus.REFUNDED)
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.REFUNDED)

    def test_second_delivery_exception_refunds(self) -> None:
        order = self._ready_order("REG-REASSIGN")
        task = self.app.delivery.dispatch(self.admin, order.order_id)
        self.app.delivery.pickup(self.rider, task.task_id)
        self.app.delivery.report_exception(self.rider, task.task_id, "摔倒", "")
        new_task = self.app.delivery.reassign(self.admin, task.task_id)
        self.app.delivery.pickup(self.rider2, new_task.task_id)
        self.app.delivery.report_exception(self.rider2, new_task.task_id, "又摔了", "")
        result = self.app.delivery.reassign(self.admin, new_task.task_id)
        self.assertIsNone(result)
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.REFUNDING)

    def test_invalid_max_price_is_domain_error(self) -> None:
        with self.assertRaises(ValidationError):
            self.app.catalog.search_for_customer(
                self.customer, self.address, max_price="abc"
            )

    def test_wrong_password_and_payment_total(self) -> None:
        self.app.auth.register_customer("13900002222", "secret1", "丙")
        with self.assertRaises(Exception):
            self.app.auth.login("13900002222", "wrong-password")
        user = self.app.auth.login("13900002222", "secret1")
        self.assertEqual(user.role.value, "CUSTOMER")
        self.assertEqual(self.app.cart.total(self.customer), Decimal("0.00"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
