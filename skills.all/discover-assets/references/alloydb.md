<!-- disableFinding(LINE_OVER_80) -->

# AlloyDB Execution Reference

Use these guardrails for read-only discovery and analytical queries against
AlloyDB for PostgreSQL (`ALLOYDB` / `@alloydb`) under `discover-assets` (not for
admin/write workflows).

## 1. Tool Dispatch, Resource Paths & Discovery

*   **Primary Tool**: Run read-only PostgreSQL queries via
    `execute_sql_read_only(instance="projects/<p>/locations/<r>/clusters/<c>/instances/<i>",
    database="<db>", sql_statement="...")`. Note the underscores in
    `execute_sql_read_only`, the **full instance resource path** (a bare
    instance ID fails with a misleading
    `Permission denied on resource project <id>`), and the plain database name.
*   **Instance & Cluster Discovery**: Knowledge Catalog AlloyDB entries carry
    cluster and database paths (`.../clusters/<c>/databases/<db>/...`) without
    an executable instance ID. Call
    `list_instances(parent="projects/<p>/locations/<r>/clusters/<c>")` once,
    prefer a `READ_POOL` instance if present (else `PRIMARY`), and reuse that
    full instance path across queries. Call
    `list_clusters(parent="projects/<p>/locations/-")` (or a specific region) or
    `get_cluster` only if the cluster is unknown. If `database` is not in the
    entry path, call
    `list_databases(parent="projects/<p>/locations/<r>/clusters/<c>")` if
    available, else connect with `database="postgres"` and run
    `SELECT datname FROM pg_database WHERE datistemplate = false`.
*   **KC-First Schema Fallback**: Use Knowledge Catalog authoritative tables and
    `lookup_context` schemas first (with
    `options: {"all_schema_fields": "true"}` when a wide table's schema is
    truncated). When columns are still missing, query
    `information_schema.tables` (`WHERE table_schema NOT IN ('pg_catalog',
    'information_schema') AND table_type IN ('BASE TABLE', 'VIEW')`) or scoped
    `information_schema.columns` for only the target schema and tables.

## 2. Error Taxonomy (Permanent vs. Recoverable)

*   **Embedded HTTP 200 Errors**: Always inspect `metadata.status`
    (`OK`/`PARTIAL`/`ERROR`), `metadata.message`, and `metadata.partialResult`
    for embedded SQL errors or truncation even on HTTP 200 responses.
*   **Permanent Errors — Fail Fast (0 Retries)**: Stop without retrying on
    `PERMISSION_DENIED`, `UNAUTHENTICATED`, `FAILED_PRECONDITION`,
    `UNIMPLEMENTED`, or `role "<user>" does not exist` (never call
    `create_user`); report the exact error and never fabricate results.
*   **Recoverable / Transient Errors**: On transient
    `failed to initialize alloydb_session_read_only` errors, retry up to 2 times
    (if it recurs on a wide `UNION ALL` or multi-table query, split into simpler
    queries). On `DEADLINE_EXCEEDED` (`context deadline exceeded`),
    `UNAVAILABLE`, or `RESOURCE_EXHAUSTED`, simplify or narrow filters and retry
    (up to 2 attempts) before reporting an error. On SQL syntax/cast errors or
    `metadata.status='PARTIAL'` / `metadata.partialResult`, fix the expression
    or project/aggregate down and rerun.

## 3. PostgreSQL Dialect Essentials

*   Schema-qualify (`schema.table`) and double-quote mixed-case or reserved
    identifiers.
*   Use `ORDER BY col DESC NULLS LAST` / `ASC NULLS LAST` (PostgreSQL sorts
    NULLs first in `DESC`); `ROUND(x::NUMERIC, 2)`; `DATE_TRUNC`/`EXTRACT`.
*   PostgreSQL has no `SAFE_DIVIDE`, `SAFE_CAST`, or `QUALIFY` — use
    `NULLIF(denom, 0)` for safe division and `DISTINCT ON` or a
    subquery-filtered `ROW_NUMBER()` for latest-record-wins deduplication.
