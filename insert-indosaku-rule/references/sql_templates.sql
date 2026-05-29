-- =====================================================
-- Indosaku Rule SQL Templates
-- =====================================================
-- 使用要求：
-- 1) 生成入库 SQL 前必须先参考本文件，禁止脱离模板手写默认配置表 SQL。
-- 2) 默认只生成默认配置表：
--    - 授信 credit: t_credit_default_rule_setting
--    - 决策 decision: t_default_config_risk_rule_setting
-- 3) t_credit_risk_rule_setting / t_merchant_risk_rule_setting 仅在用户明确要求同步到具体 credit_code 或 merchant_model_code 时使用。
-- 4) rule_sort、min/max、calculate_method、min_max_connect、increase_level 等关键字段无法确认时，先把本文件里的字段查询 SQL 给用户，让用户查询相似规则后再生成最终 INSERT。
-- 5) 仍有待确认字段时，只能输出草稿 SQL，不能称为最终入库 SQL。

-- =====================================================
-- Field Meaning Quick Reference
-- =====================================================
-- threshold_number: 代码实际放入参数的数量；只 setMinP 为 1，同时 setMinP/setMaxP 为 2。
-- min/max: 业务阈值，必须来自用户明确要求或模板查询结果。
-- min_calculate_method/max_calculate_method: 1 >, 2 <, 3 >=, 4 <=, 5 <>, 6 in, 7 equals, 8 =。
-- min_max_connect: 1 且, 2 或；双变量规则必须明确，不能默认猜。
-- is_config/increase_level: 授信规则若代码使用 creditRule.getIncreaseLevel()，通常需要 is_config=1 且配置 increase_level。
-- model_url/model_url_two: 只有代码实时调模型时才配置；只读模型分表的规则通常为 NULL 或继承空模板。

-- =====================================================
-- Query Similar Credit Default Rule Fields First
-- =====================================================
SELECT rule_code, rule_name, decision_type, threshold_number, min, max,
       min_calculate_method, max_calculate_method, min_max_connect,
       is_config, increase_level, score_version, model_url, model_url_two,
       rule_sort, is_show, is_start, min_left, min_right,
       min_left_calculate_method, min_right_calculate_method, min_left_right_type,
       max_left, max_right, max_left_calculate_method, max_right_calculate_method,
       max_left_right_type, special_params_json, special_params_json_remarks
FROM t_credit_default_rule_setting
WHERE rule_code IN ('${template_rule_code}', '${new_rule_code}');

-- Optional: query next sort after user confirms the target rule family/scope.
SELECT COALESCE(MAX(rule_sort), 0) + 1 AS next_rule_sort
FROM t_credit_default_rule_setting;

-- =====================================================
-- Query Similar Decision Default Rule Fields First
-- =====================================================
SELECT rule_code, rule_name, decision_type, threshold_number, min, max,
       min_calculate_method, max_calculate_method, min_max_connect,
       decision_values, decision_values_type, values_calculate_method,
       hit_decision_type, score_version, model_url, model_url_two,
       rule_sort, rule_start, rule_type, is_show, start_date, end_date,
       min_left, min_right, min_left_right_type,
       max_left, max_right, max_left_right_type,
       min_left_calculate_method, min_right_calculate_method,
       max_left_calculate_method, max_right_calculate_method,
       special_params_json, special_params_json_remarks
FROM t_default_config_risk_rule_setting
WHERE rule_code IN ('${template_rule_code}', '${new_rule_code}');

-- Optional: query next sort after user confirms the target rule family/scope.
SELECT COALESCE(MAX(rule_sort), 0) + 1 AS next_rule_sort
FROM t_default_config_risk_rule_setting;

-- =====================================================
-- Credit Rule Insert Template (t_credit_default_rule_setting)
-- =====================================================
-- Placeholders:
-- ${new_rule_code}
-- ${new_rule_name}
-- ${new_rule_sort}
-- ${new_rule_describe}
-- ${special_params_json}             e.g. fdcL30dAvgLoanAmtCny,modelScore
-- ${special_params_json_remarks}     e.g. fdc在前，model在后
-- ${operator}

SET @operator := '${operator}';
SET @now := NOW();

-- 1) Pre-check templates. Expand columns using the field query above when any config field is uncertain.
SELECT rule_code, rule_name
FROM t_credit_default_rule_setting
WHERE rule_code IN (
  'CURRENT_PRODUCT_FIRST_PERIOD_REPAY_CNT_AND_MODEL',
  'FDC_MAX_TOTAL_AMOUNT_AND_MODEL'
);

-- 2) Insert with fallback template
INSERT INTO t_credit_default_rule_setting (
    rule_code, rule_name, data_source, decision_type,
    threshold_number, min, max, min_calculate_method, max_calculate_method,
    min_max_connect, is_config, increase_level, score_version,
    special_params_json, special_params_json_remarks,
    model_url, model_url_two, rule_sort, rule_describe,
    is_show, is_start, create_date, update_date, creator, updater,
    min_left, min_right, min_left_calculate_method, min_right_calculate_method,
    min_left_right_type, max_left, max_right, max_left_calculate_method,
    max_right_calculate_method, max_left_right_type
)
SELECT
    '${new_rule_code}', '${new_rule_name}',
    t.data_source, t.decision_type,
    t.threshold_number, t.min, t.max, t.min_calculate_method, t.max_calculate_method,
    t.min_max_connect, t.is_config, t.increase_level, t.score_version,
    '${special_params_json}', '${special_params_json_remarks}',
    t.model_url, t.model_url_two,
    ${new_rule_sort}, '${new_rule_describe}',
    t.is_show, t.is_start, @now, @now, @operator, @operator,
    t.min_left, t.min_right, t.min_left_calculate_method, t.min_right_calculate_method,
    t.min_left_right_type, t.max_left, t.max_right, t.max_left_calculate_method,
    t.max_right_calculate_method, t.max_left_right_type
