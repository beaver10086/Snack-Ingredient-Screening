-- ============================================================
-- 阶段五补强：依据官方 GB 2760-2024 数据库回填 CNS 编码（幂等）
-- 数据源：https://gb2760.cfsa.net.cn/addtives.html （CFSA 秘书处，已更新至 2026 年第 5 号公告）
-- 覆盖：75 条；只填空不覆盖（WHERE cns_no IS NULL OR cns_no=''），可重复执行
-- 人工核定的复合条目按官方 CNS/INS 列表顺序一一对应，见每条注释
-- 官方库无数据的条目（营养强化剂/香料/泛称）保持 NULL，不猜编码
-- ============================================================

START TRANSACTION;

-- D-异抗坏血酸钠: INS 316 -> CNS 04.018 | 官方 D-异抗坏血酸及其钠盐第 2 项，INS 316
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/265.html
UPDATE biz_additive SET cns_no = '04.018' WHERE additive_name = 'D-异抗坏血酸钠' AND (cns_no IS NULL OR cns_no = '');

-- DL-苹果酸: INS 296 -> CNS 01.309 | 官方名称匹配：DL-苹果酸（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/169.html
UPDATE biz_additive SET cns_no = '01.309' WHERE additive_name = 'DL-苹果酸' AND (cns_no IS NULL OR cns_no = '');

-- β-胡萝卜素: INS 160a(i),160a(iii),160a(iv) -> CNS 08.010 | 官方名称匹配：β-胡萝卜素（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/71.html
UPDATE biz_additive SET cns_no = '08.010' WHERE additive_name = 'β-胡萝卜素' AND (cns_no IS NULL OR cns_no = '');

-- 丙二醇: INS 1520 -> CNS 18.004 | 官方名称匹配：丙二醇（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/15.html
UPDATE biz_additive SET cns_no = '18.004' WHERE additive_name = '丙二醇' AND (cns_no IS NULL OR cns_no = '');

-- 丙二醇脂肪酸酯: INS 477 -> CNS 10.020 | 官方名称匹配：丙二醇脂肪酸酯（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/16.html
UPDATE biz_additive SET cns_no = '10.020' WHERE additive_name = '丙二醇脂肪酸酯' AND (cns_no IS NULL OR cns_no = '');

-- 丙酸钙: INS 282 -> CNS 17.005 | 官方顺序第 3 项=丙酸钙，INS 列表第 3 项=282
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/17.html
UPDATE biz_additive SET cns_no = '17.005' WHERE additive_name = '丙酸钙' AND (cns_no IS NULL OR cns_no = '');

-- 丙酸钠: INS 281 -> CNS 17.006 | 官方顺序第 2 项=丙酸钠，INS 列表第 2 项=281
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/17.html
UPDATE biz_additive SET cns_no = '17.006' WHERE additive_name = '丙酸钠' AND (cns_no IS NULL OR cns_no = '');

-- 乙酸钠: INS 262(i) -> CNS 00.013 | 官方名称匹配：乙酸钠（又名醋酸钠）（标准化名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/259.html
UPDATE biz_additive SET cns_no = '00.013' WHERE additive_name = '乙酸钠' AND (cns_no IS NULL OR cns_no = '');

-- 乳酸: INS 270 -> CNS 01.102 | 官方名称匹配：乳酸（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/187.html
UPDATE biz_additive SET cns_no = '01.102' WHERE additive_name = '乳酸' AND (cns_no IS NULL OR cns_no = '');

-- 乳酸脂肪酸甘油酯: INS 472b -> CNS 10.031 | 官方名称匹配：乳酸脂肪酸甘油酯（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/192.html
UPDATE biz_additive SET cns_no = '10.031' WHERE additive_name = '乳酸脂肪酸甘油酯' AND (cns_no IS NULL OR cns_no = '');

-- 乳酸钙: INS 327 -> CNS 01.310 | 官方名称匹配：乳酸钙（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/188.html
UPDATE biz_additive SET cns_no = '01.310' WHERE additive_name = '乳酸钙' AND (cns_no IS NULL OR cns_no = '');

