"""Deterministic demo data used by the CLI and the integration tests."""

from __future__ import annotations

from typing import Any, Dict

from .app import App
from .models import Role


DEMO_PASSWORD = "demo123"


def seed_demo(app: App) -> Dict[str, Any]:
    """Create four roles, one shop and a small menu once.

    Calling it twice is safe: existing demo accounts are reused.
    """
    existing = app.store.get_user_by_phone("13800000001")
    if existing:
        existing_shop = app.store.list_shops(only_open=False)[0]
        specs = [spec for dish in app.store.list_menu(existing_shop.shop_id) for spec in dish["specs"]]
        return {
            "customer": existing.user_id,
            "merchant": app.store.get_user_by_phone("13800000002").user_id,  # type: ignore[union-attr]
            "rider": app.store.get_user_by_phone("13800000003").user_id,  # type: ignore[union-attr]
            "rider2": app.store.get_user_by_phone("13800000005").user_id,  # type: ignore[union-attr]
            "admin": app.store.get_user_by_phone("13800000004").user_id,  # type: ignore[union-attr]
            "shop": existing_shop.shop_id,
            "address": app.store.list_addresses(existing.user_id)[0].address_id,
            "specs": [s.spec_id for s in specs],
        }

    def add_user(phone: str, name: str, role: Role) -> int:
        salt, digest = app.auth.hash_new_password(DEMO_PASSWORD)
        return app.store.create_user(phone, name, role, digest, salt)

    customer = add_user("13800000001", "杨坤", Role.CUSTOMER)
    merchant = add_user("13800000002", "王店长", Role.MERCHANT)
    rider = add_user("13800000003", "李师傅", Role.RIDER)
    admin = add_user("13800000004", "平台管理员", Role.ADMIN)
    rider2 = add_user("13800000005", "陈师傅", Role.RIDER)
    app.store.ensure_cart(customer)
    address = app.store.create_address(
        customer, "杨坤", "156****8056", "北区宿舍 3 号楼 502",
        116.401, 39.901, True,
    )
    shop = app.store.create_shop(
        merchant, "阿婆砂锅饭", "北区商业街 12 号", 116.400, 39.900, 3.0,
    )
    dishes = [
        ("腊味煲仔饭", "主食", "腊肠、腊肉、青菜、秘制酱油", [("大份", "22.00", 40), ("小份", "18.00", 30)]),
        ("香菇滑鸡饭", "主食", "去骨鸡腿肉、香菇、时蔬", [("标准", "18.00", 35)]),
        ("手打柠檬茶", "饮品", "少冰、三分糖、中杯", [("中杯", "9.00", 60)]),
    ]
    spec_ids = []
    for name, category, description, specs in dishes:
        dish_id = app.store.create_dish(shop, name, category, description)
        for spec_name, price, stock in specs:
            spec_ids.append(app.store.add_spec(dish_id, spec_name, price, stock))
    return {
        "customer": customer,
        "merchant": merchant,
        "rider": rider,
        "rider2": rider2,
        "admin": admin,
        "shop": shop,
        "address": address,
        "specs": spec_ids,
    }
