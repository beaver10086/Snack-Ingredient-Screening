#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
按「数据异常核对表.xlsx」用户填写内容回写数据库（只改用户填过的字段）。

来源：database/数据异常核对表.xlsx 的黄色列「改为(请填)」「来源网址(请填)」
规则：
 - 从 Excel 读取用户实际填写的行，逐条核对；
 - 用显式解析表把自由文本映射成字段值（避免模糊匹配误伤）；
 - 只 UPDATE 用户填过的字段；写操作日志；不动原始层；来源网址若填了则一并记录。
 - pid87 填「0」= 确认钠保持 0，不做修改。
"""
import subprocess
import openpyxl

MYSQL = r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe"
DB = "snack_ingredient_screening"
XLSX = r"D:\qq\高级数据库开发\零食\零食\frontend\database\数据异常核对表.xlsx"
ROOT = r"D:\qq\高级数据库开发\零食\零食\frontend"

# 把用户填的自由文本解析为 {字段: 值}。字段前缀: P=product, L=label, N=nutrition
# 每条附解析说明，便于核对。
PARSE = {
    17:  ({"N.energy_kj": 1381},   "供能矛盾→改能量为估算自洽值1381kJ"),
    131: ({"N.sodium_mg": 800},    "钠211600→800mg"),
    169: ({"N.energy_kj": 2720},   "能量1→2720kJ（配料外文未提供中文，不改配料）"),
    190: ({"N.energy_kj": 1780},   "供能矛盾→能量377→1780kJ"),
    191: ({"N.sugar_g": 5.3, "N.sodium_mg": 667, "N.carbs_g": 62.7},
          "一填三字段：糖5.3g/钠667mg/碳水62.7g"),
    20:  ({"N.sodium_mg": 325},    "钠0.133→325mg"),
    36:  ({"N.sodium_mg": 350},    "钠0.1→350mg"),
    84:  ({"P.product_name": "巧乐思咖啡豆黑巧克力"}, "产品名去占位→正式品名"),
    105: ({"P.product_name": "良品铺子每日坚果300g"}, "产品名去占位→正式品名"),
    106: ({"N.energy_kj": 2789},   "能量3147→2789kJ"),
    125: ({"P.product_name": "天虹坚果超级工厂原味核桃仁（800g罐装）"},
          "混合描述→取产品名；『配料表只有核桃』为说明，原配料已含核桃仁100%不改；钠为0按纯核桃保留"),
    147: ({"N.sodium_mg": 676},    "钠0.676→676mg"),
    196: ({"P.product_name": "俄式饼干糕点"}, "产品名去占位→正式品名"),
    30:  ({"N.sodium_mg": 173},    "钠0→173mg"),
    65:  ({"N.sodium_mg": 5.2},    "钠0→5.2mg"),
    66:  ({"N.sodium_mg": 5},      "钠0→5mg"),
    68:  ({"N.sodium_mg": 5},      "钠0→5mg"),
    80:  ({"N.sodium_mg": 5},      "钠0→5mg"),
    87:  (None,                    "填0=确认钠保持0，不修改"),
    155: ({"N.sodium_mg": 650},    "钠0→650mg"),
    166: ({"N.sodium_mg": 420},    "钠0→420mg"),
    177: ({"N.sugar_g": 80},       "填『含糖量80g/100g』→糖0.1→80g（不是配料，改营养）"),
}


def sql_str(v):
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def mysql_execute(sql):
    r = subprocess.run([MYSQL, "-uroot", "-P3307", "--default-character-set=utf8mb4",
                        "-D", DB, "-B", "--raw", "-e", sql],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError("SQL执行失败: %s\n%s" % (r.stderr[:500], sql[:500]))
    return r.stdout


def mysql_query(sql):
    return mysql_execute(sql)


def read_user_filled():
    """读 Excel 黄色列，返回 {pid: (改为文本, 网址)}，仅含用户填过的行。"""
    wb = openpyxl.load_workbook(XLSX, data_only=True)
    ws = wb["异常核对表"]
    hdr = [ws.cell(3, c).value for c in range(1, ws.max_column + 1)]
    ci = {h: i + 1 for i, h in enumerate(hdr)}
    out = {}
    for r in range(4, ws.max_row + 1):
        pid = ws.cell(r, ci["产品ID"]).value
        if not str(pid).isdigit():
            continue
        fix = ws.cell(r, ci["改为(请填)"]).value
        url = ws.cell(r, ci["来源网址(请填)"]).value
        fix = "" if fix is None else str(fix).strip()
        url = "" if url is None else str(url).strip()
        if fix in ("", "None") and url in ("", "None"):
            continue
        out[int(pid)] = (fix, url)
    return out


def main():
    filled = read_user_filled()
    print("用户填写行数:", len(filled))

    # 校验：Excel 填过的 pid 与解析表是否一致
    missing = set(filled) - set(PARSE)
    if missing:
        raise RuntimeError("以下 pid 在Excel填了但解析表未定义，拒绝执行: %s" % sorted(missing))

    # 取 label_id / nutrition 是否存在
    meta = {}
    for ln in mysql_query("SELECT p.id,l.id,IF(n.id IS NULL,0,1) FROM biz_product p "
                          "LEFT JOIN biz_label l ON l.product_id=p.id AND l.is_adopted=1 AND l.deleted=0 "
                          "LEFT JOIN biz_label_nutrition n ON n.label_id=l.id AND n.deleted=0 "
                          "WHERE p.deleted=0;").strip().splitlines()[1:]:
        parts = ln.split("\t")
        if len(parts) >= 3 and parts[0].isdigit():
            meta[int(parts[0])] = (parts[1], parts[2])

    lines = ["-- 数据异常核对表回写，由 crawler/apply_anomaly_fix.py 生成",
             "START TRANSACTION;", ""]
    log_rows = []
    changed = 0
    for pid, (fix_text, url) in sorted(filled.items()):
        parsed, note = PARSE[pid]
        if parsed is None:
            print("跳过 pid=%d（%s）" % (pid, note))
            continue
        lid, has_nut = meta.get(pid, ("0", "0"))
        set_p, set_l, set_n = [], [], []
        for fld, val in parsed.items():
            prefix, col = fld.split(".", 1)
            if prefix == "P":
                set_p.append("%s=%s" % (col, sql_str(val)))
            elif prefix == "N":
                set_n.append("%s=%s" % (col, val if isinstance(val, (int, float)) else sql_str(val)))
        if set_p:
            lines.append("UPDATE biz_product SET %s,update_time=NOW() WHERE id=%d;" % (",".join(set_p), pid))
        if set_n:
            if has_nut != "1":
                raise RuntimeError("pid=%d 无营养行，无法更新 %s" % (pid, set_n))
            lines.append("UPDATE biz_label_nutrition SET %s,update_time=NOW() WHERE label_id=%s;" %
                         (",".join(set_n), lid))
        detail = note + ("｜网址:" + url if url else "｜无来源网址")
        log_rows.append((pid, "ANOMALY_FIX", detail))
        changed += 1
        print("pid=%d → %s" % (pid, note))

    # 操作日志
    for pid, action, detail in log_rows:
        lines.append(
            "INSERT INTO sys_operation_log (user_id,action,target_table,target_id,detail,create_time) "
            "VALUES (1,%s,'biz_product',%d,%s,NOW());" % (sql_str(action), pid, sql_str(detail)))
    lines += ["", "COMMIT;"]

    sqlfile = ROOT + r"\database\anomaly_fix_generated.sql"
    with open(sqlfile, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("SQL文件:", sqlfile, "| 更新产品数:", changed)
    mysql_execute("\n".join(lines))
    print("回写完成，已事务入库。")


if __name__ == "__main__":
    main()
