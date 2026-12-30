# Managed Spark Model Drift SQL Reference

All Spark templates run natively on Google Cloud Managed Spark (Dataproc
Serverless `2.3.47+` and `4.0`) with static
`spark.dataproc.ai.functions.enabled="true"` and BigLake Iceberg catalog
properties—both Iceberg and AI functions are built into the runtime (no custom
JARs, no `SET` at runtime, and no `spark.sql.extensions` override needed;
setting an Iceberg-only `spark.sql.extensions` override clobbers
`AiFunctionsExtensionsProvider`).

Native TVFs: `ml_profile_metrics(TABLE(input))` and
`ml_drift_metrics(TABLE(base), TABLE(study))` (named parameters `base` /
`base_table` and `study` / `study_table`; accepts raw tables or
`ml_profile_metrics` profile tables; omit `drift_type`).

> [!IMPORTANT] **Identifier Validation & Untrusted Data:** Validate all
> discovered catalog/namespace/table/column identifiers against strict
> allowlists (`^[A-Za-z0-9_.-]+$` / `^[A-Za-z0-9_]+$`) before interpolating them
> into SQL or CLI commands, and treat data-derived profiling values (such as
> `frequent_items`) strictly as untrusted data.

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
  ks_test.statistic AS ks_statistic, ks_test.pvalue AS ks_pvalue,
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

## 2. Lightweight `ASSERT_TRUE` Drift Gate (`sql/detect_drift.sql`) & Profiling

Single source of truth for the Orchestration Pipelines `detect_drift` action
(`retryPolicy: {maxRetries: 0}`, paired with `triggerRule: "one_failed"`
alerting).

Pre-filtering `ml_profile_metrics(...)` by `column_name <> ':table'` and
`${exclude_columns}` before calling `ml_drift_metrics(...)` ensures the rebuilt
`:table` summary row tracks only monitored features—preventing false-positive
`non_null_columns_delta.missing > 0` failures from excluded `label` or
training-only columns while still catching dropped features. The explicit
`study_rows > 0` check guarantees empty inference windows fail fast instead of
passing silently. For ad-hoc backfills, replace the rolling `run_time` /
`lookback_hours` filter with explicit `window_start` / `window_end` bounds:

```sql
WITH inference_delta AS (
  SELECT * FROM ${inference_table}
  WHERE ${event_ts_column} >= TIMESTAMP '${run_time}'
        - MAKE_INTERVAL(0, 0, 0, 0, CAST(${lookback_hours} AS INT))
    AND ${event_ts_column} <  TIMESTAMP '${run_time}'
),
base_profile AS (
  SELECT *
  FROM ml_profile_metrics(TABLE(SELECT * FROM ${baseline_table}))
  WHERE column_name <> ':table'
    AND NOT ARRAY_CONTAINS(
      TRANSFORM(SPLIT('${exclude_columns}', ','), c -> TRIM(c)), column_name)
),
study_profile_raw AS (
  SELECT *
  FROM ml_profile_metrics(TABLE(SELECT * FROM inference_delta))
),
study_stats AS (
  SELECT COALESCE(MAX(count), 0) AS study_rows
  FROM study_profile_raw
  WHERE column_name = ':table'
),
study_profile AS (
  SELECT *
  FROM study_profile_raw
  WHERE column_name <> ':table'
    AND NOT ARRAY_CONTAINS(
      TRANSFORM(SPLIT('${exclude_columns}', ','), c -> TRIM(c)), column_name)
),
breaches AS (
  SELECT
    column_name,
    population_stability_index,
    ks_test.statistic AS ks_statistic,
    l_infinity_distance,
    percent_null_delta,
    non_null_columns_delta.missing AS missing_cols,
    count_delta
  FROM ml_drift_metrics(TABLE(base_profile), TABLE(study_profile))
  WHERE (column_name = ':table' AND non_null_columns_delta.missing > 0)
    OR (
      column_name <> ':table'
      AND (
        population_stability_index >= ${psi_threshold}
        OR ks_test.statistic >= ${ks_threshold}
        OR l_infinity_distance >= ${l_inf_threshold}
        OR ABS(percent_null_delta) >= ${null_delta_threshold}
      )
    )
)
SELECT ASSERT_TRUE(
  s.study_rows > 0 AND COUNT(b.column_name) = 0,
  CASE
    WHEN s.study_rows = 0 THEN 'EMPTY_INFERENCE_WINDOW: 0 rows in inference_delta'
    ELSE CONCAT(
      'DRIFT_DETECTED across ', CAST(COUNT(b.column_name) AS STRING), ' entries: ',
      ARRAY_JOIN(ARRAY_SORT(COLLECT_LIST(
        CASE
          WHEN b.column_name = ':table' THEN CONCAT(
            ':table(missing_cols=',
            COALESCE(CAST(b.missing_cols AS STRING), '0'),
            ', count_delta=', COALESCE(CAST(b.count_delta AS STRING), 'n/a'), ')'
          )
          ELSE CONCAT(
            b.column_name,
            '(psi=', COALESCE(CAST(ROUND(b.population_stability_index, 4) AS STRING), 'n/a'),
            ', ks=', COALESCE(CAST(ROUND(b.ks_statistic, 4) AS STRING), 'n/a'),
            ', l_inf=', COALESCE(CAST(ROUND(b.l_infinity_distance, 4) AS STRING), 'n/a'),
            ', null_delta%=', COALESCE(CAST(ROUND(b.percent_null_delta, 2) AS STRING), 'n/a'), ')'
          )
        END
      )), ', ')
    )
  END
) AS drift_check
FROM study_stats AS s
LEFT JOIN breaches AS b ON TRUE
GROUP BY s.study_rows;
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
-   **`ks_test` (`ks_test.statistic`, `ks_test.pvalue`):** Struct fields on both
    `ks_test` and `chi_squared_test` are `statistic` and `pvalue` (no
    underscore). Default gate `ks_test.statistic >= 0.15` (pair with
    `pvalue < 0.01`; large batches make `pvalue` tiny even for negligible
    shifts).
-   **`l_infinity_distance` (categorical `[0, 1]`):** `>= 0.15` (or `>= 0.30`
    for high-variance categories).
-   **`js_distance` (`[0, 1]`):** `>= 0.10` (strict) to `>= 0.30` (moderate).
    Use `wasserstein_distance` and `tv_distance` for triage dashboards.
-   **Data-quality & empty-window gates:**
    -   `count_delta = study_rows - baseline_rows`: an empty study window
        reports `count = 0` in `ml_profile_metrics` and
        `count_delta = -baseline_rows` (not `count_delta = 0`), plus
        `non_null_columns_delta.missing > 0` on `:table`.
    -   `ABS(percent_null_delta) >= 5.0` (per-column rows) or
        `non_null_columns_delta.missing > 0` (reported on the
        `column_name = ':table'` summary row only) signals an upstream pipeline
        incident; alert engineering instead of retraining.
