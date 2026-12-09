#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段三：数据清洗与整合（离线 ETL，Python 标准库实现）

数据流：
    biz_raw_record（原始层）
      -> clean_text / normalize_nutrition（字段规范化）
      -> 条码归并 + 名称相似度匹配（去重）
      -> 多来源原文分别留存 biz_label / biz_label_nutrition
      -> 质量标记（缺失不删除，供阶段六"信息不足"判定）
      -> 事务写入 biz_product / biz_label / biz_label_nutrition / biz_product_source

幂等设计：
    只处理"尚未被 biz_product_source 关联"的 raw 记录（NOT EXISTS 子查询）。
    重跑时已处理记录自动跳过，不会重复建产品/标签。
    biz_product.barcode、biz_product_source(product_id,raw_id)、
    biz_label_nutrition.label_id 的唯一键构成第二道防线。

用法：
    python crawler/clean_to_std.py --sql-only   # 只生成 SQL，不执行
    python crawler/clean_to_std.py              # 生成并执行入库

说明：抽检公告（source_id=2）不是完整产品标签（无配料/营养），不产品化；
      它留在 biz_inspection_record，供阶段六规则验证使用。

依赖：无第三方包。调用同机 mysql.exe 读写数据库。
"""

import argparse
import datetime as dt
import json
import math
import os
import re
import subprocess
import sys
from difflib import SequenceMatcher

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
SQL_FILE = os.path.join(ROOT, "database", "clean_generated.sql")

# 数据源 ID（与 biz_data_source 一致）
SRC_OFF, SRC_SAMR, SRC_EC = 1, 2, 3

# 名称相似度阈值（PDF 4.4：无条码时 brand+name 相似度 >= 0.85 才归并）
NAME_SIM_THRESHOLD = 0.85

# categories_tags -> 已有 biz_category.id（只映射到已存在的品类，不臆造新品类）
CATEGORY_RULES = [
    (("chips-and-fries", "crisps", "potato", "salty-snacks"), 2),   # 膨化食品
    (("biscuits-and-cakes", "biscuits-and-crackers", "biscuits", "cocoa-and-its-products", "cakes"), 3),  # 饼干糕点
    (("chocolates", "candies", "confectioneries", "sweet-snacks"), 4),  # 糖果巧克力
    (("nuts-and-their-products", "nuts", "seeds-and-their-products"), 5),  # 坚果炒货
    (("jerky", "meat", "sausages", "processed-meat"), 6),  # 肉类及调味面制品
    (("snacks", "appetizers"), 1),  # 休闲零食（兜底）
]

# allergens_tags -> 中文展示名
ALLERGEN_ZH = {
    "en:gluten": "麸质谷物", "en:milk": "牛奶", "en:eggs": "鸡蛋",
    "en:peanuts": "花生", "en:nuts": "坚果", "en:soybeans": "大豆",
    "en:sesame-seeds": "芝麻", "en:crustaceans": "甲壳类", "en:fish": "鱼类",
    "en:celery": "芹菜", "en:mustard": "芥末", "en:sulphites": "亚硫酸盐",
    "en:lupin": "羽扇豆", "en:molluscs": "软体动物",
}

HTML_TAG = re.compile(r"<[^>]+>")


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------
def mysql_query(sql, batched=True):
    """执行只读查询，返回文本输出。"""
    cmd = [MYSQL, "-h", DB_HOST, "-P", str(DB_PORT), "-u", DB_USER,
           "--default-character-set=utf8mb4", "-D", DB, "-e", sql]
    if batched:
        cmd.insert(5, "--batch")
        cmd.insert(6, "--raw")
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=mysql_env())
    if p.returncode != 0:
        raise RuntimeError("MySQL 查询失败: %s\nSQL: %s" % (p.stderr.strip(), sql[:200]))
    return p.stdout


def mysql_execute(sql):
    """执行 SQL 脚本。"""
    p = subprocess.run(
        [MYSQL, "-h", DB_HOST, "-P", str(DB_PORT), "-u", DB_USER,
         "--default-character-set=utf8mb4", "-D", DB],
        input=sql, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=mysql_env())
    if p.returncode != 0:
        raise RuntimeError("SQL 执行失败: %s" % p.stderr.strip())
    return p.stdout


def parse_rows(text, ncols):
    """解析 mysql --batch 的 TSV 输出（表头在第一行）。"""
    rows = []
    for line in text.strip().split("\n")[1:]:
        if not line:
            continue
        parts = line.split("\t", ncols - 1)
        rows.append(["" if v == "NULL" else v for v in parts])
    return rows


def sql_str(v):
    if v is None:
        return "NULL"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def sql_num(v, digits=3):
    if v is None:
        return "NULL"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "NULL"
    if not math.isfinite(f) or f < 0:   # CHECK 约束禁止负值，异常值按未标注处理
        return "NULL"
    return str(round(f, digits))


def clean_text(s):
    """PDF 4.3：去 HTML 标签、全角括号统一为半角、去首尾空白。"""
    if not s:
        return None
    s = HTML_TAG.sub("", str(s))
    s = s.replace("（", "(").replace("）", ")")
    s = re.sub(r"[\r\n\t]+", " ", s)
    s = re.sub(r" {2,}", " ", s).strip()
    return s or None


def clip(s, n):
    return s[:n] if s and len(s) > n else s


def parse_ts(v):
    """OFF 的 last_modified_t 是 Unix 秒。"""
    try:
        return dt.datetime.fromtimestamp(int(v)).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def map_category(tags):
    """按 categories_tags 关键词映射到已有品类；匹配不到返回 None。"""
    if not tags:
        return None
    tags = " ".join(tags).lower()
    for keywords, cid in CATEGORY_RULES:
        if any(k in tags for k in keywords):
            return cid
    return None


def map_allergens(tags):
    """过敏原标签转中文；返回 (展示文本, 是否明确标注)。"""
    if not tags:
        return None, 0
    names = [ALLERGEN_ZH.get(t, t.replace("en:", "").replace("-", " ")) for t in tags]
    return "、".join(dict.fromkeys(names)), 1


def normalize_nutrition(nutriments, nutrition_data_per, serving_size):
    """统一换算到每 100g/100mL；钠 g -> mg；缺失一律 NULL（不填 0）。"""
    if not isinstance(nutriments, dict):
        nutriments = {}
    per = str(nutrition_data_per or "").lower()
    basis = "per_100ml" if "ml" in per else "per_100g"

    def g(key):
        v = nutriments.get(key)
        return v if isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 else None

    energy_kj = g("energy-kj_100g")
    if energy_kj is None:
        energy_kj = g("energy_100g")   # OFF 的 energy_unit 多为 kJ
    sodium_g = g("sodium_100g")
    sodium_mg = sodium_g * 1000 if sodium_g is not None else None

    vals = {
        "basis_type": basis,
        "serving_size": clip(clean_text(serving_size), 50),
        "energy_kj": energy_kj,
        "energy_kcal": g("energy-kcal_100g"),
        "protein_g": g("proteins_100g"),
        "fat_g": g("fat_100g"),
        "saturated_fat_g": g("saturated-fat_100g"),
        "trans_fat_g": g("trans-fat_100g"),
        "carbs_g": g("carbohydrates_100g"),
        "sugar_g": g("sugars_100g"),
        "dietary_fiber_g": g("fiber_100g"),
        "sodium_mg": sodium_mg,
    }
    # 核心五项：能量(任一)、蛋白、脂肪、碳水、钠
    core = (vals["energy_kj"] is not None or vals["energy_kcal"] is not None,
            vals["protein_g"], vals["fat_g"], vals["carbs_g"], vals["sodium_mg"])
    vals["nutrition_complete"] = 1 if all(v is not None for v in core) else 0
    return vals


def label_completeness(ingredient_text, nutrition):
    """FR-2.5：配料为空、营养缺失都保留记录并打标记，供阶段六'信息不足'判定。"""
    if not ingredient_text:
        return "MISSING_INGREDIENT"
    if not nutrition["nutrition_complete"]:
        return "MISSING_NUTRITION"
    if any(nutrition[k] is None for k in ("sugar_g", "dietary_fiber_g", "saturated_fat_g")):
        return "PARTIAL"
    return "COMPLETE"


# ---------------------------------------------------------------------------
# 读取数据库现状
# ---------------------------------------------------------------------------
def load_state():
    raw_sql = """
        SELECT r.id, r.source_id, IFNULL(r.source_record_key,''), r.source_url,
               DATE_FORMAT(r.fetched_at,'%Y-%m-%d %H:%i:%s'),
               CAST(r.raw_content AS CHAR)
        FROM biz_raw_record r
        WHERE r.deleted=0 AND r.crawl_status='SUCCESS' AND r.raw_content IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM biz_product_source ps WHERE ps.raw_id=r.id)
        ORDER BY r.id
    """
    raws = parse_rows(mysql_query(raw_sql), 6)

    products = {}
    for r in parse_rows(mysql_query(
            "SELECT id,IFNULL(barcode,''),product_name,IFNULL(brand_id,0),"
            "IFNULL(category_id,0) FROM biz_product WHERE deleted=0"), 5):
        products[int(r[0])] = {
            "barcode": r[1], "name": r[2], "brand": int(r[3]), "category": int(r[4])
        }

    brands = {r[1]: int(r[0]) for r in parse_rows(
        mysql_query("SELECT id,brand_name FROM biz_brand WHERE deleted=0"), 2)}
    categories = {r[1]: int(r[0]) for r in parse_rows(
        mysql_query("SELECT id,category_name FROM biz_category WHERE deleted=0"), 2)}

    labels = {}
    for r in parse_rows(mysql_query(
            "SELECT id,product_id,source_id,IFNULL(raw_id,0),"
            "IF(ingredient_text IS NULL OR ingredient_text='',0,1),IFNULL(is_adopted,0) "
            "FROM biz_label WHERE deleted=0"), 6):
        labels[int(r[0])] = {
            "product": int(r[1]), "source": int(r[2]), "raw": int(r[3]),
            "has_ing": int(r[4]), "adopted": int(r[5]), "nutri_complete": 0
        }
    for r in parse_rows(mysql_query(
            "SELECT label_id,IFNULL(nutrition_complete,0) FROM biz_label_nutrition WHERE deleted=0"), 2):
        if int(r[0]) in labels:
            labels[int(r[0])]["nutri_complete"] = int(r[1])

    return raws, products, brands, categories, labels


# ---------------------------------------------------------------------------
# 清洗主逻辑
# ---------------------------------------------------------------------------
def extract_fields(raw_id, source_id, raw_key, source_url, fetched_at, content):
    """把一条原始记录规范化为统一中间结构；返回 None 表示跳过。"""
    try:
        d = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return None

    if source_id == SRC_OFF:
        code = str(d.get("code") or "").strip()
        if not code:
            return None
        name = clean_text(d.get("product_name_zh")) or clean_text(d.get("product_name")) \
            or ("未命名产品-" + code)
        brand_raw = clean_text((d.get("brands") or "").split(",")[0])
        ingredient = clean_text(d.get("ingredients_text_zh")) or clean_text(d.get("ingredients_text"))
        allergen_text, allergen_labeled = map_allergens(d.get("allergens_tags") or [])
        nutrition = normalize_nutrition(d.get("nutriments"), d.get("nutrition_data_per"),
                                        d.get("serving_size"))
        barcode_ok = code.isdigit() and len(code) in (8, 13)
        return {
            "raw_id": raw_id, "source_id": source_id, "source_key": code,
            "barcode": code if barcode_ok else None, "barcode_raw": code,
            "barcode_ok": barcode_ok,
            "name": clip(name, 200), "brand_raw": clip(brand_raw, 100) if brand_raw else None,
            "category_id": map_category(d.get("categories_tags") or []),
            "net_content": clip(clean_text(d.get("quantity") or d.get("product_quantity")), 50),
            "ingredient": clip(ingredient, 4000) if ingredient else None,
            "has_zh_ingredient": bool(clean_text(d.get("ingredients_text_zh"))),
            "allergen_text": clip(allergen_text, 500) if allergen_text else None,
            "allergen_labeled": allergen_labeled,
            "source_updated_at": parse_ts(d.get("last_modified_t")),
            "captured_at": fetched_at or dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "nutrition": nutrition,
            "match_method": "BARCODE_EXACT" if barcode_ok else "NAME_SIMILARITY",
            "match_confidence": 1.0 if barcode_ok else None,
        }

    if source_id == SRC_EC:
        # 电商页的 URL ID 不是 GTIN，不能当条码；无配料时保留为 MISSING_INGREDIENT
        name = clean_text(d.get("product_name")) or clean_text(d.get("page_title")) \
            or ("电商产品-" + str(raw_id))
        brand_raw = clean_text(d.get("brand"))
        if not brand_raw:
            m = re.match(r"^([^（(]+)", name)
            brand_raw = clip(clean_text(m.group(1)) if m else None, 100)
        ingredient = clean_text(d.get("ingredients_text"))
        return {
            "raw_id": raw_id, "source_id": source_id, "source_key": raw_key or source_url,
            "barcode": None, "barcode_raw": None, "barcode_ok": False,
            "name": clip(name, 200), "brand_raw": clip(brand_raw, 100) if brand_raw else None,
            "category_id": None, "net_content": None,
            "ingredient": clip(ingredient, 4000) if ingredient else None,
            "has_zh_ingredient": bool(ingredient),
            "allergen_text": None, "allergen_labeled": 0,
            "source_updated_at": parse_ts(d.get("fetched_at")) if str(d.get("fetched_at", "")).isdigit() else None,
            "captured_at": fetched_at or dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "nutrition": normalize_nutrition(None, None, None),
            "match_method": "NAME_SIMILARITY", "match_confidence": None,
        }

    # 抽检公告不是完整产品标签（无配料/营养），默认不产品化；
    # 它的数据在 biz_inspection_record，供阶段六规则验证使用。
    return None


def find_or_create_product(rec, products, brands, new_brands):
    """返回 (product_id, match_method, match_confidence, is_new_product, brand_id)。"""
    brand_id = None
    if rec["brand_raw"]:
        brand_id = brands.get(rec["brand_raw"])
        if brand_id is None and rec["brand_raw"] in new_brands:
            brand_id = new_brands[rec["brand_raw"]][0]

    # 1) 条码精确归并：有条码就只认条码，不同条码一律新建（PDF 4.4）
    if rec["barcode"]:
        for pid, p in products.items():
            if p["barcode"] and p["barcode"] == rec["barcode"]:
                return pid, "BARCODE_EXACT", 1.0, False, p["brand"] or brand_id
        return None, "BARCODE_EXACT", 1.0, True, brand_id

    # 2) 无条码：同品牌 + 名称相似度（PDF 4.4），阈值 0.85
    if rec["name"]:
        best_pid, best_score = None, 0.0
        for pid, p in products.items():
            if brand_id and p["brand"] and p["brand"] != brand_id:
                continue
            score = SequenceMatcher(None, rec["name"], p["name"]).ratio()
            if score > best_score:
                best_pid, best_score = pid, score
        if best_score >= NAME_SIM_THRESHOLD:
            return best_pid, "NAME_SIMILARITY", round(best_score, 4), False, brand_id
        if best_pid and best_score > 0:
            # 低相似度结果记录到置信度字段供人工复核（仍建新产品）
            rec["low_match_hint"] = "%s:%.4f" % (best_pid, best_score)

    return None, rec["match_method"], rec["match_confidence"], True, brand_id


def label_score(l):
    """采用版本评分：配料 > 中文配料 > 营养完整 > 来源优先级。"""
    return (l["has_ing"], l.get("has_zh", 0), l["nutri_complete"],
            -l["source"], -l["raw"])


# ---------------------------------------------------------------------------
# SQL 生成
# ---------------------------------------------------------------------------
def build_sql(records, products, brands, categories, labels, new_brands):
    lines = ["-- 阶段三清洗产出，由 crawler/clean_to_db.py (clean_to_std.py) 自动生成",
             "START TRANSACTION;", ""]
    stats = {"product_new": 0, "product_matched": 0, "label": 0, "nutrition": 0,
             "source": 0, "brand_new": 0, "no_ingredient": 0, "skip_samr": 0,
             "abnormal_barcode": 0, "low_match": 0}

    for name, (tmp_id, var) in new_brands.items():
        lines.append("INSERT INTO biz_brand (brand_name) VALUES (%s);" % sql_str(name))
        lines.append("SET @%s = LAST_INSERT_ID();" % var)
        stats["brand_new"] += 1
    if new_brands:
        lines.append("")

    p_var, l_var = {}, {}
    adopted_candidates = {}   # product_id -> [(score, label_ref, label_raw)]

    for rec in records:
        if rec["source_id"] == SRC_SAMR:
            stats["skip_samr"] += 1
            continue

        pid, method, conf, is_new, brand_id = find_or_create_product(rec, products, brands, new_brands)
        if "low_match_hint" in rec:
            stats["low_match"] += 1

        if is_new:
            pkey = "p%d" % rec["raw_id"]
            p_ref = "@" + pkey
            p_var[rec["raw_id"]] = p_ref
            cat_id = rec["category_id"] or "NULL"
            b_ref = str(brand_id) if brand_id else "NULL"
            lines.append(
                "INSERT INTO biz_product (barcode,product_name,brand_id,category_id,net_content) "
                "VALUES (%s,%s,%s,%s,%s);" % (
                    sql_str(rec["barcode"]), sql_str(rec["name"]), b_ref,
                    str(cat_id), sql_str(rec["net_content"])))
            lines.append("SET %s = LAST_INSERT_ID();" % p_ref)
            stats["product_new"] += 1
            # 新建产品也登记进 products，后续同条码/相似名称可归并到它
            products[p_ref] = {"barcode": rec["barcode"] or "", "name": rec["name"],
                               "brand": brand_id, "category": cat_id}
        else:
            stats["product_matched"] += 1
            p_var[rec["raw_id"]] = str(pid) if isinstance(pid, int) else pid

        prod_ref = p_var[rec["raw_id"]]
        completeness = label_completeness(rec["ingredient"], rec["nutrition"])
        if not rec["ingredient"]:
            stats["no_ingredient"] += 1
        if not rec["barcode_ok"] and rec["barcode_raw"]:
            stats["abnormal_barcode"] += 1

        lkey = "l%d" % rec["raw_id"]
        l_var[rec["raw_id"]] = "@" + lkey
        lines.append(
            "INSERT INTO biz_label (product_id,source_id,raw_id,ingredient_text,allergen_text,"
            "allergen_labeled,label_completeness,source_updated_at,is_adopted,captured_at) "
            "VALUES (%s,%d,%d,%s,%s,%d,%s,%s,0,%s);" % (
                prod_ref, rec["source_id"], rec["raw_id"], sql_str(rec["ingredient"]),
                sql_str(rec["allergen_text"]), rec["allergen_labeled"],
                sql_str(completeness), sql_str(rec["source_updated_at"]),
                sql_str(rec["captured_at"])))
        lines.append("SET @%s = LAST_INSERT_ID();" % lkey)
        stats["label"] += 1

        n = rec["nutrition"]
        lines.append(
            "INSERT INTO biz_label_nutrition (label_id,product_id,basis_type,serving_size,"
            "energy_kj,energy_kcal,protein_g,fat_g,saturated_fat_g,trans_fat_g,carbs_g,"
            "sugar_g,dietary_fiber_g,sodium_mg,nutrition_complete) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%d);" % (
                "@" + lkey, prod_ref, sql_str(n["basis_type"]), sql_str(n["serving_size"]),
                sql_num(n["energy_kj"], 2), sql_num(n["energy_kcal"], 2),
                sql_num(n["protein_g"]), sql_num(n["fat_g"]), sql_num(n["saturated_fat_g"]),
                sql_num(n["trans_fat_g"]), sql_num(n["carbs_g"]), sql_num(n["sugar_g"]),
                sql_num(n["dietary_fiber_g"]), sql_num(n["sodium_mg"]), n["nutrition_complete"]))
        stats["nutrition"] += 1

        conf_sql = sql_num(conf, 4) if conf is not None else "NULL"
        lines.append(
            "INSERT IGNORE INTO biz_product_source (product_id,raw_id,source_id,"
            "source_product_key,match_method,match_confidence,is_primary) "
            "VALUES (%s,%d,%d,%s,%s,%s,1);" % (
                prod_ref, rec["raw_id"], rec["source_id"], sql_str(clip(rec["source_key"], 150)),
                sql_str(method), conf_sql))
        stats["source"] += 1

        # 记录采用版本候选（含本次新增标签）
        key = prod_ref.lstrip("@") if isinstance(prod_ref, str) and prod_ref.startswith("@") else "id" + str(prod_ref)
        adopted_candidates.setdefault(key, []).append({
            "score": label_score({"has_ing": 1 if rec["ingredient"] else 0,
                                  "has_zh": 1 if rec["has_zh_ingredient"] else 0,
                                  "nutri_complete": n["nutrition_complete"],
                                  "source": rec["source_id"], "raw": rec["raw_id"]}),
            "ref": "@" + lkey, "raw": rec["raw_id"], "prod_ref": prod_ref
        })
        lines.append("")

    # 采用版本：每个产品保留一条 is_adopted=1，其余为 0（多来源原文仍全部留存）
    for key, cands in adopted_candidates.items():
        prod_ref = cands[0]["prod_ref"]
        best = max(cands, key=lambda c: c["score"])
        lines.append("UPDATE biz_label SET is_adopted=0 WHERE product_id=%s;" % prod_ref)
        lines.append("UPDATE biz_label SET is_adopted=1 WHERE id=%s;" % best["ref"])
    if adopted_candidates:
        lines.append("")

    lines.append("COMMIT;")
    return "\n".join(lines), stats


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="阶段三：原始数据 -> 标准层（幂等增量）")
    ap.add_argument("--sql-only", action="store_true", help="只生成 SQL，不执行")
    ap.add_argument("--mysql", default=None, help="mysql.exe 路径（覆盖 SNACK_MYSQL）")
    ap.add_argument("--host", default=None, help="数据库主机（默认 127.0.0.1）")
    ap.add_argument("--port", default=None, help="数据库端口（默认 3307）")
    ap.add_argument("--user", default=None, help="数据库用户（默认 root）")
    ap.add_argument("--password", default=None, help="数据库密码（默认空）")
    args = ap.parse_args()
    apply_db_args(args)

    raws, products, brands, categories, labels = load_state()
    skipped_samr = sum(1 for r in raws if len(r) >= 2 and r[1] == str(SRC_SAMR))
    print("待清洗原始记录: %d 条（其中抽检公告 %d 条不产品化）" % (len(raws), skipped_samr))
    if not raws:
        print("没有新增记录（幂等：已全部处理过）。")
        return

    # 为新品牌预分配 SQL 变量
    new_brands = {}
    brand_seq = 0
    records = []
    for row in raws:
        if len(row) < 6:
            continue
        rec = extract_fields(int(row[0]), int(row[1]), row[2], row[3], row[4], row[5])
        if rec is None:
            continue
        if rec["brand_raw"] and rec["brand_raw"] not in brands and rec["brand_raw"] not in new_brands:
            brand_seq += 1
            new_brands[rec["brand_raw"]] = (None, "new_brand_%d" % brand_seq)
        records.append(rec)

    # 把变量回填给 find_or_create_product（它在建新产品时引用品牌）
    for name, (_, var) in new_brands.items():
        new_brands[name] = (("@" + var), var)

    sql, stats = build_sql(records, products, brands, categories, labels, new_brands)
    os.makedirs(os.path.dirname(SQL_FILE), exist_ok=True)
    with open(SQL_FILE, "w", encoding="utf-8") as f:
        f.write(sql)

    total_kept = stats["label"]
    rate = 100.0 * (total_kept - stats["no_ingredient"]) / total_kept if total_kept else 0.0
    print("品牌新建: %d | 产品新建: %d | 归并到已有产品: %d" % (
        stats["brand_new"], stats["product_new"], stats["product_matched"]))
    print("标签: %d | 营养: %d | 来源映射: %d" % (
        stats["label"], stats["nutrition"], stats["source"]))
    print("配料非空率: %.1f%% (%d/%d) | 配料缺失标记: %d" % (
        rate, total_kept - stats["no_ingredient"], total_kept, stats["no_ingredient"]))
    print("条码异常保留: %d | 低相似度待复核: %d | 抽检公告跳过: %d" % (
        stats["abnormal_barcode"], stats["low_match"], skipped_samr))
    print("SQL 文件: %s (%d 字节)" % (SQL_FILE, os.path.getsize(SQL_FILE)))

    if args.sql_only:
        print("--sql-only：未执行入库")
        return

    mysql_execute(sql)
    print("清洗结果已事务写入数据库。")


if __name__ == "__main__":
    main()
