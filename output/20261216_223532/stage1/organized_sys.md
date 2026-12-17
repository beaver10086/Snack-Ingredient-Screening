# 系统设计规约

## 版本信息

| 项目 | 内容 |
|---|---|
| 文档名称 | 基于开放数据的零食标签结构化与查询系统——系统设计规约 |
| 适用版本 | V2.2（需求文档最终有效版本） |
| 系统形态 | 前后端分离的本地 Web 应用，可一键启动、可点可查可写 |
| 技术栈 | Vue 3 + Vue Router 4 + Vite 6（前端）；Python 标准库 HTTP Server（后端）；MySQL 8.0（数据层） |
| 设计依据 | 《需求文档 V2.2》功能性需求 FR-1~FR-9、非功能性需求、系统边界 |
| 实现产物 | `src/`（前端）、`backend/`（后端）、`crawler/`（采集与解读脚本）、`start_all.bat`（一键启动） |

---

## 1 设计目标与范围

本规约规定系统的总体架构、模块划分、接口契约、权限模型、数据流与部署方式，作为前后端开发、联调与验收的共同契约。系统面向两类使用者：**消费者**在访客前台按个人饮食关注筛选产品；**分析员/数据维护员**在后台完成数据源与采集管理、产品检索、配料标准化、知识规则维护、成分解读、统计分析与系统管理。

系统坚持三条边界：**只做个人饮食关注提示、不做违法定性**；**数据缺失不默认通过、单列信息不足**；**规则与解读版本化、结果可追溯可复现**。系统不提供医疗建议、不构成合规结论、不承担监管职责。

---

## 2 总体架构

```
浏览器（Vue 3 SPA，Vite dev server :5173）
        │  相对路径 /api/*  →  Vite proxy
        ▼
后端服务（backend/server.py，Python 标准库 HTTP Server，:8080）
        │  subprocess 调用 mysql.exe / 采集脚本 / 解读脚本
        ▼
MySQL 8.0（127.0.0.1:3307，snack_ingredient_screening）
```

- 前端通过 Vite 代理把 `/api` 转发到后端，前后端同源访问，避免跨域配置。
- 后端零第三方依赖：仅用 Python 标准库 `http.server`、`subprocess`、`hashlib`、`threading`，与项目既有 `crawler/` 脚本风格一致，降低部署门槛。
- 数据层为 MySQL 8.0，19 张基表 + 3 个视图；后端通过 `mysql.exe -B` 命令执行 SQL（详见数据库设计规约）。

---

## 3 前端设计

### 3.1 技术选型

Vue 3（组合式 API + script setup 语法）、Vue Router 4（路由与守卫）、Vite 6（构建与开发服务器）、axios（HTTP 请求）。采用组件化结构，公共组件（如 `SeverityBadge`）复用，视图层与数据层分离——`src/api/index.js` 统一封装接口，页面只消费接口返回的同构数据。

### 3.2 页面与路由

| 路由 | 页面 | 区域 | 说明 |
|---|---|---|---|
| `/` → `/filter` | 按需求筛选 | 访客前台 | 默认首页，免登录；消费者设关注项筛选产品 |
| `/dashboard` | 仪表盘 | 分析后台 | 数据规模、映射率、最近批次等概览 |
| `/sources` | 数据源与采集 | 分析后台 | 数据源列表、采集任务、触发真实采集 |
| `/products` | 产品检索与对比 | 分析后台 | 产品查询与配料查看 |
| `/ingredients` | 配料标准化 | 分析后台 | 添加剂知识、待确认队列、人工补录 |
| `/rules` | 知识与关注规则 | 分析后台 | 添加剂知识库、用户关注规则启停 |
| `/screening` | 成分解读 | 分析后台 | 解读批次与结果、执行解读 |
| `/stats` | 统计与报告 | 分析后台 | 多维统计图表与导出 |
| `/system` | 系统管理 | 分析后台 | 用户、日志、定时配置 |

路由元信息区分公开页（`meta.public`）与后台页（`meta.admin`）；未登录访问后台页由路由守卫拦截并弹出登录框。

### 3.3 接口层设计

`src/api/index.js` 集中封装 12 个业务接口函数，统一注入 Bearer 令牌（Authorization 头）。返回值结构与改造前的 mock 数据保持同构，因此 9 个视图组件模板无需改动即可切换到真实数据——这是分层设计的直接收益。

### 3.4 登录与权限展示

登录弹窗调用后端 `/api/auth/login` 校验，token 存入 localStorage；右上角徽章显示真实用户名与角色。访客前台不触发登录要求，保证首屏体验。

---

## 4 后端设计

### 4.1 模块划分

| 模块 | 职责 |
|---|---|
| `backend/db.py` | 数据库访问层：调用 mysql.exe、解析列名、NULL 哨兵处理、SQL 转义、全局串行锁、操作日志落库 |
| `backend/auth.py` | 认证：PBKDF2-SHA256 密码哈希与校验、内存 token 会话、角色权限判定 |
| `backend/reset_passwords.py` | 一次性脚本：把 sys_user 占位哈希重置为真实 PBKDF2 哈希 |
| `backend/builders.py` | 数据构建：把 SQL 结果转换成前端同构 JSON；统计图表直接读阶段七导出的 `charts.json` |
| `backend/server.py` | HTTP 路由、鉴权、只读/写接口、后台采集线程、静态托管 |
| `backend/schedules.json` | 定时任务配置清单（供系统管理页展示） |

### 4.2 接口清单

**公开接口（免登录）**：`/api/products`、`/api/additives`、`/api/stats-charts`。保证消费者前台与首屏不弹登录框。

