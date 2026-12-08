<!-- disableFinding(LINE_OVER_80) -->

# Lakehouse & BigLake Execution Reference

Use these guardrails for read-only discovery and analytical queries against
BigLake (`BIGLAKE` / `@biglake`) or Dataproc Metastore (`DATAPROC_METASTORE` /
`@dataprocmetastore`) tables under `discover-assets` (not for separate
administration or write workflows).

## 1. Identifier Resolution (BigLake vs. BigQuery Managed Tables)

*   **Copy Entry Metadata Verbatim**: Read `entry_source.resource` and
    `fully_qualified_name` directly from the Knowledge Catalog entry before
    writing SQL — do not guess whether a table is 3-part or 4-part.
*   **BigQuery Iceberg Managed Tables (`@bigquery`)**: Query via BigQuery
    `execute_sql_readonly` using standard 3-part names
    (`` `<project>.<dataset>.<table>` ``).
*   **BigLake Iceberg REST Catalog (`@biglake`,
    `.../catalogs/<c>/namespaces/<n>/tables/<t>`)**: When federated into
    BigQuery, query via BigQuery `execute_sql_readonly` using the catalog's
    documented federated reference (for example 4-part
    `` `<project>.<catalog>.<namespace>.<table>` `` or the BigQuery
    external/Iceberg table name shown in the catalog entry).
*   **BigLake Hive / Delta Sharing & Dataproc Metastore
    (`@dataprocmetastore`)**: Check whether the entry or Context Set documents a
    BigQuery external/federated query path. If the table is Spark-only (not
    queryable from BigQuery SQL), stop before calling BigQuery
    `execute_sql_readonly` and return the resolved entry metadata and schema so
    the user or Spark / Dataproc tools can run Spark SQL directly.

## 2. Schema & Error Taxonomy

*   **KC-First Schema Fallback**: Prefer `lookup_context` (with
    `options: {"all_schema_fields": "true"}` when a wide table's schema is
    truncated) over live metadata scans.
*   **Partition & Cost Discipline**: Include partition filters and explicit
    column projections on every probe and final query against BigLake / Iceberg
    tables; never run unbounded `SELECT *` scans across federated storage.
*   **Permanent Errors — Fail Fast (0 Retries)**: Stop without retrying on
    `PERMISSION_DENIED`, `UNAUTHENTICATED`, missing GCS / BigLake connection
    permissions, or unsupported external catalog format errors; report the exact
    error and missing role or connection requirement.
*   **Recoverable / Transient Errors**: On `DEADLINE_EXCEEDED`, `UNAVAILABLE`,
    or `RESOURCE_EXHAUSTED`, narrow partition filters or aggregate earlier and
    retry (up to 2 attempts) before reporting an error.
