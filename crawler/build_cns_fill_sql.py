#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成幂等的 CNS 回填 SQL：database/seed_cns_fill.sql

数据来源：
  A. 官方精确/标准化名称匹配（从 cfsa_cns_match_proposal.csv 读取，排除泛称等人工拦下项）
  B. 人工核定的复合条目拆分（按官方 CNS/INS 列表顺序一一对应，见注释证据）
  C. 人工从"未匹配"中救回的别名条目

生成规则：UPDATE ... WHERE cns_no IS NULL OR cns_no='' —— 只填空、不覆盖、可重跑。
"""

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "database"
PROPOSAL = DB / "cfsa_cns_match_proposal.csv"
OFFICIAL = DB / "cfsa_gb2760_2024_additives.csv"
OUT = DB / "seed_cns_fill.sql"

# B. 复合条目人工拆分：(本地名, CNS, 官方条目 faid, 对应 INS, 依据说明)
MANUAL = [
    ("双甘油脂肪酸酯", "10.006", 28, "471", "单,双甘油脂肪酸酯，与 INS 471 对应"),
    ("焦亚硫酸钠", "05.003", 39, "223", "官方名称顺序第 3 项=焦亚硫酸钠，INS 列表第 3 项=223"),
    ("纽甜", "19.019", 36, "961", "官方唯一条目 INS 961"),
    ("诱惑红", "08.012", 273, "129", "诱惑红及其铝色淀 INS 129"),
    ("山梨醇酐单硬脂酸酯", "10.003", 200, "491", "司盘类第 3 项=司盘60，INS 列表第 3 项=491"),
    ("山梨糖醇", "19.006", 202, "420(i)", "官方第 1 项=山梨糖醇（非糖醇液 19.023）"),
    ("麦芽糖醇", "19.005", 147, "965(i)", "官方第 1 项=麦芽糖醇（非糖醇液 19.022）"),
    ("维生素C", "04.014", 112, "300", "抗坏血酸（又名维生素C）"),
    ("胭脂虫红", "08.145", 245, "120", "胭脂虫红及其铝色淀"),
    ("冰醋酸", "01.107", 11, "260", "冰乙酸（又名冰醋酸），不是 faid=12 的低压羰基化法 01.112"),
    ("亮蓝", "08.007", 127, "133", "亮蓝及其铝色淀"),
    ("日落黄", "08.006", 184, "110", "日落黄及其铝色淀，INS 110（项目已有柠檬黄 08.006 属 PDF 样例冲突，不在本脚本内改动）"),
    ("二氧化硫", "05.001", 39, "220", "官方名称顺序第 1 项=二氧化硫，INS 列表第 1 项=220"),
    ("亚硫酸氢钠", "05.005", 39, "222", "官方名称顺序第 5 项=亚硫酸氢钠，INS 列表第 5 项=222"),
    ("丙酸钙", "17.005", 17, "282", "官方顺序第 3 项=丙酸钙，INS 列表第 3 项=282"),
    ("丙酸钠", "17.006", 17, "281", "官方顺序第 2 项=丙酸钠，INS 列表第 2 项=281"),
    ("磷酸三钙", "02.003", 128, "341(iii)", "磷酸盐列表第 9 项=磷酸三钙，INS 列表第 9 项=341(iii)"),
    ("磷酸氢二铵", "06.008", 128, "342(ii)", "磷酸盐列表第 6 项=磷酸氢二铵，INS 列表第 6 项=342(ii)"),
    # C. 从"未匹配"救回
    ("D-异抗坏血酸钠", "04.018", 265, "316", "官方 D-异抗坏血酸及其钠盐第 2 项，INS 316"),
    ("硬脂酰乳酸钠", "10.011", 272, "481(i)", "官方硬脂酰乳酸钠/钙第 1 项，INS 481(i)"),
    ("甜蜜素", "19.002", 76, "952(iv)", "官方甜蜜素（又名环己基氨基磺酸钠）INS 952(iv)"),
    ("焦磷酸二氢二钠", "15.008", 128, "450(i)", "磷酸盐列表第 2 项，INS 450(i)"),
    ("磷酸二氢钙", "15.007", 128, "341(i)", "磷酸盐列表第 4 项，INS 341(i)"),
    ("磷酸氢钙", "06.006", 128, "341(ii)", "磷酸盐列表第 8 项，INS 341(ii)"),
]

# 精确匹配中人工拦下：不唯一/泛称，或已知错误
BLOCK = {"焦糖色"}  # INS 150 为四种焦糖色泛称，官方细分 150a/b/c/d，无法唯一确定

KNOWN = {"山梨酸钾", "柠檬黄", "特丁基对苯二酚", "三氯蔗糖",
         "单硬脂酸甘油酯", "大豆磷脂", "5'-呈味核苷酸二钠", "脱氢乙酸钠"}


def q(s):
    return s.replace("'", "''")


def main():
    proposal = list(csv.DictReader(open(PROPOSAL, encoding="utf-8-sig")))
    official = {r["faid"]: r for r in csv.DictReader(open(OFFICIAL, encoding="utf-8-sig"))}

    rows = []
    # A. 精确 / 标准化名称匹配
    for r in proposal:
        if r["how"] in ("精确名称", "标准化名称") and r["official_cns"] and r["name"] not in KNOWN and r["name"] not in BLOCK:
            fid = ""
            for k, v in official.items():
                if v["中文名称"] == r["official"]:
                    fid = k
                    break
            rows.append((r["name"], r["official_cns"], fid, r["official_ins"],
                         f"官方名称匹配：{r['official']}（{r['how']}）"))

    # B/C. 人工核定
    for name, cns, fid, ins, note in MANUAL:
        rows.append((name, cns, str(fid), ins, note))

    # 去重（同一本地名只保留一条），按名称排序
    merged = {}
    for name, cns, fid, ins, note in rows:
        if name in merged:
            print(f"[warn] 重复条目 {name}: {merged[name][1]} / {cns}")
        merged[name] = (name, cns, fid, ins, note)
    rows = sorted(merged.values(), key=lambda x: x[0])

    lines = [
        "-- ============================================================",
        "-- 阶段五补强：依据官方 GB 2760-2024 数据库回填 CNS 编码（幂等）",
        "-- 数据源：https://gb2760.cfsa.net.cn/addtives.html （CFSA 秘书处，已更新至 2026 年第 5 号公告）",
        f"-- 覆盖：{len(rows)} 条；只填空不覆盖（WHERE cns_no IS NULL OR cns_no=''），可重复执行",
        "-- 人工核定的复合条目按官方 CNS/INS 列表顺序一一对应，见每条注释",
        "-- 官方库无数据的条目（营养强化剂/香料/泛称）保持 NULL，不猜编码",
        "-- ============================================================",
        "",
        "START TRANSACTION;",
        "",
    ]
    for name, cns, fid, ins, note in rows:
        url = f"https://gb2760.cfsa.net.cn/addtives/faid/{fid}.html" if fid else ""
        lines.append(f"-- {name}: INS {ins} -> CNS {cns} | {note}")
        if url:
            lines.append(f"--   证据 {url}")
        lines.append(
            f"UPDATE biz_additive SET cns_no = '{q(cns)}' "
            f"WHERE additive_name = '{q(name)}' AND (cns_no IS NULL OR cns_no = '');"
        )
        lines.append("")
    lines += [
        "COMMIT;",
        "",
        "-- 验收：SELECT COUNT(*) FROM biz_additive WHERE cns_no IS NULL OR cns_no='';  -- 预期 19",
        "",
    ]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"已生成 {OUT}，共 {len(rows)} 条 UPDATE")
    print(f"精确匹配 {sum(1 for r in rows if r[4].startswith('官方名称匹配'))} 条；人工核定 {len(rows) - sum(1 for r in rows if r[4].startswith('官方名称匹配'))} 条")


if __name__ == "__main__":
    main()
