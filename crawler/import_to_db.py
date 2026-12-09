#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
采集结果导入脚本：把采集器输出的 JSONL 灌入数据库原始层（阶段二 → 阶段三的桥）。

只用 Python 标准库。生成 SQL 文件后交给 mysql.exe 执行（事务包裹，幂等可重跑）。

三路数据：
  1. Open Food Facts  crawler/output/products.jsonl       -> biz_crawl_task + biz_raw_record (source_id=1)
  2. 市场监管抽检       crawler/output_samr/inspections.jsonl -> biz_raw_record(2) + biz_inspection_record
  3. 电商详情页         crawler/output_ec/ec_products.jsonl  -> biz_raw_record (source_id=3)

幂等原理：biz_raw_record 有唯一键 (source_id, content_hash)，
用 INSERT ... ON DUPLICATE KEY UPDATE id=id，已存在的记录不改变、不重复。
抽检表用 NOT EXISTS 子查询保证只插入尚未关联的 raw_id。

用法：
  python crawler/import_to_db.py                      # 生成 SQL 并直接执行
  python crawler/import_to_db.py --sql-only           # 只生成 SQL，不执行
  python crawler/import_to_db.py --mysql <path> ...   # 指定 mysql.exe / 连接参数
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # frontend/
CRAWLER = ROOT / "crawler"
# 数据库连接配置：优先读环境变量，未设置时保持原开发机默认值，
# 因此其他成员不配置也能照常运行；换机只需设置环境变量或传命令行参数。
DEFAULT_MYSQL = os.environ.get("SNACK_MYSQL", r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe")
DB = os.environ.get("SNACK_DB", "snack_ingredient_screening")
DEFAULT_HOST = os.environ.get("SNACK_DB_HOST", "127.0.0.1")
DEFAULT_PORT = os.environ.get("SNACK_DB_PORT", "3307")
DEFAULT_USER = os.environ.get("SNACK_DB_USER", "root")
DEFAULT_PASSWORD = os.environ.get("SNACK_DB_PASSWORD", "")

SOURCE_OFF, SOURCE_SAMR, SOURCE_EC = 1, 2, 3


def sql_str(v):
    """把值转成 SQL 字符串字面量；None -> NULL。"""
    if v is None:
        return "NULL"
    s = str(v).replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "")
    return "'" + s + "'"


