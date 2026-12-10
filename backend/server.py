#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阶段八：后端 API 服务（纯标准库，无第三方依赖）。

启动：python -m backend.server [--port 8080]
接口：
  POST /api/auth/login          登录（PBKDF2 校验，返回 token）
  POST /api/auth/logout         退出
  GET  /api/auth/me             当前用户
  GET  /api/health              健康检查
  GET  /api/stats               仪表盘统计
  GET  /api/data-sources        数据源
  GET  /api/crawl-tasks         采集任务
  GET  /api/products            产品（支持 keyword/category/additive/limit/offset）
  GET  /api/additives           添加剂知识库
  GET  /api/pending-ingredients 待确认配料
  GET  /api/user-rules          用户关注规则
  GET  /api/interpret-runs      解读批次
  GET  /api/interpret-results   解读结果（支持 run_id/info_type/limit/offset）
  GET  /api/stats-charts        统计图表（阶段七产出）
  GET  /api/users               系统用户
  GET  /api/logs                操作日志
  GET  /api/schedules           计划任务配置
  --- 写操作（ADMIN / DATA_OPS）---
  POST /api/rules/{id}/toggle        规则启停
  POST /api/manual-confirm           人工确认配料（写回 biz_label + alias）
  POST /api/interpret/run            重跑解读引擎（新建批次）
  POST /api/crawl/trigger            触发采集器（真实启动子进程）

所有响应 JSON；失败返回 {"error": "..."} + 对应 HTTP 状态码。
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import auth, builders, db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
CRAWLER_DIR = os.path.join(ROOT, "crawler")

# 写操作审计描述
ACTION_RULE_TOGGLE = "切换关注规则启用状态"
ACTION_MANUAL_CONFIRM = "人工确认配料并回写"
ACTION_INTERPRET_RUN = "触发成分解读批次"
ACTION_CRAWL_TRIGGER = "触发数据采集任务"

CRAWL_SCRIPTS = {
    "OFF": "off_crawler.py", "OFF_CRAWLER": "off_crawler.py",
    "EC": "ec_crawler.py", "SAMR": "samr_crawler.py",
}


