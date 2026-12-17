# 数据库设计规约

## 版本信息

| 项目 | 内容 |
|---|---|
| 文档名称 | 基于开放数据的零食标签结构化与查询系统——数据库设计规约 |
| 适用版本 | V2.2（需求文档最终有效版本） |
| 数据库 | MySQL 8.0.29，库名 `snack_ingredient_screening` |
| 存储引擎 | InnoDB |
| 字符集 | utf8mb4，排序规则 utf8mb4_unicode_ci |
| 建模依据 | 《需求文档 V2.2》第 6 章数据字典、第 7 章数据库设计需求（DB-1~DB-11） |
| 实现产物 | `database/schema.sql`（建表 + 索引 + 视图）、初始化与种子脚本 |

---

## 1 设计目标与范围

本规约规定系统数据库的逻辑结构、物理结构、完整性约束、索引策略、视图与事务约定，作为建表、导入、解析、解读各阶段脚本的共同契约。数据库覆盖数据从采集到解读的完整生命周期，采用"原始层—标准层—知识与结果层—系统管理层"的分层模型，共 19 张基表与 3 个查询视图。

设计遵循三条硬性原则：**可溯源**（原始数据不可变，标准数据均可回溯到来源）、**可复现**（规则与解读版本化，结果可重算）、**不做违法定性**（规则只表达个人饮食关注，解读结果不构成合规判定）。

---

## 2 分层数据模型

| 层 | 表 | 职责 |
|---|---|---|
| 原始层 | `biz_data_source`、`biz_crawl_task`、`biz_raw_record` | 登记数据源、记录采集任务、不可变地保存每次采集的原始响应，用于溯源与重新解析 |
| 标准层 | `biz_brand`、`biz_category`、`biz_product`、`biz_product_source`、`biz_label`、`biz_label_nutrition` | 对原始数据清洗、去重、标准化后形成的产品、标签与营养主数据 |
| 词典与知识层 | `biz_additive`、`biz_ingredient`、`biz_ingredient_alias`、`biz_product_ingredient` | 配料标准词典、别名映射、添加剂知识、产品—配料多对多及括号嵌套解析明细 |
| 规则与结果层 | `biz_user_rule`、`biz_interpret_run`、`biz_interpret_result`、`biz_inspection_record` | 表驱动的用户关注规则、版本化的解读批次与结果、监管抽检验证样本 |
| 系统管理层 | `sys_user`、`sys_operation_log` | 后台用户与角色、操作审计日志 |

分层的作用：原始层保证"来源可查"，标准层保证"一份产品一个标准版本"，词典层把配料文本变成可计算数据，规则层把关注点从程序中抽离为表数据，系统层支撑权限与审计。

---

## 3 命名与字段约定

- 表名统一 `biz_` 前缀（业务）或 `sys_` 前缀（系统），小写下划线命名。
- 主键统一为 `id`（BIGINT UNSIGNED AUTO_INCREMENT）；外键以业务名 + `_id` 命名。
- 时间字段统一：`create_time`、`update_time`（后者 `ON UPDATE CURRENT_TIMESTAMP`）；业务时间用 `fetched_at`、`captured_at`、`run_time`。
- 所有表含 `deleted` 软删除标志（TINYINT(1)，默认 0），查询一律带 `deleted=0`，不做物理删除。
- 状态字段用 `status` 或语义化枚举字符串（如 `map_status`、`crawl_status`），取值在字段 COMMENT 中约定。
- JSON 字段（`request_config`、`raw_content`）保存原始结构，便于重放与再解析。

---

## 4 表结构规约

### 4.1 原始层

**biz_data_source（开放数据源）**：`id` PK｜`source_name` NOT NULL UNIQUE｜`source_type` NOT NULL｜`base_url` NOT NULL｜`access_method` NOT NULL｜`reliability_level` TINYINT（CHECK 1-5 或 NULL）｜`terms_note`｜`status` 默认 1。索引 `uk_source_name`、`idx_source_status`；约束 `chk_source_reliability`。