-- 乳酸钠: INS 325 -> CNS 15.012 | 官方名称匹配：乳酸钠（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/191.html
UPDATE biz_additive SET cns_no = '15.012' WHERE additive_name = '乳酸钠' AND (cns_no IS NULL OR cns_no = '');

-- 乳酸链球菌素: INS 234 -> CNS 17.019 | 官方名称匹配：乳酸链球菌素（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/190.html
UPDATE biz_additive SET cns_no = '17.019' WHERE additive_name = '乳酸链球菌素' AND (cns_no IS NULL OR cns_no = '');

-- 二氧化硅: INS 551 -> CNS 02.004 | 官方名称匹配：二氧化硅（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/38.html
UPDATE biz_additive SET cns_no = '02.004' WHERE additive_name = '二氧化硅' AND (cns_no IS NULL OR cns_no = '');

-- 二氧化硫: INS 220 -> CNS 05.001 | 官方名称顺序第 1 项=二氧化硫，INS 列表第 1 项=220
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/39.html
UPDATE biz_additive SET cns_no = '05.001' WHERE additive_name = '二氧化硫' AND (cns_no IS NULL OR cns_no = '');

-- 亚硫酸氢钠: INS 222 -> CNS 05.005 | 官方名称顺序第 5 项=亚硫酸氢钠，INS 列表第 5 项=222
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/39.html
UPDATE biz_additive SET cns_no = '05.005' WHERE additive_name = '亚硫酸氢钠' AND (cns_no IS NULL OR cns_no = '');

-- 亮蓝: INS 133 -> CNS 08.007 | 亮蓝及其铝色淀
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/127.html
UPDATE biz_additive SET cns_no = '08.007' WHERE additive_name = '亮蓝' AND (cns_no IS NULL OR cns_no = '');

-- 冰醋酸: INS 260 -> CNS 01.107 | 冰乙酸（又名冰醋酸），不是 faid=12 的低压羰基化法 01.112
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/11.html
UPDATE biz_additive SET cns_no = '01.107' WHERE additive_name = '冰醋酸' AND (cns_no IS NULL OR cns_no = '');

-- 卡拉胶: INS 407 -> CNS 20.007 | 官方名称匹配：卡拉胶（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/111.html
UPDATE biz_additive SET cns_no = '20.007' WHERE additive_name = '卡拉胶' AND (cns_no IS NULL OR cns_no = '');

-- 双甘油脂肪酸酯: INS 471 -> CNS 10.006 | 单,双甘油脂肪酸酯，与 INS 471 对应
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/28.html
UPDATE biz_additive SET cns_no = '10.006' WHERE additive_name = '双甘油脂肪酸酯' AND (cns_no IS NULL OR cns_no = '');

-- 山梨糖醇: INS 420(i) -> CNS 19.006 | 官方第 1 项=山梨糖醇（非糖醇液 19.023）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/202.html
UPDATE biz_additive SET cns_no = '19.006' WHERE additive_name = '山梨糖醇' AND (cns_no IS NULL OR cns_no = '');

-- 山梨醇酐单硬脂酸酯: INS 491 -> CNS 10.003 | 司盘类第 3 项=司盘60，INS 列表第 3 项=491
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/200.html
UPDATE biz_additive SET cns_no = '10.003' WHERE additive_name = '山梨醇酐单硬脂酸酯' AND (cns_no IS NULL OR cns_no = '');

-- 巴西棕榈蜡: INS 903 -> CNS 14.008 | 官方名称匹配：巴西棕榈蜡（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/6.html
UPDATE biz_additive SET cns_no = '14.008' WHERE additive_name = '巴西棕榈蜡' AND (cns_no IS NULL OR cns_no = '');

-- 抗坏血酸钠: INS 301 -> CNS 04.015 | 官方名称匹配：抗坏血酸钠（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/114.html
UPDATE biz_additive SET cns_no = '04.015' WHERE additive_name = '抗坏血酸钠' AND (cns_no IS NULL OR cns_no = '');

