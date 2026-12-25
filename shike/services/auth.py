"""Authentication and role checks."""

from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
from typing import Optional

from ..models import (
    ConflictError,
    PermissionDenied,
    Role,
    User,
    UserStatus,
    ValidationError,
)
from ..store import Store


class AuthService:
    def __init__(self, store: Store) -> None:
        self.store = store

    @staticmethod
    def _hash(password: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), 120_000
        ).hex()

    def hash_new_password(self, password: str) -> tuple[str, str]:
        """Return (salt, hash) for a new account."""
        salt = os.urandom(16).hex()
        return salt, self._hash(password, salt)

    def register_customer(self, phone: str, password: str, name: str) -> User:
        phone = phone.strip()
        name = name.strip() or "顾客"
        if len(phone) < 6:
            raise ValidationError("手机号格式不正确")
        if len(password) < 6:
            raise ValidationError("密码至少 6 位")
        if self.store.get_user_by_phone(phone):
            raise ValidationError("手机号已注册")
        salt = os.urandom(16).hex()
        digest = self._hash(password, salt)
        try:
            user_id = self.store.create_user(phone, name, Role.CUSTOMER, digest, salt)
        except sqlite3.IntegrityError:
            raise ConflictError("手机号已注册") from None
        self.store.ensure_cart(user_id)
        user = self.store.get_user(user_id)
        if user is None:
            raise ConflictError("用户创建失败")
        return user

    def login(self, phone: str, password: str) -> User:
        user = self.store.get_user_by_phone(phone.strip())
        if user is None:
            raise PermissionDenied("手机号或密码错误")
        if user.status != UserStatus.ACTIVE:
            raise PermissionDenied("账号已被停用")
        if not hmac.compare_digest(user.password_hash, self._hash(password, user.salt)):
            raise PermissionDenied("手机号或密码错误")
        return user

    def require(self, user_id: int, role: Optional[Role] = None) -> User:
        user = self.store.get_user(user_id)
        if user is None:
            raise PermissionDenied("用户不存在")
        if user.status != UserStatus.ACTIVE:
            raise PermissionDenied("账号已被停用")
        if role is not None and user.role != role:
            raise PermissionDenied(f"需要 {role.value} 角色")
        return user
