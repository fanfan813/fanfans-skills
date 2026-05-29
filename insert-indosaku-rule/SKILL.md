---
name: insert-indosaku-rule
description: End-to-end workflow for Indosaku credit or decision rule delivery from Java development to DB insertion. Use when adding or modifying ruleCode, enforcing ruleCode constraints, registering switch-case dispatch logic, and generating INSERT/UPDATE SQL for credit or decision rule config tables.
---

# Insert Indosaku Rule

将规则从“开发完成”推进到“配置可执行”的标准流程。

## 适用范围

- 新增或修改 `ruleCode`
- 需要同时处理 Java 规则代码与配置表
- 需要生成授信规则或决策规则的入库 SQL
- 需要确认 `special_params_json` / `special_params_json_remarks` 与代码中的 `min/max` 参数顺序

## 关键约束

- `ruleCode` 长度必须 `<= 64`
- 规则类型必须先确认，禁止默认推断：
  - 用户明确说明“授信/额度/credit”时，按授信规则处理
  - 用户明确说明“决策/decision”时，按决策规则处理
  - 用户点名能唯一判断的文件时，可据此判定规则类型
  - 用户未明确规则类型且未点名能唯一判断的文件时，必须先反问，不得继续写代码或 SQL
- 规则类型确认后，必须先在回复中明示：`规则类型`、`代码链路`、`默认配置表`
- 授信规则：`ruleCode` 必须与 `CreditRuleServiceImpl` 方法名一致，并在 `CreditCheckRiskServiceImpl` 中分发
- 决策规则：`ruleCode` 必须与 `GuideInternationalRuleRiskBatch1ServiceImpl` 方法名一致，并在 `CheckRiskServiceImpl` 中分发
- 默认只生成默认配置表 SQL：
  - 授信默认配置表只能是 `t_credit_default_rule_setting`
  - 决策默认配置表只能是 `t_default_config_risk_rule_setting`
  - `t_credit_risk_rule_setting` 只有用户明确要求同步到某个 `credit_code` 的授信实际执行策略时才生成
  - `t_merchant_risk_rule_setting` 只有用户明确要求同步到某个 `merchant_model_code` 的决策实际执行策略时才生成
- `special_params_json` 使用逗号分隔格式，例如：`fdcL30dAvgLoanAmtCny,modelScore`
- `special_params_json_remarks` 必须同步填写，用中文说明每个参数的含义和顺序，例如：`fdc在前，model在后`
- `special_params_json` 参数名优先使用用户明确指定的名称；用户已指定 `cover` 时，禁止自行改成 `asfSingaCover` 等同义名称
- 当规则逻辑要求“参数顺序”时，代码中的 `min/max` 与 `special_params_json` 顺序必须一致
- 如果规则从 `ruleName` 解析模型名或变量名，入库 SQL 必须保证：
  - 单模型/单变量规则：`rule_name` 的最后一段为实际模型名或变量名
  - 双模型/双变量规则：`rule_name` 的最后两段为实际模型名或变量名
  - `rule_name` 分隔符必须与代码解析逻辑兼容，例如代码按 `+` 或 `,` 拆分时，SQL 示例也必须使用兼容分隔符
- 若 `rule_sort`、阈值、计算符、双变量连接关系、等级增量等关键字段任一无法确认，必须让用户提供或让用户帮忙查询相似规则字段值；此时只能输出“查询 SQL/草稿 SQL”，不能输出最终入库 SQL

## SQL 模板优先级

- 生成或整理入库 SQL 前，必须先打开并参考 `references/sql_templates.sql`。
- `sql_templates.sql` 是默认配置表 SQL、相似规则字段查询 SQL、字段语义速查的基准模板；除非用户明确给出不同表结构或字段值，否则不得脱离该模板手写 SQL。
- 当模板字段值不明确时，优先把 `references/sql_templates.sql` 里的只读查询 SQL 给用户，让用户查询相似规则字段值后再生成最终 SQL。

## 代码位置白名单与二次确认

- 授信规则默认只允许修改以下三处：
  - `src/main/java/com/yuctime/service/credit/CreditRuleService.java`
  - `src/main/java/com/yuctime/service/impl/credit/CreditRuleServiceImpl.java`
  - `src/main/java/com/yuctime/service/impl/credit/CreditCheckRiskServiceImpl.java`
- 决策规则默认只允许修改以下三处：
  - `src/main/java/com/yuctime/service/rule/GuideInternationalRuleRiskBatch1Service.java`
  - `src/main/java/com/yuctime/service/impl/rule/GuideInternationalRuleRiskBatch1ServiceImpl.java`
  - `src/main/java/com/yuctime/service/impl/risk/CheckRiskServiceImpl.java`