**biz_crawl_task（采集任务）**：`id` PK｜`source_id` FK→data_source｜`keyword`｜`request_config` JSON｜`status`（PENDING/RUNNING/SUCCESS/FAILED/PARTIAL）｜`request_count`/`success_count`/`fail_count`/`insert_count`｜`start_time`/`end_time`｜`error_msg`。索引 `idx_source_status(source_id,status)`、`idx_task_start_time`；外键 `fk_task_source`。

**biz_raw_record（不可变原始记录）**：`id` PK｜`task_id` FK｜`source_id` FK｜`source_url` NOT NULL｜`source_record_key`｜`http_status`｜`crawl_status`（SUCCESS/FAILED/RETRYING）｜`raw_content` JSON｜`content_hash` CHAR(64) NOT NULL｜`fetched_at` NOT NULL。唯一键 `uk_source_hash(source_id,content_hash)` 支撑 SHA-256 去重；索引 `idx_task_id`、`idx_source_record_key`、`idx_fetched_at`；外键 `fk_raw_task`、`fk_raw_source`。原始响应一经写入不再修改，变更以新 hash 新记录体现。

### 4.2 标准层

**biz_brand（品牌）**：`id` PK｜`brand_name` NOT NULL UNIQUE｜`manufacturer`。**biz_category（品类）**：`id` PK｜`category_name`｜`parent_id` FK→自身（层级）｜`gb2760_code`；唯一键 `uk_category_name_parent(category_name,parent_id)`。

**biz_product（标准产品）**：`id` PK｜`barcode` UNIQUE（GTIN，允许 NULL）｜`product_name` NOT NULL｜`brand_id` FK｜`category_id` FK｜`net_content`｜`standard_no`。唯一键 `uk_product_barcode`；索引 `idx_product_name`、`idx_brand_category(brand_id,category_id)`、`idx_category_id`；外键 `fk_product_brand`、`fk_product_category`。不同来源的同一产品按条码精确匹配、名称相似度归并，统一成一个标准产品。

**biz_product_source（产品—来源映射）**：`id` PK｜`product_id` FK｜`raw_id` FK｜`source_id` FK｜`source_product_key`｜`match_method`（BARCODE_EXACT/NAME_SIMILARITY/MANUAL）｜`match_confidence` DECIMAL(5,4) CHECK 0-1｜`is_primary`。唯一键 `uk_product_raw(product_id,raw_id)`，保证一个产品对一条原始记录只有一条映射；保留多来源溯源与匹配置信度。

**biz_label（标签版本）**：`id` PK｜`product_id` FK｜`source_id` FK｜`raw_id` FK｜`ingredient_text`｜`allergen_text`｜`allergen_labeled`｜`label_completeness`（COMPLETE/MISSING_INGREDIENT/MISSING_NUTRITION/PARTIAL）｜`is_adopted`（1 为当前采用版本）｜`captured_at`。索引 `idx_label_product_adopted(product_id,is_adopted)` 支撑"取当前采用标签"的高频查询。一个产品可有多个来源标签版本，仅一个 `is_adopted=1`。

**biz_label_nutrition（结构化营养）**：`id` PK｜`label_id` FK UNIQUE｜`product_id` FK（冗余，加速单品与筛选查询）｜`basis_type`（per_100g/per_100ml）｜能量/蛋白质/脂肪/碳水/糖/膳食纤维/钠等数值字段｜`nutrition_complete`。唯一键 `uk_nutrition_label(label_id)`；索引 `idx_nutrition_product`、`idx_nutrition_sodium_sugar(sodium_mg,sugar_g)`；约束 `chk_nutrition_non_negative` 保证营养值非负。数值统一换算到每 100g/100mL；`NULL` 明确表示"未标注"，与 0 区分——这是"信息不足不默认通过"判定口径的数据基础。

### 4.3 词典与知识层

**biz_additive（添加剂知识）**：`id` PK｜`additive_name` UNIQUE｜`ins_no`（国际编码）｜`cns_no`（中国编码）｜`function_class` NOT NULL｜`common_uses`｜`knowledge_text` NOT NULL｜`knowledge_source`。索引 `idx_additive_ins`、`idx_additive_cns`、`idx_additive_fn`。科普文本明确"仅作知识科普，不作合规判定"。CNS 依据 GB 2760-2024 官方库回填，营养强化剂等不适用 CNS 的类别保留 NULL。

