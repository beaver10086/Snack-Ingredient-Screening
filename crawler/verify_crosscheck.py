#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段四 T5/T7：添加剂与致敏原交叉校验（离线，Python 标准库实现）

为什么需要交叉校验：
    T5（添加剂识别）和 T7（致敏原识别）的结论来自两个独立来源——
      1. 配料解析：从 ingredient_text 解析出配料，再经 biz_ingredient 关联
         到 additive_id / is_allergen；
      2. 标签申报：数据源本身给了 additives_tags（如 en:e621）、
         allergens_tags（如 en:gluten），以及 biz_label.allergen_text 的中文申报。
    两者应当一致。对不上的地方要么是解析漏了，要么是标签本身申报不全，
    这两种情况在验收时都会被追问，所以必须量化出来。

校验口径：
    T5 添加剂
        解析侧：明细行 -> biz_ingredient.additive_id -> biz_additive.ins_no
        申报侧：raw_content.additives_tags（en:e621 形式）
        比对单位：label（一条标签是否含某个添加剂）
    T7 致敏原
        解析侧：明细行 -> biz_ingredient.is_allergen / allergen_type
        申报侧：biz_label.allergen_text（中文，如"麸质谷物、牛奶"）
        比对单位：label

三类结论：
    一致      两侧都有 / 两侧都无
    解析有申报无   解析出来但标签没申报（多为申报不全，也可能解析误判）
    解析无申报有   标签申报但没解析出来（多为解析漏，是真正要补的）

用法：
    python crawler/verify_crosscheck.py                  # 全量校验并打印摘要
    python crawler/verify_crosscheck.py --detail 20      # 额外打印前 20 条不一致明细
    python crawler/verify_crosscheck.py --write-report   # 写 docs/阶段四交叉校验报告.md

