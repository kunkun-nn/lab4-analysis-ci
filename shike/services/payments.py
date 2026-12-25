"""Sandbox payment adapter and payment persistence."""

from __future__ import annotations

from typing import Optional

from ..models import (
    NotFoundError,
    Order,
    Payment,
    PaymentStatus,
    make_no,
    money,
    utc_now,
)
from ..store import Store


class PaymentService:
    """A deterministic sandbox payment provider.

    A real implementation would verify an HTTP callback signature.  The
    public methods here preserve the same contract: payment numbers are
    unique and repeated success callbacks are idempotent.
    """

    def __init__(self, store: Store) -> None:
        self.store = store

    def create_for_order(self, order: Order, channel: str = "sandbox") -> Payment:
        existing = self.store.get_active_payment(order.order_id)
        if existing:
            return existing
        payment_no = make_no("PAY")
        self.store.insert_payment(payment_no, order.order_id, order.amount, channel)
        payment = self.store.get_payment(payment_no)
        if payment is None:
            raise NotFoundError("支付单创建失败")
        return payment

    def pay_sandbox(self, payment_no: str, success: bool = True) -> Payment:
        payment = self.store.get_payment(payment_no)
        if payment is None:
            raise NotFoundError("支付单不存在")
        if payment.status == PaymentStatus.SUCCESS:
            return payment
        if not success:
            self.store.update_payment(payment_no, PaymentStatus.FAILED)
            failed = self.store.get_payment(payment_no)
            if failed is None:
                raise NotFoundError("支付单状态更新失败")
            return failed
        self.store.update_payment(payment_no, PaymentStatus.SUCCESS, utc_now())
        updated = self.store.get_payment(payment_no)
        if updated is None:
            raise NotFoundError("支付单状态更新失败")
        return updated

    def refund_sandbox(self, amount: object) -> bool:
        """The sandbox always succeeds unless the amount is invalid."""
        value = money(amount)
        return value > 0

    def get(self, payment_no: str) -> Payment:
        payment = self.store.get_payment(payment_no)
        if payment is None:
            raise NotFoundError("支付单不存在")
        return payment

    def active_for(self, order_id: int) -> Optional[Payment]:
        return self.store.get_active_payment(order_id)