-- 日落黄: INS 110 -> CNS 08.006 | 日落黄及其铝色淀，INS 110（项目已有柠檬黄 08.006 属 PDF 样例冲突，不在本脚本内改动）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/184.html
UPDATE biz_additive SET cns_no = '08.006' WHERE additive_name = '日落黄' AND (cns_no IS NULL OR cns_no = '');

-- 明胶: INS 428 -> CNS 20.002 | 官方名称匹配：明胶（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/152.html
UPDATE biz_additive SET cns_no = '20.002' WHERE additive_name = '明胶' AND (cns_no IS NULL OR cns_no = '');

-- 果胶: INS 440 -> CNS 20.006 | 官方名称匹配：果胶（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/59.html
UPDATE biz_additive SET cns_no = '20.006' WHERE additive_name = '果胶' AND (cns_no IS NULL OR cns_no = '');

-- 柠檬酸: INS 330 -> CNS 01.101 | 官方名称匹配：柠檬酸（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/159.html
UPDATE biz_additive SET cns_no = '01.101' WHERE additive_name = '柠檬酸' AND (cns_no IS NULL OR cns_no = '');

-- 柠檬酸钠: INS 331(iii) -> CNS 01.303 | 官方名称匹配：柠檬酸钠（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/161.html
UPDATE biz_additive SET cns_no = '01.303' WHERE additive_name = '柠檬酸钠' AND (cns_no IS NULL OR cns_no = '');

-- 柠檬酸钾: INS 332(ii) -> CNS 01.304 | 官方名称匹配：柠檬酸钾（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/160.html
UPDATE biz_additive SET cns_no = '01.304' WHERE additive_name = '柠檬酸钾' AND (cns_no IS NULL OR cns_no = '');

-- 栀子蓝: INS 165 -> CNS 08.123 | 官方名称匹配：栀子蓝（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/281.html
UPDATE biz_additive SET cns_no = '08.123' WHERE additive_name = '栀子蓝' AND (cns_no IS NULL OR cns_no = '');

-- 栀子黄: INS 164 -> CNS 08.112 | 官方名称匹配：栀子黄（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/280.html
UPDATE biz_additive SET cns_no = '08.112' WHERE additive_name = '栀子黄' AND (cns_no IS NULL OR cns_no = '');

-- 核黄素: INS 101(i),101(iii) -> CNS 08.148 | 官方名称匹配：核黄素（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/64.html
UPDATE biz_additive SET cns_no = '08.148' WHERE additive_name = '核黄素' AND (cns_no IS NULL OR cns_no = '');

-- 氯化钾: INS 508 -> CNS 00.008 | 官方名称匹配：氯化钾（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/144.html
UPDATE biz_additive SET cns_no = '00.008' WHERE additive_name = '氯化钾' AND (cns_no IS NULL OR cns_no = '');

-- 焦亚硫酸钠: INS 223 -> CNS 05.003 | 官方名称顺序第 3 项=焦亚硫酸钠，INS 列表第 3 项=223
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/39.html
UPDATE biz_additive SET cns_no = '05.003' WHERE additive_name = '焦亚硫酸钠' AND (cns_no IS NULL OR cns_no = '');

-- 焦磷酸二氢二钠: INS 450(i) -> CNS 15.008 | 磷酸盐列表第 2 项，INS 450(i)
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/128.html
UPDATE biz_additive SET cns_no = '15.008' WHERE additive_name = '焦磷酸二氢二钠' AND (cns_no IS NULL OR cns_no = '');

-- 琥珀酸二钠: INS 364(ii) -> CNS 12.005 | 官方名称匹配：琥珀酸二钠（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/73.html
UPDATE biz_additive SET cns_no = '12.005' WHERE additive_name = '琥珀酸二钠' AND (cns_no IS NULL OR cns_no = '');