- 看到名称相似但不在默认链路中的类时必须暂停确认，禁止擅自写入。例如：
  - `CreditRuleRiskService.java` / `CreditRuleRiskServiceImpl.java` 不是默认授信配置链路
  - `TestBathCreditRuleService.java`、`TestBathRuleService.java` 是测试/批量验证链路，不是默认生产分发链路
- 只有用户明确指定“就改这个文件/链路”时，才允许写入白名单外文件；最终交付必须说明这是用户指定的非默认链路。

## 开发到落库 SOP

### Step 1: 判定规则类型

先确认规则类型，再做任何代码或 SQL 操作。

- 授信规则（credit）：
  - 用户明确说“授信”“额度”“credit”，或点名 `CreditRuleService.java`、`CreditRuleServiceImpl.java`、`CreditCheckRiskServiceImpl.java`
  - 目标接口是 `CreditRuleService`
  - 实现在 `CreditRuleServiceImpl`
  - 分发在 `CreditCheckRiskServiceImpl`
  - 默认配置表是 `t_credit_default_rule_setting`
- 决策规则（decision）：
  - 用户明确说“决策”“decision”，或点名 `GuideInternationalRuleRiskBatch1Service.java`、`GuideInternationalRuleRiskBatch1ServiceImpl.java`、`CheckRiskServiceImpl.java`
  - 目标接口是 `GuideInternationalRuleRiskBatch1Service`
  - 实现在 `GuideInternationalRuleRiskBatch1ServiceImpl`
  - 分发在 `CheckRiskServiceImpl`
  - 默认配置表是 `t_default_config_risk_rule_setting`
  - 商户模型实际执行列表来自 `t_merchant_risk_rule_setting`，只有用户明确要求同步到目标商户/模型时才生成

如果用户既没有明确“授信/决策”，也没有点名能唯一判断的文件，必须先反问：“这是授信额度规则还是决策规则？”禁止根据字段名、业务直觉或历史上下文默认推断。

确认规则类型后，先输出一行确认信息，例如：

```text
本次规则类型：credit；代码链路：CreditRuleService -> CreditRuleServiceImpl -> CreditCheckRiskServiceImpl；默认配置表：t_credit_default_rule_setting。
```

### Step 2: 设计 ruleCode 和参数顺序

1. 确认 `ruleCode` 语义清晰且长度 <= 64
2. 确认可配置参数顺序，例如：
   - `fdcL30dAvgLoanAmtCny,modelScore`
   - 对应代码：`min=fdcL30dAvgLoanAmtCny`，`max=modelScore`
3. 对设备品牌、包名、产品类型等硬编码前置条件，命名中要明确体现核心限定词，例如 `DEVICE_BRAND`
4. 区分“固定前置条件”和“可配置阈值字段”：固定条件写进 `ruleCode` / `rule_name` / `rule_describe`，可配置阈值才写入 `special_params_json` 并对应代码 `min/max`

### Step 3A: 代码开发（授信 credit）

必须同时修改：

1. `CreditRuleService` 增加方法签名
2. `CreditRuleServiceImpl` 增加规则方法与私有构建逻辑
3. `CreditCheckRiskServiceImpl` 的 `switch (ruleCode)` 增加 case 分发

禁止把默认授信规则写到 `CreditRuleRiskService` / `CreditRuleRiskServiceImpl`。如果用户点名这两个文件，必须先确认这是非默认链路。

检查命令：

```bash
rg -n "<RULE_CODE>" src/main/java/com/yuctime/service/credit/CreditRuleService.java src/main/java/com/yuctime/service/impl/credit/CreditRuleServiceImpl.java src/main/java/com/yuctime/service/impl/credit/CreditCheckRiskServiceImpl.java
```

### Step 3B: 代码开发（决策 decision）

必须同时修改：

1. `GuideInternationalRuleRiskBatch1Service` 增加方法签名
2. `GuideInternationalRuleRiskBatch1ServiceImpl` 增加规则方法与私有构建逻辑
3. `CheckRiskServiceImpl` 的 `switch (ruleCode)` 增加 case 分发

检查命令：

```bash
rg -n "<RULE_CODE>" src/main/java/com/yuctime/service/rule/GuideInternationalRuleRiskBatch1Service.java src/main/java/com/yuctime/service/impl/rule/GuideInternationalRuleRiskBatch1ServiceImpl.java src/main/java/com/yuctime/service/impl/risk/CheckRiskServiceImpl.java
```