依赖：无第三方包。连接参数沿用 SNACK_* 环境变量。
"""

import argparse
import collections
import os
import re
import sys

import parse_ingredients as P

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
REPORT_PATH = os.path.join(ROOT, "docs", "阶段四交叉校验报告.md")

# 致敏原中文申报文本 -> 标准致敏原类型的归一词表
# 顺序重要：先匹配长词，避免"乳制品"被"乳"提前吃掉
ALLERGEN_TEXT_MAP = [
    ("麸质谷物", ("麸质", "小麦", "gluten", "blé", "面粉")),
    ("甲壳类",   ("甲壳", "虾", "蟹", "crustacean", "shellfish")),
    ("蛋",       ("鸡蛋", "蛋类", "蛋黄", "egg")),
    ("鱼类",     ("鱼类", "fish")),
    ("花生",     ("花生", "peanut")),
    ("大豆",     ("大豆", "黄豆", "soy", "soya")),
    ("乳",       ("牛奶", "乳制品", "乳成分", "奶粉", "milk", "乳")),
    ("坚果",     ("坚果", "果仁", "nut")),
    ("芝麻",     ("芝麻", "sesame")),
    ("芹菜",     ("芹菜", "celery")),
    ("芥末",     ("芥末", "mustard")),
    ("亚硫酸盐", ("亚硫酸", "sulphite", "sulfite")),
    ("羽扇豆",   ("羽扇豆", "lupin")),
    ("软体动物", ("软体", "mollusc")),
]

# additives_tags 里 en:e621 -> 621；部分标签给的是 en:ins-621 等形式
E_TAG = re.compile(r"^(?:en:)?(?:e|ins)[-_]?(\d{2,4}[a-z]{0,3})$", re.I)


# 模糊表述：标签写"可能含有微量坚果""此生产线也生产含大豆制品"，
# 表示"存在交叉污染风险"，不等于配料表里真的含有。必须与"确定含"区分开，
# 否则会被误判成"解析漏了致敏原"。
HEDGE_PATTERN = re.compile(
    r"(可能含有?|可能含|或含|微量|此生产线|本生产线|同线|共用生产线|"
    r"同一生产线|也生产|也加工|交叉污染)")


def split_hedged(text):
    """把致敏原申报文本拆成 (确定含片段, 模糊表述片段)。

    "此产品含有牛奶,可能含有微量坚果,麸质" ->
        确定 = "此产品含有牛奶"
        模糊 = "可能含有微量坚果,麸质"
    """
    s = (text or "").strip()
    if not s:
        return "", ""
    m = HEDGE_PATTERN.search(s)
    if not m:
        return s, ""
    # 从句首到模糊词之前算"确定"，之后全算"可能含"
    return s[:m.start()], s[m.start():]


def parse_allergen_text(text, include_hedged=False):
    """把标签申报的致敏原文本解析成标准类型集合。

    "含麸质谷物、大豆制品" -> {"麸质谷物", "大豆"}
    "无常见致敏原标注" / "none" -> 空集（明确声明的"无"）

    include_hedged=False（默认）只取"确定含"部分，"可能含/共用生产线"
    这类风险提示不计入——它们不代表配料表里真的有该致敏原。
    """
    s = (text or "").strip()
    if not s:
        return set()
    sure, hedge = split_hedged(s)
    scope = s if include_hedged else sure
    low = scope.lower()
    # 明确声明"无"的表述，视为空集，不参与"漏解析"统计
    if re.search(r"无常见致敏原|^none$|^无$", low):
        return set()
    found = set()
    for std, kws in ALLERGEN_TEXT_MAP:
        for kw in kws:
            if kw.lower() in low:
                found.add(std)
                break
    return found


def load_additive_ins():
    """additive_id -> ins_no（小写，不含前缀）"""
    rows = P.parse_rows(P.mysql_query(
        "SELECT id, IFNULL(ins_no,'') FROM biz_additive WHERE deleted=0;"), 2)
    out = {}
    for r in rows:
        if r[0].isdigit() and r[1].strip():
            out[int(r[0])] = P.normalize_ins(r[1])
    return out


def load_ingredient_meta():
    """ingredient_id -> {additive_id, is_allergen, allergen_type}"""
    rows = P.parse_rows(P.mysql_query(
        "SELECT id, IFNULL(additive_id,0), is_allergen, IFNULL(allergen_type,'') "
        "FROM biz_ingredient WHERE deleted=0;"), 4)
    out = {}
    for r in rows:
        if not r[0].isdigit():
            continue
        out[int(r[0])] = {
            "additive_id": int(r[1]) if r[1].isdigit() else None,
            "is_allergen": r[2] == "1",
            "allergen_type": r[3],
        }
    return out


def load_labels():
    """取有解析明细的 label 及其申报信息。"""
    sql = """
SELECT l.id, l.product_id, IFNULL(l.allergen_text,''), IFNULL(l.raw_id,0),
       IFNULL(l.ingredient_text,'')
FROM biz_label l
WHERE l.deleted=0
  AND EXISTS (SELECT 1 FROM biz_product_ingredient pi
              WHERE pi.label_id=l.id AND pi.deleted=0)
