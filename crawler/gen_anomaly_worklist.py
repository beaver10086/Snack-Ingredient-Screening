#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成「数据异常核对表.xlsx」
扫描数据库中不合理的数据，按产品聚合成一行，供用户核对修正：
 - 量纲错误（钠 211600 / 钠 0.1 疑似克当毫克）
 - 供能矛盾（标称能量 vs 三大营养素换算，差>35%）
 - 能量异常（<100 或 >3000 kJ）
 - 碳水/糖为 0
 - 名字带条码占位
 - 配料乱码 / 外文 / 过短
 - 钠为 0（待确认是否真实）
灰色列=数据库当前真实值（勿改）；黄色列=用户填写修正值与来源网址。
本脚本只读数据库、只生成 Excel，不改任何数据。
"""
import subprocess
import re
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

MYSQL = r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe"
DB = "snack_ingredient_screening"
ROOT = r"D:\qq\高级数据库开发\零食\零食\frontend"
OUT = ROOT + r"\database\数据异常核对表.xlsx"

SQL = r"""
SELECT p.id, IFNULL(p.barcode,'') AS barcode, p.product_name,
       IFNULL(CAST(n.protein_g AS CHAR),'') protein,
       IFNULL(CAST(n.fat_g AS CHAR),'') fat,
       IFNULL(CAST(n.carbs_g AS CHAR),'') carbs,
       IFNULL(CAST(n.sugar_g AS CHAR),'') sugar,
       IFNULL(CAST(n.sodium_mg AS CHAR),'') sodium,
       IFNULL(CAST(n.energy_kj AS CHAR),'') energy,
       IFNULL(l.ingredient_text,'') AS ingredient,
       IFNULL(r.source_url,'') AS source_url
