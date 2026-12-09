#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阶段六：成分解读引擎（表驱动、版本化、三级信息、不覆盖历史）

对齐 PDF 6.4 / 6.5 / 6.6、需求 FR-6.4：
    - 规则全部从 biz_user_rule 活动行读取，不在代码里写死阈值或关注项
    - 每条命中结果同时写 rule_id 与 rule_version，历史结果永不改写
    - 信息分级 FACT(客观事实) / KNOWLEDGE(知识科普) / PERSONAL_TIP(个人提示)
    - 结论状态 FIT / UNFIT / INSUFFICIENT_INFO / INFO_ONLY
    - 数据缺失一律 INSUFFICIENT_INFO，绝不默认判"适合"
    - 只做客观呈现与个人关注提示，不做违法定性、不评价品牌

设计要点：
    - 每个产品最多生成 1 条 FACT（配料原文）+ 1 条/添加剂 KNOWLEDGE + 每条命中规则 1 条 PERSONAL_TIP
    - ALLERGEN 规则：用 biz_product_ingredient JOIN biz_ingredient 的 is_allergen/allergen_type 判定，
      并交叉核对 biz_label.allergen_text（官方原文标注）；两者不一致时证据里都写出来
    - NUTRITION 规则：从 biz_label_nutrition 取 nutrient_field 字段，按 compare_op 比较阈值；
      字段为 NULL → INSUFFICIENT_INFO
    - 批次用 biz_interpret_run 记录；--run-id 指定批次可重跑该批次（先清该批次旧结果），
      默认新建批次，历史批次保留
    - 纯 Python 标准库，subprocess 调用同机 mysql.exe，与阶段九脚本连接参数一致

用法：
    python crawler/interpret_engine.py --dry-run              # 只预览统计，不写库
    python crawler/interpret_engine.py                         # 新建批次执行
    python crawler/interpret_engine.py --scope PRODUCT        # 只解读指定产品（逗号分隔 id）
      --products 1,2,3
    python crawler/interpret_engine.py --rerun-run-id 33      # 重跑指定批次（清旧结果重写）

