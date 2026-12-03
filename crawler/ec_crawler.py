#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
电商公开详情页采集器（阶段二数据源 3，京东等）

定位：
    补充源，不是主力采集源。只处理人工确认过的公开商品详情页 URL 清单，
    不做站内搜索、不登录、不绕验证码、不使用代理、不高频并发。

用途：
    把人工挑选的公开商品页 HTML 原样留痕，并尽力从静态文本里抽取
    产品名称/品牌/配料文本；配料是图片或动态渲染时如实标记为缺失，
    留给后续人工补录，不推断、不编造。

用法：
    python crawler/ec_crawler.py --help
    python crawler/ec_crawler.py --max-products 2 --delay 10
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
import urllib.robotparser
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

DEFAULT_CONFIG = {
    "products": [
        {
            "url": "https://item.m.jd.com/product/4825006.html",
            "site": "京东",
            "note": "乐事薯片礼盒（人工挑选的公开商品页示例）",
        }
    ],
    "delay_seconds": 10.0,
    "timeout_seconds": 30,
    "max_retries": 3,
    "backoff_base_seconds": 5.0,
    "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1 (SnackDB-CourseProject/1.0; student course project; contact: your-email@example.com)",
    "output_dir": "output_ec",
    "max_products": 50,
}

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}
GENERIC_TITLES = ("京东(JD.COM)-正品低价", "京东-正品低价", "正品低价、品质保障")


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
    if not cfg.get("products"):
        raise ValueError("config.json 中的 products 不能为空")
    return cfg


def resolve_path(value):
    path = Path(value)
    return path if path.is_absolute() else (SCRIPT_DIR / path)


def setup_logger(out_dir, level):
    logger = logging.getLogger("ec_crawler")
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


def robots_allows(url, cfg, logger, cache):
    """尽量遵守 robots.txt；取不到时只警告，因为 URL 是人工挑选的。"""
    parsed = urllib.parse.urlparse(url)
    root = "%s://%s" % (parsed.scheme, parsed.netloc)
    if root in cache:
        return cache[root]

    robots_url = root + "/robots.txt"
    parser = urllib.robotparser.RobotFileParser()
    parser.set_url(robots_url)
    try:
        request = urllib.request.Request(robots_url, headers={"User-Agent": cfg["user_agent"]})
        with urllib.request.urlopen(request, timeout=min(10, cfg["timeout_seconds"])) as response:
            body = response.read(200000).decode("utf-8", errors="replace")
        if "<html" in body[:500].lower():
            raise ValueError("robots.txt 返回了 HTML 页面")
        parser.parse(body.splitlines())
        cache[root] = parser
        result = parser.can_fetch(cfg["user_agent"], url)
        if not result:
            logger.warning("robots.txt 不允许访问该路径，跳过：%s", url)
        return result
    except Exception as exc:
        logger.warning("robots.txt 不可用（%s）；该 URL 为人工挑选，继续单次访问：%s", exc, url)
        cache[root] = None
        return True


def http_get_text(url, cfg, logger):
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


class ProductPageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts = []
        self.meta = {}
        self.parts = []
        self._skip_depth = 0
        self._title_flag = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self._title_flag = True
        if tag == "meta" and attrs.get("name"):
            self.meta[attrs["name"].lower()] = attrs.get("content", "")
        if tag in ("script", "style"):
            self._skip_depth += 1
        if tag in ("p", "div", "br", "tr", "li", "h1", "h2", "h3", "td"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._title_flag = False
        if tag in ("script", "style") and self._skip_depth:
            self._skip_depth -= 1
        if tag in ("p", "div", "tr", "li", "h1", "h2", "h3", "td"):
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

    def title(self):
        return re.sub(r"\s+", " ", " ".join(self.title_parts)).strip()

    def text(self):
        lines = [re.sub(r"\s+", " ", line).strip() for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line)


INGREDIENT_RE = re.compile(r"配料(?:表)?\s*[:：]?\s*(.{1,500})")
BRAND_RE = re.compile(r"品牌[:：]\s*([^\s,，。]{1,40})")


def clean_title(title):
    result = re.sub(r"[【\[].*?[】\]]", "", title).strip()
    result = re.sub(r"\s*[-|]\s*(京东|JD\.COM|京东商城).*$", "", result, flags=re.I)
    result = re.sub(r"\s*【.*$", "", result).strip()
    result = re.sub(r"[.…]{2,}$", "", result).strip()
    return result[:200]


def parse_product(html, url, item, fetched_at, http_status, raw_file):
    parser = ProductPageParser()
    parser.feed(html)
    page_title = parser.title()
    text = parser.text()
    is_generic = any(word in page_title for word in GENERIC_TITLES)

    product_name = clean_title(page_title) if not is_generic else ""
    if not product_name:
        product_name = item.get("note", "").strip()

    brand = ""
    brand_match = BRAND_RE.search(text) or BRAND_RE.search(parser.meta.get("keywords", ""))
    if brand_match:
        brand = brand_match.group(1)

    ingredients = ""
    ingredient_match = INGREDIENT_RE.search(text)
    if ingredient_match:
        ingredients = ingredient_match.group(1).strip(" ，,;；")

    if is_generic or len(text) < 200:
        status = "BLOCKED_OR_DYNAMIC"
    elif ingredients:
        status = "OK_WITH_INGREDIENTS"
    else:
        status = "NO_INGREDIENTS_IN_STATIC_HTML"

    return {
        "source_url": url,
        "site": item.get("site", ""),
        "page_title": page_title[:300],
        "product_name": product_name,
        "brand": brand,
        "ingredients_text": ingredients,
        "extraction_status": status,
        "http_status": http_status,
        "content_hash": hashlib.sha256(html.encode("utf-8", errors="replace")).hexdigest(),
        "source_record_key": hashlib.sha1(url.encode("utf-8")).hexdigest(),
        "raw_file": str(raw_file),
        "note": item.get("note", ""),
        "fetched_at": fetched_at,
    }


def load_seen(path):
    seen = set()
    if not path.exists():
        return seen
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    seen.add(json.loads(line)["source_record_key"])
                except (ValueError, KeyError):
                    continue
    return seen


def apply_overrides(cfg, args):
    if args.delay is not None:
        cfg["delay_seconds"] = max(0.0, args.delay)
    if args.output_dir:
        cfg["output_dir"] = args.output_dir
    if args.max_products is not None:
        cfg["max_products"] = max(0, args.max_products)
    return cfg


def parse_args():
    parser = argparse.ArgumentParser(
        description="电商公开详情页采集器：人工 URL 清单 + 限速访问 + 原始 HTML 留痕"
    )
    parser.add_argument("--config", help="配置文件路径，默认 crawler/ec_config.json")
    parser.add_argument("--max-products", type=int, help="本次最多处理几个 URL，0 表示不限")
    parser.add_argument("--delay", type=float, help="请求最小间隔（秒），建议 >= 10")
    parser.add_argument("--output-dir", help="输出目录，默认 crawler/output_ec")
    parser.add_argument("--reset", action="store_true", help="清空断点/汇总/结果，保留原始页面缓存")
    parser.add_argument("--log-level", default="INFO", help="日志级别：DEBUG/INFO/WARNING/ERROR")
    return parser.parse_args()


def main():
    args = parse_args()
    config_path = Path(args.config).resolve() if args.config else (SCRIPT_DIR / "ec_config.json")
    cfg = apply_overrides(load_config(config_path), args)

    out_dir = resolve_path(cfg["output_dir"])
    pages_dir = out_dir / "raw" / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    logger = setup_logger(out_dir, args.log_level)

    state_path = out_dir / "state.json"
    summary_path = out_dir / "crawl_summary.json"
    records_path = out_dir / "ec_products.jsonl"

    logger.info("=" * 64)
    logger.info("电商公开详情页采集器（人工 URL 清单 / 补充源）")
    logger.info("配置文件：%s", config_path)
    logger.info("输出目录：%s", out_dir)
    logger.info("页面数：%d；请求间隔：%.1f 秒", len(cfg["products"]), cfg["delay_seconds"])
    logger.warning("仅访问人工确认的公开商品页；不登录、不绕验证码、不使用代理、不高频抓取")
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
        "urls_total": len(cfg["products"]),
        "urls_processed": 0,
        "new_records": 0,
        "duplicates": 0,
        "failed_urls": 0,
        "skipped_by_robots": 0,
        "errors": {},
        "output_dir": str(out_dir),
    }

    had_error = False
    last_request_at = None
    robots_cache = {}
    max_products = int(cfg.get("max_products") or 0)

    try:
        for index, item in enumerate(cfg["products"], 1):
            if max_products and summary["urls_processed"] >= max_products:
                logger.info("达到本次上限 %d 个页面，停止", max_products)
                break
            url = item.get("url", "")
            if not url:
                continue
            if url in done_urls:
                logger.info("[%d/%d] 已完成，跳过：%s", index, len(cfg["products"]), url)
                continue

            key = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
            page_file = pages_dir / ("product_%s.html" % key)
            try:
                if not robots_allows(url, cfg, logger, robots_cache):
                    summary["skipped_by_robots"] += 1
                    continue

                if page_file.exists():
                    html = page_file.read_text(encoding="utf-8", errors="replace")
                    status = 200
                    logger.info("[%d/%d] 页面缓存命中：%s", index, len(cfg["products"]), page_file.name)
                else:
                    wait_for_delay(last_request_at, cfg["delay_seconds"])
                    html, attempts, status = http_get_text(url, cfg, logger)
                    last_request_at = time.time()
                    page_file.write_text(html, encoding="utf-8")

                fetched_at = datetime.fromtimestamp(page_file.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                record = parse_product(html, url, item, fetched_at, status, page_file.name)
                if key in seen:
                    summary["duplicates"] += 1
                    logger.info("[%d/%d] 重复，跳过写入：%s", index, len(cfg["products"]), url)
                else:
                    with records_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                    seen.add(key)
                    summary["new_records"] += 1

                done_urls.add(url)
                summary["urls_processed"] += 1
                state["done_urls"] = sorted(done_urls)
                state["updated_at"] = now_str()
                write_json(state_path, state)
                write_json(summary_path, summary)
                logger.info("[%d/%d] 完成：%s；状态 %s；产品名 %s",
                            index, len(cfg["products"]), url[:70], record["extraction_status"], record["product_name"][:50])
            except KeyboardInterrupt:
                raise
            except Exception as exc:
                had_error = True
                summary["failed_urls"] += 1
                summary["errors"][url] = str(exc)
                logger.error("[%d/%d] 页面处理失败：%s；%s", index, len(cfg["products"]), url, exc)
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
