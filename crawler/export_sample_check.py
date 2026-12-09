#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段四 T10：解析结果抽样人工核对表

为什么需要：
    映射率 96.5% 是解析器**自己算的**（map_status=MAPPED 就算对）。但"机器认为对"
    和"人对得多"是两件事。汇报时如果被问"准确率可信吗"，只有一份人工抽查过、
    逐条签过字的核对表才算证据。

抽样方法：
    按 label 分层抽样（保证覆盖各数据源与不同层级结构），每条 label 抽取其前若干
    明细行，输出成 CSV（Excel 可直接打开）。核对人只需在「人工判定」列填
    ✔ / ✘ ，在「备注」列写清错在哪。

用法：
    python crawler/export_sample_check.py                 # 默认抽 30 个 label
    python crawler/export_sample_check.py --labels 50      # 抽 50 个
    python crawler/export_sample_check.py --rows-per-label 5

输出：database/解析结果抽样核对表.csv
"""

import argparse
import os
import random
import sys

import parse_ingredients as P

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
OUT_CSV = os.path.join(ROOT, "database", "解析结果抽样核对表.csv")


def main():
    ap = argparse.ArgumentParser(description="导出台阶四解析结果抽样人工核对表")
    ap.add_argument("--labels", type=int, default=30, help="抽多少个标签（默认 30）")
    ap.add_argument("--rows-per-label", type=int, default=6,
                    help="每个标签抽多少明细行（默认 6）")
    ap.add_argument("--seed", type=int, default=20261209, help="随机种子（保证可复现）")
    ap.add_argument("--mysql", default=None)
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", default=None)
    ap.add_argument("--user", default=None)
    ap.add_argument("--password", default=None)
    args = ap.parse_args()
    P.apply_db_args(args)

    # 取所有有明细的 label，分层抽样
    sql = """
SELECT pi.label_id, COUNT(*) AS n
FROM biz_product_ingredient pi
WHERE pi.deleted=0
GROUP BY pi.label_id
ORDER BY pi.label_id;
"""
    rows = P.parse_rows(P.mysql_query(sql), 2)
    all_labels = [(int(r[0]), int(r[1])) for r in rows if r[0].isdigit()]
    if not all_labels:
        print("没有已解析的标签。")
        return

    # 全量按行数排序后等距抽样，同时再打散一次，保证覆盖长标签和短标签
    all_labels.sort(key=lambda x: (-x[1], x[0]))
    n = min(args.labels, len(all_labels))
    step = max(1, len(all_labels) // n)
    picked = [all_labels[i * step] for i in range(n) if i * step < len(all_labels)]
    seen = {x[0] for x in picked}
    # 不足时随机补齐
    rnd = random.Random(args.seed)
    rest = [x for x in all_labels if x[0] not in seen]
    rnd.shuffle(rest)
    while len(picked) < n and rest:
        picked.append(rest.pop())
    picked.sort(key=lambda x: x[0])

    print("库内已解析标签: %d 条 | 抽取: %d 条 | 每条最多 %d 行"
          % (len(all_labels), len(picked), args.rows_per_label))

    header = ("序号,label_id,产品名称,明细行号,配料原文,标准配料名,层级,"
              "映射状态,置信度,含量,类别前缀,人工判定(✔/✘),错误说明")
    lines = [header]
    idx = 0
    stat_total = 0
    for label_id, _cnt in picked:
        info_sql = """
SELECT %d, IFNULL(p.product_name,'(无)'), pi.position_no, pi.raw_name,
       IFNULL(i.std_name,''), pi.depth_level, pi.map_status,
       IFNULL(pi.map_confidence,''), IFNULL(pi.declared_percent,''),
       IFNULL(pi.declared_form,'')
FROM biz_product_ingredient pi
LEFT JOIN biz_ingredient i ON i.id = pi.ingredient_id
LEFT JOIN biz_product p ON p.id = pi.product_id
WHERE pi.label_id=%d AND pi.deleted=0
ORDER BY pi.position_no
LIMIT %d;
""" % (label_id, label_id, args.rows_per_label)
        drows = P.parse_rows(P.mysql_query(info_sql), 10)
        for r in drows:
            idx += 1
            stat_total += 1
            lines.append(",".join([
                str(idx),      # 序号
                r[0],          # label_id
                _esc(r[1]),    # 产品名称
                r[2],          # 明细行号
                _esc(r[3]),    # 配料原文
                _esc(r[4]),    # 标准配料名
                r[5],          # 层级
                r[6],          # 映射状态
                r[7],          # 置信度
                r[8],          # 含量
                _esc(r[9]),    # 类别前缀
                "",            # 人工判定
                "",            # 错误说明
            ]))

    with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        f.write("\n".join(lines) + "\n")

    print("核对表已生成: %s" % OUT_CSV)
    print("  共 %d 行待核对，覆盖 %d 条标签" % (stat_total, len(picked)))
    print("  填写方法：「人工判定(✔/✘)」列填 ✔ 或 ✘，✘ 的在「错误说明」写原因。")
    print("  抽样种子 %d，同一种子重跑可复现同一份样本。" % args.seed)


def _esc(s):
    s = (s or "").replace('"', '""')
    if any(c in s for c in ',"\n'):
        return '"%s"' % s
    return s


if __name__ == "__main__":
    main()
