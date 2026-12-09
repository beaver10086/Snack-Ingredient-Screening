#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段九：性能、事务与备份（工程化验证）

对齐 PDF 第 10 节：
    10.2 索引验证（DB-11）  —— EXPLAIN 建索引前/后对比
    10.3 事务验证（DB-6）   —— 插入后 ROLLBACK，证明可回滚
    10.4 备份与恢复（DB-10）—— mysqldump 导出 -> 临时库恢复 -> 比对行数
    10.5 约束验证          —— 外键 / 唯一键拒绝非法操作

设计原则：
    - 全程不破坏真实数据：事务测试用 ROLLBACK；约束测试包在事务里并回滚；
      索引测试用 try/finally 保证重建；备份恢复到独立临时库后删除。
    - 每一项验证的原始输出（含命令回显与错误码）写入 database/engineering_evidence/，
      可直接作为测试报告截图/附件的文字底稿。
    - 纯 Python 标准库，调用同机 mysql.exe / mysqldump.exe。

用法：
    python crawler/engineering_verify.py            # 执行全部验证
    python crawler/engineering_verify.py --keep-temp # 保留临时恢复库供人工核查

连接配置（与阶段二三脚本一致）：
    优先读环境变量 SNACK_MYSQL / SNACK_MYSQLDUMP / SNACK_DB / SNACK_DB_HOST /
    SNACK_DB_PORT / SNACK_DB_USER / SNACK_DB_PASSWORD，未设置时回落到原开发机
    默认值（D:\\MySQL\\mysql-8.0.29-winx64 + 3307），因此其他成员无需任何配置。
    密码通过 MYSQL_PWD 传给子进程，不出现在命令行参数中。
