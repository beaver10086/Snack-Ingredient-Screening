-- ============================================================
-- 阶段五：知识库与用户关注规则（幂等，可重复执行）
-- 对应需求：FR-4 / PDF 6.3（添加剂知识库）、6.4（表驱动规则）、6.5（验收）
--
-- 本脚本三项产出：
--   A. 补齐添加剂知识条目的来源标注（阶段四扩词典时遗漏的 15 条）
--   B. 用 PDF 6.3 样例锚定 5 条常见添加剂知识（幂等，只填空不覆盖已有内容）
--   C. 用户关注规则：确认 9 条 v1.0；新增「芝麻」关注项与「钠 v1.1」；
--      停用钠 v1.0 但保留该行 —— 演示 PDF 6.4 的表驱动、版本化、可停用三件事
--
-- 设计原则：
--   1. 不写死自增 id：规则用 uk_rule_code_version(rule_code, rule_version) 作业务键
--   2. 不编造 CNS 编码：仅 PDF 6.3 明确给出的编码入种子，其余保持 NULL
--   3. 不删除历史：钠 v1.0 只改 is_active=0，历史解读结果仍可按 rule_id 追溯
--   4. 全脚本幂等：重跑不新增行、不降级已有内容
-- ============================================================

-- ------------------------------------------------------------
-- A. 补齐知识来源标注
--    阶段四为解析映射扩到 102 条添加剂时，15 条未标 knowledge_source。
--    按功能类别回填：营养强化剂依据 GB 14880，其余依据 GB 2760。
--    WHERE 条件保证只对空值生效，重跑无副作用。
-- ------------------------------------------------------------
UPDATE biz_additive
SET knowledge_source = CASE
    WHEN function_class LIKE '%/%'                   THEN 'GB 2760 / GB 14880 功能类别'
    WHEN function_class LIKE '%营养强化剂%'           THEN 'GB 14880 营养强化剂'
    ELSE 'GB 2760 功能类别'
END
WHERE knowledge_source IS NULL OR knowledge_source = '';

-- ------------------------------------------------------------
-- B. PDF 6.3 样例锚定的 5 条常见添加剂知识
--    ON DUPLICATE KEY UPDATE 用 COALESCE(NULLIF(...), VALUES(...))
--    —— 只在字段为空时补入，不覆盖阶段四已写好的更详细科普文本。
--    cns_no 只写 PDF 6.3 明确列出的编码；大豆磷脂样例为 NULL，故不编造。
-- ------------------------------------------------------------
INSERT INTO biz_additive
    (additive_name, ins_no, cns_no, function_class, common_uses, knowledge_text, knowledge_source)
VALUES
    ('山梨酸钾', '202', '17.004', '防腐剂',
     '饮料、糖果、糕点',
     '常见食品防腐剂，可抑制霉菌和酵母菌生长，延长保质期；在规定使用范围内属于常见配料。',
     'GB 2760 功能类别'),
    ('柠檬黄', '102', '08.006', '着色剂',
     '糖果、饮料、糕点',
     '一种水溶性合成食用色素，常用于糖果、糕点等着色，标签常标示为「着色剂（柠檬黄）」。',
     'GB 2760 功能类别'),
    ('特丁基对苯二酚', '319', '04.007', '抗氧化剂',
     '油脂、膨化食品',
     '常用于油脂和膨化食品的抗氧化剂，可延缓油脂氧化变质；配料表中常见英文简写「TBHQ」。',
     'GB 2760 功能类别'),
    ('三氯蔗糖', '955', '19.016', '甜味剂',
     '饮料、乳制品、糖果',
     '一种高倍甜味剂，甜度约为蔗糖的数百倍，常用于低糖或无糖产品。',
     'GB 2760 功能类别'),
    ('大豆磷脂', '322', NULL, '乳化剂',
     '巧克力、烘焙食品',
     '来源于大豆的天然乳化剂，同时属于常见致敏物质，标签中需注意致敏提示。',
     'GB 2760 功能类别')
ON DUPLICATE KEY UPDATE
    ins_no           = COALESCE(NULLIF(ins_no, ''), VALUES(ins_no)),
    cns_no           = COALESCE(NULLIF(cns_no, ''), VALUES(cns_no)),
    knowledge_source = COALESCE(NULLIF(knowledge_source, ''), VALUES(knowledge_source));

-- ------------------------------------------------------------
-- C-1. 确认 9 条 v1.0 规则（PDF 6.4 样例 + 项目扩展的 3 条）
--      以 (rule_code, rule_version) 为键；已是 v1.1 的钠规则不受此处影响。
--      注：钠 v1.0 的 is_active 在此先置 0，因为 v1.1 已启用（见 C-3）。
-- ------------------------------------------------------------
INSERT INTO biz_user_rule
    (rule_code, rule_type, rule_name, target_allergen, nutrient_field,
     compare_op, threshold_value, threshold_unit,
     rule_version, hint_level, description, is_active)