### Step 4: 编译与位置验证

先编译：

```bash
mvn -q -DskipTests compile
```

再用 `rg` 验证 ruleCode 只出现在正确链路中。授信规则：

```bash
rg -n "<RULE_CODE>" \
  src/main/java/com/yuctime/service/credit/CreditRuleService.java \
  src/main/java/com/yuctime/service/impl/credit/CreditRuleServiceImpl.java \
  src/main/java/com/yuctime/service/impl/credit/CreditCheckRiskServiceImpl.java
```

决策规则：

```bash
rg -n "<RULE_CODE>" \
  src/main/java/com/yuctime/service/rule/GuideInternationalRuleRiskBatch1Service.java \
  src/main/java/com/yuctime/service/impl/rule/GuideInternationalRuleRiskBatch1ServiceImpl.java \
  src/main/java/com/yuctime/service/impl/risk/CheckRiskServiceImpl.java
```

如果 `ruleCode` 出现在白名单外文件，必须解释原因；若不是用户明确指定的非默认链路，应回退或迁移到正确链路。

### Step 5A: 生成授信 credit 配置 SQL

默认目标表必须是 `t_credit_default_rule_setting`。默认生成显式 `INSERT ... VALUES`，禁止默认使用 `INSERT ... SELECT`。只有用户明确要求“克隆模板”时，才生成 `INSERT ... SELECT`。

如果用户要求同步到具体额度策略、指定 `credit_code`，才额外生成 `t_credit_risk_rule_setting`；不得把该表当成默认规则配置表。

生成 SQL 前必须明确每个字段来源，不能凭经验填不确认的字段：

1. 规则业务字段：由当前需求确定
   - `rule_code`
   - `rule_name`
   - `special_params_json`
   - `special_params_json_remarks`
   - `rule_describe`
2. 模板配置字段：必须从目标环境已有相似规则只读查询后继承或由用户明确指定
   - `data_source`
   - `decision_type`
   - `threshold_number`
   - `min`
   - `max`
   - `min_calculate_method`
   - `max_calculate_method`
   - `min_max_connect`
   - `is_config`
   - `increase_level`
   - `score_version`
   - `model_url`
   - `model_url_two`
   - `is_show`
   - `is_start`
   - `min_left`
   - `min_right`
   - `min_left_calculate_method`
   - `min_right_calculate_method`
   - `min_left_right_type`
   - `max_left`
   - `max_right`
   - `max_left_calculate_method`
   - `max_right_calculate_method`
   - `max_left_right_type`
3. 用户明确指定字段：以用户要求为准，例如用户说 `rule_sort` 都用 `1`，则固定为 `1`
4. 无法从需求、用户要求或数据库确认的字段：不要擅自填默认值，必须给用户一段只读查询 SQL，让用户帮忙查询相似规则字段值；在结果返回前只能提供草稿 SQL，并显式列出“仍需确认字段”

如果用户要求“参考已有数据”“prod”“indo-prod”，优先组合使用 `readonly-db-python` 只读查询目标环境。若当前环境无法安全直连或用户要求自行查询，必须改为提供只读查询 SQL，让用户执行后回填结果：

- 查询相近模板规则真实字段值，例如 `decision_type`、`threshold_number`、`min/max`、计算符、`increase_level`、启停和扩展阈值字段
- 查询目标 `rule_code` 是否已存在，避免重复入库
- 禁止在未查询目标环境或未获得用户提供的模板字段结果前给出带大量默认假设的最终 SQL

常用授信模板参考：

- `firstPeriodRepayCnt + model`：`CURRENT_PRODUCT_FIRST_PERIOD_REPAY_CNT_AND_MODEL`
- `firstProductRepayCnt + double model`：优先找已有 `DOUBLE_MODEL` 同形态规则
- `fdc + model`：优先 `FDC_MAX_TOTAL_AMOUNT_AND_MODEL`
- `device brand + firstProductRepayCnt + model`：优先同类设备品牌规则

### Step 5B: 生成决策 decision 配置 SQL

默认目标表必须是 `t_default_config_risk_rule_setting`。如果用户要求同步到具体商户模型、指定 `merchant_model_code`，才额外生成 `t_merchant_risk_rule_setting`；不得把该表当成默认规则配置表。

优先从相同形态的默认决策规则克隆：