-- 甘油: INS 422 -> CNS 15.014 | 官方名称匹配：甘油（又名丙三醇）（标准化名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/50.html
UPDATE biz_additive SET cns_no = '15.014' WHERE additive_name = '甘油' AND (cns_no IS NULL OR cns_no = '');

-- 甜菊糖苷: INS 960a -> CNS 19.008 | 官方名称匹配：甜菊糖苷（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/229.html
UPDATE biz_additive SET cns_no = '19.008' WHERE additive_name = '甜菊糖苷' AND (cns_no IS NULL OR cns_no = '');

-- 甜菜红: INS 162 -> CNS 08.101 | 官方名称匹配：甜菜红（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/228.html
UPDATE biz_additive SET cns_no = '08.101' WHERE additive_name = '甜菜红' AND (cns_no IS NULL OR cns_no = '');

-- 甜蜜素: INS 952(iv) -> CNS 19.002 | 官方甜蜜素（又名环己基氨基磺酸钠）INS 952(iv)
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/76.html
UPDATE biz_additive SET cns_no = '19.002' WHERE additive_name = '甜蜜素' AND (cns_no IS NULL OR cns_no = '');

-- 硬脂酰乳酸钠: INS 481(i) -> CNS 10.011 | 官方硬脂酰乳酸钠/钙第 1 项，INS 481(i)
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/272.html
UPDATE biz_additive SET cns_no = '10.011' WHERE additive_name = '硬脂酰乳酸钠' AND (cns_no IS NULL OR cns_no = '');

-- 硬脂酸钾: INS — -> CNS 10.028 | 官方名称匹配：硬脂酸钾（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/270.html
UPDATE biz_additive SET cns_no = '10.028' WHERE additive_name = '硬脂酸钾' AND (cns_no IS NULL OR cns_no = '');

-- 硬脂酸镁: INS 470(iii) -> CNS 02.006 | 官方名称匹配：硬脂酸镁（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/271.html
UPDATE biz_additive SET cns_no = '02.006' WHERE additive_name = '硬脂酸镁' AND (cns_no IS NULL OR cns_no = '');

-- 碳酸氢钠: INS 500(ii) -> CNS 06.001 | 官方名称匹配：碳酸氢钠（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/218.html
UPDATE biz_additive SET cns_no = '06.001' WHERE additive_name = '碳酸氢钠' AND (cns_no IS NULL OR cns_no = '');

-- 碳酸氢铵: INS 503(ii) -> CNS 06.002 | 官方名称匹配：碳酸氢铵（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/216.html
UPDATE biz_additive SET cns_no = '06.002' WHERE additive_name = '碳酸氢铵' AND (cns_no IS NULL OR cns_no = '');

-- 碳酸钙: INS 170(i) -> CNS 13.006 | 官方名称匹配：碳酸钙（包括轻质碳酸钙，重质碳酸钙）（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/212.html
UPDATE biz_additive SET cns_no = '13.006' WHERE additive_name = '碳酸钙' AND (cns_no IS NULL OR cns_no = '');

-- 碳酸钠: INS 500(i) -> CNS 01.302 | 官方名称匹配：碳酸钠（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/215.html
UPDATE biz_additive SET cns_no = '01.302' WHERE additive_name = '碳酸钠' AND (cns_no IS NULL OR cns_no = '');

-- 碳酸钾: INS 501(i) -> CNS 01.301 | 官方名称匹配：碳酸钾（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/213.html
UPDATE biz_additive SET cns_no = '01.301' WHERE additive_name = '碳酸钾' AND (cns_no IS NULL OR cns_no = '');

-- 磷酸三钙: INS 341(iii) -> CNS 02.003 | 磷酸盐列表第 9 项=磷酸三钙，INS 列表第 9 项=341(iii)
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/128.html
UPDATE biz_additive SET cns_no = '02.003' WHERE additive_name = '磷酸三钙' AND (cns_no IS NULL OR cns_no = '');

