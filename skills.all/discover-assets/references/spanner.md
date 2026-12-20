<!-- disableFinding(LINE_OVER_80) -->

# Spanner Execution Reference

Use these guardrails for read-only discovery/analytics on Cloud Spanner
(`CLOUD_SPANNER` / `@spanner`) under `discover-assets` (not for admin/write
workflows).

## 1. Tool Dispatch, Sessions & Anti-DDL Guard

*   **Reuse Session**: Call
    `create_session(database="projects/<p>/instances/<i>/databases/<d>")` once
    per DB and reuse `session` across
    `execute_sql_readonly(session=..., sql="...")` calls (1 statement/call; use
    CTEs). Call `list_instances`/`list_databases` only if unknown.
*   **No Analytical DDL Dumps**: Never call `get_database_ddl` (or
    `gcloud spanner databases ddl describe`) for analytical queries; only for
    explicit DDL exports.
*   **KC-First Schema Fallback**: Use `lookup_context` schemas first
    (`options: {"all_schema_fields": "true"}` if truncated). Else query
    `INFORMATION_SCHEMA.TABLES` (`WHERE LOWER(table_schema) NOT IN
    ('information_schema', 'spanner_sys', 'pg_catalog') AND table_type IN ('BASE
    TABLE', 'VIEW')`; default `''` GoogleSQL, `'public'` PG) or scoped
    `INFORMATION_SCHEMA.COLUMNS`.

## 2. Error Taxonomy (Permanent vs. Recoverable)

*   **Session Retry**: Recreate `session` once via `create_session` only on
    `NOT_FOUND` or expired session.
*   **Permanent Errors — Fail Fast (0 Retries)**: Stop without retrying on
    `PERMISSION_DENIED`, `UNAUTHENTICATED`, `FAILED_PRECONDITION`, or
    `UNIMPLEMENTED`; report exact code, never fabricate results.
*   **Recoverable / Transient Errors**: On `DEADLINE_EXCEEDED`, `UNAVAILABLE`,
    or `RESOURCE_EXHAUSTED`, split multi-CTE joins or correlated subqueries, or
    narrow filters, and retry up to 2 times. Fix SQL syntax/dialect errors and
    rerun.

## 3. Spanner Dialect Essentials

*   **Detect Dialect**: `INFORMATION_SCHEMA.DATABASE_OPTIONS` where
    `option_name = 'database_dialect'` (0 rows or `'GOOGLE_STANDARD_SQL'` =
    GoogleSQL; `'POSTGRESQL'` = Spanner PG).
*   **No Window Functions**: Spanner forbids `ROW_NUMBER`/`RANK`/`OVER`/
    `QUALIFY`. Dedup latest rows via
    `ARRAY_AGG(col ORDER BY ts DESC LIMIT 1)[SAFE_OFFSET(0)]` or
    `ANY_VALUE(col HAVING MAX ts)` in GoogleSQL (unpack `STRUCT`s in a CTE —
    root `STRUCT` columns are forbidden), or
    `JOIN (SELECT pk, MAX(ts) ... GROUP BY pk)` in PG (rows tied on `MAX(ts)`
    all survive: break ties on a unique column, e.g. a second `MAX` join).
    Cumulative trends: `WITH daily AS (...) JOIN daily b ON b.d <= a.d`.
*   **GoogleSQL Identifiers & Unsupported Functions**: Write named tables
    unquoted (`schema.table`) or quote segments separately
    (`` `schema`.`table` ``) — never wrap `schema.table` in a single pair of
    backticks (causes `Table not found`). Avoid reserved aliases (`rows`,
    `nulls`, `groups`, `range`, `window`). Unsupported: `APPROX_QUANTILES`,
    `ROLLUP`/`CUBE`, `WEEK(<day>)`, `NULLS FIRST`/`NULLS LAST`
    (`ORDER BY col DESC` highest; `ORDER BY col IS NULL, col ASC` lowest).
    Supported: `SAFE_DIVIDE(a, b)`, `COUNTIF(cond)`, `SAFE.PARSE_DATE(fmt, s)`.
*   **PostgreSQL**: Double-quote mixed-case/reserved names;
    `ORDER BY col DESC NULLS LAST` / `ASC NULLS LAST`; no 2-arg `ROUND` (use
    `ROUND((x * 100)::FLOAT8) / 100`); 3-arg `REGEXP_REPLACE` only (no 4th
    `'g'`).
*   **Time Zone**: Spanner defaults `TIMESTAMP` to `America/Los_Angeles`; pin
    `'UTC'` unless the catalog sets a zone (GoogleSQL:
    `TIMESTAMP 'YYYY-01-01 00:00:00+00'`, `TIMESTAMP_TRUNC(ts, MONTH, 'UTC')`;
    PG: `'YYYY-01-01 00:00:00+00'`, `date_trunc('month', ts, 'UTC')`).
