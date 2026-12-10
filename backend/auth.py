#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""认证模块：PBKDF2 密码校验 + 内存 token 会话 + 角色权限。

sys_user.password_hash 格式：pbkdf2_sha256$<iterations>$<salt_hex>$<hash_hex>
角色：ADMIN / DATA_OPS 可写；ANALYST 只读。
会话存内存，进程重启即失效（本地课程演示足够；生产应换持久化 session）。
"""

import base64
import hashlib
import hmac
import os
import secrets
import threading
import time

from . import db

ITERATIONS = 180_000
SESSIONS = {}          # token -> {user_id, username, role_code, nickname, expire_at}
LOCK = threading.Lock()
TOKEN_TTL = 8 * 3600   # 8 小时


def _b64(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hash_password(password, iterations=ITERATIONS):
    """格式：pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>
    salt 12 字节、hash 20 字节用 base64 编码，整串约 65 字符，
    适配 sys_user.password_hash varchar(100)。"""
    salt = os.urandom(12)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)[:20]
    return f"pbkdf2_sha256${iterations}${_b64(salt)}${_b64(dk)}"


def verify_password(password, stored):
    if not stored or not stored.startswith("pbkdf2_sha256$"):
        return False
    try:
        _, iter_s, salt_b64, hash_b64 = stored.split("$", 3)
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"),
            _unb64(salt_b64), int(iter_s),
        )[:20]
        return hmac.compare_digest(_b64(dk), hash_b64)
    except (ValueError, TypeError):
        return False


def authenticate(username, password):
    """返回用户信息 dict 或 None。"""
    rows = db.query(
        "SELECT id, username, password_hash, nickname, role_code, status "
        "FROM sys_user WHERE username = " + db.sql_str(username) + " AND deleted = 0"
    )
    if not rows:
        return None
    u = rows[0]
    if str(u["status"]) != "1":
        return None
    if not verify_password(password, u["password_hash"]):
        return None
    return {
        "id": int(u["id"]), "username": u["username"],
        "nickname": u["nickname"], "role_code": u["role_code"],
    }


def create_session(user):
    token = secrets.token_urlsafe(32)
    with LOCK:
        SESSIONS[token] = dict(user, expire_at=time.time() + TOKEN_TTL)
    return token


def get_session(token):
    if not token:
        return None
    with LOCK:
        s = SESSIONS.get(token)
        if not s:
            return None
        if s["expire_at"] < time.time():
            SESSIONS.pop(token, None)
            return None
        return {k: v for k, v in s.items() if k != "expire_at"}


def destroy_session(token):
    with LOCK:
        SESSIONS.pop(token, None)


def can_write(user):
    return bool(user and user.get("role_code") in ("ADMIN", "DATA_OPS"))