**biz_ingredient（标准配料）**：`id` PK｜`std_name` UNIQUE｜`ingredient_type`（主料/辅料/香辛料/食品添加剂/复合配料）｜`additive_id` FK→additive｜`is_allergen`｜`allergen_type`（花生/麸质谷物/乳/大豆/坚果/蛋等）｜`description`。索引 `idx_ingredient_additive`、`idx_ingredient_allergen(is_allergen,allergen_type)`。

**biz_ingredient_alias（别名词典）**：`id` PK｜`ingredient_id` FK｜`alias_name` UNIQUE｜`alias_type`（SYNONYM/ENGLISH/INS/CNS/ABBR）｜`source_note`。人工确认的别名沉淀入此表，提升后续解析命中率。

**biz_product_ingredient（产品—配料明细）**：`id` PK｜`product_id` FK｜`label_id` FK｜`ingredient_id` FK（未映射为 NULL）｜`parent_id` FK→自身（复合配料括号嵌套）｜`raw_name`｜`position_no`（配料表顺序）｜`depth_level`（嵌套深度）｜`declared_percent` CHECK 0-100｜`declared_relation`（=/≥/≤）｜`declared_form`｜`map_status`（MAPPED/PENDING/UNRECOGNIZED）｜`map_confidence`｜`parser_version`｜`fail_reason`。唯一键 `uk_label_position(label_id,position_no)`；索引 `idx_pi_product_pos`、`idx_pi_ingredient`、`idx_pi_parent`、`idx_pi_map_status`。该表支撑"配料按标示顺序展开 + 复合配料嵌套层级"的核心解析能力。

### 4.4 规则与结果层

**biz_user_rule（用户关注规则）**：`id` PK｜`rule_code`（同类规则跨版本一致）｜`rule_type`（ALLERGEN/NUTRITION）｜`rule_name`｜`target_allergen`｜`nutrient_field`｜`compare_op`｜`threshold_value`｜`threshold_unit`｜`rule_version` NOT NULL｜`hint_level`（PERSONAL_TIP）｜`description`｜`is_active`。唯一键 `uk_rule_code_version(rule_code,rule_version)` 实现版本化——标准更新时新增版本而非覆盖；索引 `idx_rule_type_active`、`idx_rule_version`。规则存于表中而非写死在程序里（DB-4）。

**biz_interpret_run（解读批次）**：`id` PK｜`run_time`｜`scope_type`（ALL/CATEGORY/PRODUCT/INCREMENTAL）｜`scope_desc`｜`rule_version`｜`total_products`｜`hit_count`｜`status`。索引 `idx_run_time`、`idx_run_version`。

**biz_interpret_result（解读结果）**：`id` PK｜`run_id` FK｜`product_id` FK｜`label_id` FK｜`rule_id` FK→user_rule｜`additive_id` FK｜`info_type`（FACT 客观事实/KNOWLEDGE 知识科普/PERSONAL_TIP 个人提示）｜`conclusion_state`（FIT/UNFIT/INSUFFICIENT_INFO/INFO_ONLY）｜`evidence_text`｜`rule_version`。索引 `idx_ir_run_type(run_id,info_type)`、`idx_ir_product`、`idx_ir_rule`、`idx_ir_additive`。每条结果写 `rule_id + rule_version` 双字段，保证可追溯到所用规则版本（DB-5）。

**biz_inspection_record（抽检验证样本）**：`id` PK｜`raw_id` FK｜`product_id` FK（未匹配 NULL）｜`announced_product_name`｜`item_name`｜`detected_value`｜`standard_limit`｜`notice_conclusion`（官方原载结论，仅客观转引）｜`notice_title`｜`notice_date`。索引 `idx_insp_raw`、`idx_insp_product`、`idx_insp_date`。注释明确"无抽检记录不代表不合规"。

### 4.5 系统管理层

**sys_user（后台用户）**：`id` PK｜`username` UNIQUE｜`password_hash`（PBKDF2 哈希，不存明文）｜`nickname`｜`role_code`（ADMIN/DATA_OPS/ANALYST）｜`status`。三个演示账号按角色区分写权限。**sys_operation_log（操作日志）**：`id` PK｜`user_id` FK｜`action`｜`target_table`｜`target_id`｜`detail`｜`create_time`。索引 `idx_log_user_time`、`idx_log_target`；所有写操作（规则启停、人工补录、解读重跑、采集触发）均落日志，支撑审计。