"""

import argparse
import datetime as dt
import os
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
# 数据库连接配置：优先读环境变量，未设置时保持原开发机默认值，
# 因此其他成员不配置也能照常运行；换机只需设置环境变量或传命令行参数。
MYSQL = os.environ.get("SNACK_MYSQL", r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe")
MYSQLDUMP = os.environ.get(
    "SNACK_MYSQLDUMP",
    os.path.join(os.path.dirname(MYSQL), "mysqldump.exe"))
HOST = os.environ.get("SNACK_DB_HOST", "127.0.0.1")
PORT = os.environ.get("SNACK_DB_PORT", "3307")
USER = os.environ.get("SNACK_DB_USER", "root")
DB = os.environ.get("SNACK_DB", "snack_ingredient_screening")
DB_PASSWORD = os.environ.get("SNACK_DB_PASSWORD", "")
TEMP_DB = "snack_verify_restore"
EVIDENCE = os.path.join(ROOT, "database", "engineering_evidence")
TEST_BARCODE = "ENGVERIFY000001"

# MySQL 错误码：用于精确判定"约束是否真的拒绝了非法操作"。
# 只判 exit code != 0 会把外键报错误当成 CHECK 违规，产出假证据。
ER_FK_PARENT = 1451    # Cannot delete or update a parent row（外键拒删）
ER_FK_CHILD = 1452     # Cannot add or update a child row（外键拒插）
ER_DUP_ENTRY = 1062    # Duplicate entry（唯一键冲突）
ER_CHECK = 3819        # Check constraint is violated（CHECK 违规）

os.makedirs(EVIDENCE, exist_ok=True)


def mysql_env():
    """有密码时通过 MYSQL_PWD 传给子进程，避免明文出现在命令行。"""
    if not DB_PASSWORD:
        return None
    env = dict(os.environ)
    env["MYSQL_PWD"] = DB_PASSWORD
    return env


def apply_db_args(args):
    """命令行参数覆盖环境变量；未传参数时保持当前值。"""
    global MYSQL, MYSQLDUMP, HOST, PORT, USER, DB_PASSWORD
    if getattr(args, "mysql", None):
        MYSQL = args.mysql
        MYSQLDUMP = os.path.join(os.path.dirname(MYSQL), "mysqldump.exe")
    if getattr(args, "mysqldump", None):
        MYSQLDUMP = args.mysqldump
    if getattr(args, "host", None):
        HOST = args.host
    if getattr(args, "port", None):
        PORT = args.port
    if getattr(args, "user", None):
        USER = args.user
    if getattr(args, "password", None):
        DB_PASSWORD = args.password


def _base_cmd(db=None):
    return [MYSQL, "-h", HOST, "-P", PORT, "-u", USER,
            "--default-character-set=utf8mb4",
            "-D", db or DB]


def run_sql(sql, db=None, title=None):
    """执行 SQL，返回 (stdout, stderr, code)，并把过程追加到当前证据缓冲。"""
    p = subprocess.run(_base_cmd(db), input=sql, capture_output=True,
                       text=True, encoding="utf-8", errors="replace",
                       env=mysql_env())
    return p.stdout, p.stderr, p.returncode


def err_code(stderr):
    """从 mysql 客户端报错文本里取错误码，如 'ERROR 3819 (HY000)' -> 3819。"""
    m = re.search(r"ERROR\s+(\d+)", stderr or "")
    return int(m.group(1)) if m else None


def write_evidence(name, blocks):
    """把 [(标题, SQL/命令, stdout, stderr, code), ...] 写成一份证据文件。"""
    path = os.path.join(EVIDENCE, name)
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = ["=" * 78,
             "阶段九工程化验证证据：%s" % name,
             "生成时间：%s" % stamp,
             "数据库：%s @ %s:%s" % (DB, HOST, PORT),
             "=" * 78, ""]
    for block in blocks:
        title, cmd, out, err, code = block
        lines.append("-" * 78)
        lines.append("【%s】" % title)
        lines.append("-- 执行内容：")
        lines.append(cmd.strip())
        lines.append("-- 输出：")
        lines.append(out.rstrip() if out.strip() else "(无标准输出)")
        if err.strip():
            lines.append("-- 错误/提示：")
            lines.append(err.rstrip())
        lines.append("-- 退出码：%d" % code)
        lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("  证据已写入: %s" % name)
    return path


def verify_index():
    """10.2 索引验证：删索引 -> EXPLAIN -> 重建 -> EXPLAIN。"""
    print("[1/4] 索引 EXPLAIN 对比（DB-11）")
    blocks = []
    check_sql = "SHOW INDEX FROM biz_product WHERE Key_name='idx_product_name';"
    out, err, code = run_sql(check_sql)
    exists = "idx_product_name" in out
    blocks.append(("确认索引当前存在", check_sql, out, err, code))

    if not exists:
        msg = "提示：idx_product_name 不存在，跳过删除步骤"
        print("  " + msg)
        blocks.append(("提示", msg, "", "", 0))
        write_evidence("01_索引EXPLAIN对比.txt", blocks)
        return

    # 探针取库中真实存在的产品名：写死名称时若该产品不存在，
    # EXPLAIN 仍会给出执行计划，但 rows 估算失去意义，证据说服力下降。
    # 优先挑一条长度适中的中文产品名，方便在汇报时口述。
    o, _, _ = run_sql("SELECT product_name FROM biz_product "
                      "WHERE product_name IS NOT NULL AND product_name<>'' "
                      "AND product_name REGEXP '[一-龥]' "
                      "AND CHAR_LENGTH(product_name) BETWEEN 4 AND 20 "
                      "ORDER BY id LIMIT 1;")
    probe_name = o.strip().splitlines()[-1].strip() if o.strip() else ""
    if not probe_name:
        o, _, _ = run_sql("SELECT product_name FROM biz_product "
                          "WHERE product_name IS NOT NULL AND product_name<>'' "
                          "ORDER BY id LIMIT 1;")
        probe_name = o.strip().splitlines()[-1].strip() if o.strip() else ""
    if not probe_name:
        print("  !! 产品表为空，无法做索引对比，跳过 !!", file=sys.stderr)
        return
    probe = "SELECT * FROM biz_product WHERE product_name='%s';" % probe_name.replace("'", "''")
    blocks.append(("探针产品名", "SELECT product_name ... LIMIT 1", probe_name, "", 0))
    try:
        # 建索引"前"：删掉索引后 EXPLAIN
        drop_sql = "DROP INDEX idx_product_name ON biz_product;"
        out, err, code = run_sql(drop_sql)
        blocks.append(("建索引前：删除 idx_product_name", drop_sql, out, err, code))
        if code != 0:
            raise RuntimeError("删除索引失败，已中止索引验证")

        out, err, code = run_sql("EXPLAIN " + probe)
        blocks.append(("建索引前：EXPLAIN（预期 type=ALL 全表扫描）",
                       "EXPLAIN " + probe, out, err, code))
        print("  [前] type/rows 见证据（应 ALL / 210）")
    finally:
        # 无论如何都重建索引，恢复现场
        create_sql = ("CREATE INDEX idx_product_name ON biz_product (product_name);")
        out, err, code = run_sql(create_sql)
        blocks.append(("恢复：重建 idx_product_name", create_sql, out, err, code))
        if code != 0:
            print("  !! 警告：索引重建失败，请人工检查 !!", file=sys.stderr)

    out, err, code = run_sql("EXPLAIN " + probe)
    blocks.append(("建索引后：EXPLAIN（预期 type=ref, rows=1）",
                   "EXPLAIN " + probe, out, err, code))
    print("  [后] type/rows 见证据（应 ref / 1）")

    out, err, code = run_sql(check_sql)
    blocks.append(("复核：索引已恢复", check_sql, out, err, code))
    write_evidence("01_索引EXPLAIN对比.txt", blocks)


def verify_transaction():
    """10.3 事务验证：插入产品+标签后 ROLLBACK。"""
    print("[2/4] 事务回滚验证（DB-6）")
    sql = """
