#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
市场监管总局抽检公告采集器（阶段二数据源 2）

用途：
    从人工确认的总局食品抽检通报 URL 列表中抓取公告原文，
    按中文序号段落切分出“不合格样品”记录，原样保留公告 HTML 与段落文本。

合规边界：
    - 只访问总局官网公开通报页面；
    - 只客观转引公告原文（产品名称、检验项目、原载结论），不做违法定性；
    - 正文没有检出值/标准值时留空，不推断、不编造；
    - 限速、重试、断点续跑，仅使用 Python 标准库。

用法：
    python crawler/samr_crawler.py --help
    python crawler/samr_crawler.py --max-notices 1
"""

import argparse
import gzip
import hashlib
import json
import logging
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

DEFAULT_CONFIG = {
    # 栏目页是动态渲染的，采用人工确认过的公告 URL 作为种子清单
    "announcement_urls": [
        "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/spcjs/art/2026/art_da0f77d908a54a02a7feb68c5ae46aa5.html",
    ],
    "title_keywords": ["抽检", "通报", "不合格"],
    "delay_seconds": 4.0,
    "timeout_seconds": 30,
    "max_retries": 4,
    "backoff_base_seconds": 5.0,
    "user_agent": "SnackDB-CourseProject/1.0 (student course project; contact: your-email@example.com)",
    "output_dir": "output_samr",
}

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_config(path):
    cfg = dict(DEFAULT_CONFIG)
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        for key, value in data.items():
            if value is not None:
                cfg[key] = value
    if not cfg.get("announcement_urls"):
        raise ValueError("config.json 中的 announcement_urls 不能为空")
    return cfg


def resolve_path(value):
    path = Path(value)
    return path if path.is_absolute() else (SCRIPT_DIR / path)


def slugify(value, limit=60):
    cleaned = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5]+", "_", value).strip("_")
    return (cleaned or "notice")[:limit]


def content_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def setup_logger(out_dir, level):
    logger = logging.getLogger("samr_crawler")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.handlers = []
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = logging.FileHandler(str(out_dir / "crawl.log"), encoding="utf-8")
    fh.setFormatter(fmt)
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(ch)
    return logger


def write_json(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    tmp.replace(path)


def read_json(path):
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def wait_for_delay(last_request_at, delay):
    if last_request_at is None:
        return
    remaining = delay - (time.time() - last_request_at)
    if remaining > 0:
        time.sleep(remaining)


def http_get_text(url, cfg, logger):
    """抓取一个页面，返回 (text, attempts, http_status)。"""
    headers = {
        "User-Agent": cfg["user_agent"],
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    attempts = 0
    while True:
        attempts += 1
        started = time.time()
        retry_after = None
        status = None
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=cfg["timeout_seconds"]) as response:
                status = response.status
                body = response.read()
                if "gzip" in (response.headers.get("Content-Encoding") or "").lower():
                    body = gzip.decompress(body)
                content_type = response.headers.get("Content-Type") or ""
                encoding_match = re.search(r"charset=([\w-]+)", content_type, re.I)
                encoding = encoding_match.group(1) if encoding_match else None
                if not encoding:
                    head = body[:2048].decode("ascii", errors="ignore")
                    meta = re.search(r'charset=["\']?([\w-]+)', head, re.I)
                    encoding = meta.group(1) if meta else "utf-8"
                text = body.decode(encoding, errors="replace")
                logger.info("    请求成功：HTTP %s，用时 %.1f 秒，%d 字符", status, time.time() - started, len(text))
                return text, attempts, status
        except urllib.error.HTTPError as exc:
            status = exc.code
            message = "HTTP %s" % exc.code
            if exc.headers:
                retry_after = exc.headers.get("Retry-After")
            if exc.code not in RETRY_STATUS:
                raise RuntimeError("请求失败（不可重试）：%s" % message)
        except (OSError, ValueError) as exc:
            message = "%s: %s" % (type(exc).__name__, exc)

        if attempts >= cfg["max_retries"]:
            raise RuntimeError("请求失败，已尝试 %d 次：%s" % (attempts, message))

        wait = min(120.0, cfg["backoff_base_seconds"] * (2.0 ** (attempts - 1))) + random.uniform(0, 1)
        if retry_after:
            try:
                wait = max(wait, float(retry_after))
            except (TypeError, ValueError):
                pass
        logger.warning("    %s，%.1f 秒后重试（第 %d/%d 次）", message, wait, attempts, cfg["max_retries"])
        time.sleep(wait)


class NoticeParser(HTMLParser):
    """提取公告标题、正文纯文本和附件链接。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.links = []
        self.title_parts = []
        self._skip_depth = 0
        self._title_flag = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self._title_flag = True
        if tag in ("script", "style"):
            self._skip_depth += 1
        if tag in ("p", "div", "br", "tr", "li", "h1", "h2", "h3"):
            self.parts.append("\n")
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])

    def handle_endtag(self, tag):
        if tag == "title":
            self._title_flag = False
        if tag in ("script", "style") and self._skip_depth:
            self._skip_depth -= 1
        if tag in ("p", "div", "tr", "li", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip_depth:
            return
        text = data.strip()
        if not text:
            return
        self.parts.append(text)
        if self._title_flag:
            self.title_parts.append(text)

    def text(self):
        lines = [re.sub(r"\s+", " ", line).strip() for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line)

    def title(self):
        return re.sub(r"\s+", " ", " ".join(self.title_parts)).strip()


CN_NUM = "[一二三四五六七八九十百零]+"
PARA_RE = re.compile(r"^（(%s)）\s*(.+)$" % CN_NUM)
DATE_RE = re.compile(r"发布时间[：:]\s*(\d{4}-\d{2}-\d{2})")
NO_RE = re.compile(r"(?:[\u4e00-\u9fa5]{2,10})?[〔\[](\d{4})[〕\]]\s*第?\s*(\d+)\s*号")
PRODUCT_RE = re.compile(r"销售的(.+?)[，,]\s*其中")
ITEM_RE = re.compile(r"其中(.{1,200}?)(?:不符合|符合)")


def clean_product(phrase):
    phrase = phrase.strip("，,、 。")
    phrase = re.sub(r"^的+", "", phrase)
    phrase = re.sub(r"^[、,，]+", "", phrase)
    return phrase.strip()


def parse_notice(text, title, url, fetched_at):
    """从公告正文抽取不合格样品记录；不推断、不补造字段。"""
    date_match = DATE_RE.search(text)
    notice_date = date_match.group(1) if date_match else ""
    no_match = NO_RE.search(title + " " + text[:500])
    notice_no = no_match.group(0) if no_match else ""

    records = []
    for line in text.splitlines():
        match = PARA_RE.match(line)
        if not match:
            continue
        paragraph = match.group(2).strip()
        if not paragraph:
            continue
        product_match = PRODUCT_RE.search(paragraph)
        item_match = ITEM_RE.search(paragraph)
        product_name = clean_product(product_match.group(1)) if product_match else ""
        item_name = item_match.group(1).strip(" ，,") if item_match else ""
        conclusion_start = paragraph.find("其中")
        conclusion = paragraph[conclusion_start:] if conclusion_start >= 0 else paragraph
        records.append({
            "notice_title": title,
            "notice_no": notice_no,
            "notice_date": notice_date,
            "announced_product_name": product_name,
            "item_name": item_name,
            "detected_value": "",
            "standard_limit": "",
            "notice_conclusion": conclusion[:500],
            "source_url": url,
            "source_record_key": "%s#%s" % (url, match.group(1)),
            "content_hash": content_hash(paragraph),
            "raw_text": paragraph,
            "extraction_status": "OK" if product_name and item_name else "PARTIAL",
            "fetched_at": fetched_at,
        })

    if not records:
        body = "\n".join(line for line in text.splitlines() if len(line) > 20)[:500]
        records.append({
            "notice_title": title,
            "notice_no": notice_no,
            "notice_date": notice_date,
            "announced_product_name": "",
            "item_name": "",
            "detected_value": "",
            "standard_limit": "",
            "notice_conclusion": "",
            "source_url": url,
            "source_record_key": url,
            "content_hash": content_hash(text),
            "raw_text": body,
            "extraction_status": "NO_STRUCTURED_ROWS",
            "fetched_at": fetched_at,
        })
    return records


def load_seen(path):
    seen = set()
    if not path.exists():
        return seen
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                seen.add(json.loads(line)["content_hash"])
            except (ValueError, KeyError):
                continue
    return seen


def apply_overrides(cfg, args):
    if args.urls:
        cfg["announcement_urls"] = [u.strip() for u in args.urls.split(",") if u.strip()]
    if args.delay is not None:
        cfg["delay_seconds"] = max(0.0, args.delay)
    if args.output_dir:
        cfg["output_dir"] = args.output_dir
    return cfg


def parse_args():
    parser = argparse.ArgumentParser(
        description="采集市场监管总局食品抽检通报，按段落抽取不合格样品记录（只客观转引）"
    )
    parser.add_argument("--config", help="配置文件路径，默认 crawler/samr_config.json")
    parser.add_argument("--urls", help="逗号分隔的公告 URL，覆盖配置中的清单")
    parser.add_argument("--max-notices", type=int, help="本次最多处理几条公告，0 表示不限")
    parser.add_argument("--delay", type=float, help="请求最小间隔（秒）")
    parser.add_argument("--output-dir", help="输出目录，默认 crawler/output_samr")
    parser.add_argument("--reset", action="store_true", help="清空断点/汇总/结果，保留原始页面缓存")
    parser.add_argument("--log-level", default="INFO", help="日志级别：DEBUG/INFO/WARNING/ERROR")
    return parser.parse_args()


def main():
    args = parse_args()
    config_path = Path(args.config).resolve() if args.config else (SCRIPT_DIR / "samr_config.json")
    cfg = apply_overrides(load_config(config_path), args)

    out_dir = resolve_path(cfg["output_dir"])
    pages_dir = out_dir / "raw" / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    logger = setup_logger(out_dir, args.log_level)

    state_path = out_dir / "state.json"
    summary_path = out_dir / "crawl_summary.json"
    records_path = out_dir / "inspections.jsonl"
    paths = {"out": out_dir, "pages": pages_dir, "state": state_path,
             "summary": summary_path, "records": records_path}

    logger.info("=" * 64)
    logger.info("市场监管总局抽检公告采集器")
    logger.info("配置文件：%s", config_path)
    logger.info("输出目录：%s", out_dir)
    logger.info("公告数：%d；请求间隔：%.1f 秒", len(cfg["announcement_urls"]), cfg["delay_seconds"])
    logger.info("=" * 64)

    if args.reset:
        for path in (state_path, summary_path, records_path):
            if path.exists():
                path.unlink()
        logger.info("已重置断点/汇总/结果（保留 raw/pages 页面缓存）")

    state = read_json(state_path) if state_path.exists() and not args.reset else {}
    done_urls = set(state.get("done_urls", []))
    seen = load_seen(records_path)

    summary = {
        "started_at": now_str(),
        "finished_at": None,
        "urls_total": len(cfg["announcement_urls"]),
        "urls_processed": 0,
        "notices_done": 0,
        "records_total": 0,
        "new_records": 0,
        "duplicates": 0,
        "failed_urls": 0,
        "errors": {},
        "output_dir": str(out_dir),
    }

    had_error = False
    last_request_at = None
    max_notices = int(args.max_notices or 0)

    try:
        for index, url in enumerate(cfg["announcement_urls"], 1):
            if max_notices and summary["urls_processed"] >= max_notices:
                logger.info("达到本次上限 %d 条公告，停止", max_notices)
                break
            if url in done_urls:
                logger.info("[%d/%d] 已完成，跳过：%s", index, len(cfg["announcement_urls"]), url)
                continue

            page_file = pages_dir / ("notice_%s.html" % hashlib.sha1(url.encode("utf-8")).hexdigest()[:16])
            try:
                if page_file.exists():
                    html = page_file.read_text(encoding="utf-8", errors="replace")
                    attempts, status = 0, 200
                    logger.info("[%d/%d] 页面缓存命中：%s", index, len(cfg["announcement_urls"]), page_file.name)
                else:
                    wait_for_delay(last_request_at, cfg["delay_seconds"])
                    html, attempts, status = http_get_text(url, cfg, logger)
                    last_request_at = time.time()
                    page_file.write_text(html, encoding="utf-8")

                parser = NoticeParser()
                parser.feed(html)
                title = parser.title() or Path(urllib.parse.urlparse(url).path).stem
                fetched_at = datetime.fromtimestamp(page_file.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                keywords = cfg.get("title_keywords") or []
                if keywords and not any(word in title for word in keywords):
                    logger.info("标题不含关键词，跳过结构化：%s", title[:60])
                    records = []
                else:
                    records = parse_notice(parser.text(), title, url, fetched_at)

                new_count = 0
                duplicate_count = 0
                with records_path.open("a", encoding="utf-8") as fh:
                    for record in records:
                        if record["content_hash"] in seen:
                            duplicate_count += 1
                            continue
                        seen.add(record["content_hash"])
                        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                        new_count += 1

                done_urls.add(url)
                summary["urls_processed"] += 1
                summary["notices_done"] += 1
                summary["records_total"] += len(records)
                summary["new_records"] += new_count
                summary["duplicates"] += duplicate_count
                state["done_urls"] = sorted(done_urls)
                state["updated_at"] = now_str()
                write_json(state_path, state)
                write_json(summary_path, summary)
                logger.info("[%d/%d] 完成：%s；抽取 %d 条（新增 %d，重复 %d）",
                            index, len(cfg["announcement_urls"]), title[:40], len(records), new_count, duplicate_count)
            except KeyboardInterrupt:
                raise
            except Exception as exc:
                had_error = True
                summary["failed_urls"] += 1
                summary["errors"][url] = str(exc)
                logger.error("[%d/%d] 公告处理失败：%s；%s", index, len(cfg["announcement_urls"]), url, exc)
    except KeyboardInterrupt:
        logger.warning("收到中断信号，正在保存断点...")
        return 130
    finally:
        summary["finished_at"] = now_str()
        write_json(state_path, state)
        write_json(summary_path, summary)
        logger.info("-" * 64)
        logger.info("采集结束：新增记录 %d 条，累计 %d 条", summary["new_records"], len(seen))
        logger.info("原始页面：%s", pages_dir)
        logger.info("结构化结果：%s", records_path)

    return 1 if had_error else 0


if __name__ == "__main__":
    sys.exit(main())