FROM (
  SELECT *
  FROM t_credit_default_rule_setting
  WHERE rule_code IN ('FDC_MAX_TOTAL_AMOUNT_AND_MODEL','CURRENT_PRODUCT_FIRST_PERIOD_REPAY_CNT_AND_MODEL')
  ORDER BY CASE WHEN rule_code='FDC_MAX_TOTAL_AMOUNT_AND_MODEL' THEN 0 ELSE 1 END
  LIMIT 1
) t
WHERE NOT EXISTS (
  SELECT 1 FROM t_credit_default_rule_setting x
  WHERE x.rule_code='${new_rule_code}'
);

-- 3) Post-check
SELECT rule_code, rule_name, special_params_json, special_params_json_remarks, threshold_number, min, max, rule_sort
FROM t_credit_default_rule_setting
WHERE rule_code='${new_rule_code}';

-- =====================================================
-- Batch update special_params_json (comma-separated)
-- =====================================================
UPDATE t_credit_default_rule_setting
SET special_params_json='fdcL30dAvgLoanAmtCny,modelScore',
    special_params_json_remarks='fdc在前，model在后',
    update_date=NOW(),
    updater='${operator}'
WHERE rule_code IN (
    'FP_REPAY_EQ0_MODEL_FDC_L30D_AVG_AMT_CNY',
    'FP_REPAY_EQ1_MODEL_FDC_L30D_AVG_AMT_CNY',
    'FP_REPAY_GE2_MODEL_FDC_L30D_AVG_AMT_CNY',
    'FP_REPAY_1TO3_MODEL_FDC_L30D_AVG_AMT_CNY',
    'FP_REPAY_GE4_MODEL_FDC_L30D_AVG_AMT_CNY'
);

-- =====================================================
-- Decision Rule Insert Template (t_default_config_risk_rule_setting)
-- =====================================================
-- Placeholders:
-- ${template_rule_code}              e.g. CURRENT_PRODUCT_FIRST_PERIOD_REPAY_CNT_AND_MODEL
-- ${new_rule_code}
-- ${new_rule_name}                   If model score is parsed from rule_name, keep model name as the last segment.
-- ${new_rule_sort}
-- ${new_rule_describe}
-- ${special_params_json}             e.g. firstProductRepayCnt,modelScore
-- ${special_params_json_remarks}     e.g. 本产品第一期还款次数在前，模型分在后
-- ${operator}

SET @operator := '${operator}';
SET @now := NOW();

-- 1) Pre-check template. Expand columns using the field query above when any config field is uncertain.
SELECT rule_code, rule_name
FROM t_default_config_risk_rule_setting
WHERE rule_code='${template_rule_code}';

-- 2) Insert by cloning a decision default rule
INSERT INTO t_default_config_risk_rule_setting (
    rule_code, decision_type, model_url, model_url_two, rule_name,
    threshold_number, min, max, min_calculate_method, max_calculate_method,
    decision_values, decision_values_type, score_version, values_calculate_method,
    min_max_connect, rule_sort, rule_start, rule_type, rule_describe,
    hit_decision_type, special_params_json, special_params_json_remarks,
    start_date, end_date,
    min_left, min_right, min_left_right_type,
    max_left, max_right, max_left_right_type,
    min_left_calculate_method, min_right_calculate_method,
    max_left_calculate_method, max_right_calculate_method,
    is_show, create_date, update_date, creator, updater
)
SELECT
    '${new_rule_code}',
    t.decision_type, t.model_url, t.model_url_two, '${new_rule_name}',
    t.threshold_number, t.min, t.max, t.min_calculate_method, t.max_calculate_method,
    t.decision_values, t.decision_values_type, t.score_version, t.values_calculate_method,
    t.min_max_connect, ${new_rule_sort}, t.rule_start, t.rule_type, '${new_rule_describe}',
    t.hit_decision_type, '${special_params_json}', '${special_params_json_remarks}',
    t.start_date, t.end_date,
    t.min_left, t.min_right, t.min_left_right_type,
    t.max_left, t.max_right, t.max_left_right_type,
    t.min_left_calculate_method, t.min_right_calculate_method,
    t.max_left_calculate_method, t.max_right_calculate_method,
    t.is_show, @now, @now, @operator, @operator
FROM t_default_config_risk_rule_setting t
WHERE t.rule_code='${template_rule_code}'
  AND NOT EXISTS (
      SELECT 1 FROM t_default_config_risk_rule_setting x
      WHERE x.rule_code='${new_rule_code}'
  )
LIMIT 1;

-- 3) Post-check
SELECT rule_code, rule_name, special_params_json, special_params_json_remarks,
       threshold_number, min, max, rule_sort, rule_start, is_show
FROM t_default_config_risk_rule_setting
WHERE rule_code='${new_rule_code}';
