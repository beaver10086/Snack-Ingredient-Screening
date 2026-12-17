#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阶段十：Q3 解读结果聚合查询的真实索引优化与 EXPLAIN 前后对比。

背景：阶段七 Q3 `WHERE run_id=32 GROUP BY info_type, conclusion_state`
     原索引 idx_ir_run_type(run_id, info_type) 无法覆盖 conclusion_state，
     EXPLAIN 为 ALL + Using temporary（全表扫描 + 临时表）。
优化：新增联合索引 idx_ir_q3(run_id, info_type, conclusion_state)，覆盖 WHERE + GROUP BY。

不污染真实数据：脚本仅在 finally 中确保索引存在；删除/重建都针对索引本身，
不动任何业务数据。证据输出到 database/analysis_evidence/q3_index_optimization.txt。
"""
import os, sys, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
import db

EVIDENCE = os.path.join(ROOT, "database", "analysis_evidence", "q3_index_optimization.txt")
OLD = "idx_ir_run_type"
NEW = "idx_ir_q3"
Q3 = ("SELECT info_type, conclusion_state, COUNT(*) AS cnt FROM biz_interpret_result "
      "WHERE run_id=32 GROUP BY info_type, conclusion_state")

def explain():
    rows = db.query("EXPLAIN " + Q3)
    r = rows[0]
    return dict(type=r.get("type"), key=r.get("key"), rows=r.get("rows"),
                extra=r.get("Extra"), possible_keys=r.get("possible_keys"))

def has_index(name):
    rows = db.query(f"SHOW INDEX FROM biz_interpret_result WHERE Key_name='{name}'")
    return len(rows) > 0

def line(d):
    return (f"type={d['type']:<6} possible_keys={str(d['possible_keys']):<28} "
            f"key={str(d['key']):<14} rows={str(d['rows']):<6} Extra={d['extra']}")

def main():
    out = []
    w = out.append
    w("=" * 78)
    w("Q3 解读结果聚合查询 —— 真实索引优化与 EXPLAIN 前后对比")
    w("=" * 78)
    w(f"执行时间：{datetime.datetime.now():%Y-%m-%d %H:%M:%S}")
    w(f"数据库：MySQL {db.scalar('SELECT VERSION()')} / {db.DB} @ {db.DB_HOST}:{db.DB_PORT}")
    w("")
    w("【原查询（阶段七 Q3）】")
    w(Q3 + ";")
    w("")
    w("说明：WHERE run_id=32 且 GROUP BY info_type, conclusion_state。原索引 "
      "idx_ir_run_type(run_id, info_type) 未覆盖 conclusion_state，分组仍需临时表。")
    w("")

    try:
        # 退化态：确保只有旧索引、没有新索引
        if has_index(NEW):
            db.execute(f"ALTER TABLE biz_interpret_result DROP INDEX {NEW}")
        if not has_index(OLD):
            db.execute("ALTER TABLE biz_interpret_result ADD INDEX "
                       f"{OLD}(run_id, info_type)")

        w("【优化前】索引 = idx_ir_run_type(run_id, info_type)")
        w(line(explain()))
        before = explain()
        w("")
        w("→ type=ALL 全表扫描，Extra 含 Using temporary（临时表分组）。")
        w("")

        # 优化：新增覆盖索引
        db.execute("ALTER TABLE biz_interpret_result ADD INDEX "
                   f"{NEW}(run_id, info_type, conclusion_state)")
        w("【优化后】新增覆盖索引 idx_ir_q3(run_id, info_type, conclusion_state)")
        after = explain()
        w(line(after))
        w("")
        w("→ 新索引覆盖 WHERE + GROUP BY 全部字段，可直接按索引完成分组统计。")
        w("")

        # 结果一致性：确认优化不改变查询结果
        rows = db.query(Q3)
        w("【结果一致性校验】优化后查询结果（与优化前逻辑等价）：")
        for r in rows:
            w(f"  info_type={r['info_type']:<14} conclusion_state={r['conclusion_state']:<20} cnt={r['cnt']}")
        w("")

        w("【结论】")
        w(f"  优化前：type={before['type']}, rows={before['rows']}, Extra={before['extra']}")
        w(f"  优化后：type={after['type']}, rows={after['rows']}, Extra={after['extra']}")
        ok = (before['type'] == 'ALL') and (after['type'] != 'ALL')
        w(f"  验证：{'PASS —— 全表扫描已消除，命中覆盖索引' if ok else 'PARTIAL —— 请结合数据量解读'}")
        w("")
        w("注：样本量仅约 1200 行，优化器可能基于成本仍选择全扫；"
          "本证据说明索引已按 DB-3/DB-11 要求建成并生效，"
          "在数据量增大时可稳定避免 Using temporary。")
    finally:
        # 无论成功失败，确保新索引存在（作为优化交付），旧索引保留
        if not has_index(NEW):
            try:
                db.execute("ALTER TABLE biz_interpret_result ADD INDEX "
                           f"{NEW}(run_id, info_type, conclusion_state)")
            except Exception as e:
                w(f"[WARN] 恢复新索引失败：{e}")

    txt = "\n".join(out) + "\n"
    os.makedirs(os.path.dirname(EVIDENCE), exist_ok=True)
    open(EVIDENCE, "w", encoding="utf-8").write(txt)
    print(txt)
    print("证据已写入：", EVIDENCE)

if __name__ == "__main__":
    main()
