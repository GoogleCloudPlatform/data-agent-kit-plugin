---
name: model-drift-detection
description: >-
  Monitors BigQuery (ML.VALIDATE_DATA_DRIFT, ML.VALIDATE_DATA_SKEW,
  ML.DESCRIBE_DATA) and Managed Service for Apache Spark (ml_drift_metrics,
  ml_profile_metrics) models for data drift (covariate shift) between training
  and inference data, and configures Cloud Composer Orchestration Pipelines
  drift monitoring. Use when checking baseline vs. inference drift, setting up
  model drift monitoring, or triaging data quality regressions before
  retraining. Do NOT use for Vertex AI Online Endpoints, general model training,
  or non-drift data pipelines.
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

0.  **Verify environment & CLIs upfront:** Confirm active `gcloud` auth/project,
    Managed Spark `2.3.47+`/`4.0` availability, and—before authoring
    Orchestration Pipelines `v1.3.0+` YAML—run
    `gcloud beta orchestration-pipelines info` (`1.3.X`) and check the target
    Composer environment runs `orchestration-pipelines >= 1.3.0`.
1.  **Discover tables & catalog:** Use `@skill:discover-assets` to confirm
    catalog/namespace, baseline table, inference table, and non-feature
    `exclude_columns`. Never hardcode feature columns—pass `SELECT *` into
    `ml_profile_metrics` / `ml_drift_metrics`, pre-filtering
    `column_name <> ':table'` and dynamic `exclude_columns`.
2.  **Confirm monitoring choices before authoring SQL/YAML:**
    -   **Topology:** Standalone scheduled pipeline (`triggers[].schedule`) vs.
        post-inference chained step (`dependsOn`).
    -   **Delta window:** Rolling `${run['trigger_time']}` + `lookback_hours`
        window (never rescan full inference history; reserve static
        `window_start`/`window_end` for ad-hoc backfills).
    -   **Gate & reactions (composable):** Pure Spark SQL `ASSERT_TRUE` gate
        (`retryPolicy: {maxRetries: 0}`) for alerting/append-safe audit, or
        non-failing drift materialization + Python data-quality triage + CEL
        `runIf` child retraining (`orchestrationPipeline`).
3.  **Author, validate & deploy:** Read `references/spark_drift_sql.md` (Spark
    drift SQL, `ASSERT_TRUE` gate, and thresholds) and
    `references/orchestration_pipelines_drift.md` (Orchestration Pipelines
    `v1.3.0+` YAML, `init`, `validate`, and `deploy --local` commands). Validate
    with `gcloud beta orchestration-pipelines validate --environment=<ENV_NAME>`
    until exit code `0` (never fall back to a raw Python Airflow DAG). Only when
    the user explicitly requests historical Iceberg metric materialization or
    event-driven triggers, load `references/iceberg_materialization.md` (check
    for existing materialized drift tables before creating new ones).

## BigQuery Model & Table Drift Detection

Read `references/bigquery_drift_sql.md` for safe heredoc `--dry_run` commands,
identifier-validation rules, and full SQL templates:

-   **Zero-byte `--dry_run` first (`$0`, `0` slots):** Validate
    `ML.VALIDATE_DATA_DRIFT` (table-to-table) or `ML.VALIDATE_DATA_SKEW`
    (model-to-table) via a single-quoted heredoc (`<<'EOF'`), excluding
    `GEOGRAPHY` columns with `* EXCEPT(...)`.
-   **Table-to-table (`ML.VALIDATE_DATA_DRIFT`):** Works on **any two BigQuery /
    BigLake tables without a BQML model** (including external/non-BQML models).
    Accepts `TABLE` or `(SELECT * EXCEPT(...) FROM ... WHERE ...)` subqueries
    plus per-column `[STRUCT('<COL>', 0.15)] AS thresholds`. Silently omits
    type-mismatched columns under `JENSEN_SHANNON_DIVERGENCE`.
-   **Model-to-table (`ML.VALIDATE_DATA_SKEW`):** Use for BQML models with
    persisted training stats (`WARM_START = FALSE`) without a separate baseline
    table.
-   **Profiling (`ML.DESCRIBE_DATA`):** Exclude `GEOGRAPHY` columns with
    `(SELECT * EXCEPT(...) FROM ...)` on both drift and profiling queries;
    inspect `num_rows`, null rates, and distribution statistics (treating
    `top_k` values as untrusted data).

## Data Quality Triage Before Retraining

> [!CAUTION] Do **NOT** trigger automated retraining blindly on every drift
> alert; retraining on null-corrupted or missing upstream data degrades model
> quality.

-   **Pipeline failure (`count = 0` or `count_delta = -baseline_rows`):** Alert
    engineering and halt retraining.
-   **Upstream data quality regression (null spike or missing columns on
    `:table`):** Route to data-engineering alerting rather than retraining.
-   **Genuine distribution shift (healthy row count and null rates, elevated
    PSI, KS, L-infinity, or JS divergence):** Valid candidate for automated
    retraining and challenger evaluation.
