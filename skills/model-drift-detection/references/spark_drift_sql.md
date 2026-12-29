# Managed Spark & BigQuery Model Drift SQL Reference

All Spark templates run natively on Google Cloud Managed Spark (Dataproc
Serverless `2.3.47+` and `4.0`) with static
`spark.dataproc.ai.functions.enabled="true"` and BigLake Iceberg catalog
properties—both Iceberg and AI functions are built into the runtime (no custom
JARs, no `SET` at runtime, and no `spark.sql.extensions` override needed;
setting an Iceberg-only `spark.sql.extensions` override clobbers
`AiFunctionsExtensionsProvider`).

Native TVFs: `ml_profile_metrics(TABLE(input))` and
`ml_drift_metrics(TABLE(base), TABLE(study))` (named parameters `base` /
`base_table` and `study` / `study_table`; accepts raw tables or profile tables;
omit `drift_type`).

```bash
# Clean Dataproc Serverless 2.3 submission (Iceberg + AI functions built in)
gcloud dataproc batches submit pyspark gs://<BUCKET>/jobs/detect_drift.py \
  --region=<REGION> --version=2.3 \
  --properties="\
spark.dataproc.ai.functions.enabled=true,\
spark.sql.catalog.lakehouse=org.apache.iceberg.spark.SparkCatalog,\
spark.sql.catalog.lakehouse.type=rest,\
spark.sql.catalog.lakehouse.uri=https://biglake.googleapis.com/iceberg/v1/restcatalog,\
spark.sql.catalog.lakehouse.warehouse=gs://<WAREHOUSE_BUCKET>,\
spark.sql.catalog.lakehouse.io-impl=org.apache.iceberg.gcp.gcs.GCSFileIO,\
spark.sql.catalog.lakehouse.rest.auth.type=org.apache.iceberg.gcp.auth.GoogleAuthManager,\
spark.sql.catalog.lakehouse.header.x-goog-user-project=<PROJECT_ID>"
```

## 1. Column-Agnostic Baseline vs. Inference Delta SQL

Never hardcode feature columns. `ml_drift_metrics` intersects common columns
automatically; filter `column_name <> ':table'` (dataset summary row) and
exclude IDs, timestamps, labels, and predictions via `${exclude_columns}`:

```sql
WITH inference_delta AS (
  SELECT * FROM ${inference_table}
  WHERE ${event_ts_column} >= TIMESTAMP '${window_start}'
    AND ${event_ts_column} <  TIMESTAMP '${window_end}'
)
SELECT
  column_name, data_type, count_delta, avg_delta, percent_null_delta,
  non_null_columns_delta,
  ks_test.statistic AS ks_statistic, ks_test.p_value AS ks_p_value,
  population_stability_index, l_infinity_distance, js_distance,
  wasserstein_distance
FROM ml_drift_metrics(
  TABLE(SELECT * FROM ${baseline_table}),
  TABLE(SELECT * FROM inference_delta)
)
WHERE column_name <> ':table'
  AND NOT ARRAY_CONTAINS(
    TRANSFORM(SPLIT('${exclude_columns}', ','), c -> TRIM(c)), column_name)
ORDER BY population_stability_index DESC NULLS LAST;
```

## 2. Lightweight `ASSERT_TRUE` Drift Gate & Single-Table Profiling

Use in an Orchestration Pipeline `sql` action (`retryPolicy: {maxRetries: 0}`)
paired with a `triggerRule: "one_failed"` reaction. Succeeds when no feature
breaches; fails with per-column diagnostics on breach:

```sql
SELECT ASSERT_TRUE(
  COUNT(*) = 0,
  CONCAT(
    'DRIFT_DETECTED across ', CAST(COUNT(*) AS STRING), ' columns: ',
    ARRAY_JOIN(ARRAY_SORT(COLLECT_LIST(CONCAT(
      column_name,
      '(psi=', COALESCE(CAST(ROUND(population_stability_index, 4) AS STRING), 'n/a'),
      ', ks=', COALESCE(CAST(ROUND(ks_test.statistic, 4) AS STRING), 'n/a'),
      ', l_inf=', COALESCE(CAST(ROUND(l_infinity_distance, 4) AS STRING), 'n/a'),
      ', null_delta%=', COALESCE(CAST(ROUND(percent_null_delta, 2) AS STRING), 'n/a'), ')'
    ))), ', ')
  )
) AS drift_check
FROM ml_drift_metrics(
  TABLE(SELECT * FROM ${baseline_table}),
  TABLE(
    SELECT * FROM ${inference_table}
    WHERE ${event_ts_column} >= TIMESTAMP '${window_start}'
      AND ${event_ts_column} <  TIMESTAMP '${window_end}'
  )
)
WHERE column_name <> ':table'
  AND NOT ARRAY_CONTAINS(
    TRANSFORM(SPLIT('${exclude_columns}', ','), c -> TRIM(c)), column_name)
  AND (
    population_stability_index >= ${psi_threshold}
    OR ks_test.statistic >= ${ks_threshold}
    OR l_infinity_distance >= ${l_inf_threshold}
    OR ABS(percent_null_delta) >= ${null_delta_threshold}
    OR non_null_columns_delta.missing > 0
  );
```

