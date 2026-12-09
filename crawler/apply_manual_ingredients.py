#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段三补充：人工核对配料回写（Python 标准库，无第三方依赖）

用途：
    组员按 database/manual_ingredient_worklist.csv 逐条搜集配料表，
    填入「配料原文(请填写)」和「补录来源URL(请填写)」两列，
    然后运行本脚本，把配料回写到 biz_label，并重算 label_completeness。

可追溯性（对齐 NFR-5 / FR-2.7）：
    - 原始层 biz_raw_record 保持不变（绝不修改原始数据）
    - 补录来源写入 biz_label.source_updated_at 的备注中不合适，
      故单独生成 database/manual_source_log.tsv 记录 label_id -> 补录来源URL
    - 每条补录在 sys_operation_log 留痕（记录操作人、时间、说明）

安全设计：
    - 只更新「配料原文」非空的 CSV 行；空行自动跳过
    - 用事务包裹；校验 label_id 必须对应 ingredient_text 为空的标签，
      防止误覆盖已有配料
    - 支持 --dry-run 先预览，确认无误再真正执行

用法：
    python crawler/apply_manual_ingredients.py --dry-run   # 预览将更新的记录
    python crawler/apply_manual_ingredients.py             # 执行回写
"""

import argparse
import csv
import datetime as dt
import os
import subprocess

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
# 数据库连接配置：优先读环境变量，未设置时保持原开发机默认值，
# 因此其他成员不配置也能照常运行；换机只需设置环境变量或传命令行参数。
MYSQL = os.environ.get("SNACK_MYSQL", r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe")
DB = os.environ.get("SNACK_DB", "snack_ingredient_screening")
DB_HOST = os.environ.get("SNACK_DB_HOST", "127.0.0.1")
DB_PORT = os.environ.get("SNACK_DB_PORT", "3307")
DB_USER = os.environ.get("SNACK_DB_USER", "root")
DB_PASSWORD = os.environ.get("SNACK_DB_PASSWORD", "")
WORKLIST = os.path.join(ROOT, "database", "manual_ingredient_worklist.csv")
WORKLIST_XLSX = os.path.join(ROOT, "database", "人工配料补录工作清单.xlsx")
SOURCE_LOG = os.path.join(ROOT, "database", "manual_source_log.tsv")


def mysql_env():
    """有密码时通过 MYSQL_PWD 传给子进程，避免明文出现在命令行。"""
    if not DB_PASSWORD:
        return None
    env = dict(os.environ)
    env["MYSQL_PWD"] = DB_PASSWORD
    return env


def apply_db_args(args):
    """命令行参数覆盖环境变量；未传参数时保持当前值。"""
    global MYSQL, DB_HOST, DB_PORT, DB_USER, DB_PASSWORD
    if getattr(args, "mysql", None):
        MYSQL = args.mysql
    if getattr(args, "host", None):
        DB_HOST = args.host
    if getattr(args, "port", None):
        DB_PORT = args.port
    if getattr(args, "user", None):
        DB_USER = args.user
    if getattr(args, "password", None):
        DB_PASSWORD = args.password


def pick(value, *names):
    """兼容 Excel（全角括号）与 CSV（半角括号）两种列名。"""
    for n in names:
        if n in value:
            return value[n]
    return ""


def mysql_execute(sql):
    p = subprocess.run(
        [MYSQL, "-h", DB_HOST, "-P", str(DB_PORT), "-u", DB_USER,
         "--default-character-set=utf8mb4", "-D", DB],
        input=sql, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=mysql_env())
    if p.returncode != 0:
        raise RuntimeError("SQL 执行失败: %s" % p.stderr.strip())
    return p.stdout


def sql_str(v):
    if v is None:
        return "NULL"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def load_filled():
    """优先读 Excel（组员填写的交付物），没有则退回 CSV。"""
    use_xlsx = os.path.exists(WORKLIST_XLSX)
    path = WORKLIST_XLSX if use_xlsx else WORKLIST
    if not os.path.exists(path):
        raise SystemExit("找不到工作清单: %s 或 %s" % (WORKLIST_XLSX, WORKLIST))

    filled = []
    if use_xlsx:
        try:
            import openpyxl
        except ImportError:
            raise SystemExit("读取 Excel 需要 openpyxl：pip install openpyxl")
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb["补录清单"]
        header = [c.value for c in ws[3]]           # 表头在第 3 行
        for row in ws.iter_rows(min_row=4, values_only=True):  # 数据第 4 行起
            d = dict(zip(header, row))
            filled.append(_normalize(d))
    else:
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                filled.append(_normalize(row))
    return [r for r in filled if r is not None]


def _normalize(row):
    ing = str(pick(row, "配料原文(请填写)", "配料原文（请填写）") or "").strip()
    if not ing or ing == "None":
        return None
    label_id = str(pick(row, "label_id") or "").strip()
    if not label_id.isdigit():
        print("跳过：非法 label_id =", label_id)
        return None
    return {
        "label_id": int(label_id),
        "name": str(pick(row, "产品名称") or ""),
        "ingredient": ing[:4000],
        "source_url": str(pick(row, "补录来源URL(请填写)", "补录来源URL（请填写）") or "").strip(),
        "note": str(pick(row, "备注") or "").strip(),
    }


def main():
    ap = argparse.ArgumentParser(description="人工配料回写（事务、可追溯、只填空）")
    ap.add_argument("--dry-run", action="store_true", help="只预览不执行")
    ap.add_argument("--mysql", default=None, help="mysql.exe 路径（覆盖 SNACK_MYSQL）")
    ap.add_argument("--host", default=None, help="数据库主机（默认 127.0.0.1）")
    ap.add_argument("--port", default=None, help="数据库端口（默认 3307）")
    ap.add_argument("--user", default=None, help="数据库用户（默认 root）")
    ap.add_argument("--password", default=None, help="数据库密码（默认空）")
    args = ap.parse_args()
    apply_db_args(args)

    filled = load_filled()
    print("Excel 已填写: %d 条" % len(filled))
    if not filled:
        print("没有填写任何配料原文。请先在清单的「配料原文(请填写)」列填入内容。")
        return

    # 幂等：查出库中已有配料的 label，本次只处理仍为空的，避免重跑重复写日志
    ids = [str(r["label_id"]) for r in filled]
    q = "SELECT id FROM biz_label WHERE id IN (%s) AND ingredient_text IS NOT NULL AND ingredient_text<>'';" % ",".join(ids)
    already = set()
    for line in mysql_execute(q).strip().splitlines():
        line = line.strip()
        if line.isdigit():
            already.add(int(line))
    if already:
        print("跳过已补录(库中已有配料)的 label: %s" % sorted(already))
        filled = [r for r in filled if r["label_id"] not in already]
    if not filled:
        print("所有已填记录均已补录，无需重复执行。")
        return
    print("本次实际回写: %d 条" % len(filled))

    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = ["-- 人工配料回写，由 crawler/apply_manual_ingredients.py 生成",
             "START TRANSACTION;", ""]
    log_rows = []
    for r in filled:
        # 只更新仍然为空的标签；WHERE 条件防止误覆盖已有配料
        lines.append(
            "UPDATE biz_label SET ingredient_text=%s, label_completeness='COMPLETE', "
            "update_time=NOW() WHERE id=%d AND (ingredient_text IS NULL OR ingredient_text='');"
            % (sql_str(r["ingredient"]), r["label_id"]))
        # 营养信息未因补录改变，完整性由后续阶段统一复算；这里仅修正配料标记
        lines.append(
            "INSERT INTO sys_operation_log (user_id,action,target_table,target_id,detail,create_time) "
            "VALUES (1,'MANUAL_INGREDIENT','biz_label',%d,%s,%s);"
            % (r["label_id"],
               sql_str("人工补录配料：产品=%s，来源=%s" % (
                   r["name"][:60], (r["source_url"] or "未填写")[:200])),
               sql_str(now)))
        log_rows.append([str(r["label_id"]), r["name"], r["source_url"], r["note"], now])
        lines.append("")

    lines.append("COMMIT;")
    sql = "\n".join(lines)

    if args.dry_run:
        preview = os.path.join(ROOT, "database", "manual_apply_generated.sql")
        with open(preview, "w", encoding="utf-8") as f:
            f.write(sql)
        print("预览 SQL 已写入:", preview)
        for r in filled:
            print("  label %d | %s | 配料前40字: %s" % (
                r["label_id"], r["name"][:20], r["ingredient"][:40]))
        print("--dry-run：未执行。确认无误后去掉 --dry-run 重新运行。")
        return

    mysql_execute(sql)

    # 可追溯表：label_id -> 补录来源（独立于原始数据，便于老师核查）
    with open(SOURCE_LOG, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["label_id", "product_name", "manual_source_url", "note", "applied_at"])
        w.writerows(log_rows)
    print("回写完成: %d 条" % len(filled))
    print("补录来源台账:", SOURCE_LOG)
    print("提示：回写后请重跑覆盖率验收 SQL 确认配料非空率。")


if __name__ == "__main__":
    main()
