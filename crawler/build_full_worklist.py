#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成「信息补录工作清单_全量.xlsx」

把所有"信息不足 / 未命名 / 缺项"的产品拉成一张可填写的表格：
 - 只读数据库，不改任何真实数据
 - 每行一个产品（采纳标签口径），列出当前已有信息与原始来源URL
 - 黄色列供人工填写：产品名、配料、致敏原、钠、糖、能量、来源网址、备注
 - 附「问题类型」列，标明该产品到底缺什么
"""
import os
import subprocess

MYSQL = r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe"
DB = "snack_ingredient_screening"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "database", "信息补录工作清单_全量.xlsx")

SQL = r"""
SELECT
  p.id,
  IFNULL(p.barcode,''),
  p.product_name,
  IFNULL(b.brand_name,''),
  IFNULL(c.category_name,''),
  IFNULL(l.id,0),
  IFNULL(l.label_completeness,''),
  IFNULL(l.allergen_labeled,0),
  IFNULL(l.allergen_text,''),
  IFNULL(l.ingredient_text,''),
  IFNULL(CAST(n.sodium_mg AS CHAR),''),
  IFNULL(CAST(n.sugar_g AS CHAR),''),
  IFNULL(CAST(n.energy_kj AS CHAR),''),
  IFNULL(CAST(n.protein_g AS CHAR),''),
  IFNULL(r.source_url,''),
  IFNULL(r.id,0)
FROM biz_product p
LEFT JOIN biz_brand b ON p.brand_id = b.id
LEFT JOIN biz_category c ON p.category_id = c.id
LEFT JOIN biz_label l ON l.product_id = p.id AND l.is_adopted=1 AND l.deleted=0
LEFT JOIN biz_label_nutrition n ON n.label_id = l.id AND n.deleted=0
LEFT JOIN biz_raw_record r ON l.raw_id = r.id
WHERE p.deleted = 0
ORDER BY
  CASE WHEN p.product_name LIKE '未命名产品-%' THEN 0 ELSE 1 END,
  FIELD(IFNULL(l.label_completeness,''),'MISSING_INGREDIENT','MISSING_NUTRITION','PARTIAL','COMPLETE'),
  p.id;
