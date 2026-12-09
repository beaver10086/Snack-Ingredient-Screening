-- ============================================================================
-- 阶段四 T4 补充：第三轮词典扩充（补 T8 待确认高频 + 补齐维生素/矿物质类）
--
-- 依据：database/待确认配料清单.csv 中人工判定为"真实配料"的条目。
-- 噪声（纯符号、切分残片、尾部说明文字）不进词典，由解析器的 is_noise 拦截。
--
-- 跨机器安全：全部用 std_name / alias_name / additive_name 业务唯一键做
-- ON DUPLICATE KEY，不写死任何自增 id，保证五个人各自重跑结果一致。
-- ============================================================================

USE snack_ingredient_screening;

-- ---------------------------------------------------------------------------
-- 1. 新增标准配料
-- ---------------------------------------------------------------------------

INSERT INTO biz_ingredient
  (std_name, ingredient_type, is_allergen, allergen_type, additive_id, description)
VALUES
  -- 蛋白质与肉蛋水产类
  ('牛肉',        'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('肉松',        'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('辣味鸡肉松',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('鱼',          'FOOD', 1, '鱼类', NULL, 'T4 第三轮'),
  ('鸭蛋黄',      'FOOD', 1, '蛋', NULL, 'T4 第三轮'),
  ('蛋',          'FOOD', 1, '蛋', NULL, 'T4 第三轮'),
  ('大豆分离蛋白','FOOD', 1, '大豆', NULL, 'T4 第三轮'),
  ('蛋白粉',      'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('酸水解植物蛋白调味液','FOOD', 0, NULL, NULL, 'T4 第三轮'),

  -- 乳制品类
  ('炼乳',        'FOOD', 1, '乳', NULL, 'T4 第三轮'),
  ('干酪制品',    'FOOD', 1, '乳', NULL, 'T4 第三轮'),
  ('牛奶制品',    'FOOD', 1, '乳', NULL, 'T4 第三轮'),
  ('牛乳风味粉',  'FOOD', 1, '乳', NULL, 'T4 第三轮'),
  ('马斯卡布尼干酪','FOOD', 1, '乳', NULL, 'T4 第三轮'),
  ('马斯卡彭芝士粉','FOOD', 1, '乳', NULL, 'T4 第三轮'),
  ('奶味固体饮料','FOOD', 1, '乳', NULL, 'T4 第三轮'),

  -- 糖与糖浆类
  ('蜂蜜',        'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('蜂蜜味酱',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('伊代欣糖浆',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('麦芽糖醇液',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('抗性糊精',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('D-甘露糖醇',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),

  -- 油脂类
  ('葵花籽油',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('代可可脂',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),

  -- 果蔬与馅料类
  ('鲜洋葱',      'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('红桔丁',      'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('青红丝',      'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('糖纳绿豆',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('白豆沙',      'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('香芋馅',      'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('玫瑰酱',      'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('拉丝麻薯',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('沙拉酱',      'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('可思达酱',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('牛脂风味酱',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('榛子浆',      'FOOD', 1, '坚果', NULL, 'T4 第三轮'),
  ('果酱',        'FOOD', 0, NULL, NULL, 'T4 第三轮'),

  -- 浓缩汁类
  ('浓缩苹果汁',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('浓缩桃汁',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('浓缩草莓汁',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('浓缩荔枝汁',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('浓缩甜菜汁',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('浓缩果蔬汁',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('还原果汁',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('脱色脱酸苹果浓缩汁','FOOD', 0, NULL, NULL, 'T4 第三轮'),

  -- 粉体与谷物类
  ('大麦麦芽粉',  'FOOD', 1, '麸质谷物', NULL, 'T4 第三轮'),
  ('液体麦精',    'FOOD', 1, '麸质谷物', NULL, 'T4 第三轮'),
  ('速溶绿茶粉',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('食醋粉',      'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('蒜香调味粉',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('戚风蛋糕预拌粉','FOOD', 1, '麸质谷物', NULL, 'T4 第三轮'),

  -- 调味与香精类
  ('调味料',      'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('云贵土豆原味复合调料','FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('酵母用香精',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('鸡肉粉末香精','FOOD', 0, NULL, NULL, 'T4 第三轮'),

  -- 食品原料与加工助剂
  ('酵母',        'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('钝顶螺旋藻',  'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('德氏乳杆菌保加利亚种','FOOD', 1, '乳', NULL, 'T4 第三轮'),
  ('乳酸链球菌素', 'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（天然防腐剂）'),
  ('固体饮料',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('风味饮料',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('食品馅料',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('表面装饰',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('彩色硬糖颗粒','FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('代可可脂巧克力颗粒','FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('葵花籽仁',    'FOOD', 0, NULL, NULL, 'T4 第三轮'),
  ('栀子紫',      'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（天然色素）'),
  ('甜菜红',      'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（天然色素）'),

  -- 维生素与矿物质（营养强化剂）
  ('维生素B1',    'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（硫胺素）'),
  ('维生素B6',    'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（吡哆醇）'),
  ('维生素B12',   'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（钴胺素）'),
  ('维生素E',     'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（生育酚）'),
  ('维生素B',     'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（B 族统称）'),
  ('泛酸',        'ADDITIVE', 0, NULL, NULL, 'T4 第三轮'),
  ('生物素',      'ADDITIVE', 0, NULL, NULL, 'T4 第三轮'),
  ('盐酸硫胺素',  'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（维生素B1）'),
  ('盐酸吡哆醇',  'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（维生素B6）'),
  ('醋酸视黄酯',  'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（维生素A）'),
  ('D-异抗坏血酸钠','ADDITIVE', 0, NULL, NULL, 'T4 第三轮（抗氧化剂）'),

  -- 其他
  ('葡萄糖酸内酯','ADDITIVE', 0, NULL, NULL, 'T4 第三轮（别名归一到已有条目时优先别名表）'),
  ('磷酸氢二铵',  'ADDITIVE', 0, NULL, NULL, 'T4 第三轮'),
  ('脱脂乙酸钠',  'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（OCR 疑为脱氢乙酸钠，人工核对）'),
  ('麸质谷物',    'FOOD', 1, '麸质谷物', NULL, 'T4 第三轮（致敏原类目名）'),
  ('甲壳纲类动物','FOOD', 1, '甲壳类', NULL, 'T4 第三轮'),
  ('紫甘蓝色素',  'ADDITIVE', 0, NULL, NULL, 'T4 第三轮（天然色素，日文 アカキャベツ色素）'),
  ('乳酸菌饮料',  'FOOD', 1, '乳', NULL, 'T4 第三轮（日文 乳酸菌飲料）'),
  ('奶油冰沙',    'FOOD', 1, '乳', NULL, 'T4 第三轮')
ON DUPLICATE KEY UPDATE
  ingredient_type = VALUES(ingredient_type),
  is_allergen = VALUES(is_allergen),
  allergen_type = VALUES(allergen_type);

-- ---------------------------------------------------------------------------
-- 2. 新增别名（把标签原文的各种写法归一到标准名）
--    用 JOIN biz_ingredient ON std_name 定位，避免依赖自增 id
-- ---------------------------------------------------------------------------

INSERT INTO biz_ingredient_alias (ingredient_id, alias_name, alias_type)
SELECT i.id, t.alias_name, t.alias_type
FROM (
  SELECT '牛肉' AS std_name, '牛' AS alias_name, 'SYNONYM' AS alias_type UNION ALL
  SELECT '牛脂风味酱', '食用牛脂', 'SYNONYM' UNION ALL
  SELECT '葵花籽油', '精选葵花籽油', 'SYNONYM' UNION ALL
  SELECT '葵花籽油', '葵花油', 'SYNONYM' UNION ALL
  SELECT '葵花籽仁', '葵花籽', 'SYNONYM' UNION ALL
  SELECT '葡萄糖酸内酯', '葡萄糖酸-δ-内酯', 'ORTHOGRAPHIC' UNION ALL
  SELECT '葡萄糖酸内酯', '葡萄糖酸-8-内酯', 'OCR_ERROR' UNION ALL
  SELECT 'D-异抗坏血酸钠', '异抗坏血酸钠', 'SYNONYM' UNION ALL
  SELECT '维生素E', '生育酚', 'SYNONYM' UNION ALL
  SELECT '维生素E', 'dl-α-生育酚', 'SYNONYM' UNION ALL
  SELECT '维生素B1', '硫胺素', 'SYNONYM' UNION ALL
  SELECT '维生素B6', '吡哆醇', 'SYNONYM' UNION ALL
  SELECT '维生素B12', '钴胺素', 'SYNONYM' UNION ALL
  SELECT '维生素C', 'L-抗坏血酸', 'SYNONYM' UNION ALL
  SELECT '干酪制品', '芝士制品', 'SYNONYM' UNION ALL
  SELECT '马斯卡彭芝士粉', '马斯卡彭粉', 'SYNONYM' UNION ALL
  SELECT '代可可脂', '代可可脂巧克力', 'SYNONYM' UNION ALL
  SELECT '酵母抽提物', '酵母提取物', 'SYNONYM' UNION ALL
  SELECT '酿造酱油', '酱油', 'SYNONYM' UNION ALL
  SELECT '食醋', '醋', 'SYNONYM' UNION ALL
  SELECT '大豆分离蛋白', '分离大豆蛋白', 'SYNONYM' UNION ALL
  -- 日文标签写法（进口/跨境商品包装）：日文原词 -> 中文标准名
  SELECT '甘油', 'グリセリン', 'FOREIGN' UNION ALL
  SELECT '糖浆', '水あめ', 'FOREIGN' UNION ALL
  SELECT '糖浆', '水飴', 'FOREIGN' UNION ALL
  SELECT '浓缩草莓汁', '濃縮ストロベリー果汁', 'FOREIGN' UNION ALL
  SELECT '浓缩苹果汁', '濃縮りんご果汁', 'FOREIGN' UNION ALL
  SELECT '蔓越莓干', '蔓越莓', 'SYNONYM' UNION ALL
  SELECT '葡萄干', '提子干', 'SYNONYM' UNION ALL
  SELECT '葡萄干', '提子', 'COLLOQUIAL' UNION ALL
  SELECT '紫甘蓝色素', 'アカキャベツ色素', 'FOREIGN' UNION ALL
  SELECT '乳酸菌饮料', '乳酸菌飲料', 'FOREIGN' UNION ALL
  SELECT '乳酸菌饮料', '乳酸菌饮料饮品', 'SYNONYM'
) t
JOIN biz_ingredient i ON i.std_name = t.std_name AND i.deleted = 0
ON DUPLICATE KEY UPDATE
  ingredient_id = VALUES(ingredient_id),
  alias_type = VALUES(alias_type);

-- ---------------------------------------------------------------------------
-- 3. 添加剂知识库补充（真实数据里出现但尚未建档的编码与名称）
-- ---------------------------------------------------------------------------

INSERT INTO biz_additive
  (additive_name, ins_no, function_class, common_uses, knowledge_text)
VALUES
  ('乳酸链球菌素', '234', '防腐剂', '乳制品、肉制品、罐头',
   '由乳酸乳球菌发酵产生的天然多肽类防腐剂，对革兰氏阳性菌抑制作用明显，在消化道内可被蛋白酶分解。'),
  ('D-异抗坏血酸钠', '316', '抗氧化剂', '肉制品、果蔬罐头、饮料',
   '异抗坏血酸的钠盐，防止食品氧化变色，常与亚硝酸盐配合用于肉制品护色。'),
  ('磷酸氢二铵', '342ii', '酸度调节剂', '焙烤食品、发酵助剂',
   '用作面团调节剂与酵母营养源，也用于缓冲体系调节酸碱度。'),
  ('甜菜红', '162', '着色剂', '糖果、饮料、乳制品',
   '从红甜菜根提取的天然色素，主要成分为甜菜红苷，色泽随 pH 变化，不耐高温。'),
  ('栀子紫', NULL, '着色剂', '面制品、糖果',
   '从栀子果实中提取的天然色素，主要成分为京尼平苷的衍生物，遇酸呈紫色。'),
  ('维生素B1', '101', '营养强化剂', '谷物制品、饮料',
   '即硫胺素，参与糖代谢，缺乏可致脚气病，是面粉与米制品的常见强化剂。'),
  ('维生素B6', NULL, '营养强化剂', '谷物制品、饮料',
   '包括吡哆醇、吡哆醛、吡哆胺三种形式，参与氨基酸代谢。'),
  ('维生素B12', NULL, '营养强化剂', '饮料、乳制品',
   '即钴胺素，参与红细胞生成，主要来源于动物性食品，素食者易缺乏。'),
  ('维生素E', '307', '抗氧化剂/营养强化剂', '食用油、坚果制品',
   '即生育酚，既是脂溶性抗氧化剂也是必需营养素，可防止油脂氧化酸败。'),
  ('泛酸', NULL, '营养强化剂', '谷物制品、饮料',
   '即维生素B5，辅酶A 的组成成分，广泛存在于天然食物中。'),
  ('生物素', NULL, '营养强化剂', '谷物制品、饮料',
   '即维生素B7，参与羧化反应，缺乏较少见。'),
  ('盐酸硫胺素', '101', '营养强化剂', '谷物制品、饮料',
   '维生素B1 的盐酸盐形式，水溶性好，是食品强化常用形态。'),
  ('盐酸吡哆醇', NULL, '营养强化剂', '谷物制品、饮料',
   '维生素B6 的盐酸盐形式，稳定性优于游离吡哆醇。'),
  ('醋酸视黄酯', NULL, '营养强化剂', '乳制品、食用油',
   '维生素A 的醋酸酯形式，稳定性好，用于食品营养强化。')
ON DUPLICATE KEY UPDATE
  ins_no = VALUES(ins_no),
  function_class = VALUES(function_class),
  common_uses = VALUES(common_uses),
  knowledge_text = VALUES(knowledge_text);
