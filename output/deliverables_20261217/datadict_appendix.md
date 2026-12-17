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
