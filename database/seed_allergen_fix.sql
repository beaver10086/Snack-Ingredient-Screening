-- ============================================================================
-- 阶段四 T7 修正：补全配料表里漏标的致敏原
--
-- 背景：交叉校验（crawler/verify_crosscheck.py）发现，标签申报了「芝麻」
--       「甲壳类」，但对应配料 is_allergen=0，导致解析侧查不出致敏原。
--       这是数据缺陷，不是解析逻辑问题。
--
-- 判定依据：GB 7718《预包装食品标签通则》附录 C 致敏物质列表，
--           以及欧盟 14 类致敏原清单（数据源 allergens_tags 用的就是这套）。
--
-- 收录原则：只标"配料名本身即确定含该致敏原"的条目。
--           例如「起酥油」「人造奶油」可能为纯植物油脂，来源不确定，
--           不标致敏原，避免过度判定；这类应由标签申报字段决定。
--
-- 跨机器安全：按 std_name 业务唯一键更新，不依赖自增 id。
-- ============================================================================

USE snack_ingredient_screening;

-- 芝麻及其制品
UPDATE biz_ingredient
SET is_allergen = 1, allergen_type = '芝麻'
WHERE std_name IN ('芝麻', '白芝麻', '黑芝麻', '芝麻酱', '芝麻粉') AND deleted = 0;

-- 甲壳类
UPDATE biz_ingredient
SET is_allergen = 1, allergen_type = '甲壳类'
WHERE std_name IN ('虾粉', '虾皮', '虾仁', '虾米', '蟹粉', '蟹肉',
                   '甲壳纲类动物') AND deleted = 0;

-- 鱼类
UPDATE biz_ingredient
SET is_allergen = 1, allergen_type = '鱼类'
WHERE std_name IN ('鱼露', '鱼粉', '鱼', '鳀鱼', '鲣鱼') AND deleted = 0;

-- 蛋制品（蛋黄/全蛋粉类明确含蛋）
UPDATE biz_ingredient
SET is_allergen = 1, allergen_type = '蛋'
WHERE std_name IN ('蛋黄粉', '蛋清粉', '全蛋粉', '鸭蛋黄', '蛋') AND deleted = 0;

-- 「海鲜粉调味料」成分含虾蟹贝类，按甲壳类标注（配料名已明确"海鲜"）
UPDATE biz_ingredient
SET is_allergen = 1, allergen_type = '甲壳类'
WHERE std_name = '海鲜粉调味料' AND deleted = 0;

-- ---------------------------------------------------------------------------
-- T5 修正：交叉校验发现的 INS 编码错误 / 缺失
--
-- 1) 硬脂酸镁：库里登记为 470（脂肪酸镁盐类），但标签标注 e572。
--    按 INS 标准，硬脂酸镁（Magnesium stearate）为 572，470 是"脂肪酸镁盐"大类。
--    这里以具体物质编码 572 为准。
-- 2) 明胶：库内无添加剂条目，标签 203 标注 e428。
-- ---------------------------------------------------------------------------

UPDATE biz_additive
SET ins_no = '572'
WHERE additive_name = '硬脂酸镁';

INSERT INTO biz_additive
  (additive_name, ins_no, function_class, common_uses, knowledge_text)
VALUES
  ('明胶', '428', '增稠剂/稳定剂', '糖果、果冻、胶囊、乳制品',
   '由动物胶原蛋白水解制得的蛋白质类增稠剂，具有凝胶性，是软糖与果冻的主要胶体。')
ON DUPLICATE KEY UPDATE
  ins_no = VALUES(ins_no),
  function_class = VALUES(function_class),
  common_uses = VALUES(common_uses),
  knowledge_text = VALUES(knowledge_text);

-- 明胶同时是 GELATIN 来源，按欧盟 14 类不属于致敏原，不做 is_allergen 标记
UPDATE biz_ingredient
SET additive_id = (SELECT id FROM (SELECT id FROM biz_additive WHERE additive_name='明胶' LIMIT 1) t)
WHERE std_name = '明胶' AND deleted = 0;