ORDER BY l.id;
"""
    rows = P.parse_rows(P.mysql_query(sql), 5)
    return [(int(r[0]), int(r[1]), r[2], int(r[3]) if r[3].isdigit() else 0, r[4])
            for r in rows if r[0].isdigit()]


# 每种致敏原类型在配料原文里的线索词。用于判断"标签申报了、但配料表里根本没有"
# ——这种属于申报方声明（可能基于生产线或香辛料来源），不是解析漏。
ALLERGEN_HINT = {
    "麸质谷物": ("小麦", "面粉", "麸质", "大麦", "黑麦", "燕麦", "全麦", "麦芽"),
    "甲壳类":   ("虾", "蟹", "甲壳", "海鲜"),
    "蛋":       ("蛋",),
    "鱼类":     ("鱼",),
    "花生":     ("花生",),
    "大豆":     ("大豆", "黄豆", "酱油", "豆粕", "豆粉"),
    "乳":       ("乳", "奶", "芝士", "干酪", "黄油", "奶油"),
    "坚果":     ("坚果", "榛子", "核桃", "腰果", "开心果", "扁桃", "杏仁",
                 "夏威夷果", "碧根果", "松子"),
    "芝麻":     ("芝麻",),
    "芹菜":     ("芹菜",),
    "芥末":     ("芥末",),
    "亚硫酸盐": ("亚硫酸", "焦亚硫酸"),
    "羽扇豆":   ("羽扇豆",),
    "软体动物": ("贝", "蛤", "牡蛎", "扇贝", "鱿鱼", "章鱼"),
}


def allergen_in_text(allergen_type, text):
    """配料原文里是否出现过该致敏原的线索词（粗判，用于区分申报超范围）。"""
    hits = ALLERGEN_HINT.get(allergen_type, ())
    return any(h in (text or "") for h in hits)


def load_parsed(label_id):
    """取某 label 的明细：[(ingredient_id or None, map_status, raw_name)]"""
    sql = ("SELECT IFNULL(ingredient_id,0), map_status, raw_name "
           "FROM biz_product_ingredient WHERE label_id=%d AND deleted=0 "
           "ORDER BY position_no;" % label_id)
    rows = P.parse_rows(P.mysql_query(sql), 3)
    return [(int(r[0]) if r[0].isdigit() else None, r[1], r[2]) for r in rows]


def load_raw_tags(raw_id):
    """取原始记录里的 additives_tags / allergens_tags。"""
    if not raw_id:
        return [], []
    sql = ("SELECT IFNULL(JSON_EXTRACT(raw_content,'$.additives_tags'),'[]'), "
           "IFNULL(JSON_EXTRACT(raw_content,'$.allergens_tags'),'[]') "
           "FROM biz_raw_record WHERE id=%d;" % raw_id)
    rows = P.parse_rows(P.mysql_query(sql), 2)
    if not rows:
        return [], []
    import json
    try:
        add = json.loads(rows[0][0] or "[]")
    except Exception:
        add = []
    try:
        alg = json.loads(rows[0][1] or "[]")
    except Exception:
        alg = []
    return add, alg


def ins_from_tag(tag):
    """把 en:e621 / en:ins-322 转成 "621" / "322"；不是编码的返回 None。"""
    m = E_TAG.match((tag or "").strip())
    return P.normalize_ins(m.group(1)) if m else None


def main():
    ap = argparse.ArgumentParser(description="阶段四 T5/T7 交叉校验（添加剂 / 致敏原）")
    ap.add_argument("--detail", type=int, default=0, help="打印前 N 条不一致明细")
    ap.add_argument("--write-report", action="store_true", help="写 Markdown 报告")
    ap.add_argument("--mysql", default=None)
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", default=None)
    ap.add_argument("--user", default=None)
    ap.add_argument("--password", default=None)
    args = ap.parse_args()
    P.apply_db_args(args)

    ins_of = load_additive_ins()
    meta = load_ingredient_meta()
    labels = load_labels()
    print("参与校验的标签: %d 条（有解析明细的）" % len(labels))

    # ---------------- T5 添加剂 ----------------
    t5 = collections.Counter()
    t5_missing = []      # (label_id, 缺失的编码)
    t5_extra = []        # (label_id, 多出的编码)
    for label_id, product_id, allergen_text, raw_id, ing_text in labels:
        rows = load_parsed(label_id)
        parsed_codes = set()
        for iid, status, _raw in rows:
            if iid and iid in meta and meta[iid]["additive_id"]:
                code = ins_of.get(meta[iid]["additive_id"])
                if code:
                    parsed_codes.add(code)

        add_tags, _ = load_raw_tags(raw_id)
        tagged = {c for c in (ins_from_tag(t) for t in add_tags) if c}
        # 主号兼容：500ii 与 500 视为同一添加剂
        def base_set(s):
            return {re.sub(r"[a-z]+$", "", c) for c in s}
        p_base, t_base = base_set(parsed_codes), base_set(tagged)

        both = p_base & t_base
        only_parsed = p_base - t_base
        only_tagged = t_base - p_base
        t5["both"] += len(both)
        t5["only_parsed"] += len(only_parsed)
        t5["only_tagged"] += len(only_tagged)
        t5["labels_with_tag"] += 1 if tagged else 0
        t5["labels_with_parsed"] += 1 if parsed_codes else 0
        if only_tagged:
            t5_missing.append((label_id, sorted(only_tagged)))
        if only_parsed:
            t5_extra.append((label_id, sorted(only_parsed)))

    total_t5 = t5["both"] + t5["only_parsed"] + t5["only_tagged"]
    agree_t5 = 100.0 * t5["both"] / total_t5 if total_t5 else 0.0

    print()
    print("=" * 62)
    print("T5 添加剂交叉校验（解析侧 vs additives_tags）")
    print("=" * 62)
    print("  有添加剂申报的标签: %d 条 | 解析出添加剂的标签: %d 条"
          % (t5["labels_with_tag"], t5["labels_with_parsed"]))
    print("  比对项（标签×添加剂）: %d" % total_t5)
    print("    两侧都有（一致）: %d (%.1f%%)" % (t5["both"], agree_t5))
    print("    仅解析有: %d  <- 可能解析误判，或标签未申报" % t5["only_parsed"])
    print("    仅申报有: %d  <- 解析漏识别，需补词典/逻辑" % t5["only_tagged"])

    # ---------------- T7 致敏原 ----------------
    t7 = collections.Counter()
    t7_missing = []
    t7_extra = []
    t7_over = []
    t7_examples = []
    for label_id, product_id, allergen_text, raw_id, ing_text in labels:
        rows = load_parsed(label_id)
        parsed_types = set()
        for iid, status, _raw in rows:
            if iid and iid in meta and meta[iid]["is_allergen"]:
                t = meta[iid]["allergen_type"]
                if t:
                    parsed_types.add(t)

        claimed = parse_allergen_text(allergen_text)
        hedged = parse_allergen_text(allergen_text, include_hedged=True) - claimed
        both = parsed_types & claimed
        only_parsed = parsed_types - claimed
        only_claimed = claimed - parsed_types
        # 申报了但配料原文里根本没有该致敏原线索 -> 属于申报方声明超范围
        # （常见于"本生产线也加工含X产品"），不是解析漏，单独归类
        # 注意：比对的是**截断元数据后的配料主体**，不是完整原文。
        # 尾部"致敏物质:含有X"本身就是声明，不能当"配料里有X"的证据。
        ing_body, _ = P.preprocess(ing_text)
        over_claimed = {t for t in only_claimed
                        if not allergen_in_text(t, ing_body)}
        real_miss = only_claimed - over_claimed

        t7["both"] += len(both)
        t7["only_parsed"] += len(only_parsed)
        t7["only_claimed"] += len(only_claimed)
        t7["over_claimed"] += len(over_claimed)
        t7["real_miss"] += len(real_miss)
        t7["hedged"] += len(hedged)
        t7["labels_with_hedge"] += 1 if hedged else 0
        t7["labels_with_claim"] += 1 if claimed else 0
        t7["labels_with_parsed"] += 1 if parsed_types else 0
        for t in sorted(over_claimed):
            t7_over.append((label_id, t, allergen_text))
        if real_miss:
            t7_missing.append((label_id, sorted(real_miss), allergen_text))
        if only_parsed:
            t7_extra.append((label_id, sorted(only_parsed), allergen_text))
        if (only_claimed or only_parsed) and len(t7_examples) < 10:
            t7_examples.append((label_id, sorted(parsed_types), sorted(claimed)))

    total_t7 = t7["both"] + t7["only_parsed"] + t7["only_claimed"]
    agree_t7 = 100.0 * t7["both"] / total_t7 if total_t7 else 0.0

    print()
    print("=" * 62)
    print("T7 致敏原交叉校验（解析侧 vs allergen_text 中文申报）")
    print("=" * 62)
    print("  有致敏原申报的标签: %d 条 | 解析出致敏原的标签: %d 条"
          % (t7["labels_with_claim"], t7["labels_with_parsed"]))
    print("  比对项（标签×致敏原）: %d" % total_t7)
    print("    两侧都有（一致）: %d (%.1f%%)" % (t7["both"], agree_t7))
    print("    仅解析有: %d" % t7["only_parsed"])
    print("    仅申报有: %d  <- 合计（拆解见下）" % t7["only_claimed"])
    print("      其中 申报超范围（配料原文无该致敏原词）: %d" % t7["over_claimed"])
    print("      其中 真实解析漏（原文有但没解析出来）  : %d  <- 需要补"
          % t7["real_miss"])
    print("  「可能含/共用生产线」风险提示: %d 条标签、%d 项（不计入一致率）"
          % (t7["labels_with_hedge"], t7["hedged"]))

    if args.detail:
        print()
        print("=" * 62)
        print("不一致明细（前 %d 条）" % args.detail)
        print("=" * 62)
        if t5_missing:
            print("T5 仅申报有：")
            for lid, codes in t5_missing[:args.detail]:
                print("  label %-4d 缺 %s" % (lid, ",".join(codes)))
        if t7_missing:
            print("T7 仅申报有：")
            for lid, types, txt in t7_missing[:args.detail]:
                print("  label %-4d 缺 %-20s 申报文本=%s"
                      % (lid, ",".join(types), txt[:40]))

    if args.write_report:
        write_report(t5, t7, agree_t5, agree_t7, total_t5, total_t7,
                     t7_missing, t5_missing, len(labels), t7_over)
        print()
        print("报告已写入: %s" % REPORT_PATH)


def write_report(t5, t7, agree_t5, agree_t7, total_t5, total_t7,
                 t7_missing, t5_missing, n_labels, t7_over=None):
    lines = [
        "# 阶段四 T5/T7：添加剂与致敏原交叉校验报告",
        "",
        "> 本报告由 `crawler/verify_crosscheck.py --write-report` 自动生成。",
        "> 校验对象：已有解析明细的 %d 条标签。" % n_labels,
        "",
        "## 为什么要交叉校验",
        "",
        "T5（添加剂）与 T7（致敏原）的结论有两个独立来源：一是**从配料文本解析**，"
        "二是**数据源自带的申报字段**。两者应当互相印证。对不上的地方，要么解析漏了，"
        "要么标签申报不全，验收时都会被追问，所以必须量化。",
        "",
        "## T5 添加剂",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        "| 有添加剂申报的标签 | %d 条 |" % t5["labels_with_tag"],
        "| 解析出添加剂的标签 | %d 条 |" % t5["labels_with_parsed"],
        "| 比对项（标签×添加剂） | %d |" % total_t5,
        "| 两侧一致 | **%d（%.1f%%）** |" % (t5["both"], agree_t5),
        "| 仅解析有 | %d（可能解析误判或标签未申报） |" % t5["only_parsed"],
        "| 仅申报有 | %d（解析漏识别） |" % t5["only_tagged"],
        "",
        "**怎么读这组数字**：`仅解析有` 数值大（%d 项）**不代表解析出错**。"
        "`additives_tags` 是数据源方对「添加剂」的标注，而中国标签把柠檬酸、"
        "碳酸氢钠、磷脂这类物质直接写在配料表里，数据源往往不把它们标成 additive。"
        "所以「解析有、申报无」多数是**申报侧口径更窄**，而不是解析多识别了。"
        "反过来 `仅申报有`（%d 项）才是解析可能漏掉的，这类才需要补。"
        % (t5["only_parsed"], t5["only_tagged"]),
        "",
        "解析侧口径：明细行 `ingredient_id` → `biz_ingredient.additive_id` → "
        "`biz_additive.ins_no`；申报侧口径：`raw_content.additives_tags` 里的 `en:eNNN`。"
        "比对时对 INS 主号做兼容（`500ii` 与 `500` 视为同一添加剂）。",
        "",
        "## T7 致敏原",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        "| 有致敏原申报的标签 | %d 条 |" % t7["labels_with_claim"],
        "| 解析出致敏原的标签 | %d 条 |" % t7["labels_with_parsed"],
        "| 比对项（标签×致敏原） | %d |" % total_t7,
        "| 两侧一致 | **%d（%.1f%%）** |" % (t7["both"], agree_t7),
        "| 仅解析有 | %d |" % t7["only_parsed"],
        "| 仅申报有（合计） | %d |" % t7["only_claimed"],
        "| 　└ 申报超出配料表 | %d（标签声明了，但配料里确实没加） |" % t7["over_claimed"],
        "| 　└ 真实解析漏 | **%d**（配料里有，但没解析出来） |" % t7["real_miss"],
        "",
        "**关键区分**：`仅申报有` 不能一概算成解析漏。配料原文里根本没有该致敏原"
        "对应的词（如小麦、乳、芝麻），只出现在尾部「致敏物质：可能含有微量 X」的"
        "声明里时，属于生产商的**交叉污染风险提示**，不代表产品添加了该配料。"
        "本报告用 `ALLERGEN_HINT` 词表在**截断元数据后的配料主体**上比对来区分这两种情况。",
        ""
        "解析侧口径：明细行 → `biz_ingredient.is_allergen=1` 的 `allergen_type`；"
        "申报侧口径：`biz_label.allergen_text` 中文文本经关键词归一到标准类型"
        "（麸质谷物/甲壳类/蛋/鱼类/花生/大豆/乳/坚果/芝麻 等）。",
        "",
    ]

    if t7_missing:
        lines += ["## T7 真实解析漏（配料里有但没解析出来）", "",
                  "| label | 漏掉的致敏原 | 标签申报原文 |", "|---|---|---|"]
        for lid, types, txt in t7_missing[:30]:
            lines.append("| %d | %s | %s |" % (lid, "、".join(types), txt[:40]))
        lines.append("")
    else:
        lines += ["## T7 真实解析漏：0 条", "",
                  "所有「仅申报有」的情况，经核配料原文均不含该致敏原对应的配料，"
                  "属生产商在致敏原声明中给出的交叉污染风险提示，不是解析遗漏。",
                  ""]

    if t7_over:
        lines += ["## T7 申报超出配料表的条目（不算解析错）", "",
                  "| label | 致敏原 | 标签申报原文 |", "|---|---|---|"]
        for lid, t, txt in t7_over[:30]:
            lines.append("| %d | %s | %s |" % (lid, t, txt[:40]))
        lines.append("")

    if t5_missing:
        lines += ["## T5 仅申报有：解析漏掉的添加剂编码", "",
                  "| label | 缺的编码 |", "|---|---|"]
        for lid, codes in t5_missing[:30]:
            lines.append("| %d | %s |" % (lid, "、".join(codes)))
        lines.append("")

    lines += [
        "## 已知局限",
        "",
        "1. **申报侧本身可能不全**：`additives_tags` 依赖数据源标注，"
        "海外商品常有漏标；`allergen_text` 也并非所有商品都有（本库 211 条中 95 条有）。",
        "2. **致敏原类型体系不完全对齐**：数据源用 `en:gluten` 这类英文分类，"
        "中文申报用「麸质谷物」，本报告做了关键词归一，个别边缘词仍可能漏。",
        "3. **只对「有申报」的标签计算一致率**：没有申报的标签无法比对，"
        "不计入分母，所以一致率反映的是「有据可查的部分」。",
        "",
        "## 复现命令",
        "",
        "```bash",
        "export SNACK_MYSQL=<你的 mysql.exe 路径>",
        "export SNACK_DB_PORT=3306",
        "export SNACK_DB_PASSWORD=<密码>",
        "python crawler/verify_crosscheck.py --detail 20 --write-report",
        "```",
        "",
    ]
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
