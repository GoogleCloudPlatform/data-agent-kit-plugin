---
name: model-drift-detection
description: >-
  Monitors BigQuery (model-to-table and table-to-table) and Managed Service for
  Apache Spark models for data drift (covariate shift) between training and
  inference data, and configures Orchestration Pipelines drift monitoring. Use
  when checking baseline vs. inference drift, setting up model drift monitoring,
  or triaging data quality regressions before retraining.
license: Apache-2.0
metadata:
  version: v2
  publisher: google
---

# Model Drift Detection

## Engine Routing

-   **Managed Service for Apache Spark / Iceberg / GCS Lakehouse** (or
    Orchestration Pipelines):
    [Managed Service for Apache Spark & Orchestration Pipelines](#managed-service-for-apache-spark--orchestration-pipelines).
-   **BigQuery ML models & BigQuery / BigLake tables** (model-to-table or
    table-to-table):
    [BigQuery Model & Table Drift Detection](#bigquery-model--table-drift-detection).
-   **Vertex AI Online Endpoints:** Out of scope; direct the user to Vertex AI
    Model Monitoring.

## Managed Service for Apache Spark & Orchestration Pipelines

Set `spark.dataproc.ai.functions.enabled: "true"` as a static runtime property
on Managed Spark `2.3.47+` or `4.0`—both Iceberg and native AI functions are
built into the runtime (no custom JARs or `spark.sql.extensions` override
needed; running `SET` at runtime fails; omit `drift_type`):

```sql
SELECT * FROM ml_profile_metrics(TABLE(<CATALOG>.<NAMESPACE>.<TABLE>));

SELECT column_name, population_stability_index, ks_test.statistic AS ks_statistic, percent_null_delta
FROM ml_drift_metrics(
  TABLE(SELECT * FROM <CATALOG>.<NAMESPACE>.<BASELINE_TABLE>),
  TABLE(SELECT * FROM <CATALOG>.<NAMESPACE>.<INFERENCE_TABLE>)
)
WHERE column_name <> ':table';
```

### Guided "Monitor This Model" Workflow

1.  **Discover tables & catalog:** Use `@skill:discover-assets` to confirm
    catalog/namespace, baseline table, inference table, and non-feature
    `exclude_columns`. Never hardcode feature columns—pass `SELECT *` into
    `ml_drift_metrics` and filter `column_name <> ':table'` plus dynamic
    `exclude_columns`.
2.  **Confirm monitoring choices before authoring SQL/YAML:**
    -   **Topology:** Standalone scheduled pipeline (`triggers[].schedule`) vs.
        post-inference chained step (`dependsOn`).
    -   **Delta window:** Incremental timestamp or `event_date` window (never
        rescan full inference history).
    -   **Gate & reactions (composable):** Pure Spark SQL `ASSERT_TRUE` gate
        (`retryPolicy: {maxRetries: 0}`), audit table insert, Pub/Sub publish,
        email/webhook notifications, or conditional child retraining
        (`orchestrationPipeline` via `triggerRule: "one_failed"` or CEL
        `runIf`).
3.  **Author & validate:** Use `references/spark_drift_sql.md` (Spark drift SQL,
    gates, thresholds, and BigQuery SQL) and
    `references/orchestration_pipelines_drift.md` (Orchestration Pipelines
    `v1.3.0+` YAML). Validate with
    `gcloud beta orchestration-pipelines validate --environment=<ENV_NAME>`
    until exit code `0` (never fall back to a raw Python Airflow DAG; use
    `gcp-pipeline-orchestration` for `init`/`deploy`). Only when the user
    explicitly requests historical Iceberg metric materialization or
    event-driven triggers, load `references/iceberg_materialization.md` (check
    for existing materialized drift tables before creating new ones).

## BigQuery Model & Table Drift Detection

-   **Zero-byte `--dry_run` first (`$0`, `0` slots):** Run
    `SELECT 1 FROM ML.VALIDATE_DATA_DRIFT(TABLE ..., TABLE ...)`
    (table-to-table, skipping model checks) or
    `SELECT 1 FROM ML.VALIDATE_DATA_SKEW(MODEL ..., TABLE ...)`
    (model-to-table). Exclude `GEOGRAPHY` columns with `* EXCEPT(...)`.
-   **Table-to-table (`ML.VALIDATE_DATA_DRIFT`):** Works on **any two BigQuery /
    BigLake tables without a BQML model** (including external/non-BQML models).
    Accepts `TABLE` or `(SELECT * EXCEPT(...) FROM ... WHERE ...)` subqueries
    for window slicing and column exclusion, plus per-column
    `[STRUCT('<COL>', 0.15)] AS thresholds` inside `STRUCT(...)`. Note: silently
    omits type-mismatched columns under `JENSEN_SHANNON_DIVERGENCE`.
-   **Model-to-table (`ML.VALIDATE_DATA_SKEW`):** Use for BQML models with
    persisted training stats (`WARM_START = FALSE`) without a separate baseline
    table.
-   **Profiling (`ML.DESCRIBE_DATA`):** Inspect `num_rows`, null rates, and
    distribution statistics; see SQL templates in
    `references/spark_drift_sql.md`.

## Data Quality Triage Before Retraining

> [!CAUTION] Do **NOT** trigger automated retraining blindly on every drift
> alert; retraining on null-corrupted or missing upstream data degrades model
> quality.

-   **Pipeline failure (`count = 0` or row drop):** Alert engineering and halt
    retraining.
-   **Upstream data quality regression (null spike or missing columns):** Route
    to data-engineering alerting rather than retraining.
-   **Genuine distribution shift (healthy row count and null rates, elevated
    PSI, KS, L-infinity, or JS divergence):** Valid candidate for automated
    retraining and challenger evaluation.
