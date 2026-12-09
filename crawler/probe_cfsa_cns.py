#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探测：能否用官方 GB 2760-2024 数据库（CFSA）补齐 biz_additive 的空 CNS 号。

只读探测，不改数据库。产出两份文件：
  database/cfsa_gb2760_2024_additives.csv  官方 292 条添加剂字典（名称/CNS/INS/功能/URL）
  database/cfsa_cns_match_proposal.csv     94 条空 CNS 的匹配建议（含匹配方式与证据 URL）

数据源：https://gb2760.cfsa.net.cn/addtives.html （国家卫健委食品安全国家标准审评委员会秘书处）
用法：python crawler/probe_cfsa_cns.py /tmp/snack_additives.tsv
"""

import csv
import html
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE = "https://gb2760.cfsa.net.cn"
LIST_URL = BASE + "/addtives.html"
UA = {"User-Agent": "Mozilla/5.0 (compatible; snack-project-cns-probe/1.0)"}
ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "database"


def fetch(url, retry=2):
    last = None
    for i in range(retry + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.4 * (i + 1))
    raise last


def clean(text):
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).replace("\u3000", " ").strip()


def field(page, label):
    m = re.search(
        r"<th[^>]*>\s*" + re.escape(label) + r"\s*</th>\s*<td[^>]*>(.*?)</td>",
        page,
        re.S,
    )
    return clean(m.group(1)) if m else ""


def norm(name):
    """名称标准化：全角→半角、去空白与引号，保留括号主名前半段。"""
    s = html.unescape(name or "").strip().lower()
    s = s.replace("（", "(").replace("）", ")").replace("，", ",")
    s = re.sub(r"\s+", "", s)
    s = s.replace("'", "").replace("’", "").replace("－", "-")
    s = re.sub(r"\(包括.*$", "", s)
    return s


def index_key(name):
    """更宽松的索引键：只保留中文/字母/数字，去掉括号及标点。"""
    s = norm(name)
    s = re.sub(r"\(.*?\)", "", s)
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", s)


def crawl_official():
    page = fetch(LIST_URL)
    ids = sorted({int(x) for x in re.findall(r"/addtives/faid/(\d+)\.html", page)})
    print(f"官方列表页发现 {len(ids)} 个添加剂详情页", flush=True)
    rows = []

    def one(fid):
        url = f"{BASE}/addtives/faid/{fid}.html"
        p = fetch(url)
        return {
            "id": fid,
            "name": field(p, "中文名称"),
            "cns": field(p, "CNS"),
            "ins": field(p, "INS"),
            "func": field(p, "功能"),
            "url": url,
        }

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(one, i): i for i in ids}
        for idx, fut in enumerate(as_completed(futures), 1):
            try:
                rows.append(fut.result())
            except Exception as exc:  # noqa: BLE001
                print(f"  [warn] faid={futures[fut]}: {exc}", flush=True)
            if idx % 50 == 0:
                print(f"  已抓 {idx}/{len(ids)}", flush=True)

    rows.sort(key=lambda r: r["id"])
    target = OUT_DIR / "cfsa_gb2760_2024_additives.csv"
    with target.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["faid", "中文名称", "CNS", "INS", "功能", "URL"])
        for r in rows:
            w.writerow([r["id"], r["name"], r["cns"], r["ins"], r["func"], r["url"]])
    print(f"官方字典已写入 {target}（{len(rows)} 条）", flush=True)
    return rows


def match(official, local_file):
    by_name, by_key, by_ins = {}, {}, {}
    for r in official:
        if r["name"]:
            by_name.setdefault(norm(r["name"]), []).append(r)
            by_key.setdefault(index_key(r["name"]), []).append(r)
        if r["ins"] and r["ins"] not in ("—", "-", "--"):
            for part in re.split(r"[,，]", r["ins"]):
                p = part.strip().lower().replace("(", "").replace(")", "")
                if p:
                    by_ins.setdefault(p, []).append(r)

    locals_ = []
    with open(local_file, encoding="utf-8-sig") as f:
        for line in f:
            cols = line.rstrip("\n").split("\t")
            if len(cols) >= 4:
                locals_.append(cols[:4])

    out = []
    for aid, name, ins, func in locals_:
        n, k = norm(name), index_key(name)
        candidates, how = [], ""
        if n in by_name:
            candidates, how = by_name[n], "精确名称"
        elif k and k in by_key:
            candidates, how = by_key[k], "标准化名称"
        else:
            # 包含匹配：项目名与官方名互相包含（长度差不能太大）
            for r in official:
                rn = norm(r["name"])
                if rn and (n in rn or rn in n) and abs(len(n) - len(rn)) <= 12:
                    candidates.append(r)
            if candidates:
                how = "包含匹配(需人工确认)"
            elif ins and ins.lower() in by_ins:
                candidates, how = by_ins[ins.lower()], "INS 辅助匹配(需人工确认)"

        uniq = {r["id"]: r for r in candidates}
        cns_hits = [r for r in uniq.values() if r["cns"] and r["cns"] not in ("—", "-")]
        best = cns_hits[0] if len(cns_hits) == 1 else (uniq.get(list(uniq)[0]) if uniq else None)
        out.append(
            {
                "id": aid,
                "name": name,
                "ins": ins,
                "func": func,
                "how": how if uniq else "未匹配",
                "official": best["name"] if best else "",
                "official_cns": best["cns"] if best else "",
                "official_ins": best["ins"] if best else "",
                "official_func": best["func"] if best else "",
                "url": best["url"] if best else "",
                "n_candidates": len(uniq),
            }
        )
    return out


def main():
    local_file = sys.argv[1] if len(sys.argv) > 1 else "/tmp/snack_additives.tsv"
    official = crawl_official()
    rows = match(official, local_file)
    target = OUT_DIR / "cfsa_cns_match_proposal.csv"
    with target.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    empty = [r for r in rows if not r["how"].startswith("未") and r["id"]]
    # 只统计原本 CNS 为空的（本地文件没有 cns 列，用已知 8 条有 CNS 的名称排除）
    known = {"山梨酸钾", "柠檬黄", "特丁基对苯二酚", "三氯蔗糖", "单硬脂酸甘油酯", "大豆磷脂", "5'-呈味核苷酸二钠", "脱氢乙酸钠"}
    todo = [r for r in empty if r["name"] not in known]
    with_cns = [r for r in todo if r["official_cns"]]
    exact = [r for r in with_cns if r["how"] in ("精确名称", "标准化名称")]

    print("\n===== 结果摘要 =====")
    print(f"本地添加剂 {len(rows)} 条；官方字典 {len(official)} 条")
    print(f"原本 CNS 为空 {len(todo)} 条：匹配到官方条目 {len(todo)} 条中的 {len(empty)} 条（含已有）")
    print(f"其中可拿到 CNS 号 {len(with_cns)} 条；精确/标准化名称匹配 {len(exact)} 条")
    print(f"明细：{target}")
    for r in with_cns[:15]:
        print(f"  {r['name']:<16} -> {r['official_cns']:<10} {r['how']:<12} {r['official']}")


if __name__ == "__main__":
    main()