START TRANSACTION;
INSERT INTO biz_product (barcode, product_name) VALUES ('%s', '事务回滚测试产品');
SET @tid = LAST_INSERT_ID();
INSERT INTO biz_label (product_id, source_id, ingredient_text, label_completeness, captured_at)
    VALUES (@tid, 1, '测试配料：水、白砂糖', 'PARTIAL', NOW());
SELECT '事务内-产品条数' AS chk, COUNT(*) AS n FROM biz_product WHERE barcode='%s'
UNION ALL SELECT '事务内-标签条数', COUNT(*) FROM biz_label WHERE product_id=@tid;
ROLLBACK;
SELECT '回滚后-产品条数' AS chk, COUNT(*) AS n FROM biz_product WHERE barcode='%s'
UNION ALL SELECT '回滚后-标签条数', COUNT(*) FROM biz_label WHERE product_id=@tid;
""" % (TEST_BARCODE, TEST_BARCODE, TEST_BARCODE)
    out, err, code = run_sql(sql)
    # 从输出里按"标签文字"所在行取末尾计数，避免受中文字宽对齐影响
    def _count_after(marker):
        for line in out.splitlines():
            if marker in line:
                tail = line.split(marker, 1)[1].strip().split()
                if tail and tail[-1].isdigit():
                    return int(tail[-1])
        return None
    in_cnt = _count_after("事务内-产品条数")
    after_cnt = _count_after("回滚后-产品条数")
    ok = (in_cnt == 1 and after_cnt == 0)
    blocks = [("插入->回滚完整过程", sql, out, err, code),
              ("结论", "事务内可见=1、回滚后=0 即证明回滚成功",
               "PASS：事务回滚生效" if ok else "CHECK：请人工核对输出",
               "", 0)]
    write_evidence("02_事务回滚验证.txt", blocks)
    print("  " + ("PASS 回滚生效" if ok else "请核对证据"))


def verify_constraints():
    """10.5 约束验证：外键拒绝删除、唯一键拒绝重复条码（均在事务内回滚）。"""
    print("[3/4] 约束验证（外键 / 唯一键）")
    # 找一个被产品引用的 brand_id 与一个已存在的 barcode
    q = ("SELECT brand_id FROM biz_product WHERE brand_id IS NOT NULL LIMIT 1;")
    out, err, code = run_sql(q)
    brand_id = out.strip().splitlines()[-1].strip() if out.strip() else ""
    q2 = "SELECT barcode FROM biz_product WHERE barcode IS NOT NULL LIMIT 1;"
    out2, err2, code2 = run_sql(q2)
    barcode = out2.strip().splitlines()[-1].strip() if out2.strip() else ""

    blocks = []
    blocks.append(("取被引用品牌ID", q, out, err, code))
    blocks.append(("取已存在条码", q2, out2, err2, code2))

    if brand_id:
        fk_sql = ("START TRANSACTION;\n"
                  "DELETE FROM biz_brand WHERE id=%s;\n"
                  "ROLLBACK;" % brand_id)
        out, err, code = run_sql(fk_sql)
        rejected = err_code(err) == ER_FK_PARENT
        blocks.append(("外键约束：删除被引用品牌（预期被拒绝）", fk_sql, out, err, code))
        blocks.append(("外键结论", "应报 SQLSTATE 1451 Cannot delete or update a parent row",
                       "PASS：外键生效，非法删除被拒绝" if rejected else "CHECK：未被拒绝，请核对", "", 0))
        print("  " + ("PASS 外键拒绝删除" if rejected else "请核对外键"))
    else:
        blocks.append(("外键约束", "未找到被引用品牌，跳过", "", "", 0))

    if barcode:
        uk_sql = ("START TRANSACTION;\n"
                  "INSERT INTO biz_product (barcode, product_name) VALUES ('%s','重复条码测试');\n"
                  "ROLLBACK;" % barcode)
        out, err, code = run_sql(uk_sql)
        rejected = err_code(err) == ER_DUP_ENTRY
        blocks.append(("唯一约束：插入重复条码（预期被拒绝）", uk_sql, out, err, code))
        blocks.append(("唯一键结论", "应报 SQLSTATE 1062 Duplicate entry",
                       "PASS：唯一键生效，重复条码被拒绝" if rejected else "CHECK：未被拒绝，请核对", "", 0))
        print("  " + ("PASS 唯一键拒绝重复" if rejected else "请核对唯一键"))
    else:
        blocks.append(("唯一约束", "未找到已有条码，跳过", "", "", 0))

    # CHECK 约束：负数百分比应被拒绝。
    # 必须用真实存在的 (product_id, label_id) 且 position_no 不撞 uk_label_position，
    # 否则先触发的是外键/唯一键错误，会误判成 CHECK 生效（假 PASS）。
    q3 = ("SELECT product_id, id FROM biz_label "
          "WHERE deleted=0 ORDER BY id LIMIT 1;")
    out3, err3, code3 = run_sql(q3)
    blocks.append(("取真实存在的 产品/标签 组合", q3, out3, err3, code3))
    pair = out3.strip().splitlines()[-1].split() if out3.strip() else []

    if len(pair) == 2:
        real_pid, real_lid = pair[0], pair[1]
        o, _, _ = run_sql("SELECT IFNULL(MAX(position_no),0)+1000 FROM biz_product_ingredient;")
        safe_pos = o.strip().splitlines()[-1].strip() if o.strip() else "9999"
        ck_sql = ("START TRANSACTION;\n"
                  "INSERT INTO biz_product_ingredient "
                  "(product_id,label_id,raw_name,position_no,declared_percent) "
                  "VALUES (%s,%s,'约束测试',%s,-5.00);\n"
                  "ROLLBACK;" % (real_pid, real_lid, safe_pos))
        out, err, code = run_sql(ck_sql)
        rejected = err_code(err) == ER_CHECK
        blocks.append(("CHECK约束：负百分比（预期被拒绝）", ck_sql, out, err, code))
        blocks.append(("CHECK结论", "应报 SQLSTATE 3819 Check constraint is violated",
                       "PASS：CHECK 生效" if rejected else "CHECK：请核对输出", "", 0))
        print("  " + ("PASS CHECK 拒绝负百分比" if rejected else "请核对 CHECK"))
    else:
        blocks.append(("CHECK约束", "未取到 产品/标签 组合，跳过", out3, err3, code3))

    # 确认测试后无残留：只检查本脚本造的测试条码，
    # 不能用 barcode（那是库中真实产品，本来就存在，会把正常数据误报成残留）
    left = run_sql("SELECT COUNT(*) FROM biz_product WHERE barcode='%s';" % TEST_BARCODE)[0].strip()
    left_num = left.splitlines()[-1].strip() if left.strip() else "0"
    blocks.append(("残留检查",
                   "SELECT COUNT(*) FROM biz_product WHERE barcode='%s';（应为0）" % TEST_BARCODE,
                   "残留条数：%s" % left_num, "", 0))

    write_evidence("03_约束验证.txt", blocks)


def verify_backup(keep_temp=False):
    """10.4 备份与恢复：mysqldump -> 临时库 -> 行数比对 -> 清理。"""
    print("[4/4] 备份与恢复验证（DB-10）")
    dump_path = os.path.join(EVIDENCE, "backup_full.sql")
    blocks = []

    cmd = [MYSQLDUMP, "-h", HOST, "-P", PORT, "-u", USER,
           "--default-character-set=utf8mb4", "--single-transaction",
           "--no-tablespaces", DB]
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=mysql_env())
    ok_dump = p.returncode == 0 and len(p.stdout) > 1000
    if ok_dump:
        with open(dump_path, "w", encoding="utf-8") as f:
            f.write(p.stdout)
    size_kb = round(len(p.stdout.encode("utf-8")) / 1024, 1)
    blocks.append(("mysqldump 全库导出",
                   " ".join(cmd), "导出大小约 %s KB -> %s" % (size_kb, dump_path),
                   p.stderr, p.returncode))

    tables = ["biz_product", "biz_label", "biz_label_nutrition",
              "biz_raw_record", "biz_product_ingredient", "biz_additive", "biz_user_rule"]
    counts_src = {}
    for t in tables:
        o, _, _ = run_sql("SELECT COUNT(*) FROM %s;" % t)
        counts_src[t] = o.strip().splitlines()[-1].strip() if o.strip() else "?"
    blocks.append(("源库关键表行数", "SELECT COUNT(*) ... 共 %d 张表" % len(tables),
                   "\n".join("%s\t%s" % (t, n) for t, n in counts_src.items()), "", 0))
    print("  源库导出完成（约 %s KB）" % size_kb)

    if not ok_dump:
        blocks.append(("结论", "导出失败，跳过恢复", "FAIL", "", 1))
        write_evidence("04_备份与恢复验证.txt", blocks)
        return

    # 建临时库并导入
    run_sql("DROP DATABASE IF EXISTS %s;" % TEMP_DB)
    o, e, c = run_sql("CREATE DATABASE %s DEFAULT CHARACTER SET utf8mb4;" % TEMP_DB)
    blocks.append(("创建临时库", "CREATE DATABASE %s ..." % TEMP_DB, o, e, c))

    with open(dump_path, encoding="utf-8") as f:
        dump_sql = f.read()
    o, e, c = run_sql(dump_sql, db=TEMP_DB)
    blocks.append(("导入备份到临时库", "mysql -D %s < backup_full.sql" % TEMP_DB, o, e, c))
    print("  已恢复到临时库 %s" % TEMP_DB)

    counts_dst = {}
    for t in tables:
        o, _, _ = run_sql("SELECT COUNT(*) FROM %s;" % t, db=TEMP_DB)
        counts_dst[t] = o.strip().splitlines()[-1].strip() if o.strip() else "?"
    cmp_lines = ["%s\t源库=%s\t恢复库=%s\t%s" %
                 (t, counts_src[t], counts_dst[t],
                  "一致" if counts_src[t] == counts_dst[t] else "不一致")
                 for t in tables]
    all_match = all(counts_src[t] == counts_dst[t] for t in tables)
    blocks.append(("行数比对", "逐表 COUNT(*) 对比",
                   "\n".join(cmp_lines), "", 0))
    blocks.append(("结论", "恢复库与源库关键表行数应完全一致",
                   "PASS：备份恢复完整" if all_match else "CHECK：存在不一致，请核对", "", 0))
    print("  " + ("PASS 行数一致" if all_match else "请核对行数"))

    if keep_temp:
        blocks.append(("临时库处理", "--keep-temp 已指定，保留 %s 供人工核查" % TEMP_DB, "", "", 0))
    else:
        o, e, c = run_sql("DROP DATABASE %s;" % TEMP_DB)
        blocks.append(("清理临时库", "DROP DATABASE %s;" % TEMP_DB, o, e, c))

    write_evidence("04_备份与恢复验证.txt", blocks)


def main():
    ap = argparse.ArgumentParser(description="阶段九：工程化验证")
    ap.add_argument("--keep-temp", action="store_true",
                    help="保留恢复用的临时库供人工核查")
    ap.add_argument("--mysql", default=None, help="mysql.exe 路径")
    ap.add_argument("--mysqldump", default=None, help="mysqldump.exe 路径")
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", default=None)
    ap.add_argument("--user", default=None)
    ap.add_argument("--password", default=None)
    args = ap.parse_args()
    apply_db_args(args)

    print("=" * 60)
    print("阶段九 工程化验证（索引 / 事务 / 约束 / 备份恢复）")
    print("数据库: %s @ %s:%s  用户: %s" % (DB, HOST, PORT, USER))
    print("证据目录: %s" % EVIDENCE)
    print("=" * 60)
    for tool in (MYSQL, MYSQLDUMP):
        if not os.path.exists(tool):
            raise SystemExit("找不到工具: %s\n"
                             "请设置环境变量 SNACK_MYSQL / SNACK_MYSQLDUMP，"
                             "或使用 --mysql / --mysqldump 指定。" % tool)

    verify_index()
    verify_transaction()
    verify_constraints()
    verify_backup(keep_temp=args.keep_temp)
    print("=" * 60)
    print("全部验证完成。证据文件在 database/engineering_evidence/")
    print("提示：把证据文件里的 EXPLAIN/报错输出复制到测试报告即可。")


if __name__ == "__main__":
    main()
