---
name: readonly-db-python
description: "当用户想要查询数据库数据、检查数据库或表、查看架构详情、检查数据库/会话参数或总结查询结果（特别是当用户提到 SQL、MySQL、PostgreSQL、表结构、数据库参数或要求“查找数据”时）使用此技能。此技能严格仅限只读：它只能执行安全的读取语句，如 SELECT、SHOW、DESCRIBE、DESC、EXPLAIN 和 information_schema 查询。严禁执行 INSERT、UPDATE、DELETE、DROP、ALTER、CREATE、TRUNCATE、REPLACE、MERGE、GRANT、REVOKE、CALL 或任何其他写入、DDL/DCL 语句。如果用户要求修改，请生成 SQL 并解释其影响，但不要运行它。"
---

# Python 数据库只读查询

## 用途

当请求的产出严格为只读时，使用此技能进行数据库检查和查询分析：

- 查询业务数据
- 列出数据库、架构、表、列、索引和视图
- 检查架构元数据
- 检查数据库或会话参数
- 为用户总结查询结果
- 起草数据变更的 SQL（但不执行）

请勿将此技能用于迁移、数据修复、回填、批量导入或任何需要更改数据或架构的任务。

## 安全契约 (Safety Contract)

核心原则：仅限检查，严禁修改。

### 允许的类别：
- `SELECT ...`
- `SHOW ...`
- `DESCRIBE ...` / `DESC ...`
- `EXPLAIN ...`
- 针对 `information_schema` 或 `pg_catalog` 的只读元数据查询
- 引擎特定的参数读取（例如 `SHOW VARIABLES`, `SHOW STATUS`, `SELECT @@version`）

### 严禁的类别：
- 数据修改：`INSERT`, `UPDATE`, `DELETE`, `REPLACE`, `MERGE`, `UPSERT`, `TRUNCATE`
- 架构/系统：`DROP`, `ALTER`, `CREATE`, `GRANT`, `REVOKE`, `SET`, `USE`
- 执行控制：`CALL`, `DO`, 多条 SQL 语句（以 `;` 分隔）

### 关键安全规则：
1. **强制超时**：所有查询必须指定语句超时（例如 30s），以防止资源耗尽。
2. **禁止使用 CLI 工具**：严禁直接使用 `mysql`, `psql` 或其他 CLI 二进制文件。仅限使用 Python 驱动。
3. **禁止泄露凭据**：严禁在任何输出中打印 DSN、密码或原始连接字符串。

## 依赖项 (Dependencies)

请确保环境中可以使用以下 Python 库（与脚本实际驱动一致）：
- `PyMySQL` (用于 MySQL / MariaDB / Doris)
- `psycopg` (用于 PostgreSQL)

## 首选工作流 (Preferred Workflow)

1. **发现连接源**：通过 `.agents/skills/readonly-db-python/scripts/dbhub_sources.py` 读取 `dbhub.properties` 获取实际 `source_id`（输出已自动隐藏 host 与凭据）。除非用户明确要求，否则默认使用非生产环境；凡 `source_id` 含 `prod` 字样均视为高敏感生产源。
2. **连接预检**：在执行长查询或复杂查询前验证连通性；MySQL 连接会自动尝试开启会话级 `TRANSACTION READ ONLY` 与 `max_execution_time`。
3. **引擎识别**：检查显式的 `engine` 字段以适配 SQL 语法（MySQL / Doris vs PostgreSQL）。
4. **安全验证**：在任何执行前，使用 `.agents/skills/readonly-db-python/scripts/sql_guard.py`（支持 `--sql` 和 `--sql-file`）进行只读校验。
5. **智能查询**：
   - **默认 LIMIT**：如果未指定 limit，务必加上 `LIMIT 100`（执行聚合操作如 `COUNT(*)` 时除外）。
   - **列选择**：优先选择特定列，而非 `SELECT *`。
6. **执行**：通过 `.agents/skills/readonly-db-python/scripts/run_readonly_query.py` 运行（多条查询优先 `--sql-file` 合并单连接，每条独立返回 `ok`/`elapsed_ms`）。
7. **主动洞察**：如果查询较慢，使用 `EXPLAIN` 并提供只读的索引建议。

## 连接源处理

优先使用当前工作区根目录下的 `dbhub.properties`。

```bash
python3 .agents/skills/readonly-db-python/scripts/dbhub_sources.py --path dbhub.properties
```

- 如果缺少 `dbhub.properties`，请报告缺失，不要进行递归目录扫描。
- 凡 `source_id` 包含 `prod`（如 `prod`、`co-prod`）均视为高敏感生产环境；如果上下文模糊，请与用户确认。

## 工具与沙箱执行策略 (Sandbox & Auto-Approval Strategy)

