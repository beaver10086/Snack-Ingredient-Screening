#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段四 T1：配料解析器骨架（离线，Python 标准库实现）

数据流：
    biz_label.ingredient_text（中文配料原文）
      -> preprocess        去尾部元数据、全角转半角、去 OCR 噪声
      -> parse_segment     顶层按分隔符切分 + 括号递归展开
      -> match_ingredient  标准名/别名最长匹配，未命中置 PENDING
      -> 生成 SQL（父项先插、LAST_INSERT_ID 取父 id）
      -> 事务写入 biz_product_ingredient

幂等设计：
    已存在明细行的 label 直接跳过（按 label_id 去重查询）。
    表内 uk_label_position(label_id, position_no) 是第二道防线。
    重跑不会重复插入，也不会重复记日志。

用法：
    python crawler/parse_ingredients.py --dry-run          # 只预览统计，不写文件
    python crawler/parse_ingredients.py --sql-only         # 生成 SQL，不执行
    python crawler/parse_ingredients.py --limit 5          # 只处理前 5 条标签
    python crawler/parse_ingredients.py --label-id 101,102 # 指定标签
    python crawler/parse_ingredients.py                    # 生成并执行入库

范围说明（T1 骨架）：
    本版本完成"管道打通 + 一层括号递归 + 精确/别名匹配"。
    以下能力按 T2~T8 迭代增强，当前为简化实现：
      - T2 文本预处理的完整规则（元数据关键词表、OCR 噪声判定）
      - T3 多层嵌套、无括号"含xxx"写法
      - T4 词典规模化（当前仅用库内 31 标准名 + 15 别名）
      - T5 添加剂识别（INS/E 号、类别前缀细化）
      - T6 含量符号 ≤/≥ 的完整解析
      - T7 致敏原识别与交叉校验