"""


def fetch():
    p = subprocess.run(
        [MYSQL, "-uroot", "-P3307", "--default-character-set=utf8mb4",
         "-D", DB, "-B", "--raw", "-e", SQL],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise SystemExit("查询失败: " + p.stderr.strip())
    rows = []
    for line in p.stdout.splitlines():
        if not line.strip():
            continue
        rows.append(line.split("\t"))
    return rows[1:], rows[0]  # 去掉表头


def problem_tags(r):
    """根据当前字段判断缺什么，返回问题标签列表。"""
    pid, barcode, name, brand, cat, lid, completeness, allergen_labeled, \
        allergen_text, ingredient, sodium, sugar, energy, protein, url, rid = r
    tags = []
    if name.startswith("未命名产品-") or not name.strip():
        tags.append("未命名")
    if not ingredient.strip() or ingredient.strip() in ("NULL", "未知", "N/A"):
        tags.append("缺配料")
    if not sodium.strip() or sodium.strip() == "NULL":
        tags.append("缺钠")
    if not sugar.strip() or sugar.strip() == "NULL":
        tags.append("缺糖")
    if allergen_labeled in ("0", "", "NULL"):
        tags.append("致敏原未标注")
    if completeness in ("MISSING_INGREDIENT", "MISSING_NUTRITION", "PARTIAL", ""):
        pass  # 已由具体字段覆盖，避免重复
    return tags


def main():
    rows, header = fetch()
    print("查询到产品数:", len(rows))

    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()

    yellow = PatternFill("solid", fgColor="FFF2CC")
    grey = PatternFill("solid", fgColor="F2F2F2")
    head_fill = PatternFill("solid", fgColor="2F5496")
    warn_fill = PatternFill("solid", fgColor="FCE4D6")
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # ---------- Sheet1 填写说明 ----------
    ws0 = wb.active
    ws0.title = "填写说明"
    notes = [
        ("信息补录工作清单（全量）· 填写说明", ""),
        ("背景", "筛选页出现大量「信息不足」，是因为源数据缺配料/营养/致敏原标注，或部分产品未命名。本表把所有有问题的产品集中列出，能补多少补多少。"),
        ("填写原则", "只填黄色列。灰色列是数据库中已有的真实数据，供你查找时对照，请勿修改。"),
        ("关键概念", "只要你填写的每一行都附上真实的「来源网址」，这条数据仍然算『从公开数据源采集』，只是采集方式由自动爬虫变为人工辅助采集——这是正当做法，不违背项目初衷。详见对话中的说明。"),
        ("来源网址", "务必填能打开、且确实含有该产品信息的网页地址（官方旗舰店/电商详情页/品牌官网/OFF 页面均可）。这是数据可追溯的关键，也是与『编造数据』的唯一区别。"),
        ("实在找不到", "宁可留空，也不要编。留空的行后续可选择删除或保留为『信息不足』样本，由你决定。"),
        ("填写列", "产品名称｜配料原文｜致敏原文本｜钠mg/100g｜糖g/100g｜能量kJ｜来源网址｜备注"),
        ("回写方式", "填完发给我，我按来源网址逐条写入标准层并留痕，原始数据层不动。"),
    ]
    ws0["A1"] = notes[0][0]
    ws0["A1"].font = Font(bold=True, size=14, color="1F4E79")
    r = 3
    for k, v in notes[1:]:
        ws0.cell(r, 1, k).font = Font(bold=True, color="1F4E79")
        c = ws0.cell(r, 2, v)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws0.row_dimensions[r].height = 42 if len(v) > 60 else 24
        r += 1
    ws0.column_dimensions["A"].width = 14
    ws0.column_dimensions["B"].width = 100

    # ---------- Sheet2 补录清单 ----------
    ws = wb.create_sheet("补录清单")
    fixed = ["product_id", "label_id", "条码", "当前产品名", "品牌", "类别",
             "问题类型", "当前配料", "当前钠mg", "当前糖g", "当前能量kJ", "原始来源URL"]
    fillable = ["产品名称", "配料原文", "致敏原文本", "钠mg/100g", "糖g/100g",
                "能量kJ", "来源网址", "备注"]
    headers = fixed + fillable

    # 第1行标题
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    t = ws.cell(1, 1, "信息补录清单（黄色列请填写；灰色列请勿修改）")
    t.font = Font(bold=True, size=13, color="FFFFFF")
    t.fill = head_fill
    t.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26

    # 第2行实时进度
    ws.cell(2, 1, "填写进度").font = Font(bold=True)
    last_col = get_column_letter(len(fillable))
    src_col = get_column_letter(len(fixed) + 7)  # 来源网址列
    ws.cell(2, 3, '=COUNTIF(%s4:%s%d,"?*")' % (src_col, src_col, 3 + len(rows)))
    ws.cell(2, 4, "条已填 / 共")
    ws.cell(2, 5, len(rows))

    # 第3行表头
    for ci, h in enumerate(headers, 1):
        c = ws.cell(3, ci, h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=("C00000" if h in fillable else "404040"))
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
    ws.row_dimensions[3].height = 30

    # 数据行
    for ri, row in enumerate(rows, 4):
        tags = problem_tags(row)
        pid, barcode, name, brand, cat, lid, completeness, allergen_labeled, \
            allergen_text, ingredient, sodium, sugar, energy, protein, url, rid = row
        vals = [pid, lid, barcode, name, brand, cat, " / ".join(tags) or "—",
                ingredient[:500], sodium, sugar, energy, url]
        for ci, v in enumerate(vals, 1):
            c = ws.cell(ri, ci, v)
            c.fill = grey if ci <= len(fixed) else yellow
            c.border = border
            c.alignment = Alignment(vertical="top", wrap_text=(ci in (4, 7, 8)),
                                    horizontal="center" if ci in (1, 2, 3) else "left")
        # 未命名 / 问题类型高亮
        if "未命名" in tags:
            ws.cell(ri, 4).fill = warn_fill
            ws.cell(ri, 7).fill = warn_fill
        # 填写列
        for ci in range(len(fixed) + 1, len(headers) + 1):
            c = ws.cell(ri, ci)
            c.fill = yellow
            c.border = border
            c.alignment = Alignment(vertical="top", wrap_text=True)

    # 列宽
    widths = [10, 9, 16, 24, 12, 16, 20, 46, 10, 10, 12, 42,
              22, 46, 22, 12, 12, 12, 42, 20]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "D4"
    ws.auto_filter.ref = "A3:%s%d" % (get_column_letter(len(headers)), 3 + len(rows))

    # ---------- Sheet3 字段说明 ----------
    ws1 = wb.create_sheet("字段说明")
    desc = [
        ("序号", "字段", "是否填写", "说明"),
        ("1", "product_id / label_id", "勿改", "数据库主键，回写时靠它定位记录"),
        ("2", "条码", "勿改", "商品条码，可用于在电商平台/搜索引擎精确查找"),
        ("3", "当前产品名/品牌/类别/配料/钠/糖/能量", "勿改", "数据库中现有真实数据，供对照。若发现有误可在『备注』注明"),
        ("4", "问题类型", "勿改", "标明该产品缺什么：未命名/缺配料/缺钠/缺糖/致敏原未标注"),
        ("5", "原始来源URL", "勿改", "采集时的来源链接（多为OFF页面），可在其基础上找更完整信息"),
        ("6", "产品名称", "请填写", "『未命名』产品请填真实商品名；已有名字的可留空"),
        ("7", "配料原文", "请填写", "按包装配料表逐字填写；『缺配料』的行优先补这项"),
        ("8", "致敏原文本", "请填写", "如『含花生、乳』；若包装明确标注『无致敏原』也请写明"),
        ("9", "钠mg/100g / 糖g/100g / 能量kJ", "请填写", "按营养成分表（每100g）填写纯数字"),
        ("10", "来源网址", "请填写", "★最关键★ 填能打开且含该产品信息的真实网页，作为数据来源凭证"),
        ("11", "备注", "请填写", "任何补充说明，如『电商页配料为英文』『仅找到同名不同规格』"),
    ]
    for ri, row in enumerate(desc, 1):
        for ci, v in enumerate(row, 1):
            c = ws1.cell(ri, ci, v)
            c.border = border
            c.alignment = Alignment(vertical="top", wrap_text=True)
            if ri == 1:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = head_fill
    for col, w in zip("ABCD", (8, 34, 12, 76)):
        ws1.column_dimensions[col].width = w

    wb.save(OUT)
    print("已生成:", OUT)

    # 统计
    from collections import Counter
    cnt = Counter()
    for row in rows:
        for tag in problem_tags(row):
            cnt[tag] += 1
    print("问题类型统计:", dict(cnt))
    print("有问题产品数:", sum(1 for row in rows if problem_tags(row)))


if __name__ == "__main__":
    main()
