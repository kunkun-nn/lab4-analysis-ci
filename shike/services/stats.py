"""Statistics and audit-log services."""

from __future__ import annotations

from typing import List

from ..models import AdminStats, MerchantStats, OperationLog, PermissionDenied, Role
from ..store import Store
from .auth import AuthService


class StatsService:
    def __init__(self, store: Store, auth: AuthService) -> None:
        self.store = store
        self.auth = auth

    def merchant(self, merchant_id: int, shop_id: int) -> MerchantStats:
        self.auth.require(merchant_id, Role.MERCHANT)
        shop = self.store.get_shop(shop_id)
        if shop is None or shop.merchant_id != merchant_id:
            raise PermissionDenied("不能查看其他店铺的统计")
        return self.store.merchant_stats(shop_id)

    def admin(self, admin_id: int) -> AdminStats:
        self.auth.require(admin_id, Role.ADMIN)
        return self.store.admin_stats()


class AuditService:
    def __init__(self, store: Store, auth: AuthService) -> None:
        self.store = store
        self.auth = auth

    def list_logs(self, admin_id: int, limit: int = 200) -> List[OperationLog]:
        self.auth.require(admin_id, Role.ADMIN)
        return self.store.list_logs(limit)

    def list_outbox(self, admin_id: int, limit: int = 100):
        self.auth.require(admin_id, Role.ADMIN)
        return self.store.list_outbox(limit)