依赖：无第三方包。调用同机 mysql.exe 读写数据库。
"""

import argparse
import datetime as dt
import os
import re
import subprocess
from difflib import SequenceMatcher

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
# 数据库连接配置：优先读环境变量，未设置时保持原开发机默认值，
# 因此其他成员不配置也能照常运行；换机只需设置环境变量或传命令行参数。
MYSQL = os.environ.get("SNACK_MYSQL", r"D:\MySQL\mysql-8.0.29-winx64\bin\mysql.exe")
DB = os.environ.get("SNACK_DB", "snack_ingredient_screening")
DB_HOST = os.environ.get("SNACK_DB_HOST", "127.0.0.1")
DB_PORT = os.environ.get("SNACK_DB_PORT", "3307")
DB_USER = os.environ.get("SNACK_DB_USER", "root")
DB_PASSWORD = os.environ.get("SNACK_DB_PASSWORD", "")
SQL_FILE = os.path.join(ROOT, "database", "parse_generated.sql")

PARSER_VERSION = "parser-v1.0"

# 顶层配料分隔符（半角/全角逗号、顿号、分号）
SEPARATORS = "、,，;；"

# 尾部元数据关键词：从第一个命中处截断，避免把"致敏物质提示"等当配料
META_PATTERN = re.compile(
    r"(致敏物质|致敏原|过敏原|产品标准号|执行标准|生产许可证|许可证号|"
    r"保质期|贮存条件|贮存方法|保存方法|生产日期|产品类型|"
    r"营养成分表|营养素参考值|净含量|规格|配料表|本品|生产商|制造商|经销商|"
    r"地址|电话|服务热线|消费者热线|热线|原产国|产地|"
    r"食品名称|辐照信息|开袋即食|如对以上|中国大陆地区|"
    r"此生产线|本生产线|同线生产|可能含|含有微量)")


# 尾部残句：清洗后仍粘连在末尾的整句说明，直接判为噪声
TAIL_NOISE = re.compile(
    r"(如对以上|请慎食用|请勿食用|消费者热线|服务热线|营养成分表|营养素参考值|"
    r"贮存|保存|开袋即食|食品名称|产品标准代号|生产日期|委托单位|生产企业|"
    r"地址|邮编|净含量|保质期)")

# 占位表述：标签写"对应口味的色素""类别成分主料小麦粉"这类含糊说法，
# 无法落到具体配料，既非真配料也非噪声，单列一档避免污染映射率
PLACEHOLDER = re.compile(
    r"^(对应口味的?|类别成分|主料|辅料|其他添加|等)$|"
    r"(对应口味的?(色素|香精|调味料)|类别成分|主料)")


def is_placeholder(name):
    """标签中的含糊占位表述（"对应口味的色素"），无法归一，单独归类。"""
    return bool(PLACEHOLDER.search((name or "").strip()))

# 含量标注：可选比较符（含中文写法）+ 数字 + %
PERCENT_PATTERN = re.compile(
    r"[（(]?\s*(不低于|不少于|不高于|不超过|>=|≤|≥|<=|>|<|=)?\s*"
    r"(\d+(?:\.\d+)?)\s*%\s*[)）]?")

# 百分比比较符 -> 统一符号
REL_MAP = {
    "≥": ">=", "≤": "<=", "不低于": ">=", "不少于": ">=",
    "不高于": "<=", "不超过": "<=",
}

# 纯分组词：只是把后面的添加剂拢在一起，既不建行、也不占用嵌套层级
GROUP_WORDS = {
    "食品添加剂", "添加剂", "复配食品添加剂", "复合食品添加剂",
}

# 类别前缀词：这类词本身不是配料，只作为 declared_form 记录，不单独建行
CATEGORY_WORDS = {
    "食品添加剂", "添加剂", "复配食品添加剂", "复合食品添加剂",
    "防腐剂", "甜味剂", "膨松剂", "乳化剂", "增稠剂", "着色剂",
    "抗氧化剂", "酸度调节剂", "稳定剂", "抗结剂", "水分保持剂",
    "漂白剂", "护色剂", "酶制剂", "被膜剂", "消泡剂", "凝固剂",
    "增味剂", "面粉处理剂", "加工助剂", "营养强化剂",
    "复配乳化剂", "复配膨松剂", "复配增稠剂", "复配酸度调节剂",
    "复配水分保持剂", "复配营养强化剂", "复配防腐剂", "复配着色剂",
    "复合矿物质", "复合维生素",
    "食用香精", "食用香料", "香精香料", "复配调味料", "复合调味料",
    "食品用香精", "食用香精香料",
}

# 归一化时可剥掉的修饰前缀（按长度降序匹配）
STRIP_PREFIXES = ("食用", "食品用", "复配", "复合")

# 归一化时去除的括号注释，如"植物油(非转基因)"
BRACKET_NOTE = re.compile(r"[（(][^（()）]*[)）]")


# ---------------------------------------------------------------------------
# 数据库访问（与 clean_to_std.py / import_to_db.py 保持同一套写法）
# ---------------------------------------------------------------------------

def mysql_env():
    """有密码时通过 MYSQL_PWD 传给子进程，避免明文出现在命令行。"""
    if not DB_PASSWORD:
        return None
    env = dict(os.environ)
    env["MYSQL_PWD"] = DB_PASSWORD
    return env


def apply_db_args(args):
    """命令行参数覆盖环境变量；未传参数时保持当前值。"""
    global MYSQL, DB_HOST, DB_PORT, DB_USER, DB_PASSWORD
    if args.mysql:
        MYSQL = args.mysql
    if args.host:
        DB_HOST = args.host
    if args.port:
        DB_PORT = str(args.port)
    if args.user:
        DB_USER = args.user
    if args.password is not None:
        DB_PASSWORD = args.password


def mysql_query(sql, batched=True):
    """执行只读查询，返回文本输出。"""
    cmd = [MYSQL, "-h", DB_HOST, "-P", str(DB_PORT), "-u", DB_USER,
           "--default-character-set=utf8mb4", "-D", DB, "-e", sql]
    if batched:
        cmd.insert(5, "--batch")
        cmd.insert(6, "--raw")
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=mysql_env())
    if p.returncode != 0:
        raise RuntimeError("MySQL 查询失败: %s\nSQL: %s" % (p.stderr.strip(), sql[:200]))
    return p.stdout


def mysql_execute(sql):
    """执行 SQL 脚本（脚本内自带事务）。"""
    p = subprocess.run(
        [MYSQL, "-h", DB_HOST, "-P", str(DB_PORT), "-u", DB_USER,
         "--default-character-set=utf8mb4", "-D", DB],
        input=sql, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=mysql_env())
    if p.returncode != 0:
        raise RuntimeError("SQL 执行失败: %s" % p.stderr.strip())
    return p.stdout


def parse_rows(text, ncols):
    """解析 mysql --batch 的 TSV 输出（表头在第一行）。

    注意：mysql 对行尾空值不输出制表符，文本 strip 后行尾空列会整段消失，
    所以这里按 ncols 补齐，避免调用方按下标取列时越界。
    """
    rows = []
    for line in text.strip().split("\n")[1:]:
        if not line:
            continue
        parts = line.split("\t", ncols - 1)
        if len(parts) < ncols:
            parts += [""] * (ncols - len(parts))
        rows.append(["" if v == "NULL" else v for v in parts])
    return rows


def sql_str(v):
    if v is None:
        return "NULL"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def sql_num(v, digits=4):
    if v is None:
        return "NULL"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "NULL"
    if f != f:  # NaN
        return "NULL"
    return str(round(f, digits))


# ---------------------------------------------------------------------------
# T2（简版）：文本预处理
# ---------------------------------------------------------------------------

def has_chinese(s):
    return bool(re.search(r"[\u4e00-\u9fff]", s or ""))


def preprocess(text):
    """去尾部元数据、全角转半角、压缩空白。

    返回 (clean_text, truncated)：
      truncated=True 表示检测到元数据关键词并做了截断，原始文本可能不完整。
    """
    if not text:
        return "", False
    t = text.replace("\u3000", " ")
    # 全角括号/逗号/分号统一为半角，便于后续切分；方括号当作括号边界
    t = (t.replace("（", "(").replace("）", ")")
          .replace("，", ",").replace("；", ";").replace("：", ":")
          .replace("【", "(").replace("】", ")")
          .replace("[", "(").replace("]", ")"))
    # 半角/异体顿号（日文环境输入法常见）：U+FF64 ､、U+FE51 ﹑、U+FF0C
    # 这两种各影响 47 条标签，不统一会导致"全脂奶粉､低聚异麦芽糖"被当成一个配料
    t = t.replace("\uff64", "、").replace("\ufe51", "、").replace("\u60a4", "、")
    # 日文句号圈点 U+FF61 ｡ 与中文句号同级，作句末标点处理
    t = t.replace("\uff61", "。")
    t = re.sub(r"[\r\n\t]+", " ", t)
    # GB 标准名"单，双甘油脂肪酸酯"里的逗号是词内连接符，不是配料分隔符
    t = re.sub(r"单\s*,\s*双", "单双", t)
    # "添加量≥25%""含量不低于4.4%" 去掉修饰词，让百分比紧跟括号被识别为含量注记
    t = re.sub(r"(添加量|含量)(?=\s*(不低于|不少于|不高于|不超过|>=|≤|≥|<=|>|<|=)?\s*\d)", "", t)
    # OCR 产生的下划线噪声（"_小麦_粉"）
    t = re.sub(r"_+", "", t)
    # OCR 断字：中文中间的空白是排版/识别噪声，直接去掉（"乳 清粉" -> "乳清粉"）
    t = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+(?=[\u4e00-\u9fff])", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip()

    truncated = False
    m = META_PATTERN.search(t)
    if m:
        # 只在前半段就命中才认为是尾部元数据，避免误伤"含致敏原"这类正文
        head = t[:m.start()].strip(" ,;、.")
        if len(head) >= 4:
            t = head
            truncated = True
    return t.strip(" ,;、.。．·"), truncated


# ---------------------------------------------------------------------------
# T3（简版）：切分与括号展开
# ---------------------------------------------------------------------------

def split_top_level(text):
    """按顶层分隔符切分，括号内的分隔符不切。"""
    parts, buf, depth = [], [], 0
    for ch in text:
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch in SEPARATORS and depth == 0:
            seg = "".join(buf).strip()
            if seg:
                parts.append(seg)
            buf = []
        else:
            buf.append(ch)
    seg = "".join(buf).strip()
    if seg:
        parts.append(seg)
    return parts


def split_bracket(seg):
    """把 "主体(内部)" 拆成 (主体, 内部)；无括号时内部为空串。"""
    m = re.search(r"\(", seg)
    if not m:
        return seg.strip(), ""
    head = seg[:m.start()].strip()
    depth, end = 0, -1
    for i in range(m.start(), len(seg)):
        ch = seg[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                end = i
                break
    inner = seg[m.start() + 1:end] if end > 0 else seg[m.start() + 1:]
    return head, inner.strip()


def extract_percent(name):
    """从名称中提取含量标注，返回 (净名称, 百分比, 比较符)。"""
    pct, rel = None, None
    m = PERCENT_PATTERN.search(name)
    if m:
        raw_rel = m.group(1) or "="
        rel = REL_MAP.get(raw_rel, raw_rel)
        try:
            val = float(m.group(2))
            if 0 <= val <= 100:
                pct = val
        except ValueError:
            pct = None
        if pct is not None:
            name = (name[:m.start()] + name[m.end():]).strip()
    name = re.sub(r"\s+", " ", name).strip(" ,;、.。．·")
    return name, pct, rel


def is_category(name):
    """判断是否为类别前缀词（不建行，只作 declared_form）。"""
    n = re.sub(r"\s+", "", name or "")
    if not n:
        return False
    if n in CATEGORY_WORDS:
        return True
    # "食品添加剂"类词常带修饰，如"复配食品添加剂"
    return n.endswith("添加剂") and len(n) <= 8


INS_NOTE = re.compile(r"^(INS|E)\s*\d+[a-zA-Z]?$", re.I)
ASCII_WORD = re.compile(r"^[A-Za-z0-9\-\s'\./]+$")

# 加工工艺注记：出现在括号里但不是配料，不能展开成子行
PROCESS_NOTES = {
    "辐照", "非辐照", "辐照杀菌", "已辐照", "巴氏杀菌", "高温杀菌",
    "冷冻干燥", "真空干燥", "非油炸", "油炸", "烘烤", "焙烤",
}


def is_alias_note(inner):
    """括号内是英文名/缩写/INS 号/工艺注记（如 TBHQ、E322、辐照）时视为名称注记。

    这类括号不是子配料表，不能展开成子行，否则会把同一物质拆成父子两行。
    """
    s = (inner or "").strip()
    if not s:
        return False
    if s in PROCESS_NOTES:
        return True
    if has_chinese(s):
        return False
    if INS_NOTE.match(s):
        return True
    return len(s) <= 20 and bool(ASCII_WORD.match(s))


# ---------------------------------------------------------------------------
# T4/T5（简版）：名称归一化与词典匹配
# ---------------------------------------------------------------------------

def normalize_name(name):
    """归一化：去括号注释、去空格、剥修饰前缀。用于词典匹配比对。"""
    n = BRACKET_NOTE.sub("", name or "")
    n = re.sub(r"\s+", "", n)
    n = n.strip(" ,;、.-_")
    return n


def normalize_ins(code):
    """把 "INS 322" "E322" "e-322" 统一成 "322"（小写、无前缀无分隔）。"""
    c = re.sub(r"[\s\-_]", "", (code or "")).lower()
    c = re.sub(r"^(ins|e)", "", c)
    return c.strip(".")


# 原文直接写编码的形态：INS322 / E 621 / E322
INS_CODE = re.compile(r"^(?:ins|e)\s*[-_]?\s*(\d{2,4}[a-z]{0,3})$", re.I)

# 归一化名称时残留的修饰尾巴（"植物油․磷脂" 这类全角点分隔）
DOT_SPLIT = re.compile(r"[․·・]")


def load_dictionary():
    """加载标准配料、别名与添加剂索引。

    返回 (exact_map, alias_map, info_map, ins_map)：
      exact_map: 归一化标准名 -> ingredient_id
      alias_map: 归一化别名   -> ingredient_id
      info_map:  ingredient_id -> {std_name, type, is_allergen, allergen_type, additive_id}
      ins_map:   归一化 INS/E 号 -> additive_id（如 "322" / "500ii"）
    """
    exact, alias, info, ins_map = {}, {}, {}, {}

    rows = parse_rows(mysql_query(
        "SELECT id, std_name, ingredient_type, is_allergen, IFNULL(allergen_type,''), "
        "IFNULL(additive_id,0) FROM biz_ingredient WHERE deleted=0;"), 6)
    for r in rows:
        if not r[0].isdigit():
            continue
        iid = int(r[0])
        exact[normalize_name(r[1])] = iid
        info[iid] = {
            "std_name": r[1],
            "type": r[2],
            "is_allergen": r[3] == "1",
            "allergen_type": r[4],
            "additive_id": int(r[5]) if r[5].isdigit() else None,
        }

    rows = parse_rows(mysql_query(
        "SELECT alias_name, ingredient_id, alias_type FROM biz_ingredient_alias "
        "WHERE deleted=0;"), 3)
    for r in rows:
        if not r[1].isdigit():
            continue
        alias[normalize_name(r[0])] = int(r[1])

    # 添加剂 INS/E 号索引：原文直接写 "INS 322" "E621" 时靠它识别
    rows = parse_rows(mysql_query(
        "SELECT id, IFNULL(ins_no,'') FROM biz_additive WHERE deleted=0;"), 2)
    for r in rows:
        if not r[0].isdigit() or not r[1].strip():
            continue
        aid = int(r[0])
        code = normalize_ins(r[1])
        if code:
            ins_map[code] = aid
            # INS 500ii 同时登记主号 500，兼容只写大类的情况
            base = re.sub(r"[a-z]+$", "", code)
            if base and base != code:
                ins_map.setdefault(base, aid)
    return exact, alias, info, ins_map


# 未命中时的模糊匹配阈值：低于此值不猜，直接进待确认
FUZZY_FLOOR = 0.60
FUZZY_ACCEPT = 0.90      # 高置信模糊匹配仍标 PENDING，只在 fail_reason 里给出候选


def match_ingredient(raw_name, exact, alias, ins_map=None, info=None):
    """返回 (ingredient_id, status, confidence, fail_reason)。

    status:
      MAPPED      精确/别名命中
      PENDING     词典未收录（附候选与相似度，供人工确认）
      UNRECOGNIZED 噪声，不进入待确认队列
    """
    n = normalize_name(raw_name)
    if not n:
        return None, "UNRECOGNIZED", None, "预处理后名称为空"

    # 1) 标准名精确命中
    if n in exact:
        return exact[n], "MAPPED", 1.0, None

    # 2) 别名精确命中
    if n in alias:
        return alias[n], "MAPPED", 0.95, None

    # 3) 剥掉"食用/食品用"等修饰前缀再试
    for p in STRIP_PREFIXES:
        if n.startswith(p) and len(n) > len(p):
            trimmed = n[len(p):]
            if trimmed in exact:
                return exact[trimmed], "MAPPED", 0.90, None
            if trimmed in alias:
                return alias[trimmed], "MAPPED", 0.88, None

    # 4) 原文直接写 INS/E 号：先按添加剂号反查挂了该添加剂的配料
    if ins_map:
        m = INS_CODE.match(raw_name.strip()) or INS_CODE.match(n)
        if m:
            aid = ins_map.get(normalize_ins(m.group(1)))
            if aid and info:
                for iid, meta in info.items():
                    if meta.get("additive_id") == aid:
                        return iid, "MAPPED", 0.85, None
            return None, "PENDING", 0.0, "INS/E 号在添加剂库中未建档"

    # 5) 噪声判定：纯符号、单字碎片、明显残句，不入待确认队列
    if is_noise(n):
        return None, "UNRECOGNIZED", None, "疑似 OCR 噪声或残句"

    # 5b) 占位表述：标签写"对应口味的色素"这类含糊说法，无法归一
    if is_placeholder(n):
        return None, "UNRECOGNIZED", None, "标签为含糊占位表述，无法归一"

    # 6) 模糊匹配：只给候选和相似度，不自动判定，交人工确认
    best, best_score = None, 0.0
    for cand, cid in exact.items():
        if abs(len(cand) - len(n)) > 4:
            continue
        s = SequenceMatcher(None, n, cand).ratio()
        if s > best_score:
            best, best_score = cand, s
    if best and best_score >= FUZZY_FLOOR:
        hint = "词典未收录；最相近：%s(%.2f)，待人工确认" % (best, best_score)
        return None, "PENDING", round(best_score, 4), hint[:200]

    return None, "PENDING", 0.0, "词典未收录，待人工确认"


# 噪声特征：纯符号、切片残留的单字
NOISE_PATTERNS = (
    re.compile(r"^[≧≦≥≤<>=<>~～\-—_·\.。、,，;；*#]+$"),   # 纯符号
    re.compile(r"^[密辛酱汁粉粒片块条丝末丁]$"),             # 典型切分残片
)

# 单字本身即为合法配料的，不能当噪声（"鱼""蛋"在标签里就是完整配料名）
SINGLE_CHAR_OK = {"鱼", "蛋", "水", "盐", "糖", "油", "奶", "醋", "姜", "葱", "蒜", "茶"}


def is_noise(name):
    """判定是否属于解析噪声，这类不该进人工待确认队列。"""
    n = (name or "").strip()
    if not n:
        return True
    if n in SINGLE_CHAR_OK:
        return False
    for p in NOISE_PATTERNS:
        if p.match(n):
            return True
    # 常见残句前缀/片段
    if n in {"量约", "不低于", "不少于", "或", "及", "等", "配料表"}:
        return True
    # 尾部说明文字误入配料位（"如对以上配料有不良反应""消费者热线:400..."）
    if TAIL_NOISE.search(n):
        return True
    # 同一片段里混进电商文案/邮箱/广告语（多为清洗未尽的整段尾部文字）
    if len(n) > 40 and (re.search(r"@|www\.|http|™|®", n) or n.count(" ") > 5):
        return True
    return False


# ---------------------------------------------------------------------------
# 解析单条标签
# ---------------------------------------------------------------------------

def split_concatenated(name, exact, alias):
    """尝试把粘连的两个配料拆开（"蔗糖脂肪酸酯山梨酸钾" -> 蔗糖脂肪酸酯 + 山梨酸钾）。

    只在整段匹配不到时调用，取"最长前缀"，且要求**两段都能被词典命中**，
    否则宁可不拆——只按前缀拆会把"二氧化硅其他添加单双甘油脂肪酸酯"这类
    垃圾文本硬切成一个真配料加一段垃圾，反而制造假数据。
    """
    n = normalize_name(name)
    if len(n) < 4:
        return None
    keys = set(exact) | set(alias)
    for cut in range(len(n) - 2, 1, -1):
        head, tail = n[:cut], n[cut:]
        tail_clean = re.sub(r"^[0-9'’\-\.、,，:：()（）]+", "", tail)
        if head in keys and tail_clean in keys:
            return head, tail_clean
    return None


def parse_segment(seg, depth, parent_idx, rows, exact, alias, info=None, ins_map=None):
    """递归解析一个配料片段，解析结果追加到 rows。

    层级口径（与 test_data.sql 样例一致）：
      - 顶层配料 depth=1；
      - 实体父项建行时，子项 depth = 父项 depth + 1；
      - 「食品添加剂」这类纯分组词不建行、也不增层，其子项沿用当前深度；
      - 「防腐剂」这类类别词不建行，但计入一层，子项 depth+1。
    """
    # 先提取含量标注，避免 "小麦粉(≥40%)" 里的括号被当成子配料拆走
    seg, pct, rel = extract_percent(seg)
    head, inner = split_bracket(seg)
    name, pct2, rel2 = extract_percent(head)
    if pct is None and pct2 is not None:
        pct, rel = pct2, rel2
    name = name.strip()

    # "植物油․磷脂" 这类全角点分隔：拆成两个独立配料
    if DOT_SPLIT.search(name):
        pieces = [p.strip() for p in DOT_SPLIT.split(name) if p.strip()]
        if len(pieces) > 1:
            for p in pieces:
                parse_segment(p, depth, parent_idx, rows, exact, alias, info, ins_map)
            return

    form = None
    attach_parent = parent_idx

    if name and not is_category(name):
        iid, status, conf, fail = match_ingredient(name, exact, alias, ins_map, info)
        # 粘连拆分：整段匹配不到、但能切出"已知前缀 + 至少有意义的剩余"时拆成两个配料
        if status == "PENDING":
            pieces = split_concatenated(name, exact, alias)
            if pieces:
                for p in pieces:
                    parse_segment(p, depth, parent_idx, rows, exact, alias, info, ins_map)
                return
        rows.append({
            "raw_name": name[:200],
            "depth": depth,
            "parent_idx": parent_idx,
            "pct": pct,
            "rel": rel,
            "form": None,
            "ingredient_id": iid,
            "status": status,
            "confidence": conf,
            "fail_reason": fail,
        })
        attach_parent = len(rows) - 1
        child_depth = depth + 1
    elif name:
        # 类别词本身不建行：分组词不增层，其余类别词计一层
        form = name
        child_depth = depth if name in GROUP_WORDS else depth + 1
    else:
        # 括号内直接是内容（如 "(含xxx)"），层数不变
        child_depth = depth

    # 别名注记：括号内是同一物质的英文名/INS 编码，不展开成子行
    # 例外：纯 INS/E 号且该号能落到一个已知配料时，说明这是"类别(具体添加剂)"写法，
    # 需要把编码信息回填给父项，让 T5 能关联到添加剂知识库。
    if inner and is_alias_note(inner):
        if ins_map and rows and INS_CODE.match(inner.strip()):
            code = normalize_ins(INS_CODE.match(inner.strip()).group(1))
            if code in ins_map:
                rows[-1]["ins_code"] = code
        inner = ""

    if inner:
        sub_segs = split_top_level(inner)
        cleaned = []
        for s in sub_segs:
            s = re.sub(r"^(含|含有|添加)", "", s).strip()
            if s:
                cleaned.append(s)
        for s in cleaned:
            before = len(rows)
            parse_segment(s, child_depth, attach_parent, rows, exact, alias, info, ins_map)
            if form:
                # 类别前缀只标注直接子项，不能顺着递归传给孙辈
                for r in rows[before:]:
                    if r["form"] is None and r["depth"] == child_depth:
                        r["form"] = form


def parse_label(label_id, product_id, text, exact, alias, info=None, ins_map=None):
    """解析一条标签，返回明细行列表（未分配 position_no 前）。"""
    clean, truncated = preprocess(text)
    if not clean:
        return [], truncated

    parts = split_top_level(clean)
    rows = []
    for seg in parts:
        if seg:
            parse_segment(seg, 1, None, rows, exact, alias, info, ins_map)

    for i, r in enumerate(rows, 1):
        r["position_no"] = i
        r["label_id"] = label_id
        r["product_id"] = product_id
    return rows, truncated


# ---------------------------------------------------------------------------
# 生成 SQL
# ---------------------------------------------------------------------------

def build_sql(parsed, force=False):
    """parsed: [(label_id, product_id, rows)] -> SQL 文本 + 统计。

    force=True 时先清掉该 label 的旧明细再插入，用于词典升级后重解析。
    软删除不可用：uk_label_position(label_id, position_no) 会与旧行冲突。
    """
    lines = [
        "-- 阶段四配料解析结果，由 crawler/parse_ingredients.py 生成",
        "-- 解析器版本: %s%s" % (PARSER_VERSION, "（force 重解析）" if force else ""),
        "START TRANSACTION;",
        "",
    ]
    stats = {"rows": 0, "top": 0, "nested": 0, "mapped": 0,
             "pending": 0, "unrecognized": 0, "labels": 0}

    for label_id, product_id, rows in parsed:
        if not rows:
            continue
        stats["labels"] += 1
        lines.append("-- label_id=%d product_id=%d，共 %d 条明细"
                     % (label_id, product_id, len(rows)))
        if force:
            # parent_id 是自引用外键，必须先断开父子关系再删
            lines.append("UPDATE biz_product_ingredient SET parent_id=NULL "
                         "WHERE label_id=%d;" % label_id)
            lines.append("DELETE FROM biz_product_ingredient WHERE label_id=%d;" % label_id)
        var_of = {}   # rows 下标 -> 该行插入后的 LAST_INSERT_ID 变量名
        for idx, r in enumerate(rows):
            if r["parent_idx"] is not None:
                parent_expr = var_of.get(r["parent_idx"], "NULL")
            else:
                parent_expr = "NULL"
            lines.append(
                "INSERT INTO biz_product_ingredient "
                "(product_id,label_id,ingredient_id,parent_id,raw_name,position_no,"
                "depth_level,declared_percent,declared_relation,declared_form,"
                "map_status,map_confidence,parser_version,fail_reason) VALUES ("
                "%d,%d,%s,%s,%s,%d,%d,%s,%s,%s,%s,%s,%s,%s);"
                % (product_id, label_id,
                   r["ingredient_id"] if r["ingredient_id"] else "NULL",
                   parent_expr,
                   sql_str(r["raw_name"]),
                   r["position_no"], r["depth"],
                   sql_num(r["pct"], 2),
                   sql_str(r["rel"]),
                   sql_str(r["form"]),
                   sql_str(r["status"]),
                   sql_num(r["confidence"], 4),
                   sql_str(PARSER_VERSION),
                   sql_str(r["fail_reason"])))
            var = "@pi_%d_%d" % (label_id, r["position_no"])
            lines.append("SET %s = LAST_INSERT_ID();" % var)
            var_of[idx] = var

            stats["rows"] += 1
            if r["depth"] == 1:
                stats["top"] += 1
            else:
                stats["nested"] += 1
            if r["status"] == "MAPPED":
                stats["mapped"] += 1
            elif r["status"] == "PENDING":
                stats["pending"] += 1
            else:
                stats["unrecognized"] += 1
        lines.append("")

    lines.append("COMMIT;")
    return "\n".join(lines), stats


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def load_candidates(label_ids, limit, force=False):
    """取待解析标签：配料非空、未删除；默认再排除已解析过的。"""
    where = ["l.ingredient_text IS NOT NULL",
             "TRIM(l.ingredient_text) <> ''",
             "l.deleted = 0"]
    if not force:
        where.append("NOT EXISTS (SELECT 1 FROM biz_product_ingredient pi "
                     "WHERE pi.label_id = l.id AND pi.deleted = 0)")
    if label_ids:
        where.append("l.id IN (%s)" % ",".join(str(i) for i in label_ids))
    sql = ("SELECT l.id, l.product_id, l.ingredient_text FROM biz_label l "
           "WHERE " + " AND ".join(where) + " ORDER BY l.id")
    if limit:
        sql += " LIMIT %d" % limit
    return parse_rows(mysql_query(sql + ";"), 3)


PENDING_CSV = os.path.join(ROOT, "database", "待确认配料清单.csv")


def export_pending(parsed):
    """导出待确认配料清单（T8）：按出现频次降序，供人工确认后回写词典。

    输出 UTF-8 BOM 以便 Excel 直接打开不乱码；噪声（UNRECOGNIZED）不进清单。
    """
    agg = {}
    for label_id, product_id, rows in parsed:
        for r in rows:
            if r["status"] != "PENDING":
                continue
            key = r["raw_name"]
            a = agg.setdefault(key, {
                "count": 0, "conf": 0.0, "reason": r["fail_reason"] or "",
                "samples": set(),
            })
            a["count"] += 1
            if r["confidence"]:
                a["conf"] = max(a["conf"], r["confidence"])
            if len(a["samples"]) < 3:
                a["samples"].add(label_id)

    os.makedirs(os.path.dirname(PENDING_CSV), exist_ok=True)
    lines = ["序号,待确认配料名,出现次数,最高相似度,判定依据,示例label_id,"
             "人工确认标准名,确认后是否新增词典"]
    for i, (name, a) in enumerate(
            sorted(agg.items(), key=lambda kv: (-kv[1]["count"], kv[0])), 1):
        lines.append("%d,%s,%d,%.2f,%s,%s,," % (
            i,
            _csv_escape(name),
            a["count"],
            a["conf"],
            _csv_escape(a["reason"]),
            ";".join(str(x) for x in sorted(a["samples"])),
        ))
    with open(PENDING_CSV, "w", encoding="utf-8-sig", newline="") as f:
        f.write("\n".join(lines) + "\n")
    return len(agg), PENDING_CSV


def _csv_escape(s):
    s = (s or "").replace('"', '""')
    if any(c in s for c in ',"\n'):
        return '"%s"' % s
    return s


def main():
    ap = argparse.ArgumentParser(description="阶段四：配料表解析与结构化（幂等增量）")
    ap.add_argument("--dry-run", action="store_true", help="只统计预览，不写 SQL 文件、不执行")
    ap.add_argument("--sql-only", action="store_true", help="生成 SQL 文件，不执行")
    ap.add_argument("--limit", type=int, default=0, help="最多处理多少条标签（0=不限）")
    ap.add_argument("--label-id", default="", help="只处理指定标签，逗号分隔，如 101,102")
    ap.add_argument("--force", action="store_true",
                    help="重解析：先清除这些 label 的旧明细再插入（词典升级后使用）")
    ap.add_argument("--mysql", default=None, help="mysql.exe 路径（覆盖 SNACK_MYSQL）")
    ap.add_argument("--host", default=None, help="数据库主机（默认 127.0.0.1）")
    ap.add_argument("--port", default=None, help="数据库端口（默认 3307）")
    ap.add_argument("--user", default=None, help="数据库用户（默认 root）")
    ap.add_argument("--password", default=None, help="数据库密码（默认空）")
    args = ap.parse_args()
    apply_db_args(args)

    label_ids = [int(x) for x in re.split(r"[,\s]+", args.label_id.strip()) if x.isdigit()]

    exact, alias, info, ins_map = load_dictionary()
    print("词典: 标准名 %d 条 | 别名 %d 条 | 添加剂编码 %d 条"
          % (len(exact), len(alias), len(ins_map)))

    candidates = load_candidates(label_ids, args.limit, args.force)
    print("待解析标签: %d 条（%s）" % (
        len(candidates),
        "force 模式：含已解析过的" if args.force else "已跳过：配料为空或已解析过"))
    if not candidates:
        print("没有待解析标签（幂等：已全部处理过）。")
        return

    parsed, skipped_foreign, truncated_cnt = [], 0, 0
    for label_id_s, product_id_s, text in candidates:
        if not label_id_s.isdigit() or not product_id_s.isdigit():
            continue
        if not has_chinese(text):
            skipped_foreign += 1
            continue
        rows, truncated = parse_label(int(label_id_s), int(product_id_s),
                                     text, exact, alias, info, ins_map)
        if truncated:
            truncated_cnt += 1
        if rows:
            parsed.append((int(label_id_s), int(product_id_s), rows))

    total_rows = sum(len(r) for _, _, r in parsed)
    print("中文可解析: %d 条 | 纯外文跳过: %d 条 | 触发元数据截断: %d 条"
          % (len(parsed), skipped_foreign, truncated_cnt))
    print("生成明细行: %d" % total_rows)

    if not parsed:
        print("没有产出明细行。")
        return

    sql, stats = build_sql(parsed, force=args.force)
    mapped, pending, unrecognized = stats["mapped"], stats["pending"], stats["unrecognized"]
    denom = stats["rows"] or 1
    print("顶层: %d | 嵌套: %d" % (stats["top"], stats["nested"]))
    print("映射: MAPPED %d (%.1f%%) | PENDING %d | UNRECOGNIZED %d"
          % (mapped, 100.0 * mapped / denom, pending, unrecognized))

    # 未映射名称频次（供 T8 生成待确认清单）；噪声单独统计，不进队列
    freq, noise_freq = {}, {}
    for _, _, rows in parsed:
        for r in rows:
            if r["status"] == "PENDING":
                key = (r["raw_name"], r["fail_reason"] or "")
                freq[key] = freq.get(key, 0) + 1
            elif r["status"] == "UNRECOGNIZED":
                noise_freq[r["raw_name"]] = noise_freq.get(r["raw_name"], 0) + 1
    if freq:
        top = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0][0]))[:10]
        print("待确认高频 Top%d: %s" % (
            len(top), "、".join("%s(%d)" % (k[0], v) for k, v in top)))
    if noise_freq:
        print("判定为噪声（不入待确认队列）%d 种: %s"
              % (len(noise_freq), "、".join(list(noise_freq)[:10])))

    n_pending, csv_path = export_pending(parsed)
    print("待确认清单: %d 种 -> %s" % (n_pending, csv_path))

    if args.dry_run:
        print("--dry-run：未写 SQL 文件，未执行入库。")
        return

    os.makedirs(os.path.dirname(SQL_FILE), exist_ok=True)
    with open(SQL_FILE, "w", encoding="utf-8") as f:
        f.write(sql)
    print("SQL 文件: %s (%d 字节)" % (SQL_FILE, len(sql.encode("utf-8"))))

    if args.sql_only:
        print("--sql-only：未执行入库。")
        return

    mysql_execute(sql)
    print("解析结果已事务写入数据库。")


if __name__ == "__main__":
    main()
