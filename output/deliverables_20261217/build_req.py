# -*- coding: utf-8 -*-
"""把需求文档 V2.2.md 转成 workbuddy-docx 规范 HTML：封面 + 目录 + 正文，插入 E-R 图。"""
import re, html, os

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = r"D:/qq/高级数据库开发/零食/需求文档V2.2.md"
ER_IMG = os.path.join(BASE, "er_diagram.png").replace("\\", "/")
OUT = os.path.join(BASE, "formatted-需求文档V2.2.html")

def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', s)
    s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
    return s

def is_table_sep(line):
    return bool(re.match(r'^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$', line))

def split_row(line):
    line = line.strip()
    if line.startswith('|'): line = line[1:]
    if line.endswith('|'): line = line[:-1]
    return [c.strip() for c in line.split('|')]

def md_to_body(md_text, id_prefix):
    lines = md_text.splitlines()
    out, toc = [], []
    i = 0
    para = []
    def flush_para():
        nonlocal para
        if para:
            txt = ''.join(x.strip() for x in para)
            if txt:
                out.append(f'<p style="font-family:var(--ff-body);font-size:var(--fs-body);line-height:var(--lh-body);text-indent:2em;margin:var(--spacing-paragraph) 0;color:var(--color-text)">{inline(txt)}</p>')
            para = []
    while i < len(lines):
        ln = lines[i]
        st = ln.strip()
        if not st:
            flush_para(); i += 1; continue
        # 代码块
        if st.startswith('```'):
            flush_para()
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith('```'):
                buf.append(lines[i]); i += 1
            i += 1
            code = html.escape('\n'.join(buf), quote=False)
            out.append(f'<pre style="font-family:var(--ff-body);font-size:var(--fs-small);line-height:1.5;color:var(--color-text);background-color:var(--color-bg-soft);padding:10px 12px;border:1px solid var(--color-border);margin:var(--spacing-paragraph) 0;white-space:pre-wrap">{code}</pre>')
            continue
        # 图片
        mimg = re.match(r'^!\[(.*?)\]\((.*?)\)$', st)
        if mimg:
            flush_para()
            cap, src = mimg.group(1), mimg.group(2)
            if src.startswith('ER_IMG'):
                src = ER_IMG
            out.append(f'<figure style="margin:var(--spacing-section) 0;text-align:center"><img src="{html.escape(src, quote=True)}" style="width:100%;max-width:16cm;border:1px solid var(--color-border)"/><figcaption style="font-family:var(--ff-body);font-size:var(--fs-small);color:var(--color-sub);margin-top:6px">{inline(cap)}</figcaption></figure>')
            i += 1; continue
        # 表格
        if st.startswith('|') and i+1 < len(lines) and is_table_sep(lines[i+1]):
            flush_para()
            header = split_row(st)
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                rows.append(split_row(lines[i])); i += 1
            thead = ''.join(f'<th style="font-family:var(--ff-heading);font-size:var(--fs-small);font-weight:var(--fw-bold);color:var(--color-white);background-color:var(--color-primary);padding:6px 8px;border:1px solid var(--color-border)">{inline(c)}</th>' for c in header)
            tbody = ''
            for r in rows:
                cells = ''.join(f'<td style="font-family:var(--ff-body);font-size:var(--fs-small);padding:5px 8px;border:1px solid var(--color-border);color:var(--color-text)">{inline(c)}</td>' for c in r)
                tbody += f'<tr>{cells}</tr>'
            out.append(f'<table style="width:100%;border-collapse:collapse;margin:var(--spacing-section) 0"><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table>')
            continue
        # 标题
        m = re.match(r'^(#{1,4})\s+(.*)$', st)
        if m:
            flush_para()
            level = len(m.group(1)); text = m.group(2).strip()
            if level == 1:   # 全部 level1 由封面承载，正文不重复
                i += 1; continue
            if text.startswith('——'):  # 副标题行，封面已承载
                i += 1; continue
            hid = f'{id_prefix}-sec-{len(toc)+1}'
            toc.append((level, hid, text))
            sizes = {2:'--fs-h1', 3:'--fs-h2', 4:'--fs-h3'}
            fs = sizes.get(level, '--fs-body')
            if level == 2:
                out.append(f'<h1 id="{hid}" style="font-family:var(--ff-heading);font-size:var(--fs-h1);font-weight:var(--fw-bold);color:var(--color-primary);margin:var(--spacing-section) 0 var(--spacing-paragraph);line-height:var(--lh-heading)">{inline(text)}</h1>')
            elif level == 3:
                out.append(f'<h2 id="{hid}" style="font-family:var(--ff-heading);font-size:var(--fs-h2);font-weight:var(--fw-bold);color:var(--color-primary);margin:var(--spacing-section) 0 var(--spacing-paragraph);line-height:var(--lh-heading)">{inline(text)}</h2>')
            else:
                out.append(f'<h3 id="{hid}" style="font-family:var(--ff-heading);font-size:var(--fs-h3);font-weight:var(--fw-bold);color:var(--color-text);margin:var(--spacing-paragraph) 0;line-height:var(--lh-heading)">{inline(text)}</h3>')
            i += 1; continue
        # 引用
        if st.startswith('>'):
            flush_para()
            txt = st.lstrip('>').strip()
            out.append(f'<p style="font-family:var(--ff-body);font-size:var(--fs-body);color:var(--color-sub);text-indent:2em;margin:var(--spacing-paragraph) 0">{inline(txt)}</p>')
            i += 1; continue
        # 列表
        if re.match(r'^- ', st):
            flush_para()
            items = []
            while i < len(lines) and lines[i].strip().startswith('- '):
                items.append(lines[i].strip()[2:]); i += 1
            lis = ''.join(f'<li style="font-family:var(--ff-body);font-size:var(--fs-body);color:var(--color-text);line-height:var(--lh-body)">{inline(x)}</li>' for x in items)
            out.append(f'<ul style="margin:var(--spacing-paragraph) 0;padding-left:2em">{lis}</ul>')
            continue
        para.append(ln)
        i += 1
    flush_para()
    return '\n'.join(out), toc