VALUES
    ('RULE_ALLERGEN_PEANUT',  'ALLERGEN',  '花生',     '花生',     NULL,        NULL, NULL,   NULL,      'v1.0', 'PERSONAL_TIP', '配料或致敏原中含花生或花生制品时给出个人提示', 1),
    ('RULE_ALLERGEN_GLUTEN',  'ALLERGEN',  '麸质谷物', '麸质谷物', NULL,        NULL, NULL,   NULL,      'v1.0', 'PERSONAL_TIP', '配料中含小麦、大麦等含麸质谷物时给出个人提示', 1),
    ('RULE_ALLERGEN_MILK',    'ALLERGEN',  '乳',       '乳',       NULL,        NULL, NULL,   NULL,      'v1.0', 'PERSONAL_TIP', '配料中含乳或乳制品时给出个人提示', 1),
    ('RULE_ALLERGEN_NUTS',    'ALLERGEN',  '坚果',     '坚果',     NULL,        NULL, NULL,   NULL,      'v1.0', 'PERSONAL_TIP', '配料中含扁桃仁、腰果、核桃仁等坚果类时给出个人提示', 1),
    ('RULE_ALLERGEN_SOY',     'ALLERGEN',  '大豆',     '大豆',     NULL,        NULL, NULL,   NULL,      'v1.0', 'PERSONAL_TIP', '配料中含大豆或大豆磷脂等大豆衍生成分时给出个人提示', 1),
    ('RULE_ALLERGEN_EGG',     'ALLERGEN',  '蛋',       '蛋',       NULL,        NULL, NULL,   NULL,      'v1.0', 'PERSONAL_TIP', '配料中含鸡蛋或蛋制品时给出个人提示', 1),
    ('RULE_NUTR_SODIUM',      'NUTRITION', '钠',       NULL,       'sodium_mg', '>',  600.000, 'mg/100g', 'v1.0', 'PERSONAL_TIP', '钠含量高于 600 mg/100g 时给出个人控钠提示（v1.0 已由 v1.1 取代，保留供历史结果追溯）', 0),
    ('RULE_NUTR_SUGAR',       'NUTRITION', '糖',       NULL,       'sugar_g',   '>',  25.000,  'g/100g',  'v1.0', 'PERSONAL_TIP', '糖含量高于 25 g/100g 时给出个人控糖提示', 1),
    ('RULE_NUTR_CARBS',       'NUTRITION', '碳水化合物', NULL,     'carbs_g',   '>',  60.000,  'g/100g',  'v1.0', 'PERSONAL_TIP', '碳水化合物含量高于 60 g/100g 时给出个人提示', 1)
ON DUPLICATE KEY UPDATE
    rule_name      = VALUES(rule_name),
    hint_level     = VALUES(hint_level),
    description    = VALUES(description);

-- ------------------------------------------------------------
-- C-2. 新增关注项示例：「芝麻」
--      演示 PDF 6.4 的「新增关注项只需 INSERT 一行数据，无需修改代码」。
--      芝麻在 biz_ingredient 中已有 2 条标为致敏原，规则有真实匹配对象。
-- ------------------------------------------------------------
INSERT INTO biz_user_rule
    (rule_code, rule_type, rule_name, target_allergen, nutrient_field,
     compare_op, threshold_value, threshold_unit,
     rule_version, hint_level, description, is_active)
VALUES
    ('RULE_ALLERGEN_SESAME', 'ALLERGEN', '芝麻', '芝麻', NULL, NULL, NULL, NULL,
     'v1.0', 'PERSONAL_TIP', '配料中含芝麻或芝麻制品时给出个人提示', 1)
ON DUPLICATE KEY UPDATE
    rule_name   = VALUES(rule_name),
    is_active   = 1;

-- ------------------------------------------------------------
-- C-3. 版本演进示例：钠规则 v1.1
--      rule_code 与 v1.0 相同（同类规则跨版本保持一致），rule_version 不同。
--      阈值由 600 收紧到 550 mg/100g —— 这是用户个人关注线的调整，
--      不是法规限值，也不作任何合规判定（PDF 6.6）。
-- ------------------------------------------------------------
INSERT INTO biz_user_rule
    (rule_code, rule_type, rule_name, target_allergen, nutrient_field,
     compare_op, threshold_value, threshold_unit,
     rule_version, hint_level, description, is_active)
VALUES
    ('RULE_NUTR_SODIUM', 'NUTRITION', '钠', NULL, 'sodium_mg', '>', 550.000, 'mg/100g',
     'v1.1', 'PERSONAL_TIP',
     '钠含量高于 550 mg/100g 时给出个人控钠提示；本版本收紧了个人关注阈值（v1.0 仍保留，供历史解读结果追溯）',
     1)
ON DUPLICATE KEY UPDATE
    threshold_value = VALUES(threshold_value),
    description     = VALUES(description),
    is_active       = 1;

-- 兜底：无论重跑顺序如何，确保 v1.0 停用、v1.1 启用。
-- v1.0 行不删除 —— 历史 biz_interpret_result 通过 rule_id=7 仍可追溯到当时的 v1.0 规则。
UPDATE biz_user_rule SET is_active = 0
WHERE rule_code = 'RULE_NUTR_SODIUM' AND rule_version = 'v1.0';
UPDATE biz_user_rule SET is_active = 1
WHERE rule_code = 'RULE_NUTR_SODIUM' AND rule_version = 'v1.1';

-- ============================================================
-- 验收（PDF 6.5）：
--   SELECT rule_type, rule_name, rule_version FROM biz_user_rule WHERE is_active=1;
--   SELECT function_class, COUNT(*) FROM biz_additive GROUP BY function_class;
--   验收点：常见添加剂都有知识条目；规则版本非空；规则可停用而不删除。
--   版本追溯：
--   SELECT i.evidence_text, i.rule_version, r.threshold_value
--   FROM biz_interpret_result i LEFT JOIN biz_user_rule r ON r.id=i.rule_id
--   WHERE i.rule_id IS NOT NULL LIMIT 5;
--   —— 历史结果仍指向 v1.0 的 600 mg/100g，证明「版本更新不改写历史」。
-- ============================================================