class APIHandler(BaseHTTPRequestHandler):
    server_version = "SnackAPI/1.0"

    def log_message(self, fmt, *args):
        print("[HTTP] " + (fmt % args), file=sys.stderr)

    # ---------- 响应工具 ----------
    def _send(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def ok(self, data):
        self._send(200, data)

    def fail(self, status, msg):
        self._send(status, {"error": msg})

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not n:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    def _user(self):
        h = self.headers.get("Authorization", "")
        if h.startswith("Bearer "):
            return auth.get_session(h[7:].strip())
        return None

    def _require_write(self):
        u = self._user()
        if not u:
            self.fail(401, "未登录或会话已过期")
            return None
        if not auth.can_write(u):
            self.fail(403, "只读分析员无权执行写操作")
            return None
        return u

    # ---------- 路由 ----------
    def do_OPTIONS(self):
        self._send(200, {})

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path.rstrip("/") or "/"
        q = parse_qs(u.query)
        try:
            self._get(path, q)
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            self.fail(500, f"服务器内部错误：{e}")

    def do_POST(self):
        u = urlparse(self.path)
        path = u.path.rstrip("/") or "/"
        body = self._body()
        try:
            self._post(path, body)
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            self.fail(500, f"服务器内部错误：{e}")

    def _get(self, path, q):
        one = lambda k, d=None: q.get(k, [d])[0]

        if path == "/api/health":
            return self.ok({"status": "ok", "db": db.ping()})
        if path == "/api/auth/me":
            user = self._user()
            return self.ok({"user": user}) if user else self.fail(401, "未登录")
        if path in ("/api/", "/api"):
            return self.ok({"service": "零食标签数据与查询系统 API", "version": "1.0"})

        # 以下只读接口要求登录（避免前台首屏就弹登录：products/additives/stats 除外）
        public = {"/api/products", "/api/additives", "/api/stats-charts"}
        if path not in public and not self._user():
            return self.fail(401, "请先登录分析员账号")

        if path == "/api/stats":
            return self.ok(builders.build_stats())
        if path == "/api/data-sources":
            return self.ok(builders.build_data_sources())
        if path == "/api/crawl-tasks":
            return self.ok(builders.build_crawl_tasks())
        if path == "/api/products":
            return self.ok(builders.build_products(
                keyword=one("keyword", "") or "", category=one("category", "") or "",
                additive=one("additive", "") or "",
                limit=int(one("limit", 0) or 0), offset=int(one("offset", 0) or 0)))
        if path == "/api/additives":
            return self.ok(builders.build_additives())
        if path == "/api/pending-ingredients":
            return self.ok(builders.build_pending_ingredients())
        if path == "/api/user-rules":
            return self.ok(builders.build_user_rules())
        if path == "/api/interpret-runs":
            return self.ok(builders.build_interpret_runs())
        if path == "/api/interpret-results":
            return self.ok(builders.build_interpret_results(
                run_id=int(one("run_id", 0) or 0) or None,
                info_type=one("info_type", "") or None,
                limit=int(one("limit", 300) or 300),
                offset=int(one("offset", 0) or 0)))
        if path == "/api/stats-charts":
            return self.ok(builders.build_stats_charts())
        if path == "/api/users":
            return self.ok(builders.build_users())
        if path == "/api/logs":
            return self.ok(builders.build_logs())
        if path == "/api/schedules":
            return self.ok(builders.build_schedules())
        self.fail(404, "接口不存在：" + path)

    def _post(self, path, body):
        if path == "/api/auth/login":
            user = auth.authenticate(str(body.get("username", "")), str(body.get("password", "")))
            if not user:
                return self.fail(401, "账号或密码不正确，或账号已禁用")
            token = auth.create_session(user)
            return self.ok({"token": token, "user": user})
        if path == "/api/auth/logout":
            h = self.headers.get("Authorization", "")
            if h.startswith("Bearer "):
                auth.destroy_session(h[7:].strip())
            return self.ok({"ok": True})

        # 写操作统一鉴权
        user = self._require_write()
        if not user:
            return

        if path.startswith("/api/rules/") and path.endswith("/toggle"):
            rule_id = path.split("/")[3]
            return self._toggle_rule(int(rule_id), user)
        if path == "/api/manual-confirm":
            return self._manual_confirm(body, user)
        if path == "/api/interpret/run":
            return self._interpret_run(body, user)
        if path == "/api/crawl/trigger":
            return self._crawl_trigger(body, user)
        self.fail(404, "接口不存在：" + path)

    # ---------- 写操作 ----------
    def _toggle_rule(self, rule_id, user):
        row = db.query(
            "SELECT id, rule_name, is_active, rule_version FROM biz_user_rule "
            f"WHERE id={int(rule_id)} AND deleted=0"
        )
        if not row:
            return self.fail(404, "规则不存在")
        old = int(row[0]["is_active"])
        new = 1 - old
        db.execute(
            f"UPDATE biz_user_rule SET is_active={new}, update_time=NOW() WHERE id={int(rule_id)}"
        )
        db.log_action(user["id"], ACTION_RULE_TOGGLE, "biz_user_rule", rule_id,
                      f"规则「{row[0]['rule_name']}」{row[0]['rule_version']}："
                      f"{'启用' if old == 0 else '停用'} -> {'启用' if new == 1 else '停用'}")
        self.ok({"ok": True, "id": rule_id, "is_active": new})

    def _manual_confirm(self, body, user):
        label_id = body.get("label_id")
        ingredient_text = str(body.get("ingredient_text", "")).strip()
        source_url = str(body.get("source_url", "")).strip()
        std_name = str(body.get("std_name", "")).strip()
        if not label_id or not ingredient_text:
            return self.fail(400, "label_id 与 ingredient_text 必填")
        row = db.query(
            "SELECT l.id, l.ingredient_text, p.product_name FROM biz_label l "
            "JOIN biz_product p ON p.id=l.product_id "
            f"WHERE l.id={int(label_id)} AND l.deleted=0"
        )
        if not row:
            return self.fail(404, "标签不存在")
        if (row[0]["ingredient_text"] or "").strip():
            return self.fail(409, "该标签已有配料原文，拒绝覆盖（只填空不覆盖）")
        db.execute(
            f"UPDATE biz_label SET ingredient_text={db.sql_str(ingredient_text)}, "
            "label_completeness='FULL', source_updated_at=NOW(), update_time=NOW() "
            f"WHERE id={int(label_id)}"
        )
        if std_name:
            # 沉淀到别名词典：若已有同标准名配料则插入别名，否则跳过
            ing = db.query(
                "SELECT id FROM biz_ingredient WHERE std_name=" +
                db.sql_str(std_name) + " AND deleted=0 LIMIT 1"
            )
            if ing:
                db.execute(
                    "INSERT INTO biz_ingredient_alias (ingredient_id,alias_name,alias_type,source_note) "
                    "SELECT " + str(int(ing[0]["id"])) + "," + db.sql_str(ingredient_text[:80]) +
                    ",'MANUAL','后端人工确认沉淀' "
                    "WHERE NOT EXISTS (SELECT 1 FROM biz_ingredient_alias "
                    "WHERE ingredient_id=" + str(int(ing[0]["id"])) +
                    " AND alias_name=" + db.sql_str(ingredient_text[:80]) + ")"
                )
        detail = (f"产品={row[0]['product_name']}；来源={source_url or '未填写'}；"
                  f"配料={ingredient_text[:120]}")
        db.log_action(user["id"], ACTION_MANUAL_CONFIRM, "biz_label", label_id, detail)
        # 同步人工来源日志（与 crawler/apply_manual_ingredients.py 一致）
        try:
            log_path = os.path.join(ROOT, "database", "manual_source_log.tsv")
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"{label_id}\t{source_url}\t{user['username']}\n")
        except OSError:
            pass
        self.ok({"ok": True, "label_id": int(label_id)})

    def _interpret_run(self, body, user):
        script = os.path.join(CRAWLER_DIR, "interpret_engine.py")
        cmd = [PY, script]
        scope = str(body.get("scope", "ALL") or "ALL").upper()
        if scope == "PRODUCT":
            products = str(body.get("products", "")).strip()
            if not products:
                return self.fail(400, "scope=PRODUCT 时必须提供 products")
            cmd += ["--scope", "PRODUCT", "--products", products]
        else:
            cmd += ["--scope", "ALL"]
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=300, cwd=ROOT)
        except subprocess.TimeoutExpired:
            return self.fail(504, "解读引擎超时（>300 秒）")
        if p.returncode != 0:
            return self.fail(500, "解读引擎失败：" + p.stderr.decode("utf-8", "replace")[-500:])
        runs = db.query(
            "SELECT id, total_products, hit_count, rule_version, status "
            "FROM biz_interpret_run WHERE deleted=0 ORDER BY id DESC LIMIT 1"
        )
        run = runs[0] if runs else {}
        db.log_action(user["id"], ACTION_INTERPRET_RUN, "biz_interpret_run",
                      run.get("id"), f"新批次 #{run.get('id')}，"
                      f"产品 {run.get('total_products')}，解读 {run.get('hit_count')} 条，"
                      f"规则版本 {run.get('rule_version')}")
        self.ok({"ok": True, "run": run,
                 "stdout": p.stdout.decode("utf-8", "replace")[-1500:]})

    def _crawl_trigger(self, body, user):
        source = str(body.get("source", "OFF") or "OFF").upper()
        script_name = CRAWL_SCRIPTS.get(source)
        if not script_name:
            return self.fail(400, "未知数据源：" + source + "（可选 OFF/EC/SAMR）")
        script = os.path.join(CRAWLER_DIR, script_name)
        if not os.path.isfile(script):
            return self.fail(404, "采集脚本不存在：" + script_name)
        max_pages = int(body.get("max_pages", 1) or 1)
        if max_pages < 1 or max_pages > 3:
            return self.fail(400, "演示环境 max_pages 限 1~3，避免长时间联网")
        delay = max(float(body.get("delay", 4) or 4), 4.0)
        keyword = str(body.get("keyword", "en:snacks") or "en:snacks")
        source_map = {"OFF": 1, "EC": 3, "SAMR": 2}
        source_id = source_map.get(source, 1)

        # 先写任务记录（RUNNING），再后台启动采集器
        cfg = json.dumps({"triggered_by": "api", "source": source,
                          "max_pages": max_pages, "delay": delay}, ensure_ascii=False)
        db.execute(
            "INSERT INTO biz_crawl_task (source_id,keyword,request_config,status,"
            "request_count,success_count,fail_count,insert_count,start_time) VALUES ("
            f"{source_id},{db.sql_str(keyword)},{db.sql_str(cfg)},'RUNNING',0,0,0,0,NOW())"
        )
        # mysql.exe 每次是新连接，跨进程 LAST_INSERT_ID() 拿不到；
        # request_config 是 JSON 列，MySQL 会重排键顺序，不能用原始字符串精确比对。
        # 用 triggered_by 标记 + source_id + MAX(id) 定位本次任务（单用户演示，无并发采集）。
        task_id = int(db.scalar(
            "SELECT MAX(id) FROM biz_crawl_task WHERE source_id=" + str(source_id) +
            " AND keyword=" + db.sql_str(keyword) +
            " AND request_config LIKE '%triggered_by%'") or 0)
        cmd = [PY, script, "--max-pages", str(max_pages), "--delay", str(delay)]
        if source == "OFF" and keyword:
            cmd += ["--categories", keyword]

        def run_bg():
            try:
                p = subprocess.run(cmd, capture_output=True, timeout=600, cwd=ROOT)
                status = "SUCCESS" if p.returncode == 0 else "FAILED"
                out = p.stdout.decode("utf-8", "replace")
                err = p.stderr.decode("utf-8", "replace")[-800:]
                # 采集器把关键信息写到 stdout（logging）；截取摘要留在任务记录里，
                # 便于前端任务列表看到「断点跳过 / 唯一产品数」等真实执行结果。
                summary_lines = [
                    line.strip() for line in out.splitlines()
                    if any(k in line for k in ("采集结束", "已完成，跳过", "唯一产品"))
                ]
                detail = ("采集摘要：" + "；".join(summary_lines[-3:]))[:600] if summary_lines else ""
                note = (detail + " | " + err if err else detail) or None
                db.execute(
                    f"UPDATE biz_crawl_task SET status={db.sql_str(status)}, "
                    "end_time=NOW(), error_msg=" + db.sql_str(note) +
                    f" WHERE id={task_id}"
                )
                db.log_action(user["id"], ACTION_CRAWL_TRIGGER, "biz_crawl_task", task_id,
                              f"数据源={source}；参数={keyword}；结果={status}；{detail[:120]}")
            except subprocess.TimeoutExpired:
                db.execute(
                    f"UPDATE biz_crawl_task SET status='FAILED', end_time=NOW(), "
                    f"error_msg='采集超时（>600秒）' WHERE id={task_id}"
                )
            except Exception as e:
                db.execute(
                    f"UPDATE biz_crawl_task SET status='FAILED', end_time=NOW(), "
                    f"error_msg={db.sql_str(str(e)[:500])} WHERE id={task_id}"
                )

        threading.Thread(target=run_bg, daemon=True).start()
        db.log_action(user["id"], ACTION_CRAWL_TRIGGER + "（已启动）", "biz_crawl_task", task_id,
                      f"数据源={source}；参数={keyword}；后台采集进行中")
        self.ok({"ok": True, "task_id": task_id, "source": source,
                 "status": "RUNNING", "message": "采集器已在后台启动，可在采集任务列表刷新查看状态"})


def main():
    ap = argparse.ArgumentParser(description="阶段八后端 API 服务")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    if not db.ping():
        print("[WARN] 数据库未就绪，请确认 MySQL 3307 已启动", file=sys.stderr)
    srv = ThreadingHTTPServer((args.host, args.port), APIHandler)
    print(f"[OK] 后端 API 已启动：http://{args.host}:{args.port}  (Ctrl+C 停止)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[OK] 后端已停止")
        srv.server_close()


if __name__ == "__main__":
    main()