- firstProductRepayCnt + model：`CURRENT_PRODUCT_FIRST_PERIOD_REPAY_CNT_AND_MODEL`
- 单特征最近逾期天数：`LAST_15_MAX_OVERDUE_DAY`
- 身份证黑名单：`IDCARDNO_IS_BLACKLIST`
- 设备品牌 + 包名 + model：`DEVICE_BRAND_1_PACKAGE_COVER_AND_MODEL`

默认目标表：

- 默认规则配置：`t_default_config_risk_rule_setting`
- 商户模型实际执行规则：`t_merchant_risk_rule_setting`

生成 SQL 时必须说明 SQL 是“默认配置”还是“商户模型执行配置”。如果用户只要求“入库 SQL”且上下文是决策规则，默认先生成 `t_default_config_risk_rule_setting` 的 SQL，并提醒需要同步到目标 `merchant_model_code`。

### Step 5C: 字段语义与赋值闸门

生成最终入库 SQL 前，必须基于代码和配置语义逐项确认以下字段。无法确认时，不要猜；给用户查询相似规则的 SQL，让用户返回结果。

- `threshold_number`：由代码实际放入 `DecisionParams` / `CreditDecisionParams` 的变量数量决定；只设置 `minP` 为 `1`，同时设置 `minP` 和 `maxP` 为 `2`
- `min` / `max`：业务阈值；必须来自用户明确要求或相似规则配置结果
- `min_calculate_method` / `max_calculate_method`：必须匹配业务判断方向，常见值为 `1` 表示 `>`，`2` 表示 `<`，`3` 表示 `>=`，`4` 表示 `<=`，`5` 表示 `<>`，`6` 表示 `in`，`7` 表示 `equals`，`8` 表示 `=`
- `min_max_connect`：双变量规则必须明确，`1` 表示“且”，`2` 表示“或”；不能默认猜测
- `rule_sort`：必须来自用户指定或相似规则查询结果；如果要自动追加，必须让用户查询目标规则集当前 `MAX(rule_sort)` 后再确定
- `decision_type`：必须明确是“决策生效”还是“调用不决策”；不确定时查询模板或询问用户
- `is_config` / `increase_level`：授信规则必须结合代码确认等级增量来源；若代码使用 `creditRule.getIncreaseLevel()`，则通常需要配置 `is_config=1` 和明确的 `increase_level`
- `model_url` / `model_url_two`：只有代码会实时调用模型时才配置；如果代码只读取模型分表，应填 `NULL` 并说明代码未使用
- 扩展阈值字段（`min_left`、`min_right`、`max_left`、`max_right` 及其 calculate/type 字段）：只有代码或模板确实使用多段阈值时才配置；否则按模板结果或 `NULL`

生成最终 SQL 前必须先输出字段确认摘要：

```text
规则类型：credit/decision
默认配置表：...
rule_code：...
rule_name 解析方式：...
min/max 对应变量：...
threshold_number：...
calculate_method：...
min_max_connect：...
rule_sort 来源：用户指定 / 模板查询 / 待确认
仍需确认字段：无 / ...
```

当仍有待确认字段时，只能输出查询 SQL 或草稿 SQL，不能称为最终入库 SQL。

相似规则查询 SQL 示例：

授信默认配置：

```sql
SELECT rule_code, rule_name, decision_type, threshold_number, min, max,
       min_calculate_method, max_calculate_method, min_max_connect,
       is_config, increase_level, score_version, model_url, model_url_two,
       rule_sort, is_show, is_start, min_left, min_right,
       min_left_calculate_method, min_right_calculate_method, min_left_right_type,
       max_left, max_right, max_left_calculate_method, max_right_calculate_method,
       max_left_right_type, special_params_json, special_params_json_remarks
FROM t_credit_default_rule_setting
WHERE rule_code IN ('<TEMPLATE_RULE_CODE>', '<NEW_RULE_CODE>');
```

决策默认配置：

```sql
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
WHERE rule_code IN ('<TEMPLATE_RULE_CODE>', '<NEW_RULE_CODE>');
```

### Step 5D: 最终 SQL 禁止条件

存在以下任一情况时，禁止输出“最终入库 SQL”；只能输出查询 SQL 或草稿 SQL，并列出待确认字段：

- 未确认规则类型或默认配置表
- 未确认 `rule_sort` 来源
- 未确认 `min` / `max` 阈值
- 未确认 `min_calculate_method` / `max_calculate_method`
- 双变量规则未确认 `min_max_connect` 是“且”还是“或”
- 授信规则未确认 `is_config` / `increase_level`，且代码依赖 `creditRule.getIncreaseLevel()`
- 规则从 `rule_name` 解析模型名或变量名，但 SQL 示例中的 `rule_name` 分隔符与代码不兼容
- 未查询或未让用户查询相似模板，且 SQL 中存在模板配置字段需要继承

