# -*- coding: utf-8 -*-
"""把 information_schema 导出的字段 TSV 转成规约附录 Markdown（按表分组）。"""
import os, collections

BASE = os.path.dirname(os.path.abspath(__file__))
TSV = r"D:/qq/高级数据库开发/零食/零食/frontend/database/data_dict_columns.tsv"
OUT = os.path.join(BASE, "datadict_appendix.md")

KEYMAP = {"PRI": "PK", "UNI": "UK", "MUL": "IDX"}
CN = {
 "biz_data_source":"开放数据源","biz_crawl_task":"采集任务","biz_raw_record":"不可变原始采集记录",
 "biz_brand":"品牌","biz_category":"零食品类","biz_product":"标准产品","biz_product_source":"产品来源映射",
 "biz_label":"标签版本","biz_label_nutrition":"结构化营养成分","biz_additive":"添加剂知识",
 "biz_ingredient":"标准配料","biz_ingredient_alias":"配料别名","biz_product_ingredient":"产品配料明细",
 "biz_user_rule":"用户关注规则","biz_interpret_run":"解读批次","biz_interpret_result":"解读结果",
 "biz_inspection_record":"抽检验证样本","sys_user":"后台用户","sys_operation_log":"操作审计日志",
}
ORDER = ["biz_data_source","biz_crawl_task","biz_raw_record","biz_brand","biz_category","biz_product",
 "biz_product_source","biz_label","biz_label_nutrition","biz_additive","biz_ingredient","biz_ingredient_alias",
 "biz_product_ingredient","biz_user_rule","biz_interpret_run","biz_interpret_result","biz_inspection_record",
 "sys_user","sys_operation_log"]

rows = []
with open(TSV, encoding="utf-8") as f:
    header = f.readline().rstrip("\n").split("\t")
    for line in f:
        parts = line.rstrip("\n").split("\t")
        if len(parts) < 6 or not parts[0]:
            continue
        rows.append(dict(zip(header, parts)))

by_table = collections.defaultdict(list)
for r in rows:
    by_table[r["TABLE_NAME"]].append(r)

out = []
out.append("## 附录 A 数据字典（物理表字段清单）\n")
out.append("> 本附录由 `information_schema.COLUMNS` 直接从 MySQL 8.0.29 实例 `snack_ingredient_screening` 导出，反映**已落地的物理表结构**（与第 4 章的规约描述一致），共 19 张基表、%d 个字段。PK=主键，UK=唯一键，IDX=普通索引；空值列标 `NULL` 表示允许 NULL，其中营养字段的 NULL 语义为“未标注”而非 0。\n" % len(rows))
for t in ORDER:
    if t not in by_table:
        continue
    out.append(f"### A.{ORDER.index(t)+1} {t}（{CN.get(t,t)}）\n")
    out.append("| 字段名 | 类型 | 可空 | 键 | 说明 |")
    out.append("|---|---|---|---|---|")
    for r in by_table[t]:
        key = KEYMAP.get(r["COLUMN_KEY"], "")
        nullable = "是" if r["IS_NULLABLE"] == "YES" else "否"
        comment = r["COLUMN_COMMENT"].replace("|", "/").strip()
        # 尖括号全角化，避免 HTML 转换时被当作标签吞掉
        comment = comment.replace("<", "＜").replace(">", "＞")
        out.append(f"| `{r['COLUMN_NAME']}` | {r['COLUMN_TYPE']} | {nullable} | {key} | {comment} |")
    out.append("")

txt = "\n".join(out)
open(OUT, "w", encoding="utf-8").write(txt)
print("OK", OUT, "| tables:", len([t for t in ORDER if t in by_table]), "| fields:", len(rows), "| chars:", len(txt))
