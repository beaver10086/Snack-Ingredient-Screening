#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阶段七：查询分析与统计导出（FR-6.4 / FR-6.5 / FR-7 / G7）

能力：
    1. 统一筛选逻辑 screen_products()：复用了阶段六 interpret_engine.evaluate_product()，
       后台专业检索（FR-6.4）与消费者免登录筛选（FR-9）调用同一函数，避免判定口径分叉。
    2. 多维统计：品类 / 品牌 / 高频添加剂 / 营养区间 / 数据源质量 / 数据质量指标（FR-7.1 / 7.2）。
    3. 导出：CSV（筛选结果 + 各统计表）、Excel 多 sheet、图表 JSON（对齐前端 statsCharts 字段）。
    4. 典型查询 SQL 与 EXPLAIN 证据（A5 / DB-11）。

判定口径（与阶段六一致）：
    - UNFIT：命中用户个人关注项（过敏原或营养阈值），不是法规不合格
    - INSUFFICIENT_INFO：数据缺失，不默认判适合
    - 未命中且数据完整：可考虑（CANDIDATE）

用法：
    python crawler/query_analysis.py --dry-run
    python crawler/query_analysis.py \
        --exclude-allergens 花生,大豆 --max-nutrient sodium_mg:550 --max-nutrient sugar_g:25
    python crawler/query_analysis.py --category 饼干糕点 --top-additives 10

输出目录：output/analysis/
    screen_result.csv / stats_*.csv / analysis_report.xlsx / charts.json
    database/analysis_evidence/typical_queries.txt