### Step 6: 设置 special_params_json 与 remarks

`special_params_json` 必须只表达代码实际放入 `min/max` 或多阈值字段的可配置参数，不能把已由代码固定过滤的前置条件重复写成可配置参数。

示例：

```sql
UPDATE t_credit_default_rule_setting
SET special_params_json='fdcL30dAvgLoanAmtCny,modelScore',
    special_params_json_remarks='fdc在前，model在后',
    update_date=NOW(),
    updater='codex'
WHERE rule_code='<RULE_CODE>';
```

决策规则示例：

```sql
UPDATE t_default_config_risk_rule_setting
SET special_params_json='firstProductRepayCnt,modelScore',
    special_params_json_remarks='本产品第一期还款次数在前，模型分在后',
    update_date=NOW(),
    updater='codex'
WHERE rule_code='<RULE_CODE>';
```

对组合规则，`remarks` 要清楚写出 `min/max` 对应关系；例如：

```sql
UPDATE t_default_config_risk_rule_setting
SET special_params_json='idCardBlacklist,last15MaxOverdueDay',
    special_params_json_remarks='身份证黑名单命中值在前，最近15天最大逾期天数在后',
    update_date=NOW(),
    updater='codex'
WHERE rule_code='<RULE_CODE>';
```

### Step 7: 数据校验

授信规则：

```sql
SELECT rule_code, rule_name, special_params_json, special_params_json_remarks, threshold_number, min, max, rule_sort, is_start, is_show
FROM t_credit_default_rule_setting
WHERE rule_code IN ('<RULE_CODE_1>','<RULE_CODE_2>');
```

决策规则：

```sql
SELECT rule_code, rule_name, special_params_json, special_params_json_remarks, threshold_number, min, max, rule_sort, rule_start, is_show
FROM t_default_config_risk_rule_setting
WHERE rule_code IN ('<RULE_CODE_1>','<RULE_CODE_2>');
```

## 常见问题排查

- SQL 里留了过多占位符：先给用户相似规则查询 SQL，拿到模板字段值后再生成最终 SQL；只有模型名、业务阈值等数据库无法推断且用户未提供的值可以保留占位
- 用户指定参数名与 SQL 不一致：以用户指定为准，重新检查 `special_params_json` 和备注
- `INSERT 0 rows`：模板 `rule_code` 在目标库不存在
  - 用回退模板（见 `references/sql_templates.sql`）
- 命中但等级不变：检查 `decision_type`
  - `decision_type=2` 是调用不决策，不加等级
- 配置顺序错误：检查 `special_params_json` 与代码 `min/max` 是否一致
- 参数备注缺失或误导：检查 `special_params_json_remarks` 是否逐项解释参数含义和顺序
- 决策规则已进默认表但不执行：检查目标 `merchant_model_code` 下的 `t_merchant_risk_rule_setting`
- 模型分为空或异常：检查 `rule_name` 最后一段是否为模型名，以及 `model_url` 是否配置

## 交付检查清单

- [ ] ruleCode <= 64
- [ ] 已明确规则类型：credit 或 decision；若用户未明确且未点名唯一文件，已先反问
- [ ] Service / Impl / switch 三处已同步，且位于规则类型对应的默认代码链路
- [ ] 编译通过
- [ ] 已用 `rg -n "<RULE_CODE>" ...` 验证 ruleCode 没有落到错误链路
- [ ] 若要求参考 prod/indo-prod，已用 `readonly-db-python` 只读查询目标环境，或已给用户只读查询 SQL 并收到模板字段结果
- [ ] SQL 目标表正确：credit 用 `t_credit_default_rule_setting`，decision 用 `t_default_config_risk_rule_setting` 或目标商户表
- [ ] SQL 默认使用显式 `INSERT ... VALUES`，未在用户未要求时使用 `INSERT ... SELECT`
- [ ] SQL 中每个非业务字段都有来源：用户指定、代码语义推导、用户返回的模板查询结果；仍待确认时只输出草稿 SQL
- [ ] 不存在 Step 5D 的最终 SQL 禁止条件
- [ ] `special_params_json` 正确
- [ ] `special_params_json_remarks` 已填写并准确解释参数顺序
- [ ] 代码 `min/max` 与 `special_params_json` 顺序一致
- [ ] 抽样跑单验证通过
