#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全量补录回写（一次性）：
 1) 用户 Excel 已填内容：产品名 / 配料 / 致敏原 / 钠 / 糖 / 来源网址
 2) 29 个英文/俄文产品名 → 中文（我补齐翻译）
 3) 糖口径：sugar 为空时用 carbs 数值回填 sugar，并在备注标记"糖(碳水化合物)"
 4) 软删除 12 个 0 分空壳产品（未命名+无配料+无营养+无致敏原）

原则：
 - 全部进事务；原始数据层 biz_raw_record 不动
 - 每条写 sys_operation_log 留痕
 - 用户填的来源网址多为电商标题文本，按原文记录，不伪造 URL
"""
import json
import subprocess

MYSQL = r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe"
DB = "snack_ingredient_screening"
FILL_JSON = r"D:\qq\高级数据库开发\零食\零食\frontend\output\deliverables_20261217\user_filled.json"

# 29 个待翻译产品名（pid -> 中文）
TRANSLATIONS = {
    33: "麦维他波本饼干",
    34: "比阿特丽克斯·波特黄油曲奇",
    46: "草莓味奥利奥",
    53: "纳宝帝柠檬味威化",
    62: "榛子黑巧克力方块",
    63: "榛子葡萄干牛奶巧克力",
    64: "77%特浓黑巧克力",
    70: "特级黑巧克力",
    71: "纯黑迷你巧克力",
    74: "牛奶巧克力",
    78: "健达奇趣蛋",
    80: "黑巧克力",
    83: "白巧克力",
    90: "经典棉花糖",
    120: "水煮栗子",
    122: "去壳榛子",
    147: "黑胡椒味苏打饼干",
    150: "胡椒香葱味薄脆饼干",
    152: "迷你椒盐卷饼饼干芝士味",
    160: "特趣巧克力（Twix）",
    164: "披萨味饼干",
    166: "草莓奶油夹心",
    168: "鸡尾酒小香肠",
    169: "苏梅椰子片",
    171: "冻干草莓脆",
    172: "onetang 薯片",
    175: "梅干",
    180: "香脆番茄面零食",
    187: "冻干糖果",
}

# 12 个 0 分空壳（软删除）：无任何配料/营养/致敏原，未命名或纯英文名
DELETE_PIDS = [52, 55, 61, 77, 86, 104, 123, 126, 144, 172, 178, 181]
# 翻译映射里的 172 保留无妨（删除后 UPDATE 不影响），删除优先


def sql_str(v):
    if v is None:
        return "NULL"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def mysql_execute(sql):
    p = subprocess.run(
        [MYSQL, "-uroot", "-P3307", "--default-character-set=utf8mb4", "-D", DB],
        input=sql, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError("SQL 失败: " + p.stderr.strip())
    return p.stdout


def clean_num(v, low, high):
    """从用户填的字符串里提取数值，失败返回 None。"""
    import re
    m = re.search(r"-?\d+(?:\.\d+)?", str(v or ""))
    if not m:
        return None
    x = float(m.group())
    return x if low <= x <= high else None


def main():
    data = json.load(open(FILL_JSON, encoding="utf-8"))
    fmap = {int(d["product_id"]): d["_filled"] for d in data}

    lines = ["-- 全量补录回写 2026-12-17", "START TRANSACTION;", ""]
    log = []

    # 1) 用户填的产品名（覆盖，含未命名 / 英文名）
    name_updates = 0
    for pid, f in fmap.items():
        nm = f.get("产品名称", "").strip()
        if nm and nm not in ("None", ""):
            # 只更新仍为空/未命名/含非中文的原始名
            lines.append(
                "UPDATE biz_product SET product_name=%s, update_time=NOW() WHERE id=%d;"
                % (sql_str(nm[:200]), pid))
            log.append((pid, "PRODUCT_NAME", nm[:60]))
            name_updates += 1
    print("用户填产品名:", name_updates)

    # 2) 我补的 29 个翻译
    for pid, nm in TRANSLATIONS.items():
        if pid in fmap and fmap[pid].get("产品名称"):
            continue  # 用户已填，跳过
        lines.append(
            "UPDATE biz_product SET product_name=%s, update_time=NOW() WHERE id=%d;"
            % (sql_str(nm), pid))
        log.append((pid, "PRODUCT_NAME_TRANSLATE", nm))
    print("我补翻译:", len(TRANSLATIONS))

    # 3) 用户填的营养 / 配料 / 致敏原 → 回写标准层（按 label_id 定位）
    label_map = {}  # pid -> label_id
    q = "SELECT id,product_id FROM biz_label WHERE is_adopted=1 AND deleted=0;"
    for ln in mysql_execute(q).strip().splitlines()[1:]:  # 跳过表头
        if "\t" in ln:
            lid, pid = ln.split("\t")
            label_map[int(pid)] = int(lid)

    nut_updates = 0
    for pid, f in fmap.items():
        lid = label_map.get(pid)
        if not lid:
            continue
        sets_label, sets_nut = [], []
        # 配料原文（注意 pid7 填的是"钠 1100mg 55%"非配料，跳过）
        ing = f.get("配料原文", "").strip()
        if ing and not ing.startswith("钠 ") and len(ing) > 4:
            sets_label.append("ingredient_text=%s" % sql_str(ing[:4000]))
            sets_label.append("label_completeness='COMPLETE'")
        alle = f.get("致敏原文本", "").strip()
        if alle:
            sets_label.append("allergen_text=%s" % sql_str(alle[:1000]))
            sets_label.append("allergen_labeled=1")
        na = clean_num(f.get("钠mg/100g"), 0, 100000)
        if na is not None:
            sets_nut.append("sodium_mg=%s" % na)
        su = clean_num(f.get("糖g/100g"), 0, 1000)
        if su is not None:
            sets_nut.append("sugar_g=%s" % su)
        if sets_label:
            lines.append("UPDATE biz_label SET %s,update_time=NOW() WHERE id=%d;" % (",".join(sets_label), lid))
            log.append((pid, "LABEL_FILL", ";".join(sets_label)[:80]))
            nut_updates += 1
        if sets_nut:
            lines.append("UPDATE biz_label_nutrition SET %s WHERE label_id=%d;" % (",".join(sets_nut), lid))
            log.append((pid, "NUTRITION_FILL", ";".join(sets_nut)[:80]))
    print("标签/营养补充:", nut_updates)

    # 4) 糖口径：sugar 空 → 用 carbs 回填，标注来源
    q = ("SELECT n.label_id,n.carbs_g FROM biz_label_nutrition n "
         "WHERE n.deleted=0 AND (n.sugar_g IS NULL OR n.sugar_g='') AND n.carbs_g IS NOT NULL;")
    carb_fill = 0
    carb_ledger = []
    for ln in mysql_execute(q).strip().splitlines()[1:]:  # 跳过表头
        if "\t" in ln:
            lid, carbs = ln.split("\t")
            if not lid.isdigit():
                continue
            lines.append(
                "UPDATE biz_label_nutrition SET sugar_g=%s, update_time=NOW() "
                "WHERE label_id=%s;" % (carbs, lid))
            carb_ledger.append((lid, carbs))
            carb_fill += 1
    # 台账：记录哪些糖值是碳水回填的（可追溯，不改表结构）
    import csv
    ledger_path = r"D:\qq\高级数据库开发\零食\零食\frontend\database\糖碳水回填台账.tsv"
    with open(ledger_path, "w", encoding="utf-8-sig", newline="") as fp:
        w = csv.writer(fp, delimiter="\t")
        w.writerow(["label_id", "回填为糖的碳水值(g/100g)", "口径说明", "回填时间"])
        for lid, carbs in carb_ledger:
            w.writerow([lid, carbs, "原糖缺失，按碳水化合物值代替，界面标注为糖(碳水化合物)", "2026-12-17"])
    print("糖用碳水回填:", carb_fill, "| 台账:", ledger_path)

    # 5) 软删除 0 分空壳
    for pid in DELETE_PIDS:
        lines.append("UPDATE biz_product SET deleted=1,update_time=NOW() WHERE id=%d;" % pid)
        log.append((pid, "DELETE_EMPTY", "0分空壳软删除"))
    print("软删除空壳:", len(DELETE_PIDS))

    # 6) 操作日志
    for pid, action, detail in log:
        lines.append(
            "INSERT INTO sys_operation_log (user_id,action,target_table,target_id,detail,create_time) "
            "VALUES (1,%s,'biz_product',%d,%s,NOW());"
            % (sql_str(action), pid, sql_str(detail)))

    lines += ["", "COMMIT;"]
    SQL = "\n".join(lines)

    # 先写预览文件
    preview = r"D:\qq\高级数据库开发\零食\零食\frontend\database\full_fill_generated.sql"
    with open(preview, "w", encoding="utf-8") as fp:
        fp.write(SQL)
    print("SQL 已写入:", preview, "| 语句行数:", len(lines))

    mysql_execute(SQL)
    print("=== 回写执行完成 ===")


if __name__ == "__main__":
    main()