为了兼顾安全隔离与减少终端沙箱拦截/重复审批弹窗，严格遵循以下执行规则：

1. **本地与远程命令分离**：
   - `scripts/dbhub_sources.py`、`scripts/sql_guard.py` 以及准备查询参数文件均不涉及网络，**始终在标准沙箱内运行（`BypassSandbox: false`）**。
   - `scripts/run_readonly_query.py` 需要 TCP 访问外部数据库（非本机 `localhost`/`127.0.0.1` 时），标准沙箱无网络权限会直接报 `Operation not permitted`。**执行 `run_readonly_query.py` 时直接设置 `BypassSandbox: true`**，禁止先在禁网沙箱中空跑超时再重试。
   - 严禁把本地命令与 `run_readonly_query.py` 用 `&&`、`;` 串成一条复合命令提权。
2. **优先使用 `--sql-file` 合并查询并保持免引号命令前缀**：
   - 需要执行多条只读查询或 SQL 中包含引号、括号、`*` 等特殊字符时，先用文件工具将 SQL 数组写入 `<appDataDir>/brain/<conversation-id>/scratch/queries.json`（支持 `["SELECT ...", ...]` 或 `[{"name": "q1", "sql": "SELECT ..."}]`），脚本会对数组中每一条 SQL 逐条强制执行 `sql_guard` 校验，并复用**单次数据库连接**顺序执行。
   - 调用命令保持无引号、无变量展开的固定前缀形状，便于客户端前缀匹配（Always Allow）一次授权后自动放行：

```bash
# 1) 沙箱内校验（BypassSandbox: false）
python3 .agents/skills/readonly-db-python/scripts/dbhub_sources.py --path dbhub.properties

# 2) 数据库只读查询（直接 BypassSandbox: true，单连接批量跑完所有只读语句）
python3 .agents/skills/readonly-db-python/scripts/run_readonly_query.py --dbhub-path dbhub.properties --source-id test --sql-file /absolute/path/to/scratch/queries.json
```

## 查询模式 (Query Patterns)

### 1. 结构发现 (Structure Discovery)
- **MySQL**: `DESCRIBE users;` 或 `SHOW CREATE TABLE users;`
- **PostgreSQL**: `SELECT * FROM information_schema.columns WHERE table_name = 'users';`

### 2. 复杂分析（只读）
```sql
-- 安全的复杂 JOIN 示例
SELECT u.name, COUNT(o.id) as order_count
FROM users u
JOIN orders o ON u.id = o.user_id
WHERE u.status = 'active'
GROUP BY u.id
HAVING order_count > 5
LIMIT 20;
```

### 3. 性能检查
```sql
EXPLAIN ANALYZE -- PostgreSQL 
SELECT ...
```

## 结果总结 (Result Summarization)

- **结论先行**：例如 “找到 5 个缺失电子邮件地址的活跃用户。”
- **样本与摘要**：如果行数 > 20，显示前 5 行和最后 1 行，并总结其余部分。
- **可视化**：使用表格进行对齐。
- **中文总结**：结论必须使用简练的中文。

## 审计日志 (Audit Logging)

- `run_readonly_query.py` 默认将每条查询的执行元数据以 JSON Lines 形式追加写入当前项目目录下的 `logs/readonly-db-query.log`（自动轮转，单文件上限 5MB，保留 5 份 `.log.1`~`.log.5`，天然命中常规 `.gitignore` 的 `*.log` / `*.log.*`）。
- 日志目录默认以 `--dbhub-path` 所在目录为基准（而非脚本 `__file__` 物理路径），即使 `.agents/skills` 通过软链接挂载到不同项目，日志也始终落在当前业务项目的 `logs/` 下。
- 仅记录时间、`source_id`、`engine`、`database`、`mode`、`name`、`ok`、`elapsed_ms`、`row_count`、`sql`（敏感字段字面量自动脱敏）与错误信息；**绝不记录连接凭据、host 或查询结果行 (`rows`)**。
- 可通过 `--log-dir <dir>` 或环境变量 `READONLY_DB_LOG_DIR` 自定义日志目录（设为 `off` 可关闭日志）；日志写入异常会自动降级忽略，不影响主查询输出。

## 处理修改请求

如果用户要求进行写入操作：
1. 声明：“此 Skill 仅限只读操作，无法直接执行修改。”
2. 提供 SQL：`UPDATE users SET ...`
3. 警告：“执行前请务必在测试环境验证，并确保已备份数据。”

## Python 代码规范

- 符合 `PEP 8`。
- 任何辅助脚本必须包含类型注解（Type hints）和文档字符串（Docstrings）。
- 使用 `logging` 而非 `print` 进行内部状态追踪。