FROM biz_product p
LEFT JOIN biz_label l ON l.product_id=p.id AND l.is_adopted=1 AND l.deleted=0
LEFT JOIN biz_label_nutrition n ON n.label_id=l.id AND n.deleted=0
LEFT JOIN biz_raw_record r ON l.raw_id=r.id
WHERE p.deleted=0
ORDER BY p.id;
"""


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def fetch():
    r = subprocess.run([MYSQL, "-uroot", "-P3307", "--default-character-set=utf8mb4",
                        "-D", DB, "-B", "--raw", "-e", SQL],
                       capture_output=True, text=True, encoding="utf-8")
    out = []
    lines = r.stdout.splitlines()
    if not lines:
        return out
    hdr = lines[0].split("\t")
    for ln in lines[1:]:
        parts = ln.split("\t")
        if len(parts) < len(hdr):
            parts += [""] * (len(hdr) - len(parts))
        out.append(dict(zip(hdr, parts)))
    return out


# 异常类型的处理优先级：数字越小越该优先改
PRIORITY = {
    "钠量纲错误": 1, "能量异常低": 1, "供能结构矛盾": 1, "碳水或糖为0": 1,
    "钠量纲可疑": 2, "能量偏高待核": 2, "产品名占位": 2,
    "配料疑似乱码/误填": 2,
    "钠为0待确认": 3, "配料为外文": 3,
}


def analyze(row):
    """返回该产品的异常列表 [(类型, 当前值, 问题说明, 建议), ...]"""
    issues = []
    pid = row["id"]
    name = row["product_name"]
    protein, fat, carbs = fnum(row["protein"]), fnum(row["fat"]), fnum(row["carbs"])
    sugar, sodium, energy = fnum(row["sugar"]), fnum(row["sodium"]), fnum(row["energy"])
    ing = row["ingredient"].strip()

    # 1. 钠量纲
    if sodium is not None:
        if sodium > 10000:
            issues.append(("钠量纲错误", f"{sodium:g} mg",
                           "钠值超过 10000 mg，正常零食每100g一般<3000mg，疑似单位填错",
                           "核对标签，常见应为数百 mg；若原标签是 211.6mg 请填 211.6"))
        elif 0 < sodium <= 1:
            issues.append(("钠量纲可疑", f"{sodium:g} mg",
                           "钠值≤1mg，很可能把克当毫克填了（0.1g=100mg）",
                           "核对标签，若写 0.1g 请换算成 100 mg 填写"))
        elif sodium == 0:
            issues.append(("钠为0待确认", "0 mg",
                           "钠标注为0，部分产品确实低钠，也可能漏填",
                           "若为真实0可留空此列；若有值请填"))

    # 2. 能量异常
    if energy is not None:
        if energy < 100:
            issues.append(("能量异常低", f"{energy:g} kJ",
                           "能量<100kJ，每100g零食通常>500kJ，疑似漏填或填错",
                           "核对标签能量值（kJ/100g）"))
        elif energy > 3000:
            issues.append(("能量偏高待核", f"{energy:g} kJ",
                           "能量>3000kJ，坚果/巧克力可接近，需确认是否为每100g",
                           "核对标签能量值（kJ/100g）"))

    # 3. 供能矛盾（kcal×4.184 vs kJ）
    if energy and energy > 100 and None not in (protein, fat, carbs):
        est = (4 * protein + 9 * fat + 4 * carbs) * 4.184
        if est > 0 and abs(est - energy) / energy > 0.35:
            issues.append(("供能结构矛盾",
                           f"标称{energy:g}kJ / 估算{est:.0f}kJ",
                           "三大营养素换算能量与标称值差>35%，可能有字段填错或口径不一",
                           "核对能量/蛋白/脂肪/碳水，至少改一处使其自洽"))

    # 4. 碳水/糖为0
    if carbs == 0 or sugar == 0:
        issues.append(("碳水或糖为0", f"碳水{carbs:g} / 糖{sugar:g} g",
                       "碳水或糖为0，零食通常含碳水，疑似漏填",
                       "核对标签；糖缺失可用碳水代替"))

    # 5. 名字带条码占位
    if "条码" in name or "未命名" in name or "未知" in name:
        issues.append(("产品名占位", name,
                       "产品名带条码占位，是之前根据条码推断的临时名",
                       "若能查到正式品名请填写"))

    # 6. 配料异常
    if ing:
        cn = bool(re.search(r"[\u4e00-\u9fff]", ing))
        digits_ratio = len(re.findall(r"\d", ing)) / max(len(ing), 1)
        if not cn:
            issues.append(("配料为外文", ing[:40],
                           "配料原文是外文（如法语/英语），中文界面显示不友好",
                           "若有中文配料表请填写"))
        elif digits_ratio > 0.25 or len(ing) < 4 or ing.startswith("钠"):
            issues.append(("配料疑似乱码/误填", ing[:40],
                           "配料含大量数字、过短或以'钠'开头，疑似OCR乱码或误填",
                           "核对标签重新填写配料"))

    return issues


def main():
    rows = fetch()
    anomalies = []
    for r in rows:
        issues = analyze(r)
        if issues:
            # 产品优先级 = 其所有异常中最高（数字最小）的那个
            pri = min(PRIORITY.get(it[0], 9) for it in issues)
            anomalies.append((pri, r, issues))
    # 高优先级在前；同级按产品ID
    anomalies.sort(key=lambda x: (x[0], int(x[1]["id"])))

    wb = openpyxl.Workbook()

    # ---- Sheet1 核对表 ----
    ws = wb.active
    ws.title = "异常核对表"
    gray = PatternFill("solid", fgColor="E8E8E8")
    yellow = PatternFill("solid", fgColor="FFF2A8")
    hdr_fill = PatternFill("solid", fgColor="4472C4")
    hdr_font = Font(bold=True, color="FFFFFF", size=10)
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="center")

    title = ws.cell(1, 1, f"数据异常核对表（共 {len(anomalies)} 个产品有可疑数据）")
    title.font = Font(bold=True, size=13)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=10)
    tip = ws.cell(2, 1, "灰色列=数据库当前值（勿改）｜黄色列=请填写修正值与来源网址｜拿不准的可留空，宁缺勿编")
    tip.font = Font(size=10, color="808080")
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=10)

    headers = ["优先级", "产品ID", "条码", "产品名(当前)", "异常类型", "当前值", "问题说明",
               "修正建议", "改为(请填)", "来源网址(请填)"]
    for c, h in enumerate(headers, 1):
        cell = ws.cell(3, c, h)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = wrap
        cell.border = border

    pri_label = {1: "高(明显错误)", 2: "中(待核对)", 3: "低(可选改)"}
    rr = 4
    for pri, r, issues in anomalies:
        types = "；".join(i[0] for i in issues)
        cur = " | ".join(i[1] for i in issues)
        desc = " | ".join(i[2] for i in issues)
        sugg = " | ".join(i[3] for i in issues)
        vals = [pri_label[pri], r["id"], r["barcode"], r["product_name"], types,
                cur, desc, sugg, "", ""]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(rr, c, v)
            cell.border = border
            cell.alignment = wrap
            cell.fill = yellow if c >= 9 else gray
        rr += 1

    widths = [13, 8, 15, 24, 20, 30, 42, 38, 20, 28]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:J{rr-1}"

    # ---- Sheet2 填写说明 ----
    ws2 = wb.create_sheet("填写说明")
    notes = [
        ("数据异常核对表 — 填写说明", True),
        ("", False),
        ("本表列出数据库中扫描出的可疑数据，请你逐行核对。", False),
        ("", False),
        ("【灰色列】产品ID、条码、当前值、问题说明 —— 是数据库里的真实数据，供你对照，不要修改。", False),
        ("【黄色列】“改为”“来源网址” —— 请你填写。", False),
        ("", False),
        ("填写规则：", True),
        ("1. 若当前值确实是真实数据（比如钠本来就接近0），黄色列留空即可，我按原样保留。", False),
        ("2. 若要修正，在“改为”列填正确值；多个字段要改请用分号分隔，并尽量在“问题说明”对应顺序说明。", False),
        ("3. 营养数值统一口径：能量 kJ/100g、钠 mg/100g、糖/碳水 g/100g。", False),
        ("4. “来源网址”填你查到该数据的网页地址（中国信息服务平台等），有网址才算可核查的采集。", False),
        ("5. 拿不准的一律留空，不要猜填 —— 宁可留空也不能编造。", False),
        ("", False),
        ("你填完后把文件发我，我只改你填过的字段，并逐条写操作日志，不动原始数据层。", False),
    ]
    for i, (text, bold) in enumerate(notes, 1):
        cell = ws2.cell(i, 1, text)
        cell.font = Font(bold=bold, size=12 if i == 1 else 10)
    ws2.column_dimensions["A"].width = 110

    wb.save(OUT)
    print(f"生成成功: {OUT}")
    print(f"异常产品数: {len(anomalies)}")
    # 按类型统计
    from collections import Counter
    cnt = Counter()
    for _, _, issues in anomalies:
        for it in issues:
            cnt[it[0]] += 1
    for k, v in cnt.most_common():
        print(f"  {k}: {v}")
    from collections import Counter as _C
    pricnt = _C(p for p, _, _ in anomalies)
    print("优先级分布:", dict(pricnt))


if __name__ == "__main__":
    main()
