#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
第二轮补录回写（从「信息补录成果表_补全后.xlsx」读取改动）：
 - product_id 列被改成「不要了」→ 软删除该产品（按条码反查 pid）
 - 数据列新填/修改：产品名称、配料表、致敏原、钠、糖、碳水、能量
 - 只写有差异的单元格；事务 + 操作日志；原始数据层不动
 - 糖列用户填的就是"糖(碳水)"口径，直接写 sugar_g
"""
import openpyxl
import subprocess
import re

MYSQL = r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe"
DB = "snack_ingredient_screening"
XLSX = r"D:\qq\高级数据库开发\零食\零食\frontend\database\信息补录成果表_补全后.xlsx"


def mysql_exec(sql):
    p = subprocess.run([MYSQL, "-uroot", "-P3307", "--default-character-set=utf8mb4", "-D", DB],
                       input=sql, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError("SQL 失败: " + p.stderr.strip())
    return p.stdout


def sql_str(v):
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def norm_num(v):
    s = str(v if v is not None else "").strip()
    if s in ("None", "", "—"):
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return float(m.group()) if m else None


def norm_txt(v):
    s = str(v if v is not None else "").strip()
    return "" if s in ("None", "—") else s


def main():
    # 读库：pid -> {barcode, 各字段现状}
    q = ("SELECT p.id,p.barcode,p.product_name,IFNULL(l.ingredient_text,''),"
         "IFNULL(l.allergen_labeled,0),IFNULL(l.allergen_text,''),"
         "IFNULL(CAST(n.sodium_mg AS CHAR),''),IFNULL(CAST(n.sugar_g AS CHAR),''),"
         "IFNULL(CAST(n.carbs_g AS CHAR),''),IFNULL(CAST(n.energy_kj AS CHAR),''),IFNULL(l.id,0) "
         "FROM biz_product p LEFT JOIN biz_label l ON l.product_id=p.id AND l.is_adopted=1 AND l.deleted=0 "
         "LEFT JOIN biz_label_nutrition n ON n.label_id=l.id AND n.deleted=0 WHERE p.deleted=0;")
    db = {}
    by_barcode = {}
    for ln in mysql_exec(q).strip().splitlines()[1:]:
        x = ln.split("\t")
        if len(x) < 11:
            continue
        pid = int(x[0])
        db[pid] = dict(barcode=x[1], name=x[2], ing=x[3], alle_label=int(x[4]),
                       alle_text=x[5], sodium=x[6], sugar=x[7], carbs=x[8], energy=x[9], lid=int(x[10]))
        by_barcode[x[1]] = pid

    wb = openpyxl.load_workbook(XLSX, data_only=True)
    ws = wb["补全成果"]
    hdr = [ws.cell(2, c).value for c in range(1, ws.max_column + 1)]
    ci = {h: i + 1 for i, h in enumerate(hdr)}

    lines = ["-- 第二轮补录回写 2026-12-17", "START TRANSACTION;", ""]
    log = []
    deletes, updates = [], []

    for r in range(3, ws.max_row + 1):
        pid_cell = ws.cell(r, ci["product_id"]).value
        barcode = norm_txt(ws.cell(r, ci["条码"]).value)
        name = norm_txt(ws.cell(r, ci["产品名称"]).value)
        # 删除标记
        if "不要" in str(pid_cell or ""):
            pid = by_barcode.get(barcode)
            if pid:
                lines.append("UPDATE biz_product SET deleted=1,update_time=NOW() WHERE id=%d;" % pid)
                log.append((pid, "DELETE_MARKED", "表格标记不要了，条码%s" % barcode))
                deletes.append((pid, name))
            continue
        try:
            pid = int(pid_cell)
        except (ValueError, TypeError):
            continue
        d = db.get(pid)
        if not d:
            continue
        # 逐字段比较
        set_lbl, set_nut, set_prod = [], [], []
        # 产品名
        if name and name != d["name"]:
            set_prod.append("product_name=%s" % sql_str(name[:200]))
        # 配料
        ing = norm_txt(ws.cell(r, ci["配料表"]).value)
        d_ing = norm_txt(d["ing"])
        if ing and ing != d_ing and not d_ing.startswith(ing[:60]):
            set_lbl.append("ingredient_text=%s" % sql_str(ing[:4000]))
        # 致敏原
        alle = norm_txt(ws.cell(r, ci["致敏原"]).value)
        if alle and alle != norm_txt(d["alle_text"]):
            set_lbl.append("allergen_text=%s" % sql_str(alle[:1000]))
            set_lbl.append("allergen_labeled=1")
        # 营养
        for h, col, old in [("钠mg/100g", "sodium_mg", d["sodium"]),
                            ("糖(碳水)g/100g", "sugar_g", d["sugar"]),
                            ("碳水g/100g", "carbs_g", d["carbs"]),
                            ("能量kJ", "energy_kj", d["energy"])]:
            nv = norm_num(ws.cell(r, ci[h]).value)
            ov = norm_num(old)
            if nv is not None and (ov is None or abs(nv - ov) > 0.001):
                set_nut.append("%s=%s" % (col, nv))
        if set_prod:
            lines.append("UPDATE biz_product SET %s,update_time=NOW() WHERE id=%d;" % (",".join(set_prod), pid))
            log.append((pid, "NAME_UPDATE", ";".join(set_prod)[:80]))
            updates.append((pid, name, "产品名"))
        if set_lbl:
            lines.append("UPDATE biz_label SET %s,update_time=NOW() WHERE id=%d;" % (",".join(set_lbl), d["lid"]))
            log.append((pid, "LABEL_UPDATE", ";".join(set_lbl)[:80]))
            updates.append((pid, name, "标签"))
        if set_nut:
            lines.append("UPDATE biz_label_nutrition SET %s,update_time=NOW() WHERE label_id=%d;" % (",".join(set_nut), d["lid"]))
            log.append((pid, "NUTRITION_UPDATE", ";".join(set_nut)[:80]))
            updates.append((pid, name, "营养"))

    # 操作日志
    for pid, action, detail in log:
        lines.append(
            "INSERT INTO sys_operation_log (user_id,action,target_table,target_id,detail,create_time) "
            "VALUES (1,%s,'biz_product',%d,%s,NOW());" % (sql_str(action), pid, sql_str(detail)))
    lines += ["", "COMMIT;"]
    SQL = "\n".join(lines)
    with open(r"D:\qq\高级数据库开发\零食\零食\frontend\database\fill2_generated.sql", "w", encoding="utf-8") as f:
        f.write(SQL)

    print("删除标记:", len(deletes))
    for pid, name in deletes:
        print("  ", pid, name)
    print("更新产品数:", len(set(p for p, _, _ in updates)), "| 更新语句块:", len(updates))
    print("SQL 语句行数:", len(lines))

    mysql_exec(SQL)
    print("=== 第二轮回写完成 ===")


if __name__ == "__main__":
    main()