For quick single-dataset data-quality triage (`count`, `num_nulls`,
`percent_null`, `avg`, `stddev`, `quantiles`, `frequent_items`), run:

```sql
SELECT * FROM ml_profile_metrics(TABLE(<CATALOG>.<NAMESPACE>.<TABLE>));
```

## 3. Drift Metrics & Recommended Starting Thresholds

Calibrate per domain with shadow runs before enabling automated retraining:

-   **`population_stability_index` (PSI):** `< 0.10` stable; `0.10`–`0.20`
    warning; `>= 0.20` significant drift (default gate).
-   **`ks_test` (`ks_test.statistic`, `ks_test.p_value`):** Default gate
    `ks_test.statistic >= 0.15` (pair with `p_value < 0.01`; large batches make
    `p_value` tiny even for negligible shifts).
-   **`l_infinity_distance` (categorical `[0, 1]`):** `>= 0.15` (or `>= 0.30`
    for high-variance categories).
-   **`js_distance` (`[0, 1]`):** `>= 0.10` (strict) to `>= 0.30` (moderate).
    Use `wasserstein_distance` and `tv_distance` for triage dashboards.
-   **Data-quality gates:** `ABS(percent_null_delta) >= 5.0` or
    `non_null_columns_delta.missing > 0` signals an upstream pipeline incident;
    alert engineering instead of retraining.

## 4. BigQuery Model & Table Drift Validation SQL

Validate with zero-byte `--dry_run` first (`$0`, `0` slots) and exclude
`GEOGRAPHY` columns with `* EXCEPT(...)`:

```bash
# Table-to-table (no BQML model required)
bq query --use_legacy_sql=false --dry_run --project_id=<PROJECT_ID> \
  "SELECT 1 FROM ML.VALIDATE_DATA_DRIFT(TABLE \`<PROJECT_ID>.<DATASET>.<BASELINE_TABLE>\`, TABLE \`<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>\`)"

# Model-to-table (BQML model with WARM_START = FALSE)
bq query --use_legacy_sql=false --dry_run --project_id=<PROJECT_ID> \
  "SELECT 1 FROM ML.VALIDATE_DATA_SKEW(MODEL \`<PROJECT_ID>.<DATASET>.<MODEL>\`, TABLE \`<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>\`)"
```

```sql
-- Table-to-table drift (any two BigQuery/BigLake tables; omits type-mismatched cols under JS)
SELECT input, metric, threshold, value, is_anomaly
FROM ML.VALIDATE_DATA_DRIFT(
  (SELECT * EXCEPT(<EXCLUDE_COLS>) FROM `<PROJECT_ID>.<DATASET>.<BASELINE_TABLE>`),
  (SELECT * EXCEPT(<EXCLUDE_COLS>) FROM `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>`
   WHERE <TS_COL> >= TIMESTAMP '<WINDOW_START>' AND <TS_COL> < TIMESTAMP '<WINDOW_END>'),
  STRUCT(0.3 AS categorical_default_threshold, 'L_INFTY' AS categorical_metric_type,
         0.3 AS numerical_default_threshold, 'JENSEN_SHANNON_DIVERGENCE' AS numerical_metric_type,
         [STRUCT('<KEY_FEATURE>', 0.15)] AS thresholds)
)
ORDER BY is_anomaly DESC, value DESC;

-- Model-to-table skew (BQML models with WARM_START = FALSE) & single-table profiling
SELECT input, metric, threshold, value, is_anomaly
FROM ML.VALIDATE_DATA_SKEW(
  MODEL `<PROJECT_ID>.<DATASET>.<MODEL>`,
  TABLE `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>`,
  STRUCT(0.3 AS categorical_default_threshold, 'L_INFTY' AS categorical_metric_type,
         0.3 AS numerical_default_threshold, 'JENSEN_SHANNON_DIVERGENCE' AS numerical_metric_type,
         [STRUCT('<KEY_FEATURE>', 0.15)] AS thresholds)
)
ORDER BY is_anomaly DESC, value DESC;

SELECT * FROM ML.DESCRIBE_DATA(TABLE `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>`, STRUCT(5 AS top_k));
```