def build():
    md_text = open(SRC, encoding='utf-8').read()
    # 在第 7 章标题后插入 E-R 图
    marker = '## 7 数据库设计需求\n'
    if marker in md_text:
        md_text = md_text.replace(marker, marker + '\n![图 7-1 核心实体关系（E-R）图](ER_IMG)\n', 1)
    body, toc = md_to_body(md_text, 'd')
    toc_items = []
    for level, hid, text in toc:
        if level in (2, 3):
            indent = '' if level == 2 else ' style="padding-left:1.5em"'
            toc_items.append(f'<li{indent}><a href="#{hid}" style="color:var(--color-text);font-size:var(--fs-body);text-decoration:none">{inline(text)}</a></li>')
    toc_html = '\n'.join(toc_items)
    css = '''
:root {
  --typography-fontFamily-heading: "SimHei", "黑体", sans-serif;
  --typography-fontFamily-body: "SimSun", "宋体", serif;
  --typography-fontSize-h1: 18pt;
  --typography-fontSize-h2: 15pt;
  --typography-fontSize-h3: 13pt;
  --typography-fontSize-body: 12pt;
  --typography-fontSize-small: 10.5pt;
  --typography-lineHeight-body: 1.6;
  --typography-lineHeight-heading: 1.3;
  --typography-fontWeight-bold: 700;
  --typography-fontWeight-normal: 400;
  --color-primary: #1F3864;
  --color-text: #1A1A1A;
  --color-sub: #555555;
  --color-white: #FFFFFF;
  --color-border: #B7C3D6;
  --color-bg-soft: #F4F6FA;
  --fs-h1: var(--typography-fontSize-h1);
  --fs-h2: var(--typography-fontSize-h2);
  --fs-h3: var(--typography-fontSize-h3);
  --fs-body: var(--typography-fontSize-body);
  --fs-small: var(--typography-fontSize-small);
  --fs-cover-title: 30pt;
  --fs-cover-sub: 16pt;
  --ff-heading: var(--typography-fontFamily-heading);
  --ff-body: var(--typography-fontFamily-body);
  --lh-body: var(--typography-lineHeight-body);
  --lh-heading: var(--typography-lineHeight-heading);
  --fw-bold: var(--typography-fontWeight-bold);
  --fw-normal: var(--typography-fontWeight-normal);
  --spacing-paragraph: 8px;
  --spacing-section: 18px;
  --margin-page: 2.5cm;
  --page-content-width: 16cm;
}
@page { margin: var(--margin-page); @bottom-center { content: counter(page); } }
@page cover { @bottom-center { content: none; } }
section[role="cover"] { page: cover; }
.toc-list, .toc-list ol, .toc-list ul { list-style: none; }
.toc-list li { margin: 6px 0; }
'''
    title = "项目需求文档"
    subtitle = "—— 基于开放数据的零食标签结构化与查询系统（V2.2）"
    doc = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="docx-page-size" content="A4">
<title>{html.escape(title)}</title>
<style>{css}</style>
</head>
<body>
<section role="cover">
  <p style="font-family:var(--ff-heading);font-size:var(--fs-cover-title);font-weight:var(--fw-bold);color:var(--color-primary);text-align:center;margin-top:6cm;line-height:1.4">{html.escape(title)}</p>
  <p style="font-family:var(--ff-heading);font-size:var(--fs-cover-sub);color:var(--color-sub);text-align:center;margin-top:1cm">{html.escape(subtitle)}</p>
  <p style="font-family:var(--ff-body);font-size:var(--fs-body);color:var(--color-sub);text-align:center;margin-top:6cm">高级数据库 课程设计</p>
  <p style="font-family:var(--ff-body);font-size:var(--fs-body);color:var(--color-sub);text-align:center">需求文档 V2.2 · 课程设计交付</p>
</section>
<section role="cover">
<nav class="doc-toc" aria-label="文档目录">
  <p class="toc-title" style="font-family:var(--ff-heading);font-size:var(--fs-h1);font-weight:var(--fw-bold);color:var(--color-primary);text-align:center;margin-bottom:0.8cm">目 录</p>
  <ol class="toc-list">{toc_html}</ol>
</nav>
</section>
<section role="body" data-page-restart="1">
{body}
</section>
</body>
</html>'''
    open(OUT, 'w', encoding='utf-8').write(doc)
    print(f'OK {OUT} | toc={len(toc_items)} | bytes={len(doc)} | img={doc.count("<img")}')

if __name__ == '__main__':
    build()
