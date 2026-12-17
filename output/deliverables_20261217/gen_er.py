# -*- coding: utf-8 -*-
"""生成核心 E-R 图（分层实体关系图），插入到需求文档。"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False

OUT = r"D:/qq/高级数据库开发/零食/零食/frontend/output/deliverables_20261217/er_diagram.png"

# 实体: name -> (cn, table, cx, cy, w, h, pk, fk, layer_color)
C = {"raw":"#EAF1F8", "std":"#EAF6EE", "parse":"#FDF3E3", "rule":"#F3EAF7", "sys":"#F0F0F0"}
E = {}
def ent(name, cn, cx, cy, w, pk, fk, layer):
    E[name] = dict(cn=cn, table=name, cx=cx, cy=cy, w=w, h=11, pk=pk, fk=fk, color=C[layer])

# 层1 原始层 y=96
ent("biz_data_source", "数据源", 40, 96, 30, "id", "", "raw")
ent("biz_crawl_task", "采集任务", 82, 96, 30, "id", "source_id", "raw")
ent("biz_raw_record", "原始采集记录", 126, 96, 32, "id", "task_id, source_id", "raw")
# 层2 标准层 y=74
ent("biz_brand", "品牌", 18, 74, 24, "id", "", "std")
ent("biz_category", "零食品类", 45, 74, 24, "id", "parent_id", "std")
ent("biz_product", "标准产品", 72, 74, 24, "id", "brand_id, category_id", "std")
ent("biz_product_source", "产品来源映射", 99, 74, 24, "id", "product_id, raw_id", "std")
ent("biz_label", "标签版本", 126, 74, 24, "id", "product_id, raw_id", "std")
ent("biz_label_nutrition", "营养成分", 150, 74, 22, "id", "label_id, product_id", "std")
# 层3 解析层 y=52
ent("biz_additive", "添加剂知识", 28, 52, 30, "id", "", "parse")
ent("biz_ingredient", "标准配料", 68, 52, 30, "id", "additive_id", "parse")
ent("biz_ingredient_alias", "配料别名", 108, 52, 30, "id", "ingredient_id", "parse")
ent("biz_product_ingredient", "产品配料明细", 146, 52, 30, "id", "product_id, ingredient_id", "parse")
# 层4 规则结果层 y=30
ent("biz_user_rule", "用户关注规则", 28, 30, 30, "id", "", "rule")
ent("biz_interpret_run", "解读批次", 68, 30, 30, "id", "", "rule")
ent("biz_interpret_result", "解读结果", 108, 30, 30, "id", "run_id, product_id, rule_id", "rule")
ent("biz_inspection_record", "抽检样本", 146, 30, 30, "id", "raw_id, product_id", "rule")
# 层5 系统层 y=9
ent("sys_user", "系统用户", 62, 9, 32, "id", "", "sys")
ent("sys_operation_log", "操作日志", 112, 9, 32, "id", "user_id", "sys")

fig, ax = plt.subplots(figsize=(16, 11))
ax.set_xlim(0, 165)
ax.set_ylim(0, 110)
ax.axis("off")

# 层标签条
layers = [(96, "原始采集层", "#5B7FA6"), (74, "标准层", "#4F8A63"),
          (52, "解析层", "#B07D2B"), (30, "知识规则层", "#7E5492"), (9, "系统管理层", "#777777")]
for y, cn, col in layers:
    bar = FancyBboxPatch((1, y-6), 6.5, 12, boxstyle="round,pad=0.2,rounding_size=1.5",
                         linewidth=0, facecolor=col, zorder=1)
    ax.add_patch(bar)
    ax.text(4.25, y, cn, rotation=90, ha="center", va="center", fontsize=10,
            color="white", fontweight="bold", zorder=2)

# 实体框
for name, d in E.items():
    x0 = d["cx"] - d["w"]/2
    y0 = d["cy"] - d["h"]/2
    box = FancyBboxPatch((x0, y0), d["w"], d["h"],
                         boxstyle="round,pad=0.15,rounding_size=1.6",
                         linewidth=1.1, edgecolor="#44546A", facecolor=d["color"], zorder=3)
    ax.add_patch(box)
    ax.text(d["cx"], d["cy"]+3.1, d["cn"], ha="center", va="center",
            fontsize=10.5, color="#1F2A44", fontweight="bold", zorder=4)
    ax.text(d["cx"], d["cy"]+0.4, name, ha="center", va="center",
            fontsize=7.3, color="#5A6A85", style="italic", zorder=4)
    ax.text(d["cx"], d["cy"]-2.3, "PK: " + d["pk"], ha="center", va="center",
            fontsize=7.2, color="#33415C", zorder=4)
    if d["fk"]:
        fk = d["fk"]
        if len(fk) > 26:
            fk = fk[:24] + "…"
        ax.text(d["cx"], d["cy"]-4.4, "FK: " + fk, ha="center", va="center",
                fontsize=6.6, color="#7A5A3A", zorder=4)

# 关系连线: (from, to, label, mode)
# mode: right=水平, down=向下, diag=斜向
R = [
    ("biz_data_source","biz_crawl_task","1:N","right",0),
    ("biz_crawl_task","biz_raw_record","1:N","right",0),
    ("biz_raw_record","biz_product_source","1:N","diag",0),
    ("biz_raw_record","biz_label","1:N","diag",0),
    ("biz_brand","biz_product","1:N","right",-0.32),
    ("biz_category","biz_product","1:N","right",0),
    ("biz_product","biz_product_source","1:N","right",0),
    ("biz_product","biz_label","1:N","right",0),
    ("biz_label","biz_label_nutrition","1:1","right",0),
    ("biz_label","biz_product_ingredient","1:N","diag",0),
    ("biz_additive","biz_ingredient","1:N","right",0),
    ("biz_ingredient","biz_ingredient_alias","1:N","right",0),
    ("biz_ingredient","biz_product_ingredient","1:N","diag",0.18),
    ("biz_user_rule","biz_interpret_result","1:N","diag",0),
    ("biz_interpret_run","biz_interpret_result","1:N","right",0),
    ("biz_additive","biz_interpret_result","1:N","diag",0),
    ("biz_product","biz_interpret_result","1:N","diag2",0),
    ("biz_inspection_record","biz_raw_record","N:1","up",0),
    ("sys_user","sys_operation_log","1:N","right",0),
]

def pts(a, b, mode):
    A, B = E[a], E[b]
    if mode == "right":
        return (A["cx"]+A["w"]/2, A["cy"]), (B["cx"]-B["w"]/2, B["cy"])
    if mode == "left":
        return (A["cx"]-A["w"]/2, A["cy"]), (B["cx"]+B["w"]/2, B["cy"])
    if mode == "down":
        return (A["cx"], A["cy"]-A["h"]/2), (B["cx"], B["cy"]+B["h"]/2)
    if mode == "up":
        return (A["cx"], A["cy"]+A["h"]/2), (B["cx"], B["cy"]-B["h"]/2)
    if mode == "diag":
        return (A["cx"], A["cy"]-A["h"]/2), (B["cx"]-B["w"]/2, B["cy"]+B["h"]/2)
    if mode == "diag2":
        return (A["cx"], A["cy"]-A["h"]/2), (B["cx"], B["cy"]+B["h"]/2)
    return (A["cx"], A["cy"]), (B["cx"], B["cy"])

for a, b, label, mode, rad in R:
    (x1, y1), (x2, y2) = pts(a, b, mode)
    conn = f"arc3,rad={rad}" if rad else None
    ap = dict(arrowstyle="->", color="#8A97AC", lw=1.0,
              shrinkA=0.5, shrinkB=0.5)
    if conn:
        ap["connectionstyle"] = conn
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=ap, zorder=2)
    if rad:
        mx, my = (x1+x2)/2, (y1+y2)/2 - abs(rad)*38
    else:
        mx, my = (x1+x2)/2, (y1+y2)/2
    ax.text(mx, my+1.2, label, ha="center", va="center", fontsize=7.3,
            color="#6B4E8A", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.85), zorder=5)

ax.text(81, 106, "零食标签数据与查询系统 —— 核心实体关系（E-R）图",
        ha="center", va="center", fontsize=15, color="#1F3864", fontweight="bold")
ax.text(81, 1.5, "说明：实体框内首行为中文名、次行为物理表名，PK 为主键、FK 为外键；连线标注基数（1:N 表示一对多，N:1 表示多对一）。共 19 张业务/系统表，分五层组织。",
        ha="center", va="center", fontsize=8.3, color="#555555")

plt.tight_layout()
fig.savefig(OUT, dpi=200, bbox_inches="tight", facecolor="white")
print("OK", OUT)
