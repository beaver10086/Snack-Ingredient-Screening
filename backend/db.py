#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""后端数据库访问层：纯标准库，subprocess 调用同机 mysql.exe。

与 crawler/ 下脚本保持同一连接约定（环境变量优先，回落开发机默认值）。
query() 用 mysql -B（带列名表头）输出，第一行即列名，NULL 转 Python None。
"""

import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MYSQL = os.environ.get("SNACK_MYSQL", r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe")
DB = os.environ.get("SNACK_DB", "snack_ingredient_screening")
DB_HOST = os.environ.get("SNACK_DB_HOST", "127.0.0.1")
DB_PORT = os.environ.get("SNACK_DB_PORT", "3307")
DB_USER = os.environ.get("SNACK_DB_USER", "root")
DB_PASSWORD = os.environ.get("SNACK_DB_PASSWORD", "")


def _env():
    if not DB_PASSWORD:
        return None
    e = dict(os.environ)
    e["MYSQL_PWD"] = DB_PASSWORD
    return e


def _base_cmd():
    return [
        MYSQL, f"-h{DB_HOST}", f"-P{DB_PORT}", f"-u{DB_USER}",
        "--default-character-set=utf8mb4", "-B", "-D", DB,
    ]


def sql_str(value):
    """SQL 字符串字面量：反斜杠与单引号转义，None -> NULL。"""
    if value is None:
        return "NULL"
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


import threading

# Windows 下并发 spawn mysql.exe 偶发失败（stderr 空、rc!=0），
# 用全局锁串行化所有 DB 调用，兼顾稳定性（本地课程演示并发量很低）。
_DB_LOCK = threading.RLock()


def _run(sql, timeout=40, retries=2):
    import time
    cmd = _base_cmd() + ["-e", sql.strip().rstrip(";")]
    last = None
    with _DB_LOCK:
        for i in range(retries + 1):
            try:
                p = subprocess.run(cmd, capture_output=True, env=_env(), timeout=timeout)
            except FileNotFoundError as e:
                raise RuntimeError(f"找不到 mysql.exe：{MYSQL}（可设 SNACK_MYSQL 环境变量）") from e
            if p.returncode == 0:
                return p
            last = p
            if i < retries:
                time.sleep(0.15 * (i + 1))
    err = (last.stderr or b"").decode("utf-8", "replace").strip()
    out = (last.stdout or b"").decode("utf-8", "replace").strip()
    raise RuntimeError(
        f"SQL 执行失败（重试 {retries} 次后）：{err or '(stderr 为空)'}；"
        f"stdout={out[:200]!r}；returncode={last.returncode}"
    )


def query(sql, timeout=40):
    """执行 SELECT，返回 list[dict]；列名取 mysql -B 的表头行；NULL -> None。"""
    p = _run(sql, timeout)
    if p.returncode != 0:
        raise RuntimeError("SQL 执行失败：" + p.stderr.decode("utf-8", "replace").strip())
    lines = [ln for ln in p.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
    if not lines:
        return []
    header = lines[0].split("\t")
    out = []
    for line in lines[1:]:
        cells = line.split("\t")
        cells += [None] * (len(header) - len(cells))
        out.append({h: (None if c == "NULL" else c) for h, c in zip(header, cells)})
    return out


def execute(sql, timeout=60):
    """执行写操作（可含多条语句 / 事务），成功返回 True，失败抛异常。"""
    p = _run(sql, timeout)
    if p.returncode != 0:
        raise RuntimeError("SQL 执行失败：" + p.stderr.decode("utf-8", "replace").strip())
    return True


def scalar(sql, default=None):
    rows = query(sql)
    if not rows:
        return default
    return next(iter(rows[0].values()))


def ping():
    try:
        return scalar("SELECT 1 AS ok") == "1"
    except Exception:
        return False


def log_action(user_id, action, target_table=None, target_id=None, detail=None):
    """写操作审计日志（sys_operation_log），失败不阻断主流程，但会打印到 stderr。"""
    try:
        execute(
            "INSERT INTO sys_operation_log (user_id,action,target_table,target_id,detail) VALUES ("
            f"{int(user_id) if user_id else 'NULL'},"
            f"{sql_str(action)},{sql_str(target_table)},"
            f"{int(target_id) if target_id else 'NULL'},{sql_str(detail)})"
        )
    except Exception as e:
        import sys
        print("[WARN] 写操作日志失败：" + str(e), file=sys.stderr)
