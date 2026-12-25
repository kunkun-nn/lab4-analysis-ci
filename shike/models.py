"""Domain models and state rules for the Shike delivery system.

The module intentionally depends only on the Python standard library so the
project can be built and run on a clean teaching machine.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Dict, Iterable, Optional, Set


CENT = Decimal("0.01")


def money(value: object) -> Decimal:
    """Return a two-decimal Decimal and reject non-finite input."""
    dec = Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    if not dec.is_finite():
        raise ValueError("金额必须是有限数字")
    return dec


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_datetime(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    return datetime.fromisoformat(value)


def iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def make_no(prefix: str) -> str:
    """Create a human-readable unique business number."""
    stamp = utc_now().strftime("%Y%m%d%H%M%S")
    return f"{prefix}-{stamp}-{uuid.uuid4().hex[:6].upper()}"


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * radius * math.asin(math.sqrt(a)), 3)


class Role(str, Enum):
    CUSTOMER = "CUSTOMER"
    MERCHANT = "MERCHANT"
    RIDER = "RIDER"
    ADMIN = "ADMIN"


class UserStatus(str, Enum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class BusinessStatus(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class DishStatus(str, Enum):
    ON_SALE = "ON_SALE"
    SOLD_OUT = "SOLD_OUT"
    OFF_SHELF = "OFF_SHELF"


class OrderStatus(str, Enum):
    PENDING_PAYMENT = "PENDING_PAYMENT"
    PENDING_ACCEPT = "PENDING_ACCEPT"
    PREPARING = "PREPARING"
    READY_FOR_DELIVERY = "READY_FOR_DELIVERY"
    DELIVERING = "DELIVERING"
    DELIVERY_EXCEPTION = "DELIVERY_EXCEPTION"
    DELIVERED = "DELIVERED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    REFUNDING = "REFUNDING"
    REFUNDED = "REFUNDED"


class PaymentStatus(str, Enum):
    CREATED = "CREATED"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class RefundStatus(str, Enum):
    PROCESSING = "PROCESSING"
    REFUNDED = "REFUNDED"
    FAILED = "FAILED"


class DeliveryStatus(str, Enum):
    ASSIGNED = "ASSIGNED"
    PICKED_UP = "PICKED_UP"
    DELIVERING = "DELIVERING"
    DELIVERED = "DELIVERED"
    EXCEPTION = "EXCEPTION"
    CANCELLED = "CANCELLED"


class Responsibility(str, Enum):
    MERCHANT = "MERCHANT"
    PLATFORM = "PLATFORM"
    CUSTOMER = "CUSTOMER"


# The transition table is the executable version of the Lab 2 state diagram.
ALLOWED_TRANSITIONS: Dict[OrderStatus, Set[OrderStatus]] = {
    OrderStatus.PENDING_PAYMENT: {OrderStatus.PENDING_ACCEPT, OrderStatus.CANCELLED},
    OrderStatus.PENDING_ACCEPT: {OrderStatus.PREPARING, OrderStatus.REFUNDING},
    OrderStatus.PREPARING: {OrderStatus.READY_FOR_DELIVERY, OrderStatus.REFUNDING},
    OrderStatus.READY_FOR_DELIVERY: {OrderStatus.DELIVERING, OrderStatus.REFUNDING},
    OrderStatus.DELIVERING: {OrderStatus.DELIVERED, OrderStatus.DELIVERY_EXCEPTION},
    OrderStatus.DELIVERY_EXCEPTION: {OrderStatus.DELIVERING, OrderStatus.REFUNDING},
    OrderStatus.DELIVERED: {OrderStatus.COMPLETED, OrderStatus.REFUNDING},
    OrderStatus.COMPLETED: {OrderStatus.REFUNDING},
    OrderStatus.CANCELLED: set(),
    OrderStatus.REFUNDING: {OrderStatus.REFUNDED},
    OrderStatus.REFUNDED: set(),
}


class DomainError(Exception):
    """Base class for expected business errors."""


class ValidationError(DomainError):
    """Input does not satisfy a business rule."""


class NotFoundError(DomainError):
    """The requested entity does not exist."""


class PermissionDenied(DomainError):
    """The actor is not allowed to perform the action."""


class ConflictError(DomainError):
    """Current state conflicts with the requested operation."""


class InsufficientStock(DomainError):
    """A SKU does not have enough stock."""


class InvalidTransition(ConflictError):
    """The order state machine does not allow this edge."""


def ensure_transition(current: OrderStatus, target: OrderStatus) -> None:
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidTransition(f"订单状态不能从 {current.value} 变为 {target.value}")


@dataclass
class User:
    user_id: int
    phone: str
    name: str
    role: Role
    status: UserStatus
    password_hash: str = ""
    salt: str = ""


@dataclass
class Address:
    address_id: int
    customer_id: int
    contact: str
    phone: str
    detail: str
    lng: float
    lat: float
    is_default: bool = False


@dataclass
class Shop:
    shop_id: int
    merchant_id: int
    name: str
    address: str
    lng: float
    lat: float
    delivery_range_km: float
    business_status: BusinessStatus
    open_time: str = "08:00"
    close_time: str = "22:00"


@dataclass
class Dish:
    dish_id: int
    shop_id: int
    name: str
    category: str
    description: str
    status: DishStatus


@dataclass
class DishSpec:
    spec_id: int
    dish_id: int
    name: str
    price: Decimal
    stock: int
    dish_name: str = ""
    shop_id: int = 0


@dataclass
class CartItem:
    cart_item_id: int
    spec_id: int
    quantity: int
    spec_name: str
    dish_name: str
    unit_price: Decimal
    stock: int
    shop_id: int


@dataclass
class OrderItem:
    order_item_id: int
    spec_id: int
    name_snapshot: str
    spec_snapshot: str
    unit_price: Decimal
    quantity: int

    @property
    def amount(self) -> Decimal:
        return money(self.unit_price * self.quantity)


@dataclass
class Order:
    order_id: int
    order_no: str
    request_id: str
    customer_id: int
    shop_id: int
    address_snapshot: str
    goods_amount: Decimal
    delivery_fee: Decimal
    packaging_fee: Decimal
    amount: Decimal
    status: OrderStatus
    version: int
    note: str = ""
    cancel_reason: str = ""
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def transition_to(self, target: OrderStatus, expected_version: int) -> None:
        if expected_version != self.version:
            raise ConflictError("订单已被其他操作更新，请刷新后重试")
        ensure_transition(self.status, target)
        self.status = target
        self.version += 1


@dataclass
class Payment:
    payment_id: int
    payment_no: str
    order_id: int
    amount: Decimal
    status: PaymentStatus
    channel: str
    paid_at: Optional[datetime] = None


@dataclass
class Refund:
    refund_id: int
    refund_no: str
    order_id: int
    amount: Decimal
    status: RefundStatus
    responsibility: Responsibility
    reason: str
    retry_count: int = 0
    created_at: datetime = field(default_factory=utc_now)


@dataclass
class DeliveryTask:
    task_id: int
    task_no: str
    order_id: int
    rider_id: Optional[int]
    status: DeliveryStatus
    assigned_at: datetime = field(default_factory=utc_now)
    picked_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    fail_reason: str = ""


@dataclass
class OperationLog:
    log_id: int
    operator_id: int
    role: str
    action: str
    object_type: str
    object_id: str
    before_value: str
    after_value: str
    reason: str
    created_at: datetime


@dataclass
class MerchantStats:
    order_count: int
    revenue: Decimal
    average_order_value: Decimal
    dish_sales: Dict[str, int]


@dataclass
class AdminStats:
    order_count: int
    paid_count: int
    cancel_count: int
    gmv: Decimal
    cancel_rate: float
    average_delivery_minutes: float


def cart_total(items: Iterable[CartItem]) -> Decimal:
    return money(sum((item.unit_price * item.quantity for item in items), Decimal("0")))
