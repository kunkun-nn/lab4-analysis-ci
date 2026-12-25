"""Shop, dish and inventory use cases."""

from __future__ import annotations

import sqlite3
from decimal import InvalidOperation
from typing import Any, Dict, List, Optional

from ..models import (
    Address,
    BusinessStatus,
    ConflictError,
    Dish,
    DishSpec,
    DishStatus,
    NotFoundError,
    PermissionDenied,
    Role,
    Shop,
    ValidationError,
    haversine_km,
    money,
)
from ..store import Store
from .auth import AuthService


class CatalogService:
    def __init__(self, store: Store, auth: AuthService) -> None:
        self.store = store
        self.auth = auth

    def _owned_shop(self, merchant_id: int, shop_id: int) -> Shop:
        self.auth.require(merchant_id, Role.MERCHANT)
        shop = self.store.get_shop(shop_id)
        if shop is None:
            raise NotFoundError("店铺不存在")
        if shop.merchant_id != merchant_id:
            raise PermissionDenied("不能操作其他商家的店铺")
        return shop

    def create_shop(self, merchant_id: int, name: str, address: str,
                    lng: float, lat: float, delivery_range_km: float = 3.0) -> Shop:
        self.auth.require(merchant_id, Role.MERCHANT)
        if not name.strip() or not address.strip():
            raise ValidationError("店铺名称和地址不能为空")
        if delivery_range_km <= 0:
            raise ValidationError("配送范围必须大于 0")
        shop_id = self.store.create_shop(merchant_id, name.strip(), address.strip(),
                                         lng, lat, delivery_range_km)
        shop = self.store.get_shop(shop_id)
        if shop is None:
            raise NotFoundError("店铺创建失败")
        return shop

    def set_business_status(self, merchant_id: int, shop_id: int,
                            status: BusinessStatus) -> None:
        self._owned_shop(merchant_id, shop_id)
        self.store.set_shop_status(shop_id, status)

    def add_dish(self, merchant_id: int, shop_id: int, name: str,
                 category: str, description: str = "") -> Dish:
        self._owned_shop(merchant_id, shop_id)
        if not name.strip():
            raise ValidationError("菜品名称不能为空")
        dish_id = self.store.create_dish(shop_id, name.strip(), category.strip() or "其他",
                                         description.strip())
        dish = self.store.get_dish(dish_id)
        if dish is None:
            raise NotFoundError("菜品创建失败")
        return dish

    def add_spec(self, merchant_id: int, dish_id: int, name: str,
                 price: object, stock: int) -> DishSpec:
        dish = self.store.get_dish(dish_id)
        if dish is None:
            raise NotFoundError("菜品不存在")
        self._owned_shop(merchant_id, dish.shop_id)
        if stock < 0:
            raise ValidationError("库存不能为负数")
        if money(price) <= 0:
            raise ValidationError("价格必须大于 0")
        try:
            spec_id = self.store.add_spec(dish_id, name.strip() or "默认", price, stock)
        except sqlite3.IntegrityError:
            raise ConflictError("该菜品下已存在同名规格") from None
        spec = self.store.get_spec(spec_id)
        if spec is None:
            raise NotFoundError("规格创建失败")
        return spec

    def change_price(self, merchant_id: int, spec_id: int, price: object) -> None:
        spec = self.store.get_spec(spec_id)
        if spec is None:
            raise NotFoundError("规格不存在")
        self._owned_shop(merchant_id, spec.shop_id)
        if money(price) <= 0:
            raise ValidationError("价格必须大于 0")
        self.store.set_spec_price(spec_id, price)

    def change_stock(self, merchant_id: int, spec_id: int, stock: int) -> None:
        spec = self.store.get_spec(spec_id)
        if spec is None:
            raise NotFoundError("规格不存在")
        self._owned_shop(merchant_id, spec.shop_id)
        if stock < 0:
            raise ValidationError("库存不能为负数")
        self.store.set_spec_stock(spec_id, stock)

    def set_dish_status(self, merchant_id: int, dish_id: int, status: DishStatus) -> None:
        dish = self.store.get_dish(dish_id)
        if dish is None:
            raise NotFoundError("菜品不存在")
        self._owned_shop(merchant_id, dish.shop_id)
        self.store.set_dish_status(dish_id, status)

    def menu(self, shop_id: int) -> List[Dict[str, Any]]:
        if not self.store.get_shop(shop_id):
            raise NotFoundError("店铺不存在")
        return self.store.list_menu(shop_id)

    def _address_for_customer(self, customer_id: int, address_id: Optional[int]) -> Address:
        if address_id is not None:
            address = self.store.get_address(address_id)
            if address is None or address.customer_id != customer_id:
                raise NotFoundError("收货地址不存在")
            return address
        addresses = self.store.list_addresses(customer_id)
        if not addresses:
            raise NotFoundError("请先添加收货地址")
        return addresses[0]

    def search_for_customer(self, customer_id: int, address_id: Optional[int] = None,
                            keyword: str = "", category: str = "",
                            max_price: Optional[object] = None) -> List[Dict[str, Any]]:
        self.auth.require(customer_id, Role.CUSTOMER)
        address = self._address_for_customer(customer_id, address_id)
        try:
            price_limit = money(max_price) if max_price is not None else None
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError("最高价格格式不正确") from None
        rows = self.store.search_dishes(keyword, category, price_limit)
        result: List[Dict[str, Any]] = []
        for row in rows:
            shop = self.store.get_shop(row["shop_id"])
            if shop is None or shop.business_status != BusinessStatus.OPEN:
                continue
            distance = haversine_km(address.lat, address.lng, shop.lat, shop.lng)
            if distance > shop.delivery_range_km:
                continue
            row = dict(row)
            row["distance_km"] = distance
            row["shop"] = shop
            result.append(row)
        result.sort(key=lambda item: (item["distance_km"], item["dish_id"]))
        return result

    def get_shop_for_customer(self, customer_id: int, shop_id: int,
                              address_id: Optional[int] = None) -> Dict[str, Any]:
        self.auth.require(customer_id, Role.CUSTOMER)
        shop = self.store.get_shop(shop_id)
        if shop is None:
            raise NotFoundError("店铺不存在")
        address = self._address_for_customer(customer_id, address_id)
        distance = haversine_km(address.lat, address.lng, shop.lat, shop.lng)
        if shop.business_status != BusinessStatus.OPEN:
            raise ValidationError("店铺休息中")
        if distance > shop.delivery_range_km:
            raise ValidationError("收货地址超出配送范围")
        return {"shop": shop, "distance_km": distance, "menu": self.store.list_menu(shop_id)}
