"""Application composition root."""

from __future__ import annotations

from pathlib import Path

from .database import Database
from .services.auth import AuthService
from .services.cart import CartService
from .services.catalog import CatalogService
from .services.delivery import DeliveryService
from .services.orders import OrderService
from .services.payments import PaymentService
from .services.refunds import RefundService
from .services.stats import AuditService, StatsService
from .store import Store


class App:
    """Wire repositories and services together.

    The class is deliberately a plain object rather than a global singleton:
    tests create an App with ``:memory:`` and each CLI invocation creates its
    own instance with the SQLite file.
    """

    def __init__(self, db_path: str = "shike.db", reset: bool = False) -> None:
        if reset and db_path != ":memory:":
            path = Path(db_path)
            if path.exists():
                path.unlink()
        self.db = Database(db_path)
        self.store = Store(self.db)
        self.auth = AuthService(self.store)
        self.catalog = CatalogService(self.store, self.auth)
        self.cart = CartService(self.store, self.auth)
        self.payments = PaymentService(self.store)
        self.orders = OrderService(self.store, self.auth, self.catalog, self.payments)
        self.refunds = RefundService(self.store, self.payments)
        self.orders.set_refund_service(self.refunds)
        self.delivery = DeliveryService(self.store, self.auth, self.orders, self.refunds)
        self.stats = StatsService(self.store, self.auth)
        self.audit = AuditService(self.store, self.auth)

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> "App":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