def sql_json(obj):
    """把 dict/list 转成 MySQL JSON 字符串字面量。"""
    return sql_str(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def content_hash(obj):
    """整条记录按 key 排序序列化后取 SHA-256，与采集器去重口径一致。"""
    payload = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def fetch_dt(rec, fallback):
    """优先用记录里的 fetched_at / last_modified_t，否则用文件修改时间。"""
    raw = rec.get("fetched_at") or rec.get("last_modified_t")
    if raw:
        try:
            if isinstance(raw, (int, float)):
                return datetime.fromtimestamp(raw).strftime("%Y-%m-%d %H:%M:%S")
            return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    return fallback


def read_jsonl(path):
    if not Path(path).exists():
        print("  [跳过] 文件不存在:", path)
        return []
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def gen_task_sql(task_var, source_id, keyword, count, started):
    """生成幂等的采集任务 UPSERT，返回任务变量的 SQL 引用（@var）。

    biz_crawl_task 没有唯一键，靠 (source_id, keyword, imported_by) 条件判断复用：
    已存在同标记的任务则取它的 id，否则插入新任务。这样重复运行不会堆积任务记录。
    """
    marker = "import_to_db.py"   # request_config JSON 里的纯标记，不含引号以免破坏 LIKE 字符串
    return (
        f"SET {task_var} = (SELECT id FROM biz_crawl_task WHERE source_id={source_id} "
        f"AND keyword={sql_str(keyword)} AND request_config LIKE '%{marker}%' ORDER BY id LIMIT 1);\n"
        f"INSERT INTO biz_crawl_task (source_id,keyword,request_config,status,request_count,"
        f"success_count,fail_count,insert_count,start_time,end_time) "
        f"SELECT {source_id},{sql_str(keyword)},"
        f"{sql_json({'imported_by': 'import_to_db.py', 'file_count': count})},"
        f"'SUCCESS',{count},{count},0,{count},{sql_str(started)},{sql_str(started)} "
        f"WHERE {task_var} IS NULL;\n"
        f"SET {task_var} = COALESCE({task_var}, LAST_INSERT_ID());\n"
    )


def gen_raw_values(rec, source_id, task_var, fallback_dt):
    h = rec.get("content_hash") or content_hash(rec)
    url = rec.get("url") or rec.get("source_url") or ""
    key = rec.get("code") or rec.get("source_record_key")
    return (
        f"({task_var},{source_id},{sql_str(url)},{sql_str(key)},200,'SUCCESS',"
        f"{sql_json(rec)},{sql_str(h)},{sql_str(fetch_dt(rec, fallback_dt))})"
    )


def build_sql(args):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    off_path = CRAWLER / "output" / "products.jsonl"
    samr_path = CRAWLER / "output_samr" / "inspections.jsonl"
    ec_path = CRAWLER / "output_ec" / "ec_products.jsonl"

    off = read_jsonl(off_path)
    samr = read_jsonl(samr_path)
    ec = read_jsonl(ec_path)
    fallback = datetime.fromtimestamp(off_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S") if off_path.exists() else now

    out = [
        "-- 由 crawler/import_to_db.py 自动生成；事务包裹，重复执行不产生重复数据",
        "START TRANSACTION;",
    ]

    # ---- 1. OFF 主源 ----
    if off:
        out.append(gen_task_sql("@task_off", SOURCE_OFF, "OFF:china:7categories", len(off), now))
        vals = ",\n".join(gen_raw_values(r, SOURCE_OFF, "@task_off", fallback) for r in off)
        out.append(
            "INSERT INTO biz_raw_record (task_id,source_id,source_url,source_record_key,"
            "http_status,crawl_status,raw_content,content_hash,fetched_at) VALUES\n"
            + vals + "\nON DUPLICATE KEY UPDATE id=id;\n"
        )
        print(f"  OFF 主源: {len(off)} 条")

    # ---- 2. 抽检公告：raw_record + inspection_record ----
    if samr:
        out.append(gen_task_sql("@task_samr", SOURCE_SAMR, "SAMR:抽检公告", len(samr), now))
        vals = ",\n".join(gen_raw_values(r, SOURCE_SAMR, "@task_samr", fallback) for r in samr)
        out.append(
            "INSERT INTO biz_raw_record (task_id,source_id,source_url,source_record_key,"
            "http_status,crawl_status,raw_content,content_hash,fetched_at) VALUES\n"
            + vals + "\nON DUPLICATE KEY UPDATE id=id;\n"
        )
        # 每条抽检记录关联到其 raw_id（按 source_id + content_hash 定位）
        for r in samr:
            h = r.get("content_hash") or content_hash(r)
            name = (r.get("announced_product_name") or "")[:200] or "未标示产品名"
            item = (r.get("item_name") or "")[:100] or "未标示检验项目"
            detected = (r.get("detected_value") or "")[:100] or None
            limit = (r.get("standard_limit") or "")[:100] or None
            concl = (r.get("notice_conclusion") or "")[:30] or None   # 表字段 varchar(30)
            title = (r.get("notice_title") or "")[:300] or None
            ndate = (r.get("notice_date") or "")[:10] or None
            out.append(
                "INSERT INTO biz_inspection_record (raw_id,announced_product_name,item_name,"
                "detected_value,standard_limit,notice_conclusion,notice_title,notice_date) "
                f"SELECT id,{sql_str(name)},{sql_str(item)},{sql_str(detected)},{sql_str(limit)},"
                f"{sql_str(concl)},{sql_str(title)},{sql_str(ndate)} "
                f"FROM biz_raw_record WHERE source_id={SOURCE_SAMR} AND content_hash={sql_str(h)} "
                "AND NOT EXISTS (SELECT 1 FROM biz_inspection_record i WHERE i.raw_id=biz_raw_record.id);\n"
            )
        print(f"  抽检公告: {len(samr)} 条")

    # ---- 3. 电商详情页 ----
    if ec:
        out.append(gen_task_sql("@task_ec", SOURCE_EC, "EC:京东公开详情页", len(ec), now))
        vals = ",\n".join(gen_raw_values(r, SOURCE_EC, "@task_ec", fallback) for r in ec)
        out.append(
            "INSERT INTO biz_raw_record (task_id,source_id,source_url,source_record_key,"
            "http_status,crawl_status,raw_content,content_hash,fetched_at) VALUES\n"
            + vals + "\nON DUPLICATE KEY UPDATE id=id;\n"
        )
        print(f"  电商详情页: {len(ec)} 条")

    out.append("COMMIT;")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description="采集结果导入数据库原始层")
    ap.add_argument("--sql-only", action="store_true", help="只生成 SQL 文件，不执行")
    ap.add_argument("--sql-file", default=str(ROOT / "database" / "import_generated.sql"), help="SQL 输出路径")
    ap.add_argument("--mysql", default=DEFAULT_MYSQL, help="mysql.exe 路径")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", default=DEFAULT_PORT)
    ap.add_argument("--user", default=DEFAULT_USER)
    ap.add_argument("--password", default=DEFAULT_PASSWORD)
    args = ap.parse_args()

    print("生成导入 SQL ...")
    sql = build_sql(args)
    sql_path = Path(args.sql_file)
    sql_path.parent.mkdir(parents=True, exist_ok=True)
    sql_path.write_text(sql, encoding="utf-8")
    print(f"SQL 已写入: {sql_path}  ({len(sql)} 字符)")

    if args.sql_only:
        print("--sql-only 已指定，跳过执行。")
        return

    cmd = [args.mysql, "-h", args.host, "-P", args.port, "-u", args.user,
           "--default-character-set=utf8mb4", "-D", DB]
    if args.password:
        cmd.append("-p" + args.password)
    print("执行导入 ...")
    try:
        with open(sql_path, "rb") as f:
            proc = subprocess.run(cmd, stdin=f, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        print("错误: 找不到 mysql.exe:", args.mysql, file=sys.stderr)
        sys.exit(2)
    if proc.stdout:
        print(proc.stdout.decode("utf-8", "replace"))
    if proc.returncode != 0:
        print(proc.stderr.decode("utf-8", "replace"), file=sys.stderr)
        sys.exit(proc.returncode)
    print("导入完成。")


if __name__ == "__main__":
    main()