连接配置：优先 SNACK_DB_HOST/PORT/USER/PASSWORD/DB、SNACK_MYSQL 环境变量，
未设置时回落到原开发机默认值（127.0.0.1:3307 / root / D:\\MySQL\\mysql-8.0.29-winx64）。
"""

import argparse
import datetime as dt
import os
import subprocess
import sys
from collections import defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)

MYSQL = os.environ.get("SNACK_MYSQL", r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe")
HOST = os.environ.get("SNACK_DB_HOST", "127.0.0.1")
PORT = os.environ.get("SNACK_DB_PORT", "3307")
USER = os.environ.get("SNACK_DB_USER", "root")
DB = os.environ.get("SNACK_DB", "snack_ingredient_screening")
DB_PASSWORD = os.environ.get("SNACK_DB_PASSWORD", "")

MAX_EVIDENCE = 800  # evidence_text 截断长度，避免超长原文


def esc(s):
    """SQL 字符串转义：反斜杠、单引号、换行。"""
    return (str(s).replace("\\", "\\\\").replace("'", "\\'")
            .replace("\n", " ").replace("\r", " "))


def mysql_sql(sql, *, quiet=False):
    """执行 SQL 并以 TSV 取回结果；失败时抛出带原始错误的异常。"""
    env = dict(os.environ)
    if DB_PASSWORD:
        env["MYSQL_PWD"] = DB_PASSWORD
    cmd = [MYSQL, f"-h{HOST}", f"-P{PORT}", f"-u{USER}",
           "--default-character-set=utf8mb4", "-B", "-N", "-D", DB, "-e", sql]
    p = subprocess.run(cmd, capture_output=True, env=env)
    if p.returncode:
        raise RuntimeError(f"MySQL 执行失败（exit={p.returncode}）: "
                           f"{p.stderr.decode('utf-8', 'replace')[:800]}\nSQL: {sql[:200]}")
    return p.stdout.decode("utf-8", "replace")


def rows(sql):
    """返回二维列表；空字段为 ''，NULL 由 SQL 层 COALESCE 转空串。"""
    out = []
    for line in mysql_sql(sql).splitlines():
        if not line.strip():
            continue
        cols = line.split("\t")
        out.append([c.replace("\\t", "\t").replace("\\n", "\n") for c in cols])
    return out


def load_state():
    """一次性读入规则、产品、标签、营养、配料明细、添加剂知识。"""
    rules = rows("""
        SELECT id, rule_code, rule_type, rule_name,
               IFNULL(target_allergen,''), IFNULL(nutrient_field,''),
               IFNULL(compare_op,''), IFNULL(threshold_value,0),
               rule_version
        FROM biz_user_rule
        WHERE is_active=1 AND deleted=0
        ORDER BY rule_type, rule_code, rule_version DESC
    """)
    products = rows("""
        SELECT p.id, p.product_name, IFNULL(l.id,0), IFNULL(l.ingredient_text,''),
               IFNULL(l.allergen_text,'')
        FROM biz_product p
        LEFT JOIN biz_label l ON l.product_id=p.id AND l.is_adopted=1 AND l.deleted=0
        WHERE p.deleted=0
        ORDER BY p.id
    """)
    nutrition = {}
    for r in rows("""
        SELECT product_id, IFNULL(sugar_g,''), IFNULL(sodium_mg,''), IFNULL(carbs_g,'')
        FROM biz_label_nutrition WHERE deleted=0
    """):
        nutrition[int(r[0])] = {"sugar_g": r[1], "sodium_mg": r[2], "carbs_g": r[3]}

    ingredients = defaultdict(list)
    for r in rows("""
        SELECT pi.product_id, IFNULL(i.std_name,pi.raw_name),
               IFNULL(i.allergen_type,''), IFNULL(i.additive_id,0)
        FROM biz_product_ingredient pi
        LEFT JOIN biz_ingredient i ON i.id=pi.ingredient_id
        WHERE pi.deleted=0
        ORDER BY pi.product_id, pi.position_no
    """):
        ingredients[int(r[0])].append(
            {"name": r[1], "allergen": r[2], "additive_id": int(r[3] or 0)})

    additives = {}
    for r in rows("""
        SELECT id, additive_name, knowledge_text FROM biz_additive WHERE deleted=0
    """):
        additives[int(r[0])] = (r[1], r[2])

    return rules, products, nutrition, ingredients, additives


def compare(value, op, threshold):
    """按规则表的 compare_op 比较；只支持 >, >=, <, <=, =，其他视为配置错误。"""
    try:
        v = float(value)
    except (ValueError, TypeError):
        return None
    t = float(threshold)
    return {">": v > t, ">=": v >= t, "<": v < t, "<=": v <= t,
            "=": abs(v - t) < 1e-9}.get(op)


def evaluate_product(product, rules, nutrition, ingredient_map, additives):
    """对一个产品执行全部活动规则，返回待写入的结果行列表（不含 run_id/product_id）。

    行结构：(rule_id|None, additive_id|None, info_type, conclusion_state, evidence, rule_version)
    """
    pid, name, label_id, ingredient_text, allergen_text = product
    pid = int(pid)
    label_id = int(label_id or 0)
    found = []

    # 1) FACT：原文配料事实（无配料原文时不生成，交给规则层判信息不足）
    if ingredient_text.strip():
        evidence = f"配料表原文（{name}）：{ingredient_text}"[:MAX_EVIDENCE]
        found.append((None, None, "FACT", "INFO_ONLY", evidence, None))

    ings = ingredient_map.get(pid, [])
    detail_names = [i["name"] for i in ings if i["name"]]

    # 2) KNOWLEDGE：该产品用到的添加剂科普（同添加剂只出现一次）
    seen_add = set()
    for ing in ings:
        aid = ing["additive_id"]
        if aid and aid in additives and aid not in seen_add:
            seen_add.add(aid)
            aname, text = additives[aid]
            evidence = f"配料含{ing['name']}（标准添加剂：{aname}）。{text}"[:MAX_EVIDENCE]
            found.append((None, aid, "KNOWLEDGE", "INFO_ONLY", evidence, None))

    # 3) PERSONAL_TIP：逐条活动规则
    for (rid, rcode, rtype, rname, target_allergen, nutrient_field,
         op, threshold, rversion) in rules:
        rid = int(rid)
        rtype_key = str(rtype).strip().upper()

        if rtype_key == "ALLERGEN":
            hits = [ing["name"] for ing in ings
                    if target_allergen and ing["allergen"] == target_allergen]
            # 标签原文致敏原文本交叉核对（只作证据，不覆盖配料解析结果）
            label_mention = bool(target_allergen and target_allergen in allergen_text)

            if hits:
                ev = (f"配料解析命中「{rname}」关注项：{'、'.join(hits[:8])}。"
                      if len(hits) <= 8 else
                      f"配料解析命中「{rname}」关注项：{'、'.join(hits[:8])}等 {len(hits)} 项。")
                if allergen_text.strip():
                    ev += f" 标签致敏原原文：{allergen_text}。"
                ev += " 仅为配料客观呈现与个人关注提示，不构成合规判定。"
                found.append((rid, None, "PERSONAL_TIP", "UNFIT",
                              ev[:MAX_EVIDENCE], rversion))
            elif label_mention:
                found.append((rid, None, "PERSONAL_TIP", "UNFIT",
                              f"标签致敏原原文标注含「{rname}」：{allergen_text}。"
                              " 仅为客观呈现与个人关注提示，不构成合规判定。"[:MAX_EVIDENCE],
                              rversion))
            # 未命中不逐条生成"信息不足"：7 条致敏原规则 × 缺标签产品会产生大量噪音。
            # 数据缺失的汇总提示在规则循环后统一生成一条（见下方 allergen_unknown）。

        elif rtype_key == "NUTRITION":
            nut = nutrition.get(pid, {})
            raw = nut.get(nutrient_field, "")
            if raw is None or str(raw).strip() == "":
                found.append((rid, None, "PERSONAL_TIP", "INSUFFICIENT_INFO",
                              f"{name} 的营养成分表未标注 {nutrient_field}，"
                              f"无法与关注的 {rname} 阈值（{op} {threshold}）比较。"
                              " 信息不足，不默认为适合。"[:MAX_EVIDENCE], rversion))
                continue
            hit = compare(raw, op, threshold)
            if hit is None:
                found.append((rid, None, "PERSONAL_TIP", "INSUFFICIENT_INFO",
                              f"{nutrient_field} 原始值「{raw}」无法解析，跳过比较。"
                              " 信息不足，不默认为适合。"[:MAX_EVIDENCE], rversion))
            elif hit:
                found.append((rid, None, "PERSONAL_TIP", "UNFIT",
                              f"{name} {nutrient_field} 为 {raw}，"
                              f"高于个人关注的 {rname} 阈值 {threshold}（规则 {rversion}）。"
                              " 仅为个人关注提示，不是法规限值或合规判定。"[:MAX_EVIDENCE],
                              rversion))
            # 未超限不产生结果，避免噪音

        else:
            # 未知规则类型：生成一条信息不足，提醒配置问题，绝不静默忽略
            found.append((rid, None, "PERSONAL_TIP", "INSUFFICIENT_INFO",
                          f"规则类型 {rtype} 暂不支持自动比对，未作判定。"
                          " 信息不足，不默认为适合。"[:MAX_EVIDENCE], rversion))

    # 4) 致敏原信息不足：按产品生成一条汇总提示，而不是按规则逐条刷屏。
    #    判定口径：标签无致敏原栏，或明确写"无常见致敏原"但配料解析未覆盖全部原料时，
    #    都不能默认判为"适合"。rule_id 留 NULL（这是数据缺口，不是规则命中）。
    allergen_rules = [r for r in rules if str(r[2]).upper() == "ALLERGEN"]
    if allergen_rules:
        no_claim = any(k in allergen_text for k in ("无常见致敏原", "不含", "无致敏"))
        if not allergen_text.strip() or (no_claim and not ings):
            names = "、".join(str(r[3]) for r in allergen_rules[:8])
            found.append((None, None, "PERSONAL_TIP", "INSUFFICIENT_INFO",
                          f"{name} 的标签未给出可核对的致敏原标注"
                          f"（原文：{allergen_text.strip() or '空'}），"
                          f"无法确认是否含 {names} 等关注项。"
                          " 信息不足，不默认为适合；不构成功效或合规结论。"[:MAX_EVIDENCE],
                          None))

    return found


def parse_args():
    ap = argparse.ArgumentParser(description="阶段六成分解读引擎")
    ap.add_argument("--dry-run", action="store_true", help="只统计预览，不写库")
    ap.add_argument("--scope", default="ALL", choices=["ALL", "PRODUCT"],
                    help="解读范围：ALL 全部产品 / PRODUCT 指定产品")
    ap.add_argument("--products", default="", help="--scope PRODUCT 时用逗号分隔产品 id")
    ap.add_argument("--rerun-run-id", type=int, default=0,
                    help="重跑指定批次：先删除该批次旧结果再写入（历史其他批次保留）")
    return ap.parse_args()


def main():
    args = parse_args()
    rules, products, nutrition, ingredients, additives = load_state()
    if args.scope == "PRODUCT":
        wanted = {int(x) for x in args.products.split(",") if x.strip().isdigit()}
        products = [p for p in products if int(p[0]) in wanted]
        if not products:
            print("指定的产品 id 未找到，退出。", file=sys.stderr)
            return 2

    print(f"读取到：活动规则 {len(rules)} 条（"
          f"ALLERGEN {sum(1 for r in rules if str(r[2]).upper()=='ALLERGEN')} / "
          f"NUTRITION {sum(1 for r in rules if str(r[2]).upper()=='NUTRITION')}）、"
          f"产品 {len(products)} 个、添加剂知识 {len(additives)} 条")

    all_rows = []
    stat = defaultdict(int)
    for p in products:
        for rid, aid, info_type, state, evidence, rversion in evaluate_product(
                p, rules, nutrition, ingredients, additives):
            all_rows.append((int(p[0]), int(p[2]) or None, rid, aid,
                             info_type, state, evidence, rversion))
            stat[info_type] += 1
            stat[state] += 1

    print(f"生成解读结果 {len(all_rows)} 条："
          f"FACT {stat['FACT']} / KNOWLEDGE {stat['KNOWLEDGE']} / "
          f"PERSONAL_TIP {stat['PERSONAL_TIP']}")
    print(f"结论状态：UNFIT {stat['UNFIT']} / INSUFFICIENT_INFO {stat['INSUFFICIENT_INFO']} / "
          f"INFO_ONLY {stat['INFO_ONLY']}")
    versions = sorted({r[7] for r in all_rows if r[7]})
    print(f"写入规则版本：{', '.join(versions) if versions else '（无规则命中）'}")

    if args.dry_run:
        print("--dry-run：未写库。")
        return 0

    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    versions_all = sorted({r[8] for r in rules})
    run_version = versions_all[-1] if versions_all else "NA"
    scope_desc = (f"全部产品 {len(products)} 个；活动规则 "
                  + "、".join(f"{r[3]}{r[8]}" for r in rules if str(r[2]).upper() == "NUTRITION"))
    scope_desc = scope_desc[:200]

    # 事务：建批次 -> 写结果 -> 回填统计；任一步失败整体回滚
    statements = ["START TRANSACTION;"]
    if args.rerun_run_id:
        run_id = args.rerun_run_id
        exists = rows(f"SELECT COUNT(*) FROM biz_interpret_run WHERE id={run_id}")
        if not exists or exists[0][0] == "0":
            print(f"批次 {run_id} 不存在，退出。", file=sys.stderr)
            return 2
        statements.append(f"DELETE FROM biz_interpret_result WHERE run_id={run_id};")
        statements.append(
            f"UPDATE biz_interpret_run SET run_time='{now}', scope_type='{args.scope}', "
            f"scope_desc='{esc(scope_desc)}', rule_version='{run_version}', "
            f"total_products={len(products)}, status='RUNNING' WHERE id={run_id};")
    else:
        statements.append(
            f"INSERT INTO biz_interpret_run "
            f"(run_time, scope_type, scope_desc, rule_version, total_products, hit_count, status) "
            f"VALUES ('{now}', '{args.scope}', '{esc(scope_desc)}', '{run_version}', "
            f"{len(products)}, {len(all_rows)}, 'RUNNING');")

    statements.append("SET @run_id = LAST_INSERT_ID();") if not args.rerun_run_id else None
    rid_expr = "@run_id" if not args.rerun_run_id else str(run_id)

    # 分批 INSERT，避免单条 SQL 过长
    batch = []
    for pid, label_id, rid, aid, info_type, state, evidence, rversion in all_rows:
        batch.append(
            f"({rid_expr}, {pid}, {label_id or 'NULL'}, {rid or 'NULL'}, {aid or 'NULL'}, "
            f"'{info_type}', '{state}', '{esc(evidence)}', "
            f"{chr(39) + esc(rversion) + chr(39) if rversion else 'NULL'}, '{now}')")
        if len(batch) >= 80:
            statements.append(
                "INSERT INTO biz_interpret_result "
                "(run_id, product_id, label_id, rule_id, additive_id, info_type, "
                "conclusion_state, evidence_text, rule_version, generated_at) VALUES "
                + ",".join(batch) + ";")
            batch = []
    if batch:
        statements.append(
            "INSERT INTO biz_interpret_result "
            "(run_id, product_id, label_id, rule_id, additive_id, info_type, "
            "conclusion_state, evidence_text, rule_version, generated_at) VALUES "
            + ",".join(batch) + ";")

    statements.append(f"UPDATE biz_interpret_run SET hit_count={len(all_rows)}, status='SUCCESS' "
                      f"WHERE id={rid_expr};")
    statements.append("COMMIT;")

    # 用单个 mysql 进程执行整个脚本，保证 @run_id 在同一连接内有效
    env = dict(os.environ)
    if DB_PASSWORD:
        env["MYSQL_PWD"] = DB_PASSWORD
    sql_text = "\n".join(statements)
    p = subprocess.run([MYSQL, f"-h{HOST}", f"-P{PORT}", f"-u{USER}",
                        "--default-character-set=utf8mb4", "-D", DB],
                       input=sql_text.encode("utf-8"), capture_output=True, env=env)
    if p.returncode:
        # 事务未 COMMIT，连接断开会自动回滚
        print("写入失败，事务已回滚：\n" + p.stderr.decode("utf-8", "replace")[:1000],
              file=sys.stderr)
        return 3

    if args.rerun_run_id:
        print(f"已重跑批次 {run_id}（旧结果已替换）。")
    else:
        latest = rows("SELECT MAX(id) FROM biz_interpret_run")
        print(f"已新建解读批次 run_id={latest[0][0]}，写入 {len(all_rows)} 条结果。")
    print("验收：SELECT r.id, r.rule_version, i.info_type, i.conclusion_state, "
          "COUNT(*) FROM biz_interpret_run r JOIN biz_interpret_result i ON i.run_id=r.id "
          "GROUP BY r.id, r.rule_version, i.info_type, i.conclusion_state;")
    return 0


if __name__ == "__main__":
    sys.exit(main())