依赖：openpyxl（Excel 导出）；其余为标准库。连接参数沿用阶段六/九的 SNACK_DB_* 环境变量。
"""

import argparse
import csv
import datetime as dt
import json
import os
import sys
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
sys.path.insert(0, BASE)

from interpret_engine import load_state, evaluate_product, rows, mysql_sql  # noqa: E402

OUT = os.path.join(ROOT, "output", "analysis")
EVIDENCE = os.path.join(ROOT, "database", "analysis_evidence")
os.makedirs(OUT, exist_ok=True)
os.makedirs(EVIDENCE, exist_ok=True)

CATEGORY_COLORS = ["#378ADD", "#1D9E75", "#7F77DD", "#BA7517", "#D85A30", "#888780"]


# ---------------------------------------------------------------- 筛选（复用阶段六）

def screen_products(criteria, state=None):
    """统一筛选：后台与消费者入口共用。

    criteria:
        exclude_allergens: list[str]   要避开的对敏原类别（消费者入口）
        max_nutrients: dict[str,float] 营养字段上限（消费者入口 / 后台专业检索）
        category / brand: str          后台专业检索的等值条件
        additive: str                  后台专业检索：必须含该标准添加剂名
    return: list[dict]，每个产品带 judgement（EXCLUDED / CANDIDATE / INSUFFICIENT_INFO）
    """
    exclude = set(criteria.get("exclude_allergens") or [])
    limits = criteria.get("max_nutrients") or {}
    category = (criteria.get("category") or "").strip()
    brand = (criteria.get("brand") or "").strip()
    additive = (criteria.get("additive") or "").strip()

    rules, products, nutrition, ingredient_map, additives = state or load_state()
    # 后台维度过滤需要品牌/品类/添加剂，单独取一次（视图已建好）
    cat_map, brand_map = {}, {}
    for r in rows("SELECT p.id, IFNULL(c.category_name,''), IFNULL(b.brand_name,'') "
                  "FROM biz_product p LEFT JOIN biz_category c ON c.id=p.category_id "
                  "LEFT JOIN biz_brand b ON b.id=p.brand_id WHERE p.deleted=0"):
        cat_map[int(r[0])], brand_map[int(r[0])] = r[1], r[2]
    additive_products = set()
    if additive:
        for r in rows("SELECT DISTINCT pi.product_id FROM biz_product_ingredient pi "
                      "JOIN biz_ingredient i ON i.id=pi.ingredient_id "
                      "WHERE pi.deleted=0 AND i.std_name LIKE '%" + additive.replace("'", "''") + "%'"):
            additive_products.add(int(r[0]))

    out = []
    for p in products:
        pid = int(p[0])
        if category and cat_map.get(pid, "") != category:
            continue
        if brand and brand_map.get(pid, "") != brand:
            continue
        if additive and pid not in additive_products:
            continue

        results = evaluate_product(p, rules, nutrition, ingredient_map, additives)
        hit_states = {r[3] for r in results if r[0] is not None and r[2] == "PERSONAL_TIP"}
        reasons = []
        unknown = False

        for (rid, aid, info_type, state_name, evidence, rversion) in results:
            if rid is None or info_type != "PERSONAL_TIP":
                continue
            rule = next((r for r in rules if int(r[0]) == rid), None)
            if not rule:
                continue
            rtype = str(rule[2]).upper()
            target = str(rule[4] or "")   # rules: id, code, type, name, target_allergen, nutrient_field, ...
            field = str(rule[5] or "")
            if rtype == "ALLERGEN" and target in exclude and state_name == "UNFIT":
                reasons.append(f"含关注致敏原：{rule[3]}")
            if rtype == "NUTRITION" and field in limits and state_name == "UNFIT":
                reasons.append(f"{rule[3]}超用户设定上限（{evidence[:60]}）")
            if state_name == "INSUFFICIENT_INFO" and (
                    (rtype == "ALLERGEN" and target in exclude)
                    or (rtype == "NUTRITION" and field in limits)):
                unknown = True

        if reasons:
            judgement = "EXCLUDED"
        elif unknown:
            judgement = "INSUFFICIENT_INFO"
        else:
            judgement = "CANDIDATE"

        out.append({
            "product_id": pid,
            "product_name": p[1],
            "category": cat_map.get(pid, ""),
            "brand": brand_map.get(pid, ""),
            "judgement": judgement,
            "reasons": "；".join(reasons),
            "has_insufficient": "是" if unknown else "否",
        })
    return out


# ---------------------------------------------------------------- 统计

def stats_category():
    data = rows("SELECT IFNULL(c.category_name,'未分类'), COUNT(*) "
                "FROM biz_product p LEFT JOIN biz_category c ON c.id=p.category_id "
                "WHERE p.deleted=0 GROUP BY c.category_name ORDER BY 2 DESC")
    return [{"label": a, "value": int(b)} for a, b in data]


def stats_brand(limit=15):
    data = rows("SELECT IFNULL(b.brand_name,'未标注品牌'), COUNT(*) "
                "FROM biz_product p LEFT JOIN biz_brand b ON b.id=p.brand_id "
                "WHERE p.deleted=0 GROUP BY b.brand_name ORDER BY 2 DESC LIMIT " + str(limit))
    return [{"label": a, "value": int(b)} for a, b in data]


def stats_top_additives(limit=10):
    data = rows("SELECT additive_name, product_count FROM v_additive_usage_stats "
                "WHERE product_count>0 ORDER BY product_count DESC, additive_name LIMIT " + str(limit))
    return [{"label": a, "value": int(b)} for a, b in data]


def stats_nutrition_bands():
    """营养区间分布：按阶段六关注的三个字段分档，NULL 单列。"""
    bands = {}
    specs = [
        ("sodium_mg", [("0-200", 0, 200), ("200-400", 200, 400), ("400-600", 400, 600),
                       ("600-800", 600, 800), ("800+", 800, None)]),
        ("sugar_g", [("0-5", 0, 5), ("5-15", 5, 15), ("15-25", 15, 25),
                     ("25-40", 25, 40), ("40+", 40, None)]),
        ("carbs_g", [("0-20", 0, 20), ("20-40", 20, 40), ("40-60", 40, 60),
                     ("60-80", 60, 80), ("80+", 80, None)]),
    ]
    for field, ranges in specs:
        buckets = Counter()
        total_null = 0
        # 用哨兵值：mysql -B -N 下 NULL 会输出成空行，被 rows() 当作空行跳过，
        # 直接 IFNULL(...,'') 会让 NULL 记录凭空消失（实测 sodium 59 条被漏掉）。
        for r in rows(f"SELECT IFNULL({field},'__NULL__') FROM biz_label_nutrition WHERE deleted=0"):
            raw = r[0]
            if not raw or raw.strip() in ("NULL", "__NULL__"):
                total_null += 1
                continue
            v = float(raw)
            for label, lo, hi in ranges:
                if v >= lo and (hi is None or v < hi):
                    buckets[label] += 1
                    break
        bands[field] = {
            "bands": [{"label": rng[0], "value": buckets[rng[0]]} for rng in ranges],
            "null_count": total_null,
        }
    return bands


def stats_source_quality():
    data = rows("""
        SELECT ds.source_name,
               COUNT(DISTINCT ps.product_id) products,
               SUM(CASE WHEN l.ingredient_text IS NOT NULL AND TRIM(l.ingredient_text)<>''
                        THEN 1 ELSE 0 END) ingredient_filled,
               SUM(CASE WHEN l.allergen_text IS NOT NULL AND TRIM(l.allergen_text)<>''
                        THEN 1 ELSE 0 END) allergen_filled,
               SUM(CASE WHEN n.id IS NOT NULL THEN 1 ELSE 0 END) nutrition_filled
        FROM biz_product_source ps
        JOIN biz_data_source ds ON ds.id=ps.source_id
        LEFT JOIN biz_label l ON l.product_id=ps.product_id AND l.is_adopted=1 AND l.deleted=0
        LEFT JOIN biz_label_nutrition n ON n.label_id=l.id AND n.deleted=0
        WHERE ps.deleted=0 GROUP BY ds.source_name ORDER BY products DESC
    """)
    out = []
    for r in data:
        n = int(r[1]) or 1
        out.append({
            "label": r[0], "products": int(r[1]),
            "ingredient_pct": round(100 * int(r[2]) / n, 1),
            "allergen_pct": round(100 * int(r[3]) / n, 1),
            "nutrition_pct": round(100 * int(r[4]) / n, 1),
        })
    return out


def stats_data_quality():
    r = rows("""
        SELECT COUNT(*),
               SUM(CASE WHEN ingredient_text IS NOT NULL AND TRIM(ingredient_text)<>'' THEN 1 ELSE 0 END),
               SUM(CASE WHEN allergen_text IS NOT NULL AND TRIM(allergen_text)<>'' THEN 1 ELSE 0 END),
               SUM(is_adopted=1)
        FROM biz_label WHERE deleted=0
    """)[0]
    total = int(r[0]) or 1
    pi = rows("SELECT COUNT(*), SUM(map_status='MAPPED') FROM biz_product_ingredient WHERE deleted=0")[0]
    pi_total = int(pi[0]) or 1
    return [
        {"label": "配料表非空", "value": round(100 * int(r[1]) / total, 1)},
        {"label": "致敏原标注", "value": round(100 * int(r[2]) / total, 1)},
        {"label": "采纳标签", "value": round(100 * int(r[3]) / total, 1)},
        {"label": "解析映射成功率", "value": round(100 * int(pi[1] or 0) / pi_total, 1)},
    ]


def write_sql_evidence():
    """典型查询与 EXPLAIN 证据（A5 / DB-11）。"""
    queries = [
        ("Q1 品类分布（走 idx_product_category）",
         "SELECT c.category_name, COUNT(*) FROM biz_product p "
         "LEFT JOIN biz_category c ON c.id=p.category_id WHERE p.deleted=0 "
         "GROUP BY c.category_name ORDER BY 2 DESC"),
        ("Q2 高频添加剂（使用物化视图）",
         "SELECT additive_name, product_count FROM v_additive_usage_stats "
         "WHERE product_count>0 ORDER BY product_count DESC LIMIT 10"),
        ("Q3 个人关注命中结果（走 idx_ir_run_type）",
         "SELECT info_type, conclusion_state, COUNT(*) FROM biz_interpret_result "
         "WHERE run_id=32 GROUP BY info_type, conclusion_state"),
        ("Q4 高钠产品筛选（走 idx_nutrition_sodium）",
         "SELECT p.id, p.product_name, n.sodium_mg FROM biz_product p "
         "JOIN biz_label_nutrition n ON n.product_id=p.id "
         "WHERE n.sodium_mg > 550 AND p.deleted=0 ORDER BY n.sodium_mg DESC"),
    ]
    lines = [f"# 阶段七典型查询与执行计划（生成于 {dt.datetime.now():%Y-%m-%d %H:%M:%S}）", ""]
    for title, sql in queries:
        lines += [f"## {title}", "", "SQL:", sql + ";", "", "EXPLAIN:"]
        try:
            lines.append(mysql_sql("EXPLAIN " + sql))
        except Exception as exc:  # noqa: BLE001
            lines.append(f"（EXPLAIN 失败：{exc}）")
        lines.append("")
    path = os.path.join(EVIDENCE, "typical_queries.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


# ---------------------------------------------------------------- 导出

def write_csv(name, rows_data, headers):
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows_data)
    return path


def write_excel(screen, category, brand, additives, bands, sources, quality):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "筛选结果"
    ws.append(["产品ID", "产品名称", "品类", "品牌", "判定", "原因", "含信息不足"])
    for r in screen:
        ws.append([r["product_id"], r["product_name"], r["category"], r["brand"],
                   r["judgement"], r["reasons"], r["has_insufficient"]])
    for title, data, headers in [
        ("品类分布", category, ("品类", "产品数")),
        ("品牌分布", brand, ("品牌", "产品数")),
        ("高频添加剂", additives, ("添加剂", "涉及产品数")),
        ("数据源质量", sources, ("数据源", "产品数", "配料非空%", "致敏原标注%", "营养非空%")),
        ("数据质量", quality, ("指标", "百分比")),
    ]:
        s = wb.create_sheet(title)
        s.append(headers)
        if title == "数据源质量":
            for d in data:
                s.append([d["label"], d["products"], d["ingredient_pct"],
                          d["allergen_pct"], d["nutrition_pct"]])
        else:
            for d in data:
                s.append([d["label"], d["value"]])
    for field, payload in bands.items():
        s = wb.create_sheet(f"营养区间_{field}"[:31])
        s.append(["区间", "产品数"])
        for d in payload["bands"]:
            s.append([d["label"], d["value"]])
        s.append(["未标注", payload["null_count"]])
    path = os.path.join(OUT, "analysis_report.xlsx")
    wb.save(path)
    return path


def main():
    ap = argparse.ArgumentParser(description="阶段七查询分析与统计导出")
    ap.add_argument("--dry-run", action="store_true", help="只预览统计，不写文件")
    ap.add_argument("--exclude-allergens", default="", help="消费者入口：要避开的致敏原，逗号分隔")
    ap.add_argument("--max-nutrient", action="append", default=[],
                    help="营养字段上限，如 sodium_mg:550，可多次传入")
    ap.add_argument("--category", default="", help="后台入口：品类精确匹配")
    ap.add_argument("--brand", default="", help="后台入口：品牌精确匹配")
    ap.add_argument("--additive", default="", help="后台入口：必须含某标准添加剂")
    ap.add_argument("--top-additives", type=int, default=10, help="高频添加剂 TOP N")
    args = ap.parse_args()

    exclude = [x.strip() for x in args.exclude_allergens.split(",") if x.strip()]
    limits = {}
    for item in args.max_nutrient:
        if ":" in item:
            k, v = item.split(":", 1)
            try:
                limits[k.strip()] = float(v)
            except ValueError:
                print(f"忽略非法营养上限：{item}", file=sys.stderr)

    criteria = {"exclude_allergens": exclude, "max_nutrients": limits,
                "category": args.category, "brand": args.brand, "additive": args.additive}
    print("筛选条件：", json.dumps(criteria, ensure_ascii=False))

    state = load_state()
    screen = screen_products(criteria, state)
    counter = Counter(r["judgement"] for r in screen)
    print(f"筛选结果：共 {len(screen)} 个产品 —— "
          f"可考虑 {counter['CANDIDATE']} / 已排除 {counter['EXCLUDED']} / "
          f"信息不足 {counter['INSUFFICIENT_INFO']}")

    category = stats_category()
    brand = stats_brand()
    additives = stats_top_additives(args.top_additives)
    bands = stats_nutrition_bands()
    sources = stats_source_quality()
    quality = stats_data_quality()
    print(f"统计：品类 {len(category)} 类、品牌 {len(brand)} 个、添加剂 TOP {len(additives)}、"
          f"数据源 {len(sources)} 个")

    if args.dry_run:
        print("--dry-run：未写文件。")
        return 0

    write_csv("screen_result.csv",
              [[r["product_id"], r["product_name"], r["category"], r["brand"],
                r["judgement"], r["reasons"], r["has_insufficient"]] for r in screen],
              ["product_id", "product_name", "category", "brand",
               "judgement", "reasons", "has_insufficient"])
    write_csv("stats_category.csv", [[d["label"], d["value"]] for d in category], ["品类", "产品数"])
    write_csv("stats_brand.csv", [[d["label"], d["value"]] for d in brand], ["品牌", "产品数"])
    write_csv("stats_top_additives.csv", [[d["label"], d["value"]] for d in additives],
              ["添加剂", "涉及产品数"])
    write_csv("stats_source_quality.csv",
              [[d["label"], d["products"], d["ingredient_pct"], d["allergen_pct"],
                d["nutrition_pct"]] for d in sources],
              ["数据源", "产品数", "配料非空%", "致敏原标注%", "营养非空%"])
    write_csv("stats_data_quality.csv", [[d["label"], d["value"]] for d in quality],
              ["指标", "百分比"])
    for field, payload in bands.items():
        write_csv(f"stats_nutrition_{field}.csv",
                  [[d["label"], d["value"]] for d in payload["bands"]] + [["未标注", payload["null_count"]]],
                  ["区间", "产品数"])

    charts = {
        "category": [{"label": d["label"], "value": d["value"],
                      "color": CATEGORY_COLORS[i % len(CATEGORY_COLORS)]}
                     for i, d in enumerate(category)],
        "topAdditives": [{"label": d["label"], "value": d["value"]} for d in additives],
        "dataQuality": quality,
        "nutrition": bands,
        "sourceQuality": sources,
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    with open(os.path.join(OUT, "charts.json"), "w", encoding="utf-8") as f:
        json.dump(charts, f, ensure_ascii=False, indent=2)

    xlsx = write_excel(screen, category, brand, additives, bands, sources, quality)
    evidence = write_sql_evidence()
    print(f"CSV / charts.json 输出目录：{OUT}")
    print(f"Excel 报告：{xlsx}")
    print(f"典型查询与 EXPLAIN：{evidence}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