---

## 5 完整性约束规约

| 约束类型 | 实现 | 例子 |
|---|---|---|
| 主键 | 每表 `id` BIGINT UNSIGNED AUTO_INCREMENT | 全局统一 |
| 唯一键 | 业务唯一性 | `uk_product_barcode`、`uk_source_hash`、`uk_rule_code_version`、`uk_label_position` |
| 外键 | 所有关联 | `fk_task_source`、`fk_pi_ingredient`、`fk_ir_rule` 等，保证参照完整性（DB-2） |
| CHECK | 取值范围 | `chk_nutrition_non_negative`（营养非负）、`chk_ps_confidence`（0-1）、`chk_pi_percent`（0-100）、`chk_source_reliability`（1-5） |
| NOT NULL | 关键字段 | 产品名、来源、原始 hash、解读证据文本 |
| 软删除 | `deleted` 标志 | 所有查询带 `deleted=0`，避免误删与保留历史 |

MySQL 8.0 起 CHECK 约束真正生效（5.7 静默忽略），这是选择 8.0 的关键原因；工程化验证已实测：外键拒绝删除被引用记录（ERROR 1451）、唯一键拒绝重复（ERROR 1062）、CHECK 拒绝负值（ERROR 3819）。

---

## 6 索引规约

按 DB-3 要求建立索引，遵循"高频查询字段 + 联合索引最左前缀"原则：

| 表 | 关键索引 | 支撑查询 |
|---|---|---|
| biz_product | `uk_product_barcode`、`idx_brand_category`、`idx_category_id`、`idx_product_name` | 条码去重、按品牌/品类筛选、名称检索 |
| biz_product_ingredient | `idx_pi_ingredient`、`idx_pi_product_pos`、`idx_pi_map_status` | 配料反查产品、按序展开、待确认队列 |
| biz_ingredient_alias | `uk_alias_name` | 别名映射（名称→标准配料） |
| biz_interpret_result | `idx_ir_run_type(run_id,info_type)` | 按批次与信息分级聚合 |
| biz_label_nutrition | `idx_nutrition_sodium_sugar` | 钠/糖区间筛选 |

EXPLAIN 实测：典型查询由全表扫描 `ALL/210` 优化为索引 `ref/1`；阶段七也如实记录了个别统计查询因 `deleted=0` 选择性差而走全表扫描，属优化器的正确选择，并给出补索引方案，不虚报优化效果。

---

## 7 视图规约

| 视图 | 用途 |
|---|---|
| `v_product_adopted_overview` | 产品采用标签宽视图：产品 + 品牌 + 品类 + 当前采用标签 + 来源 + 营养，仅 `is_adopted=1` 且未删除 |
| `v_product_ingredient_detail` | 产品配料明细宽视图：配料原文 + 标准配料 + 添加剂知识，按采用标签过滤 |
| `v_additive_usage_stats` | 添加剂使用频次：按添加剂统计出现在多少采用标签的产品中 |

视图统一在 JOIN 条件中过滤 `deleted=0`，避免软删除数据泄漏。

---

## 8 事务与幂等规约

- **事务边界**：导入合并、解析写入、批量解读使用事务，出错整体回滚（DB-6）。工程化验证以真实事务证明写入前后计数 `1→0`（回滚生效）。
- **幂等设计**：采集去重靠 `uk_source_hash(source_id,content_hash)`；产品归并靠 `uk_product_barcode`；种子脚本用 `INSERT IGNORE` 与 `ON DUPLICATE KEY UPDATE ... COALESCE(NULLIF(col,''), VALUES(col))` 实现"只填空、不覆盖、可重跑"。
- **版本演进**：规则新增版本而非覆盖（`uk_rule_code_version`）；解读结果记录 `rule_version`；历史解读结果不随规则停用而被改写（如钠规则 v1.0 停用后，历史结果仍指向 v1.0/阈值 600）。

---

## 9 备份与恢复规约