-- 磷酸二氢钙: INS 341(i) -> CNS 15.007 | 磷酸盐列表第 4 项，INS 341(i)
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/128.html
UPDATE biz_additive SET cns_no = '15.007' WHERE additive_name = '磷酸二氢钙' AND (cns_no IS NULL OR cns_no = '');

-- 磷酸氢二铵: INS 342(ii) -> CNS 06.008 | 磷酸盐列表第 6 项=磷酸氢二铵，INS 列表第 6 项=342(ii)
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/128.html
UPDATE biz_additive SET cns_no = '06.008' WHERE additive_name = '磷酸氢二铵' AND (cns_no IS NULL OR cns_no = '');

-- 磷酸氢钙: INS 341(ii) -> CNS 06.006 | 磷酸盐列表第 8 项，INS 341(ii)
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/128.html
UPDATE biz_additive SET cns_no = '06.006' WHERE additive_name = '磷酸氢钙' AND (cns_no IS NULL OR cns_no = '');

-- 磷酸酯双淀粉: INS 1412 -> CNS 20.034 | 官方名称匹配：磷酸酯双淀粉（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/131.html
UPDATE biz_additive SET cns_no = '20.034' WHERE additive_name = '磷酸酯双淀粉' AND (cns_no IS NULL OR cns_no = '');

-- 紫胶: INS 904 -> CNS 14.001 | 官方名称匹配：紫胶（又名虫胶）（标准化名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/287.html
UPDATE biz_additive SET cns_no = '14.001' WHERE additive_name = '紫胶' AND (cns_no IS NULL OR cns_no = '');

-- 红花黄: INS — -> CNS 08.103 | 官方名称匹配：红花黄（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/67.html
UPDATE biz_additive SET cns_no = '08.103' WHERE additive_name = '红花黄' AND (cns_no IS NULL OR cns_no = '');

-- 纽甜: INS 961 -> CNS 19.019 | 官方唯一条目 INS 961
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/36.html
UPDATE biz_additive SET cns_no = '19.019' WHERE additive_name = '纽甜' AND (cns_no IS NULL OR cns_no = '');

-- 维生素C: INS 300 -> CNS 04.014 | 抗坏血酸（又名维生素C）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/112.html
UPDATE biz_additive SET cns_no = '04.014' WHERE additive_name = '维生素C' AND (cns_no IS NULL OR cns_no = '');

-- 维生素E: INS 307 -> CNS 04.016 | 官方名称匹配：维生素E（包括dl-α-生育酚，d-α-生育酚，混合生育酚浓缩物）（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/233.html
UPDATE biz_additive SET cns_no = '04.016' WHERE additive_name = '维生素E' AND (cns_no IS NULL OR cns_no = '');

-- 羟丙基二淀粉磷酸酯: INS 1442 -> CNS 20.016 | 官方名称匹配：羟丙基二淀粉磷酸酯（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/177.html
UPDATE biz_additive SET cns_no = '20.016' WHERE additive_name = '羟丙基二淀粉磷酸酯' AND (cns_no IS NULL OR cns_no = '');

-- 羟丙基淀粉: INS 1440 -> CNS 20.014 | 官方名称匹配：羟丙基淀粉（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/176.html
UPDATE biz_additive SET cns_no = '20.014' WHERE additive_name = '羟丙基淀粉' AND (cns_no IS NULL OR cns_no = '');

-- 聚甘油脂肪酸酯: INS 475 -> CNS 10.022 | 官方名称匹配：聚甘油脂肪酸酯（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/101.html
UPDATE biz_additive SET cns_no = '10.022' WHERE additive_name = '聚甘油脂肪酸酯' AND (cns_no IS NULL OR cns_no = '');

-- 聚甘油蓖麻醇酸酯: INS 476 -> CNS 10.029 | 官方名称匹配：聚甘油蓖麻醇酸酯（简称“PGPR”）（标准化名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/100.html
UPDATE biz_additive SET cns_no = '10.029' WHERE additive_name = '聚甘油蓖麻醇酸酯' AND (cns_no IS NULL OR cns_no = '');

