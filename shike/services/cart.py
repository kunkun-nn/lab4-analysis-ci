"""Shopping cart use cases."""

from __future__ import annotations

from decimal import Decimal
from typing import List

from ..models import (
    CartItem,
    ConflictError,
    NotFoundError,
    Role,
    ValidationError,
    cart_total,
)
from ..store import Store
from .auth import AuthService


class CartService:
    def __init__(self, store: Store, auth: AuthService) -> None:
        self.store = store
        self.auth = auth

    def _require_customer(self, customer_id: int) -> None:
        self.auth.require(customer_id, Role.CUSTOMER)

    def add_item(self, customer_id: int, spec_id: int, quantity: int = 1) -> None:
        self._require_customer(customer_id)
        if quantity <= 0:
            raise ValidationError("数量必须大于 0")
        spec = self.store.get_spec(spec_id)
        if spec is None:
            raise NotFoundError("菜品规格不存在")
        cart_id = self.store.ensure_cart(customer_id)
        existing = self.store.get_cart_item_quantity(cart_id, spec_id)
        if spec.stock < existing + quantity:
            raise ValidationError("库存不足")
        current_shop = self.store.get_cart_shop(customer_id)
        if current_shop is not None and current_shop != spec.shop_id:
            raise ConflictError("购物车只能放同一家店的菜品")
        self.store.set_cart_shop(customer_id, spec.shop_id)
        self.store.add_cart_item(cart_id, spec_id, quantity)

    def update_quantity(self, customer_id: int, spec_id: int, quantity: int) -> None:
        self._require_customer(customer_id)
        if quantity < 0:
            raise ValidationError("数量不能为负数")
        spec = self.store.get_spec(spec_id)
        if spec is None:
            raise NotFoundError("菜品规格不存在")
        if quantity > spec.stock:
            raise ValidationError("库存不足")
        cart_id = self.store.ensure_cart(customer_id)
        self.store.set_cart_quantity(cart_id, spec_id, quantity)

    def remove(self, customer_id: int, spec_id: int) -> None:
        self._require_customer(customer_id)
        cart_id = self.store.ensure_cart(customer_id)
        self.store.remove_cart_item(cart_id, spec_id)

    def view(self, customer_id: int) -> List[CartItem]:
        self._require_customer(customer_id)
        return self.store.list_cart_items(customer_id)

    def total(self, customer_id: int) -> Decimal:
        return cart_total(self.view(customer_id))

    def clear(self, customer_id: int) -> None:
        self._require_customer(customer_id)
        self.store.clear_cart(customer_id)
