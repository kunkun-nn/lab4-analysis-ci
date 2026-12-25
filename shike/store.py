"""Data access layer.

All SQL lives here so the service layer is about business rules, not about
the shape of a SQLite row.  Methods that participate in a larger transaction
use the connection from ``Database.transaction`` and never commit by
themselves.
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from .database import Database
from .models import (
    Address,
    AdminStats,
    BusinessStatus,
    CartItem,
    DeliveryStatus,
    DeliveryTask,
    Dish,
    DishSpec,
    DishStatus,
    MerchantStats,
    OperationLog,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentStatus,
    Refund,
    RefundStatus,
    Responsibility,
    Role,
    Shop,
    User,
    UserStatus,
    iso,
    money,
    parse_datetime,
    utc_now,
)


def _user(row: Any) -> User:
    return User(
        user_id=row["user_id"],
        phone=row["phone"],
        name=row["name"],
        role=Role(row["role"]),
        status=UserStatus(row["status"]),
        password_hash=row["password_hash"],
        salt=row["salt"],
    )


def _address(row: Any) -> Address:
    return Address(
        address_id=row["address_id"],
        customer_id=row["customer_id"],
        contact=row["contact"],
        phone=row["phone"],
        detail=row["detail"],
        lng=row["lng"],
        lat=row["lat"],
        is_default=bool(row["is_default"]),
    )


def _shop(row: Any) -> Shop:
    return Shop(
        shop_id=row["shop_id"],
        merchant_id=row["merchant_id"],
        name=row["name"],
        address=row["address"],
        lng=row["lng"],
        lat=row["lat"],
        delivery_range_km=row["delivery_range_km"],
        business_status=BusinessStatus(row["business_status"]),
        open_time=row["open_time"],
        close_time=row["close_time"],
    )


def _dish(row: Any) -> Dish:
    return Dish(
        dish_id=row["dish_id"],
        shop_id=row["shop_id"],
        name=row["name"],
        category=row["category"],
        description=row["description"],
        status=DishStatus(row["status"]),
    )


def _spec(row: Any) -> DishSpec:
    return DishSpec(
        spec_id=row["spec_id"],
        dish_id=row["dish_id"],
        name=row["name"],
        price=money(row["price"]),
        stock=row["stock"],
        dish_name=row["dish_name"] if "dish_name" in row.keys() else "",
        shop_id=row["shop_id"] if "shop_id" in row.keys() else 0,
    )


def _order(row: Any) -> Order:
    return Order(
        order_id=row["order_id"],
        order_no=row["order_no"],
        request_id=row["request_id"],
        customer_id=row["customer_id"],
        shop_id=row["shop_id"],
        address_snapshot=row["address_snapshot"],
        goods_amount=money(row["goods_amount"]),
        delivery_fee=money(row["delivery_fee"]),
        packaging_fee=money(row["packaging_fee"]),
        amount=money(row["amount"]),
        status=OrderStatus(row["status"]),
        version=row["version"],
        note=row["note"],
        cancel_reason=row["cancel_reason"],
        created_at=parse_datetime(row["created_at"]) or utc_now(),
        updated_at=parse_datetime(row["updated_at"]) or utc_now(),
    )


def _item(row: Any) -> OrderItem:
    return OrderItem(
        order_item_id=row["order_item_id"],
        spec_id=row["spec_id"],
        name_snapshot=row["name_snapshot"],
        spec_snapshot=row["spec_snapshot"],
        unit_price=money(row["unit_price"]),
        quantity=row["quantity"],
    )


def _payment(row: Any) -> Payment:
    return Payment(
        payment_id=row["payment_id"],
        payment_no=row["payment_no"],
        order_id=row["order_id"],
        amount=money(row["amount"]),
        status=PaymentStatus(row["status"]),
        channel=row["channel"],
        paid_at=parse_datetime(row["paid_at"]),
    )


def _refund(row: Any) -> Refund:
    return Refund(
        refund_id=row["refund_id"],
        refund_no=row["refund_no"],
        order_id=row["order_id"],
        amount=money(row["amount"]),
        status=RefundStatus(row["status"]),
        responsibility=Responsibility(row["responsibility"]),
        reason=row["reason"],
        retry_count=row["retry_count"],
        created_at=parse_datetime(row["created_at"]) or utc_now(),
    )


def _task(row: Any) -> DeliveryTask:
    return DeliveryTask(
        task_id=row["task_id"],
        task_no=row["task_no"],
        order_id=row["order_id"],
        rider_id=row["rider_id"],
        status=DeliveryStatus(row["status"]),
        assigned_at=parse_datetime(row["assigned_at"]) or utc_now(),
        picked_at=parse_datetime(row["picked_at"]),
        delivered_at=parse_datetime(row["delivered_at"]),
        fail_reason=row["fail_reason"],
    )


class Store:
    """Repository facade for all aggregates."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ---------------------------- users ----------------------------
    def create_user(self, phone: str, name: str, role: Role,
                    password_hash: str, salt: str) -> int:
        cur = self.db.execute(
            "INSERT INTO users(phone,name,role,password_hash,salt) VALUES(?,?,?,?,?)",
            (phone, name, role.value, password_hash, salt),
        )
        return int(cur.lastrowid)

    def get_user(self, user_id: int) -> Optional[User]:
        row = self.db.fetchone("SELECT * FROM users WHERE user_id=?", (user_id,))
        return _user(row) if row else None

    def get_user_by_phone(self, phone: str) -> Optional[User]:
        row = self.db.fetchone("SELECT * FROM users WHERE phone=?", (phone,))
        return _user(row) if row else None

    def list_users(self, role: Optional[Role] = None) -> List[User]:
        if role:
            rows = self.db.fetchall("SELECT * FROM users WHERE role=? ORDER BY user_id", (role.value,))
        else:
            rows = self.db.fetchall("SELECT * FROM users ORDER BY user_id")
        return [_user(r) for r in rows]

    # --------------------------- addresses --------------------------
    def create_address(self, customer_id: int, contact: str, phone: str,
                       detail: str, lng: float, lat: float, is_default: bool = False) -> int:
        cur = self.db.execute(
            "INSERT INTO addresses(customer_id,contact,phone,detail,lng,lat,is_default)"
            " VALUES(?,?,?,?,?,?,?)",
            (customer_id, contact, phone, detail, lng, lat, int(is_default)),
        )
        return int(cur.lastrowid)

    def get_address(self, address_id: int) -> Optional[Address]:
        row = self.db.fetchone("SELECT * FROM addresses WHERE address_id=?", (address_id,))
        return _address(row) if row else None

    def list_addresses(self, customer_id: int) -> List[Address]:
        rows = self.db.fetchall(
            "SELECT * FROM addresses WHERE customer_id=? ORDER BY is_default DESC, address_id",
            (customer_id,),
        )
        return [_address(r) for r in rows]

    # ----------------------------- shops ----------------------------
    def create_shop(self, merchant_id: int, name: str, address: str, lng: float,
                    lat: float, delivery_range_km: float = 3.0) -> int:
        cur = self.db.execute(
            "INSERT INTO shops(merchant_id,name,address,lng,lat,delivery_range_km)"
            " VALUES(?,?,?,?,?,?)",
            (merchant_id, name, address, lng, lat, delivery_range_km),
        )
        return int(cur.lastrowid)

    def get_shop(self, shop_id: int) -> Optional[Shop]:
        row = self.db.fetchone("SELECT * FROM shops WHERE shop_id=?", (shop_id,))
        return _shop(row) if row else None

    def list_shops(self, only_open: bool = True) -> List[Shop]:
        sql = "SELECT * FROM shops"
        if only_open:
            sql += " WHERE business_status='OPEN'"
        rows = self.db.fetchall(sql + " ORDER BY shop_id")
        return [_shop(r) for r in rows]

    def set_shop_status(self, shop_id: int, status: BusinessStatus) -> None:
        self.db.execute("UPDATE shops SET business_status=? WHERE shop_id=?",
                        (status.value, shop_id))

    # --------------------------- menu ------------------------------
    def create_dish(self, shop_id: int, name: str, category: str,
                    description: str = "") -> int:
        cur = self.db.execute(
            "INSERT INTO dishes(shop_id,name,category,description) VALUES(?,?,?,?)",
            (shop_id, name, category, description),
        )
        return int(cur.lastrowid)

    def add_spec(self, dish_id: int, name: str, price: object, stock: int) -> int:
        cur = self.db.execute(
            "INSERT INTO dish_specs(dish_id,name,price,stock) VALUES(?,?,?,?)",
            (dish_id, name, str(money(price)), stock),
        )
        return int(cur.lastrowid)

    def get_dish(self, dish_id: int) -> Optional[Dish]:
        row = self.db.fetchone("SELECT * FROM dishes WHERE dish_id=?", (dish_id,))
        return _dish(row) if row else None

    def get_spec(self, spec_id: int) -> Optional[DishSpec]:
        row = self.db.fetchone(
            "SELECT s.*, d.name AS dish_name, d.shop_id AS shop_id"
            " FROM dish_specs s JOIN dishes d ON d.dish_id=s.dish_id WHERE s.spec_id=?",
            (spec_id,),
        )
        return _spec(row) if row else None

    def list_menu(self, shop_id: int) -> List[Dict[str, Any]]:
        dishes = self.db.fetchall(
            "SELECT * FROM dishes WHERE shop_id=? ORDER BY category, dish_id", (shop_id,)
        )
        result: List[Dict[str, Any]] = []
        for dish_row in dishes:
            specs = self.db.fetchall(
                "SELECT s.*, d.name AS dish_name, d.shop_id AS shop_id"
                " FROM dish_specs s JOIN dishes d ON d.dish_id=s.dish_id"
                " WHERE s.dish_id=? ORDER BY s.spec_id",
                (dish_row["dish_id"],),
            )
            result.append({
                "dish": _dish(dish_row),
                "specs": [_spec(s) for s in specs],
            })
        return result

    def search_dishes(self, keyword: str = "", category: str = "",
                      max_price: Optional[object] = None) -> List[Dict[str, Any]]:
        clauses = ["d.status='ON_SALE'", "s.business_status='OPEN'"]
        params: List[Any] = []
        if keyword:
            clauses.append("(d.name LIKE ? OR d.description LIKE ?)")
            params.extend([f"%{keyword}%", f"%{keyword}%"])
        if category:
            clauses.append("d.category=?")
            params.append(category)
        if max_price is not None:
            clauses.append("EXISTS (SELECT 1 FROM dish_specs x WHERE x.dish_id=d.dish_id AND CAST(x.price AS REAL)<=?)")
            params.append(float(money(max_price)))
        sql = (
            "SELECT d.*, s.name AS shop_name, s.shop_id AS shop_id,"
            " (SELECT MIN(CAST(p.price AS REAL)) FROM dish_specs p WHERE p.dish_id=d.dish_id) AS min_price"
            " FROM dishes d JOIN shops s ON s.shop_id=d.shop_id"
            " WHERE " + " AND ".join(clauses) + " ORDER BY d.dish_id"
        )
        return [dict(r) for r in self.db.fetchall(sql, params)]

    def set_spec_price(self, spec_id: int, price: object) -> None:
        self.db.execute("UPDATE dish_specs SET price=? WHERE spec_id=?", (str(money(price)), spec_id))

    def set_spec_stock(self, spec_id: int, stock: int) -> None:
        if stock < 0:
            raise ValueError("库存不能为负数")
        self.db.execute("UPDATE dish_specs SET stock=? WHERE spec_id=?", (stock, spec_id))

    def deduct_stock(self, spec_id: int, quantity: int) -> bool:
        cur = self.db.execute(
            "UPDATE dish_specs SET stock=stock-? WHERE spec_id=? AND stock>=?",
            (quantity, spec_id, quantity),
        )
        return cur.rowcount == 1

    def restore_stock(self, spec_id: int, quantity: int) -> None:
        self.db.execute("UPDATE dish_specs SET stock=stock+? WHERE spec_id=?", (quantity, spec_id))

    def set_dish_status(self, dish_id: int, status: DishStatus) -> None:
        self.db.execute("UPDATE dishes SET status=? WHERE dish_id=?", (status.value, dish_id))

    # ----------------------------- cart -----------------------------
    def ensure_cart(self, customer_id: int) -> int:
        row = self.db.fetchone("SELECT cart_id FROM carts WHERE customer_id=?", (customer_id,))
        if row:
            return row["cart_id"]
        cur = self.db.execute("INSERT INTO carts(customer_id) VALUES(?)", (customer_id,))
        return int(cur.lastrowid)

    def get_cart_shop(self, customer_id: int) -> Optional[int]:
        row = self.db.fetchone("SELECT shop_id FROM carts WHERE customer_id=?", (customer_id,))
        return row["shop_id"] if row and row["shop_id"] else None

    def set_cart_shop(self, customer_id: int, shop_id: int) -> None:
        self.ensure_cart(customer_id)
        self.db.execute("UPDATE carts SET shop_id=? WHERE customer_id=?", (shop_id, customer_id))

    def get_cart_item_quantity(self, cart_id: int, spec_id: int) -> int:
        row = self.db.fetchone(
            "SELECT quantity FROM cart_items WHERE cart_id=? AND spec_id=?",
            (cart_id, spec_id),
        )
        return int(row["quantity"]) if row else 0

    def add_cart_item(self, cart_id: int, spec_id: int, quantity: int) -> None:
        self.db.execute(
            "INSERT INTO cart_items(cart_id,spec_id,quantity) VALUES(?,?,?)"
            " ON CONFLICT(cart_id,spec_id) DO UPDATE SET quantity=quantity+excluded.quantity",
            (cart_id, spec_id, quantity),
        )

    def set_cart_quantity(self, cart_id: int, spec_id: int, quantity: int) -> None:
        if quantity <= 0:
            self.db.execute("DELETE FROM cart_items WHERE cart_id=? AND spec_id=?", (cart_id, spec_id))
        else:
            self.db.execute("UPDATE cart_items SET quantity=? WHERE cart_id=? AND spec_id=?",
                            (quantity, cart_id, spec_id))

    def remove_cart_item(self, cart_id: int, spec_id: int) -> None:
        self.db.execute("DELETE FROM cart_items WHERE cart_id=? AND spec_id=?", (cart_id, spec_id))

    def list_cart_items(self, customer_id: int) -> List[CartItem]:
        rows = self.db.fetchall(
            "SELECT ci.*, s.name AS spec_name, s.price, s.stock, d.name AS dish_name, d.shop_id"
            " FROM cart_items ci JOIN carts c ON c.cart_id=ci.cart_id"
            " JOIN dish_specs s ON s.spec_id=ci.spec_id JOIN dishes d ON d.dish_id=s.dish_id"
            " WHERE c.customer_id=? ORDER BY ci.cart_item_id",
            (customer_id,),
        )
        return [
            CartItem(
                cart_item_id=r["cart_item_id"],
                spec_id=r["spec_id"],
                quantity=r["quantity"],
                spec_name=r["spec_name"],
                dish_name=r["dish_name"],
                unit_price=money(r["price"]),
                stock=r["stock"],
                shop_id=r["shop_id"],
            )
            for r in rows
        ]

    def clear_cart(self, customer_id: int) -> None:
        self.db.execute(
            "DELETE FROM cart_items WHERE cart_id IN (SELECT cart_id FROM carts WHERE customer_id=?)",
            (customer_id,),
        )
        self.db.execute("UPDATE carts SET shop_id=NULL WHERE customer_id=?", (customer_id,))

    # --------------------------- orders -----------------------------
    def insert_order(self, order_no: str, request_id: str, customer_id: int, shop_id: int,
                     address_snapshot: str, goods_amount: Decimal, delivery_fee: Decimal,
                     packaging_fee: Decimal, amount: Decimal, status: OrderStatus,
                     note: str = "") -> int:
        now = iso(utc_now())
        cur = self.db.execute(
            "INSERT INTO orders(order_no,request_id,customer_id,shop_id,address_snapshot,"
            "goods_amount,delivery_fee,packaging_fee,amount,status,note,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (order_no, request_id, customer_id, shop_id, address_snapshot, str(goods_amount),
             str(delivery_fee), str(packaging_fee), str(amount), status.value, note, now, now),
        )
        return int(cur.lastrowid)

    def insert_order_item(self, order_id: int, spec_id: int, name_snapshot: str,
                          spec_snapshot: str, unit_price: Decimal, quantity: int) -> None:
        self.db.execute(
            "INSERT INTO order_items(order_id,spec_id,name_snapshot,spec_snapshot,unit_price,quantity)"
            " VALUES(?,?,?,?,?,?)",
            (order_id, spec_id, name_snapshot, spec_snapshot, str(unit_price), quantity),
        )

    def get_order(self, order_id: int) -> Optional[Order]:
        row = self.db.fetchone("SELECT * FROM orders WHERE order_id=?", (order_id,))
        return _order(row) if row else None

    def get_order_by_no(self, order_no: str) -> Optional[Order]:
        row = self.db.fetchone("SELECT * FROM orders WHERE order_no=?", (order_no,))
        return _order(row) if row else None

    def get_order_by_request(self, request_id: str) -> Optional[Order]:
        row = self.db.fetchone("SELECT * FROM orders WHERE request_id=?", (request_id,))
        return _order(row) if row else None

    def list_orders(self, customer_id: Optional[int] = None,
                    shop_id: Optional[int] = None,
                    status: Optional[OrderStatus] = None,
                    limit: int = 100) -> List[Order]:
        clauses: List[str] = []
        params: List[Any] = []
        if customer_id is not None:
            clauses.append("customer_id=?")
            params.append(customer_id)
        if shop_id is not None:
            clauses.append("shop_id=?")
            params.append(shop_id)
        if status:
            clauses.append("status=?")
            params.append(status.value)
        sql = "SELECT * FROM orders"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY order_id DESC LIMIT ?"
        params.append(limit)
        return [_order(r) for r in self.db.fetchall(sql, params)]

    def update_order_status(self, order_id: int, status: OrderStatus,
                            expected_version: int, reason: str = "") -> bool:
        cur = self.db.execute(
            "UPDATE orders SET status=?, version=version+1, updated_at=?,"
            " cancel_reason=CASE WHEN ?='' THEN cancel_reason ELSE ? END"
            " WHERE order_id=? AND version=?",
            (status.value, iso(utc_now()), reason, reason, order_id, expected_version),
        )
        return cur.rowcount == 1

    def list_order_items(self, order_id: int) -> List[OrderItem]:
        rows = self.db.fetchall("SELECT * FROM order_items WHERE order_id=? ORDER BY order_item_id",
                                (order_id,))
        return [_item(r) for r in rows]

    def restore_order_stock(self, order_id: int) -> bool:
        """Restore reserved stock once for an order that never entered production."""
        with self.db.transaction():
            cur = self.db.execute(
                "UPDATE orders SET stock_restored=1 WHERE order_id=? AND stock_restored=0",
                (order_id,),
            )
            if cur.rowcount != 1:
                return False
            for item in self.list_order_items(order_id):
                self.restore_stock(item.spec_id, item.quantity)
            return True

    # --------------------------- payments ---------------------------
    def insert_payment(self, payment_no: str, order_id: int, amount: Decimal,
                       channel: str = "sandbox") -> int:
        cur = self.db.execute(
            "INSERT INTO payments(payment_no,order_id,amount,status,channel,created_at)"
            " VALUES(?,?,?,'CREATED',?,?)",
            (payment_no, order_id, str(amount), channel, iso(utc_now())),
        )
        return int(cur.lastrowid)

    def get_payment(self, payment_no: str) -> Optional[Payment]:
        row = self.db.fetchone("SELECT * FROM payments WHERE payment_no=?", (payment_no,))
        return _payment(row) if row else None

    def get_active_payment(self, order_id: int) -> Optional[Payment]:
        row = self.db.fetchone(
            "SELECT * FROM payments WHERE order_id=? AND status IN ('CREATED','SUCCESS')"
            " ORDER BY payment_id DESC LIMIT 1",
            (order_id,),
        )
        return _payment(row) if row else None

    def update_payment(self, payment_no: str, status: PaymentStatus,
                       paid_at: Optional[datetime] = None) -> bool:
        cur = self.db.execute(
            "UPDATE payments SET status=?, paid_at=? WHERE payment_no=?",
            (status.value, iso(paid_at or utc_now()), payment_no),
        )
        return cur.rowcount == 1

    # --------------------------- refunds ----------------------------
    def insert_refund(self, refund_no: str, order_id: int, amount: Decimal,
                      responsibility: Responsibility, reason: str) -> int:
        cur = self.db.execute(
            "INSERT INTO refunds(refund_no,order_id,amount,status,responsibility,reason,created_at)"
            " VALUES(?,?,?,'PROCESSING',?,?,?)",
            (refund_no, order_id, str(amount), responsibility.value, reason, iso(utc_now())),
        )
        return int(cur.lastrowid)

    def get_refund(self, refund_no: str) -> Optional[Refund]:
        row = self.db.fetchone("SELECT * FROM refunds WHERE refund_no=?", (refund_no,))
        return _refund(row) if row else None

    def get_active_refund(self, order_id: int) -> Optional[Refund]:
        row = self.db.fetchone(
            "SELECT * FROM refunds WHERE order_id=? AND status IN ('PROCESSING','REFUNDED')"
            " ORDER BY refund_id DESC LIMIT 1",
            (order_id,),
        )
        return _refund(row) if row else None

    def update_refund(self, refund_no: str, status: RefundStatus,
                      retry_count: Optional[int] = None) -> bool:
        if retry_count is None:
            cur = self.db.execute("UPDATE refunds SET status=? WHERE refund_no=?",
                                  (status.value, refund_no))
        else:
            cur = self.db.execute("UPDATE refunds SET status=?, retry_count=? WHERE refund_no=?",
                                  (status.value, retry_count, refund_no))
        return cur.rowcount == 1

    # -------------------------- delivery ----------------------------
    def insert_delivery_task(self, task_no: str, order_id: int, rider_id: Optional[int],
                             status: DeliveryStatus = DeliveryStatus.ASSIGNED) -> int:
        cur = self.db.execute(
            "INSERT INTO delivery_tasks(task_no,order_id,rider_id,status,assigned_at)"
            " VALUES(?,?,?,?,?)",
            (task_no, order_id, rider_id, status.value, iso(utc_now())),
        )
        return int(cur.lastrowid)

    def get_delivery_task(self, task_id: int) -> Optional[DeliveryTask]:
        row = self.db.fetchone("SELECT * FROM delivery_tasks WHERE task_id=?", (task_id,))
        return _task(row) if row else None

    def get_delivery_task_by_no(self, task_no: str) -> Optional[DeliveryTask]:
        row = self.db.fetchone("SELECT * FROM delivery_tasks WHERE task_no=?", (task_no,))
        return _task(row) if row else None

    def get_active_task_for_order(self, order_id: int) -> Optional[DeliveryTask]:
        row = self.db.fetchone(
            "SELECT * FROM delivery_tasks WHERE order_id=? AND status IN"
            " ('ASSIGNED','PICKED_UP','DELIVERING','EXCEPTION') ORDER BY task_id DESC LIMIT 1",
            (order_id,),
        )
        return _task(row) if row else None

    def update_delivery_task(self, task_id: int, status: DeliveryStatus,
                             rider_id: Optional[int] = None, fail_reason: str = "") -> bool:
        sets = ["status=?"]
        params: List[Any] = [status.value]
        if rider_id is not None:
            sets.append("rider_id=?")
            params.append(rider_id)
        if status == DeliveryStatus.PICKED_UP:
            sets.append("picked_at=?")
            params.append(iso(utc_now()))
        if status == DeliveryStatus.DELIVERED:
            sets.append("delivered_at=?")
            params.append(iso(utc_now()))
        if fail_reason:
            sets.append("fail_reason=?")
            params.append(fail_reason)
        params.append(task_id)
        cur = self.db.execute(f"UPDATE delivery_tasks SET {', '.join(sets)} WHERE task_id=?", params)
        return cur.rowcount == 1

    def list_rider_tasks(self, rider_id: int, active_only: bool = True) -> List[DeliveryTask]:
        sql = "SELECT * FROM delivery_tasks WHERE rider_id=?"
        if active_only:
            sql += " AND status IN ('ASSIGNED','PICKED_UP','DELIVERING','EXCEPTION')"
        sql += " ORDER BY task_id DESC"
        return [_task(r) for r in self.db.fetchall(sql, (rider_id,))]

    def add_delivery_exception(self, task_id: int, reason: str, note: str = "") -> int:
        cur = self.db.execute(
            "INSERT INTO delivery_exceptions(task_id,reason,note,created_at) VALUES(?,?,?,?)",
            (task_id, reason, note, iso(utc_now())),
        )
        return int(cur.lastrowid)

    def count_active_tasks_for_rider(self, rider_id: int) -> int:
        row = self.db.fetchone(
            "SELECT COUNT(*) AS n FROM delivery_tasks WHERE rider_id=?"
            " AND status IN ('ASSIGNED','PICKED_UP','DELIVERING')",
            (rider_id,),
        )
        return int(row["n"]) if row else 0

    # ---------------------------- logs -----------------------------
    def log(self, operator_id: int, role: Role, action: str, object_type: str,
            object_id: str, before_value: str = "", after_value: str = "",
            reason: str = "") -> None:
        self.db.execute(
            "INSERT INTO operation_logs(operator_id,role,action,object_type,object_id,"
            "before_value,after_value,reason,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (operator_id, role.value, action, object_type, object_id, before_value,
             after_value, reason, iso(utc_now())),
        )

    def list_logs(self, limit: int = 200) -> List[OperationLog]:
        rows = self.db.fetchall("SELECT * FROM operation_logs ORDER BY log_id DESC LIMIT ?", (limit,))
        return [
            OperationLog(
                log_id=r["log_id"], operator_id=r["operator_id"], role=r["role"],
                action=r["action"], object_type=r["object_type"], object_id=r["object_id"],
                before_value=r["before_value"], after_value=r["after_value"],
                reason=r["reason"], created_at=parse_datetime(r["created_at"]) or utc_now(),
            )
            for r in rows
        ]

    # --------------------------- outbox -----------------------------
    def add_outbox(self, event_type: str, payload: Dict[str, Any]) -> None:
        self.db.execute(
            "INSERT INTO outbox_events(event_type,payload,created_at) VALUES(?,?,?)",
            (event_type, json.dumps(payload, ensure_ascii=False), iso(utc_now())),
        )

    def list_outbox(self, limit: int = 100) -> List[Dict[str, Any]]:
        rows = self.db.fetchall("SELECT * FROM outbox_events ORDER BY event_id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def mark_outbox(self, event_id: int) -> None:
        self.db.execute("UPDATE outbox_events SET status='DELIVERED' WHERE event_id=?", (event_id,))

    # ---------------------------- stats -----------------------------
    def merchant_stats(self, shop_id: int) -> MerchantStats:
        row = self.db.fetchone(
            "SELECT COUNT(*) AS n,"
            " COALESCE(SUM(CASE WHEN status='COMPLETED' THEN CAST(amount AS REAL) ELSE 0 END),0) AS gross,"
            " (SELECT COALESCE(SUM(CAST(r.amount AS REAL)),0) FROM refunds r"
            "  JOIN orders o2 ON o2.order_id=r.order_id"
            "  WHERE o2.shop_id=? AND r.status='REFUNDED') AS refunded"
            " FROM orders WHERE shop_id=? AND status IN ('COMPLETED','REFUNDED')",
            (shop_id, shop_id),
        )
        gross = money(row["gross"] if row else 0)
        refunded = money(row["refunded"] if row else 0)
        revenue = money(gross - refunded)
        count = int(row["n"] if row else 0)
        avg = money(revenue / count) if count else money(0)
        dish_rows = self.db.fetchall(
            "SELECT oi.name_snapshot, SUM(oi.quantity) AS qty FROM order_items oi"
            " JOIN orders o ON o.order_id=oi.order_id"
            " WHERE o.shop_id=? AND o.status='COMPLETED' GROUP BY oi.name_snapshot",
            (shop_id,),
        )
        return MerchantStats(count, revenue, avg, {r["name_snapshot"]: int(r["qty"]) for r in dish_rows})

    def admin_stats(self) -> AdminStats:
        row = self.db.fetchone(
            "SELECT COUNT(*) AS total,"
            " SUM(CASE WHEN status NOT IN ('PENDING_PAYMENT','CANCELLED') THEN 1 ELSE 0 END) AS paid,"
            " SUM(CASE WHEN status IN ('CANCELLED','REFUNDING','REFUNDED') THEN 1 ELSE 0 END) AS cancel_count,"
            " COALESCE(SUM(CASE WHEN status='COMPLETED' THEN CAST(amount AS REAL) ELSE 0 END),0) AS gmv"
            " FROM orders"
        )
        total = int(row["total"] if row else 0)
        paid = int(row["paid"] if row else 0)
        cancelled = int(row["cancel_count"] if row else 0)
        delivery = self.db.fetchone(
            "SELECT AVG((julianday(delivered_at)-julianday(assigned_at))*24*60) AS m"
            " FROM delivery_tasks WHERE status='DELIVERED'"
        )
        minutes = float(delivery["m"]) if delivery and delivery["m"] is not None else 0.0
        return AdminStats(
            order_count=total,
            paid_count=paid,
            cancel_count=cancelled,
            gmv=money(row["gmv"] if row else 0),
            cancel_rate=round(cancelled / paid, 4) if paid else 0.0,
            average_delivery_minutes=round(minutes, 2),
        )