-- 胭脂树橙: INS 160b -> CNS 08.144 | 官方名称匹配：胭脂树橙（又名红木素，降红木素）（标准化名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/247.html
UPDATE biz_additive SET cns_no = '08.144' WHERE additive_name = '胭脂树橙' AND (cns_no IS NULL OR cns_no = '');

-- 胭脂虫红: INS 120 -> CNS 08.145 | 胭脂虫红及其铝色淀
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/245.html
UPDATE biz_additive SET cns_no = '08.145' WHERE additive_name = '胭脂虫红' AND (cns_no IS NULL OR cns_no = '');

-- 葡萄糖酸-δ-内酯: INS 575 -> CNS 18.007 | 官方名称匹配：葡萄糖酸-δ-内酯（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/172.html
UPDATE biz_additive SET cns_no = '18.007' WHERE additive_name = '葡萄糖酸-δ-内酯' AND (cns_no IS NULL OR cns_no = '');

-- 蔗糖脂肪酸酯: INS 473 -> CNS 10.001 | 官方名称匹配：蔗糖脂肪酸酯（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/279.html
UPDATE biz_additive SET cns_no = '10.001' WHERE additive_name = '蔗糖脂肪酸酯' AND (cns_no IS NULL OR cns_no = '');

-- 诱惑红: INS 129 -> CNS 08.012 | 诱惑红及其铝色淀 INS 129
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/273.html
UPDATE biz_additive SET cns_no = '08.012' WHERE additive_name = '诱惑红' AND (cns_no IS NULL OR cns_no = '');

-- 谷氨酸钠: INS 621 -> CNS 12.001 | 官方名称匹配：谷氨酸钠（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/55.html
UPDATE biz_additive SET cns_no = '12.001' WHERE additive_name = '谷氨酸钠' AND (cns_no IS NULL OR cns_no = '');

-- 辣椒红: INS 160c(ii) -> CNS 08.106 | 官方名称匹配：辣椒红（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/122.html
UPDATE biz_additive SET cns_no = '08.106' WHERE additive_name = '辣椒红' AND (cns_no IS NULL OR cns_no = '');

-- 酪蛋白酸钠: INS — -> CNS 10.002 | 官方名称匹配：酪蛋白酸钠（又名酪朊酸钠）（标准化名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/125.html
UPDATE biz_additive SET cns_no = '10.002' WHERE additive_name = '酪蛋白酸钠' AND (cns_no IS NULL OR cns_no = '');

-- 阿拉伯胶: INS 414 -> CNS 20.008 | 官方名称匹配：阿拉伯胶（精确名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/1.html
UPDATE biz_additive SET cns_no = '20.008' WHERE additive_name = '阿拉伯胶' AND (cns_no IS NULL OR cns_no = '');

-- 阿斯巴甜: INS 951 -> CNS 19.004 | 官方名称匹配：阿斯巴甜（又名天门冬酰苯丙氨酸甲酯）（标准化名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/223.html
UPDATE biz_additive SET cns_no = '19.004' WHERE additive_name = '阿斯巴甜' AND (cns_no IS NULL OR cns_no = '');

-- 麦芽糖醇: INS 965(i) -> CNS 19.005 | 官方第 1 项=麦芽糖醇（非糖醇液 19.022）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/147.html
UPDATE biz_additive SET cns_no = '19.005' WHERE additive_name = '麦芽糖醇' AND (cns_no IS NULL OR cns_no = '');

-- 黄原胶: INS 415 -> CNS 20.009 | 官方名称匹配：黄原胶（又名汉生胶）（标准化名称）
--   证据 https://gb2760.cfsa.net.cn/addtives/faid/77.html
UPDATE biz_additive SET cns_no = '20.009' WHERE additive_name = '黄原胶' AND (cns_no IS NULL OR cns_no = '');

COMMIT;

-- 验收：SELECT COUNT(*) FROM biz_additive WHERE cns_no IS NULL OR cns_no='';  -- 预期 19