**登录后只读接口**：`/api/stats`（仪表盘统计）、`/api/data-sources`、`/api/crawl-tasks`、`/api/pending-ingredients`、`/api/user-rules`、`/api/interpret-runs`、`/api/interpret-results`、`/api/users`、`/api/logs`、`/api/schedules`、`/api/auth/me`。

**写操作接口（仅管理员/数据维护员）**：

| 接口 | 动作 | 落库 |
|---|---|---|
| `POST /api/auth/login` / `/api/auth/logout` | 登录校验、登出 | 会话 |
| `POST /api/rules/{id}/toggle` | 规则启停 | `biz_user_rule.is_active` + 操作日志 |
| `POST /api/manual-confirm` | 人工补录配料（只填空不覆盖） | `biz_label` + 操作日志 + 补录来源日志 |
| `POST /api/interpret/run` | 重跑解读引擎 | 新解读批次 + 结果 + 操作日志 |
| `POST /api/crawl/trigger` | 触发真实采集器（后台线程） | `biz_crawl_task` + 操作日志 |

`/api/interpret-results` 支持 `run_id`/`info_type`/`limit`/`offset` 参数，默认 `limit=300`，`limit=0` 取全量，兼顾首屏性能与完整取数。

### 4.3 认证与权限模型

三个演示账号：`admin`（管理员，可读写）、`data_ops`（数据维护员，可读写）、`analyst`（分析员，只读）。密码以 PBKDF2-SHA256（12 万轮）哈希存储，不存明文；校验用恒定时间比较。token 为内存会话，服务重启后需重新登录。只读账号调用任何写接口返回 403。所有写操作记录 `sys_operation_log`（操作人、动作、目标表/记录、详情），支撑审计。

> 重建数据库后必须运行一次 `python -m backend.reset_passwords`，否则 sys_user 中是占位哈希、登录校验无法通过。

### 4.4 并发与稳定性

Windows 下并发启动 `mysql.exe` 偶发失败（return code 5 且无错误输出），后端通过**全局串行锁**保证同一时刻只有一个 mysql.exe 子进程运行，消除该问题。采集任务 ID 因跨进程 `LAST_INSERT_ID()` 失效、且 `request_config` 为 JSON 列键序会被重排，改用 `triggered_by` 标记 + `source_id` + `keyword` + `MAX(id)` 精确定位。采集器输出的关键信息（断点跳过、唯一产品数）由后台线程解析 stdout 后回填任务记录，前端任务列表可见真实执行结果。

---

## 5 数据流设计

### 5.1 采集与入库流

采集器（OFF 开放库 / 监管抽检公告 / 电商详情页）限速、退避、断点续跑采集 → 原始 JSON 落 `biz_raw_record`（SHA-256 去重）→ 清洗脚本 `clean_to_std.py` 归并成标准产品、标签、营养 → 解析脚本 `parse_ingredients.py` 生成配料明细 → 人工补录回填空配料。

### 5.2 解读流

解读引擎 `interpret_engine.py` 从 `biz_user_rule` 读取活动规则（不硬编码阈值）→ 对产品配料与营养逐条比对 → 生成 FACT/KNOWLEDGE/PERSONAL_TIP 三级信息，写 `rule_id + rule_version` → 数据缺失判 `INSUFFICIENT_INFO`，不默认判"适合" → 结果写入新批次，历史批次不覆盖。

### 5.3 查询与展示流

消费者在前台设关注项 → 查询分析脚本 `query_analysis.py`（复用解读引擎的 `evaluate_product()`，保证前后台同一判定口径）→ 筛选结果与多维统计 → 导出 charts.json、CSV、Excel → 前端接口读取并渲染。后台检索与消费者筛选共用同一判定函数，杜绝两套实现口径不一致。

---

## 6 统计与导出设计

统计维度包括品类分布、品牌、添加剂使用频次、钠/糖营养区间、数据源质量与数据质量。产物有三类：`charts.json`（键名对齐前端 `statsCharts`，供图表直接消费）、`analysis_report.xlsx`（多 sheet）、配套 CSV。典型查询附 EXPLAIN 执行计划作为性能证据；如实记录个别全表扫描及其原因与优化方案。

---

## 7 部署与启动

前置条件：MySQL 8.0 在 127.0.0.1:3307 运行、库已导入。双击 `start_all.bat` 依次拉起后端（8080）与前端 Vite（5173），浏览器访问 `http://127.0.0.1:5173`。启动脚本优先使用 WorkBuddy 托管 Python，回落系统 python。前端生产构建 `dist/` 亦可由后端静态托管。

一键启动的设计目的：让答辩现场无需记忆命令、无需配置环境变量，即可复现完整系统。

---

## 8 验收要点

| 维度 | 验收项 | 实测结果 |
|---|---|---|
| 接口 | 9 个页面依赖接口结构 | 全部通过，字段齐全、类型正确 |
| 数据 | 产品 / 添加剂 / 解读结果 / 规则 | 210 / 102 / 1220 / 10，均来自数据库 |
| 权限 | 只读账号调用写接口 | 正确返回 403 |
| 写操作 | 规则启停、补录幂等、解读重跑、采集触发 | 全部通过，均落操作日志 |
| 前端 | Vite 构建、访客免登录、代理转发 | 全部通过 |

---

## 9 已知边界

- token 存内存，服务重启需重新登录；无 refresh 机制、无 HTTPS（课程演示环境）。
- 真实采集触发复用采集器断点状态；品类已采过时显示"已完成，跳过"属正常机制。演示环境限制 `max_pages` 为 1~3，避免长时间联网。
- `schedules.json` 为静态配置清单，未实现真正的定时器调度。
- 增量写操作（新增产品、新增规则）未开放接口，仍通过脚本与 SQL 完成。
- 项目命名沿用早期 `screening` 字样（仓库名、路由 `/screening`），实际功能已调整为标签查询与个人提示，汇报时需说明沿革。