提供 mysqldump 备份脚本并演示恢复流程（DB-10）：备份覆盖全部基表与视图；恢复按 `schema.sql` → 阶段四词典种子 → 阶段五规则种子 → CNS 回填脚本的顺序执行即可重建。工程化验证已做备份恢复实测，恢复后各表行数与备份前一致。

---

## 10 已知边界与约定

- 营养字段 `NULL` 表示未标注，统计时单列"信息不足"，不按 0 处理；解读引擎对缺失字段判 `INSUFFICIENT_INFO`，不默认判"适合"。
- 规则与解读均不涉及法规限量判定；`notice_conclusion` 仅客观转引监管公告原文。
- 部分统计查询走全表扫描是优化器在数据选择性差时的正确决策；如需优化按 EXPLAIN 证据补联合索引，不以牺牲可读性强行改查询。
- 本规约描述的是设计契约；数据规模（产品 210、明细 1086、添加剂 102、解读 1220 条）为原型验证数据集，非全量市场数据。

---

## 附录 A 数据字典（物理表字段清单）

> 本附录由 `information_schema.COLUMNS` 直接从 MySQL 8.0.29 实例 `snack_ingredient_screening` 导出，反映**已落地的物理表结构**（与第 4 章的规约描述一致），共 19 张基表、225 个字段。PK=主键，UK=唯一键，IDX=普通索引；空值列标 `NULL` 表示允许 NULL，其中营养字段的 NULL 语义为“未标注”而非 0。

### A.1 biz_data_source（开放数据源）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `source_name` | varchar(100) | 否 | UK | 数据源名称 |
| `source_type` | varchar(30) | 否 |  | 数据源类型(开放库/官方公告/网页) |
| `base_url` | varchar(500) | 否 |  | 数据源地址 |
| `access_method` | varchar(30) | 否 |  | 访问方式(API/附件解析/人工摘录) |
| `reliability_level` | tinyint unsigned | 是 |  | 来源可信度等级(1-5) |
| `terms_note` | varchar(500) | 是 |  | 授权及使用说明 |
| `status` | tinyint | 否 | IDX | 状态(0停用 1启用) |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.2 biz_crawl_task（采集任务）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `source_id` | bigint unsigned | 否 | IDX | 数据源ID |
| `keyword` | varchar(200) | 否 |  | 采集关键词/品类 |
| `request_config` | json | 是 |  | 请求参数快照(分页/字段白名单/限速/重试配置) |
| `status` | varchar(20) | 否 |  | 任务状态(PENDING/RUNNING/SUCCESS/FAILED/PARTIAL) |
| `request_count` | int unsigned | 否 |  | 请求数 |
| `success_count` | int unsigned | 否 |  | 成功数 |
| `fail_count` | int unsigned | 否 |  | 失败数 |
| `insert_count` | int unsigned | 否 |  | 新增/关联原始记录数 |
| `start_time` | datetime | 是 | IDX | 开始时间 |
| `end_time` | datetime | 是 |  | 结束时间 |
| `error_msg` | text | 是 |  | 错误摘要 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.3 biz_raw_record（不可变原始采集记录）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `task_id` | bigint unsigned | 是 | IDX | 采集任务ID |
| `source_id` | bigint unsigned | 否 | IDX | 数据源ID |
| `source_url` | varchar(1000) | 否 |  | 原始记录来源URL |
| `source_record_key` | varchar(150) | 是 |  | 来源侧记录标识 |
| `http_status` | smallint unsigned | 是 |  | HTTP状态码 |
| `crawl_status` | varchar(20) | 否 |  | 采集状态(SUCCESS/FAILED/RETRYING) |
| `raw_content` | json | 是 |  | 原始响应内容 |
| `content_hash` | char(64) | 否 |  | 内容SHA-256摘要(用于去重与变更识别) |
| `fetched_at` | datetime | 否 | IDX | 采集时间 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.4 biz_brand（品牌）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `brand_name` | varchar(100) | 否 | UK | 品牌名称 |
| `manufacturer` | varchar(200) | 是 |  | 生产企业 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.5 biz_category（零食品类）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `category_name` | varchar(100) | 否 | IDX | 品类名称 |
| `parent_id` | bigint unsigned | 是 | IDX | 父品类ID |
| `gb2760_code` | varchar(20) | 是 |  | 食品分类编号(GB 2760) |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.6 biz_product（标准产品）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `barcode` | varchar(20) | 是 | UK | 产品条码GTIN |
| `product_name` | varchar(200) | 否 | IDX | 产品名称 |
| `brand_id` | bigint unsigned | 是 | IDX | 品牌ID |
| `category_id` | bigint unsigned | 是 | IDX | 品类ID |
| `net_content` | varchar(50) | 是 |  | 净含量标示 |
| `standard_no` | varchar(50) | 是 |  | 产品执行标准号 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |

### A.7 biz_product_source（产品来源映射）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `product_id` | bigint unsigned | 否 | IDX | 标准产品ID |
| `raw_id` | bigint unsigned | 否 | IDX | 原始采集记录ID |
| `source_id` | bigint unsigned | 否 | IDX | 数据源ID |
| `source_product_key` | varchar(150) | 是 |  | 来源侧产品唯一标识(如条码或网页ID) |
| `match_method` | varchar(30) | 否 |  | 归并匹配方式(BARCODE_EXACT/NAME_SIMILARITY/MANUAL) |
| `match_confidence` | decimal(5,4) | 是 |  | 匹配置信度(0.0000-1.0000) |
| `is_primary` | tinyint(1) | 否 |  | 是否为主参考来源(0否 1是) |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.8 biz_label（标签版本）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `product_id` | bigint unsigned | 否 | IDX | 标准产品ID |
| `source_id` | bigint unsigned | 否 | IDX | 数据源ID |
| `raw_id` | bigint unsigned | 是 | IDX | 来源原始记录ID |
| `ingredient_text` | text | 是 |  | 配料表原文 |
| `allergen_text` | text | 是 |  | 致敏原标注原文 |
| `allergen_labeled` | tinyint(1) | 否 |  | 致敏原是否明确标注(0未标注 1已标注) |
| `label_completeness` | varchar(30) | 是 |  | 标签完整性标记(COMPLETE/MISSING_INGREDIENT/MISSING_NUTRITION/PARTIAL) |
| `source_updated_at` | datetime | 是 |  | 来源更新时间 |
| `is_adopted` | tinyint(1) | 否 |  | 是否作为当前展示版本(0历史/备选 1当前采用) |
| `captured_at` | datetime | 否 |  | 采集时间 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.9 biz_label_nutrition（结构化营养成分）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `label_id` | bigint unsigned | 否 | UK | 标签版本ID |
| `product_id` | bigint unsigned | 否 | IDX | 标准产品ID(冗余外键以加速单品与筛选查询) |
| `basis_type` | varchar(20) | 否 |  | 营养换算基准(per_100g/per_100ml) |
| `serving_size` | varchar(50) | 是 |  | 标签原始每份规格(如30g/份) |
| `energy_kj` | decimal(8,2) | 是 |  | 能量(kJ/100g或100mL) |
| `energy_kcal` | decimal(8,2) | 是 |  | 能量(kcal/100g或100mL) |
| `protein_g` | decimal(8,3) | 是 |  | 蛋白质(g/100g或100mL) |
| `fat_g` | decimal(8,3) | 是 |  | 脂肪(g/100g或100mL) |
| `saturated_fat_g` | decimal(8,3) | 是 |  | 饱和脂肪(g/100g或100mL) |
| `trans_fat_g` | decimal(8,3) | 是 |  | 反式脂肪(g/100g或100mL) |
| `carbs_g` | decimal(8,3) | 是 |  | 碳水化合物(g/100g或100mL) |
| `sugar_g` | decimal(8,3) | 是 |  | 糖(g/100g或100mL，NULL表示未标注) |
| `dietary_fiber_g` | decimal(8,3) | 是 |  | 膳食纤维(g/100g或100mL) |
| `sodium_mg` | decimal(10,3) | 是 | IDX | 钠(mg/100g或100mL，NULL表示未标注) |
| `nutrition_complete` | tinyint(1) | 否 |  | 核心营养字段是否完整(0缺失 1完整) |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.10 biz_additive（添加剂知识）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `additive_name` | varchar(100) | 否 | UK | 添加剂标准名称 |
| `ins_no` | varchar(20) | 是 | IDX | 国际编码(INS) |
| `cns_no` | varchar(20) | 是 | IDX | 中国编码(CNS) |
| `function_class` | varchar(50) | 否 | IDX | 功能类别(防腐剂/着色剂/甜味剂/抗氧化剂/乳化剂等) |
| `common_uses` | varchar(300) | 是 |  | 常见食品用途 |
| `knowledge_text` | text | 否 |  | 客观科普说明(仅作知识科普，不作合规判定) |
| `knowledge_source` | varchar(200) | 是 |  | 科普内容来源说明 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.11 biz_ingredient（标准配料）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `std_name` | varchar(100) | 否 | UK | 配料标准名称 |
| `ingredient_type` | varchar(30) | 否 |  | 配料分类(主料/辅料/香辛料/食品添加剂/复合配料) |
| `additive_id` | bigint unsigned | 是 | IDX | 关联添加剂知识ID(仅食品添加剂填值) |
| `is_allergen` | tinyint(1) | 否 | IDX | 是否属常见致敏物质(0否 1是) |
| `allergen_type` | varchar(50) | 是 |  | 致敏原标准类别(花生/麸质谷物/乳/大豆/坚果/蛋等) |
| `description` | varchar(500) | 是 |  | 配料基础说明 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.12 biz_ingredient_alias（配料别名）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `ingredient_id` | bigint unsigned | 否 | IDX | 标准配料ID |
| `alias_name` | varchar(100) | 否 | UK | 配料别名/俗称/英文名/编码写法 |
| `alias_type` | varchar(30) | 否 |  | 别名类型(SYNONYM/ENGLISH/INS/CNS/ABBR) |
| `source_note` | varchar(200) | 是 |  | 词条来源或人工确认备注 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.13 biz_product_ingredient（产品配料明细）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `product_id` | bigint unsigned | 否 | IDX | 标准产品ID |
| `label_id` | bigint unsigned | 否 | IDX | 标签版本ID |
| `ingredient_id` | bigint unsigned | 是 | IDX | 标准配料ID(未映射成功时为NULL) |
| `parent_id` | bigint unsigned | 是 | IDX | 父级配料明细ID(用于复合配料括号嵌套层级) |
| `raw_name` | varchar(200) | 否 |  | 标签配料原文片段 |
| `position_no` | int unsigned | 否 |  | 配料表前序展开顺序号(从1开始，保留递减顺序) |
| `depth_level` | tinyint unsigned | 否 |  | 括号嵌套深度(1为顶层配料) |
| `declared_percent` | decimal(5,2) | 是 |  | 标签标示含量百分比(0.00-100.00) |
| `declared_relation` | varchar(10) | 是 |  | 含量比较符号(=/＞=/＜=) |
| `declared_form` | varchar(100) | 是 |  | 标示形态/类别前缀(如防腐剂/甜味剂) |
| `map_status` | varchar(20) | 否 | IDX | 映射状态(MAPPED/PENDING/UNRECOGNIZED) |
| `map_confidence` | decimal(5,4) | 是 |  | 名称映射置信度(0.0000-1.0000) |
| `parser_version` | varchar(30) | 是 |  | 解析器及词典版本号 |
| `fail_reason` | varchar(200) | 是 |  | 未映射或解析异常原因 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.14 biz_user_rule（用户关注规则）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `rule_code` | varchar(50) | 否 | IDX | 规则编码(同类规则跨版本保持一致) |
| `rule_type` | varchar(20) | 否 | IDX | 规则类型(ALLERGEN/NUTRITION) |
| `rule_name` | varchar(100) | 否 |  | 关注项名称(如花生/钠/糖) |
| `target_allergen` | varchar(50) | 是 |  | 匹配的致敏原标准类别 |
| `nutrient_field` | varchar(30) | 是 |  | 匹配的营养字段名(如sodium_mg/sugar_g) |
| `compare_op` | varchar(10) | 是 |  | 比较操作符(＞/＜=等) |
| `threshold_value` | decimal(10,3) | 是 |  | 个人关注阈值 |
| `threshold_unit` | varchar(20) | 是 |  | 阈值单位(mg/100g, g/100g) |
| `rule_version` | varchar(20) | 否 | IDX | 规则版本号(新增版本而非覆盖历史) |
| `hint_level` | varchar(20) | 否 |  | 提示级别(PERSONAL_TIP，非违法判定) |
| `description` | varchar(500) | 是 |  | 规则触发说明 |
| `is_active` | tinyint(1) | 否 |  | 是否启用(0停用 1启用) |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.15 biz_interpret_run（解读批次）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `run_time` | datetime | 否 | IDX | 批次执行时间 |
| `scope_type` | varchar(20) | 否 |  | 解读范围类型(ALL/CATEGORY/PRODUCT/INCREMENTAL) |
| `scope_desc` | varchar(200) | 否 |  | 解读范围描述 |
| `rule_version` | varchar(20) | 否 | IDX | 本批次使用的规则版本号 |
| `total_products` | int unsigned | 否 |  | 涉及产品总数 |
| `hit_count` | int unsigned | 否 |  | 生成解读/提示条数 |
| `status` | varchar(20) | 否 |  | 批次状态(RUNNING/SUCCESS/FAILED) |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.16 biz_interpret_result（解读结果）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `run_id` | bigint unsigned | 否 | IDX | 解读批次ID |
| `product_id` | bigint unsigned | 否 | IDX | 标准产品ID |
| `label_id` | bigint unsigned | 是 | IDX | 依据的标签版本ID |
| `rule_id` | bigint unsigned | 是 | IDX | 命中的用户关注规则ID |
| `additive_id` | bigint unsigned | 是 | IDX | 关联的添加剂知识ID |
| `info_type` | varchar(20) | 否 |  | 信息分级(FACT客观事实/KNOWLEDGE知识科普/PERSONAL_TIP个人提示) |
| `conclusion_state` | varchar(20) | 否 |  | 客观状态(FIT适合/UNFIT不适合/INSUFFICIENT_INFO信息不足/INFO_ONLY仅信息展示) |
| `evidence_text` | text | 否 |  | 原文依据或科普说明 |
| `rule_version` | varchar(20) | 是 |  | 生成时所用规则版本 |
| `generated_at` | datetime | 否 |  | 结果生成时间 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.17 biz_inspection_record（抽检验证样本）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `raw_id` | bigint unsigned | 否 | IDX | 关联原始公告记录ID |
| `product_id` | bigint unsigned | 是 | IDX | 匹配的标准产品ID(未匹配到则为NULL) |
| `announced_product_name` | varchar(200) | 否 |  | 公告原文标示产品名称 |
| `item_name` | varchar(100) | 否 |  | 抽检检验项目 |
| `detected_value` | varchar(100) | 是 |  | 公告载明检出值 |
| `standard_limit` | varchar(100) | 是 |  | 公告载明标准限值 |
| `notice_conclusion` | varchar(30) | 是 |  | 官方公告原载结论(仅客观转引，不自行推论) |
| `notice_title` | varchar(300) | 是 |  | 监管抽检通告标题 |
| `notice_date` | date | 是 | IDX | 通告发布日期 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.18 sys_user（后台用户）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `username` | varchar(50) | 否 | UK | 登录账号 |
| `password_hash` | varchar(100) | 否 |  | 密码哈希值(不存明文) |
| `nickname` | varchar(50) | 否 |  | 显示名称 |
| `role_code` | varchar(30) | 否 |  | 角色编码(ADMIN管理员/DATA_OPS数据维护员/ANALYST只读分析员) |
| `status` | tinyint | 否 | IDX | 账号状态(0禁用 1正常) |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |

### A.19 sys_operation_log（操作审计日志）

| 字段名 | 类型 | 可空 | 键 | 说明 |
|---|---|---|---|---|
| `id` | bigint unsigned | 否 | PK | 主键 |
| `user_id` | bigint unsigned | 是 | IDX | 操作人ID |
| `action` | varchar(100) | 否 |  | 操作动作描述 |
| `target_table` | varchar(64) | 是 | IDX | 关联目标表名 |
| `target_id` | bigint unsigned | 是 |  | 关联目标记录ID |
| `detail` | varchar(500) | 是 |  | 操作详情摘要 |
| `create_time` | datetime | 否 |  | 创建时间 |
| `update_time` | datetime | 否 |  | 更新时间 |
| `deleted` | tinyint(1) | 否 |  | 删除标志(0未删除 1已删除) |
