<!-- disableFinding(LINE_OVER_80) -->

# Cloud SQL Execution Reference

Use these guardrails for read-only discovery and analytical queries against
Cloud SQL (`CLOUD_SQL` / `@cloudsql`) under `discover-assets` (not for separate
database administration or write workflows).

## 1. Tool Dispatch, Engines & Discovery

*   **Primary Tool**: Run read-only SQL via `execute_sql_readonly(project="<p>",
    instance="<bare_id>", database="<db>", sql_statement="...")`. Pass the
    **bare instance ID** (never a full `projects/.../instances/...` path);
    `database` is optional for MySQL if unknown. Call `list_instances` or
    `get_instance` only when instance or `databaseVersion` is unknown.
*   **SQL Server (`SQLSERVER_*`)**: `execute_sql_readonly` does not support SQL
    Server. Do **not** run SQL against `SQLSERVER_*` (never fall back to
    write-capable `execute_sql`); stop before SQL execution and return the
    discovered Knowledge Catalog metadata and schema instead.
*   **Database Discovery**: No `list_databases` tool. If `database` is not in
    the entry path: on PG (`database` required), use `database="postgres"` and
    `SELECT datname FROM pg_database WHERE datistemplate = false`; on MySQL,
    `SHOW DATABASES`.
*   **KC-First Schema Fallback**: Use Knowledge Catalog `lookup_context` schemas
    first (with `options: {"all_schema_fields": "true"}` when truncated). When
    columns are missing, query `information_schema.tables` (`WHERE table_schema
    NOT IN ('pg_catalog', 'information_schema', 'mysql', 'performance_schema',
    'sys', 'ndbinfo') AND table_type IN ('BASE TABLE', 'VIEW')`) or scoped
    `information_schema.columns`.

## 2. Limits & Error Taxonomy (Permanent vs. Recoverable)

*   **Limits & Embedded HTTP 200 Errors**: 30s timeout (`DEADLINE_EXCEEDED`), 10
    MB cap. Inspect `status`, `messages[]`, and `results[].status` / `message` /
    `partialResult` even on HTTP 200 (`partialResult` with non-OK
    `results[].status` is an error, not success).
*   **Permanent Errors — Fail Fast (0 Retries)**: Stop without retrying on
    `PERMISSION_DENIED`, `UNAUTHENTICATED`, `FAILED_PRECONDITION`,
    `UNIMPLEMENTED`, or a missing role, credential, or data API access (never
    call `create_user` or `update_user`); report the exact error and never
    fabricate results.
*   **Recoverable / Transient Errors**: On `DEADLINE_EXCEEDED`
    (`context deadline exceeded`), `UNAVAILABLE`, or `RESOURCE_EXHAUSTED`,
    simplify or narrow filters and retry (up to 2 attempts) before reporting an
    error. On SQL syntax/cast errors or server `partialResult` / size limits,
    fix the expression or project/aggregate down and rerun.

## 3. Dialect Essentials (PostgreSQL & MySQL)

*   **PostgreSQL**: Schema-qualify (`schema.table`) and double-quote
    mixed-case/reserved names; `ORDER BY col DESC NULLS LAST` /
    `ASC NULLS LAST`; `ROUND(x::NUMERIC, 2)`; `DATE_TRUNC`/`EXTRACT`; no
    `SAFE_DIVIDE`/`SAFE_CAST`/`QUALIFY` (use `NULLIF(denom, 0)` and
    `DISTINCT ON` or subquery-filtered `ROW_NUMBER()`).
*   **MySQL**: Backtick names; `NULLIF(denom, 0)`; explicit `DECIMAL(18, 4)`
    (bare `DECIMAL` truncates); `DATE_FORMAT`/`STR_TO_DATE(s, '<fmt>')`; no
    `DATE_TRUNC`, `QUALIFY`, `FULL OUTER JOIN`, or `NULLS LAST` (use
    `ORDER BY col IS NULL, col ASC` for lowest). CTEs and window functions
    (`ROW_NUMBER()` / `SUM(...) OVER`) require `MYSQL_8_*` (8.0+); on MySQL 5.7
    use aliased derived subqueries (dedup via a `MAX`-key join).
