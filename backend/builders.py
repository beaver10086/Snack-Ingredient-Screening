#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据构建层：把数据库行转换成与 src/data/mock.js 完全同构的 JSON。

前端 9 个视图组件零改动：字段名、类型、取值口径与 mock 保持一致，
但数值全部来自真实数据库（210 产品 / 102 添加剂 / 1220 解读结果等）。
"""

import json
import os

from . import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE_SIZE = 24

# 信息类型 -> 中文（与前端 SeverityBadge / 筛选一致）
INFO_TYPE_CN = {
    "FACT": "客观事实", "KNOWLEDGE": "知识科普",
    "PERSONAL_TIP": "个人提示", "OTHER": "其他",
}
RULE_TYPE_CN = {"ALLERGEN": "过敏原", "NUTRITION": "营养阈值"}
ROLE_CN = {"ADMIN": "管理员", "DATA_OPS": "数据维护员", "ANALYST": "分析员（只读）"}
STATUS_CN = {
    "SUCCESS": "成功", "RUNNING": "运行中", "PENDING": "等待中",
    "PARTIAL": "部分成功", "FAILED": "失败",
}
HINT_CN = {"PERSONAL_TIP": "个人提示", "INFO": "信息提示", "FACT": "客观事实"}

# 前端 ALLERGENS 顺序
FRONT_ALLERGENS = ["花生", "麸质谷物", "乳", "大豆", "坚果", "蛋"]
# 食物类别 -> INS 字段显示（前端 FilterView 的 gb 字段）
GB_BY_CATEGORY = {
    "膨化食品": "06.03", "饼干糕点": "07.01", "糖果巧克力": "05.02",
    "坚果炒货": "04.05", "肉类零食": "08.03", "饮料": "14.01",
}


def _num(v, default=None):
    if v is None or v == "":
        return default
    try:
        f = float(v)
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return default


def build_stats():
    product_count = _num(db.scalar("SELECT COUNT(*) AS v FROM biz_product WHERE deleted=0"), 0)
    source_count = _num(db.scalar("SELECT COUNT(*) AS v FROM biz_data_source WHERE deleted=0"), 0)
    rule_count = _num(db.scalar(
        "SELECT COUNT(*) AS v FROM biz_user_rule WHERE is_active=1 AND deleted=0"), 0)
    pending_count = _num(db.scalar(
        "SELECT COUNT(DISTINCT raw_name) AS v FROM biz_product_ingredient "
        "WHERE deleted=0 AND map_status IN ('PENDING','UNRECOGNIZED')"), 0)
    mapped = _num(db.scalar(
        "SELECT COUNT(*) AS v FROM biz_product_ingredient WHERE deleted=0 AND map_status='MAPPED'"), 0)
    total_map = mapped + pending_count  # 明细映射率（按行，pending 用 distinct 近似）
    total_rows = _num(db.scalar("SELECT COUNT(*) AS v FROM biz_product_ingredient WHERE deleted=0"), 0)
    covered = round(mapped / total_rows, 4) if total_rows else 0
    last_run = db.scalar("SELECT MAX(run_time) AS v FROM biz_interpret_run WHERE deleted=0")
    return {
        "productCount": product_count,
        "sourceCount": source_count,
        "ruleCount": rule_count,
        "pendingConfirm": pending_count,
        "coveredRate": covered,
        "lastRun": str(last_run)[:16] if last_run else "—",
        "apiLimit": "15 req/min",
    }


def build_data_sources():
    rows = db.query(
        "SELECT id, source_name AS name, source_type AS type, base_url AS url, "
        "access_method AS method, reliability_level AS reliability, status, "
        "terms_note AS terms FROM biz_data_source WHERE deleted=0 ORDER BY id"
    )
    field_map = {
        1: "条码/名称/品牌/配料原文/添加剂/营养成分",
        2: "产品名/检验项目/检出值/标准限值",
        3: "商品名/品牌/配料表",
    }
    out = []
    for r in rows:
        out.append({
            "id": int(r["id"]), "name": r["name"], "type": r["type"],
            "url": r["url"], "method": r["method"],
            "reliability": _num(r["reliability"], 0),
            "active": str(r["status"]) == "1",
            "terms": r["terms"] or "",
            "fields": field_map.get(int(r["id"]), "—"),
        })
    return out


def build_crawl_tasks(limit=200):
    rows = db.query(
        "SELECT t.id, s.source_name AS source, t.keyword, t.status, "
        "DATE_FORMAT(t.start_time,'%Y-%m-%d %H:%i') AS start, "
        "t.success_count AS ok, t.fail_count AS fail, t.request_config AS cfg "
        "FROM biz_crawl_task t LEFT JOIN biz_data_source s ON s.id=t.source_id "
        f"WHERE t.deleted=0 ORDER BY t.id DESC LIMIT {int(limit)}"
    )
    out = []
    for r in rows:
        cfg = r["cfg"] or ""
        try:
            cfg_obj = json.loads(cfg) if cfg else {}
        except (ValueError, TypeError):
            cfg_obj = {}
        rate = f"{cfg_obj.get('rate_limit_sec', '4')} 秒/请求" if cfg_obj.get("rate_limit_sec") else "—"
        retry = f"指数退避 {cfg_obj.get('max_retries', 2)} 次" if cfg_obj.get("max_retries") else "—"
        raw = "JSON 原样入库" if cfg_obj.get("imported_by") else "原始层留存"
        out.append({
            "id": int(r["id"]), "source": r["source"] or "—",
            "keyword": r["keyword"], "status": STATUS_CN.get(r["status"], r["status"]),
            "start": r["start"] or "—", "ok": _num(r["ok"], 0), "fail": _num(r["fail"], 0),
            "rate": rate, "retry": retry, "raw": raw,
        })
    return out


def build_products(keyword="", category="", additive="", limit=0, offset=0):
    """一次性拉取产品+标签+营养+配料+添加剂+来源，在 Python 里拼成前端结构。"""
    where = ["p.deleted=0"]
    args = []
    if keyword:
        where.append("(p.product_name LIKE " + db.sql_str(f"%{keyword}%") +
                     " OR p.barcode LIKE " + db.sql_str(f"%{keyword}%") + ")")
    if category:
        where.append("c.category_name = " + db.sql_str(category))
    if additive:
        where.append("EXISTS (SELECT 1 FROM biz_product_ingredient pi "
                     "JOIN biz_ingredient i2 ON i2.id=pi.ingredient_id "
                     "JOIN biz_additive a2 ON a2.id=i2.additive_id "
                     "WHERE pi.product_id=p.id AND a2.additive_name=" + db.sql_str(additive) + ")")
    wsql = " AND ".join(where)
    lim = f" LIMIT {int(limit)} OFFSET {int(offset)}" if limit else ""

    rows = db.query(
        "SELECT p.id, p.product_name AS name, p.barcode, "
        "b.brand_name AS brand, c.category_name AS category, p.standard_no AS gb, "
        "l.id AS label_id, l.ingredient_text AS ingredients, "
        "l.allergen_text, l.allergen_labeled, l.label_completeness, "
        "n.energy_kcal, n.fat_g, n.carbs_g, n.sugar_g, n.sodium_mg "
        "FROM biz_product p "
        "LEFT JOIN biz_brand b ON b.id=p.brand_id "
        "LEFT JOIN biz_category c ON c.id=p.category_id "
        "LEFT JOIN biz_label l ON l.product_id=p.id AND l.deleted=0 AND l.is_adopted=1 "
        "LEFT JOIN biz_label_nutrition n ON n.product_id=p.id AND n.deleted=0 "
        f"WHERE {wsql} ORDER BY p.id{lim}"
    )
    if not rows:
        return []

    ids = [int(r["id"]) for r in rows]
    id_set = set(ids)

    # 配料明细（含致敏原、添加剂名）
    ings = db.query(
        "SELECT pi.product_id AS pid, i.std_name, i.is_allergen, i.allergen_type, "
        "a.additive_name AS additive "
        "FROM biz_product_ingredient pi "
        "JOIN biz_ingredient i ON i.id=pi.ingredient_id "
        "LEFT JOIN biz_additive a ON a.id=i.additive_id "
        f"WHERE pi.deleted=0 AND pi.product_id IN ({','.join(map(str, ids))})"
    )
    by_product_ing = {i: [] for i in ids}
    for x in ings:
        pid = int(x["pid"])
        if pid in by_product_ing:
            by_product_ing[pid].append(x)

    # 来源数
    src = db.query(
        "SELECT product_id AS pid, COUNT(*) AS n FROM biz_product_source "
        f"WHERE deleted=0 AND product_id IN ({','.join(map(str, ids))}) GROUP BY product_id"
    )
    src_count = {int(x["pid"]): int(x["n"]) for x in src}

    out = []
    for r in rows:
        pid = int(r["id"])
        pings = by_product_ing.get(pid, [])
        additives = list(dict.fromkeys(
            x["additive"] for x in pings if x["additive"]
        ))
        allergens = list(dict.fromkeys(
            x["allergen_type"] for x in pings
            if str(x["is_allergen"]) == "1" and x["allergen_type"]
        ))
        # 对齐前端 ALLERGENS 顺序，保持数组稳定
        allergens = [a for a in FRONT_ALLERGENS if a in allergens] + [
            a for a in allergens if a not in FRONT_ALLERGENS]
        ingredient_text = r["ingredients"] or ""
        allergen_labeled = str(r["allergen_labeled"]) == "1" or bool(
            (r["allergen_text"] or "").strip())

        nutrition = {
            "energy": (f"{_num(r['energy_kcal'], 0)} kcal/100g"
                       if r["energy_kcal"] is not None else "—"),
            "fat": f"{_num(r['fat_g'], 0)}g" if r["fat_g"] is not None else "—",
            "carbs": f"{_num(r['carbs_g'], 0)}g" if r["carbs_g"] is not None else "—",
            "sodium": f"{_num(r['sodium_mg'], 0)}mg" if r["sodium_mg"] is not None else "—",
        }
        nutrition_num = {
            "sodium": _num(r["sodium_mg"]), "carbs": _num(r["carbs_g"]),
            "sugar": _num(r["sugar_g"]),
        }
        gb = r["gb"] or GB_BY_CATEGORY.get(r["category"] or "", "—")
        out.append({
            "id": pid, "name": r["name"], "barcode": r["barcode"] or "",
            "brand": r["brand"] or "未标注品牌", "category": r["category"] or "未分类",
            "gb": gb, "sources": src_count.get(pid, 0),
            "ingredientCount": len(pings),
            "sourceUrl": "world.openfoodfacts.org/api/v2/search?countries_tags=en:china",
            "ingredients": ingredient_text or "（该标签未提供配料原文）",
            "additives": additives, "allergens": allergens,
            "nutrition": nutrition, "nutritionNum": nutrition_num,
            "allergenLabeled": allergen_labeled,
        })
    return out


def build_additives():
    rows = db.query(
        "SELECT a.id, a.additive_name AS name, a.ins_no AS ins, a.cns_no AS cns, "
        "a.function_class AS fn, a.knowledge_text AS knowledge, "
        "(SELECT COUNT(DISTINCT pi.product_id) FROM biz_product_ingredient pi "
        " JOIN biz_ingredient i ON i.id=pi.ingredient_id "
        " WHERE i.additive_id=a.id AND pi.deleted=0) AS products "
        "FROM biz_additive a WHERE a.deleted=0 ORDER BY a.id"
    )
    out = []
    for r in rows:
        out.append({
            "id": int(r["id"]), "name": r["name"], "ins": r["ins"] or "—",
            "cns": r["cns"] or "—", "fn": r["fn"] or "—",
            "products": _num(r["products"], 0),
            "knowledge": r["knowledge"] or "暂无科普说明，待人工补充。",
        })
    return out


def build_pending_ingredients(limit=60):
    rows = db.query(
        "SELECT raw_name AS raw, COUNT(*) AS times, "
        "MAX(fail_reason) AS reason "
        "FROM biz_product_ingredient "
        "WHERE deleted=0 AND map_status IN ('PENDING','UNRECOGNIZED') "
        f"GROUP BY raw_name ORDER BY times DESC LIMIT {int(limit)}"
    )
    out = []
    for r in rows:
        reason = r["reason"] or ""
        guess = "词典未收录，待人工确认"
        if "最相近" in reason:
            guess = reason.split("最相近：", 1)[1].split("，", 1)[0][:40]
        out.append({"raw": r["raw"], "times": int(r["times"]), "guess": guess})
    return out


def build_user_rules():
    rows = db.query(
        "SELECT id, rule_type, rule_name, target_allergen, nutrient_field, compare_op, "
        "threshold_value, threshold_unit, rule_version, hint_level, description, is_active "
        "FROM biz_user_rule WHERE deleted=0 ORDER BY id"
    )
    out = []
    for r in rows:
        rtype = r["rule_type"]
        if rtype == "ALLERGEN":
            name = r["target_allergen"] or r["rule_name"]
            threshold = "—"
        else:
            field = (r["nutrient_field"] or "").replace("_mg", "").replace("_g", "")
            name = {"sodium": "钠", "sugar": "糖", "carbs_g": "碳水化合物",
                    "carbs": "碳水化合物"}.get(field, field or r["rule_name"])
            op = {">": ">", ">=": "≥", "<": "<"}.get(r["compare_op"], ">")
            threshold = f"{op} {_num(r['threshold_value'], 0)}{r['threshold_unit'] or ''}/100g"
        out.append({
            "id": int(r["id"]), "type": RULE_TYPE_CN.get(rtype, rtype),
            "name": name, "threshold": threshold,
            "version": r["rule_version"] or "v1.0",
            "hint": HINT_CN.get(r["hint_level"], "个人提示"),
            "active": str(r["is_active"]) == "1",
            "desc": r["description"] or "—",
        })
    return out


def build_interpret_runs(limit=50):
    rows = db.query(
        "SELECT id, DATE_FORMAT(run_time,'%Y-%m-%d %H:%i') AS time, "
        "scope_desc AS scope, rule_version AS version, "
        "total_products AS total, hit_count AS hits "
        f"FROM biz_interpret_run WHERE deleted=0 ORDER BY id DESC LIMIT {int(limit)}"
    )
    out = []
    for r in rows:
        scope = r["scope"] or "全量产品"
        out.append({
            "id": int(r["id"]), "time": r["time"] or "—", "scope": scope,
            "version": r["version"] or "—", "total": _num(r["total"], 0),
            "hits": _num(r["hits"], 0),
        })
    return out


INFO_CN = INFO_TYPE_CN


def build_interpret_results(run_id=None, info_type=None, limit=300, offset=0):
    # i.deleted：结果行软删；p.deleted：产品若被软删（如数据治理剔除的空壳/低质产品），
    # 其历史解读结果仍留在库里做证据，但不在任何批次视图中展示。
    where = ["i.deleted=0", "p.deleted=0"]
    if run_id:
        where.append(f"i.run_id={int(run_id)}")
    if info_type:
        where.append("i.info_type=" + db.sql_str(info_type))
    lim = f" LIMIT {int(limit)} OFFSET {int(offset)}" if limit else ""
    rows = db.query(
        "SELECT i.id, p.product_name AS product, i.info_type, "
        "rr.rule_name, a.additive_name AS additive_name, i.evidence_text AS evidence, "
        "i.rule_version, i.conclusion_state "
        "FROM biz_interpret_result i "
        "LEFT JOIN biz_product p ON p.id=i.product_id "
        "LEFT JOIN biz_user_rule rr ON rr.id=i.rule_id "
        "LEFT JOIN biz_additive a ON a.id=i.additive_id "
        f"WHERE {' AND '.join(where)} ORDER BY i.id{lim}"
    )
    out = []
    for r in rows:
        rule = (r["rule_name"] or r["additive_name"] or "—")
        if r["rule_version"]:
            rule = f"{rule}（{r['rule_version']}）"
        detail = "生成于解读批次，含 rule_id + rule_version 版本追溯"
        note = {
            "FACT": "这是标签原文的客观呈现",
            "KNOWLEDGE": "这是添加剂功能的科普说明",
            "PERSONAL_TIP": "这是按用户设定给出的个人提示，非合规判定",
        }.get(r["info_type"], "仅作客观呈现，不构成合规判定")
        out.append({
            "id": int(r["id"]), "product": r["product"] or "—",
            "infoType": INFO_TYPE_CN.get(r["info_type"], r["info_type"]),
            "rule": rule, "evidence": r["evidence"] or "",
            "detail": detail, "note": note,
        })
    return out


def build_stats_charts():
    """直接读阶段七导出的 charts.json（键名已对齐前端 statsCharts）。"""
    path = os.path.join(ROOT, "output", "analysis", "charts.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_users():
    rows = db.query(
        "SELECT id, username AS name, role_code, status FROM sys_user WHERE deleted=0 ORDER BY id"
    )
    return [{
        "id": int(r["id"]), "name": r["name"],
        "role": ROLE_CN.get(r["role_code"], r["role_code"]),
        "status": "正常" if str(r["status"]) == "1" else "禁用",
    } for r in rows]


def build_logs(limit=200):
    rows = db.query(
        "SELECT DATE_FORMAT(l.create_time,'%Y-%m-%d %H:%i') AS time, "
        "u.username AS user, l.action, l.target_table AS target "
        "FROM sys_operation_log l LEFT JOIN sys_user u ON u.id=l.user_id "
        f"WHERE l.deleted=0 ORDER BY l.id DESC LIMIT {int(limit)}"
    )
    return [{
        "time": r["time"] or "—", "user": r["user"] or "系统",
        "action": r["action"], "target": r["target"] or "—",
    } for r in rows]


def build_schedules():
    """需求 FR-8.3：采集/解读/备份的计划配置。数据库无独立表，用后端配置文件。"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schedules.json")
    default = [
        {"type": "增量采集", "mode": "每日 02:00 · 限速 4 秒/请求", "next": "见后端配置"},
        {"type": "全量解读", "mode": "每周一 09:00", "next": "见后端配置"},
        {"type": "数据备份", "mode": "每日 03:30", "next": "见后端配置"},
    ]
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default
