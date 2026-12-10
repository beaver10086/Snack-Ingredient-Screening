#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性：把 sys_user 的 DEMO 占位哈希替换为真实 PBKDF2 哈希。

幂等：脚本可重复运行；每次都会重新生成随机 salt，因此重跑会让旧 token 失效。
账号密码（本地课程演示，写进文档）：
    admin     / admin123      管理员（可写）
    data_ops  / ops123        数据维护员（可写）
    analyst   / 123456        只读分析员（沿用前端演示值）
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import db, auth

ACCOUNTS = [
    ("admin", "admin123"),
    ("data_ops", "ops123"),
    ("analyst", "123456"),
]


def main():
    if not db.ping():
        print("[ERROR] 数据库连不上，请先启动 MySQL 3307")
        sys.exit(1)
    for username, password in ACCOUNTS:
        row = db.query(
            "SELECT id FROM sys_user WHERE username=" + db.sql_str(username) + " AND deleted=0"
        )
        if not row:
            print(f"[SKIP] 账号不存在：{username}")
            continue
        h = auth.hash_password(password)
        db.execute(
            f"UPDATE sys_user SET password_hash={db.sql_str(h)}, update_time=NOW() "
            f"WHERE id={int(row[0]['id'])}"
        )
        print(f"[OK] {username} / {password} -> 已写入真实 PBKDF2 哈希")
    print("\n=== 校验 ===")
    for username, password in ACCOUNTS:
        ok = auth.authenticate(username, password)
        print(f"  {username}/{password}: {'PASS' if ok else 'FAIL'}")


if __name__ == "__main__":
    main()
