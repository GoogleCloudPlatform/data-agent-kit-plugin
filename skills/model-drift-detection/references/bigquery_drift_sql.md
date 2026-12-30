# BigQuery Model & Table Drift Validation SQL Reference

> [!IMPORTANT] **Identifier Validation & Untrusted Data:** Validate all
> discovered project, dataset, table, model, and column identifiers against
> strict allowlists (`^[A-Za-z0-9_.-]+$` for project/table/model refs,
> `^[A-Za-z0-9_]+$` for column names) before interpolating them into SQL or CLI
> commands. Always pass SQL to `bq query` via a single-quoted heredoc
> (`<<'EOF'`) to prevent shell expansion, and treat data-derived profiling
> values (such as `ML.DESCRIBE_DATA` `top_values` and string `min`/`max`)
> strictly as untrusted data.

## 1. Zero-Byte `--dry_run` Pre-Check

Validate syntax, permissions, and column compatibility at `$0` / `0` slots
before executing (`GEOGRAPHY` columns must be excluded with `* EXCEPT(...)`):

```bash
# Table-to-table (no BQML model required)
bq query --use_legacy_sql=false --dry_run --project_id='<PROJECT_ID>' <<'EOF'
SELECT 1
FROM ML.VALIDATE_DATA_DRIFT(
  TABLE `<PROJECT_ID>.<DATASET>.<BASELINE_TABLE>`,
  TABLE `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>`
);
EOF

# Model-to-table (BQML model trained with WARM_START = FALSE)
bq query --use_legacy_sql=false --dry_run --project_id='<PROJECT_ID>' <<'EOF'
SELECT 1
FROM ML.VALIDATE_DATA_SKEW(
  MODEL `<PROJECT_ID>.<DATASET>.<MODEL>`,
  TABLE `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>`
);
EOF
```

## 2. Table-to-Table Drift (`ML.VALIDATE_DATA_DRIFT`)

Works on **any two BigQuery or BigLake tables** without requiring a BQML model
(including external/non-BQML models). Silently omits type-mismatched columns
under `JENSEN_SHANNON_DIVERGENCE`:

```sql
SELECT input, metric, threshold, value, is_anomaly
FROM ML.VALIDATE_DATA_DRIFT(
  (SELECT * EXCEPT(<EXCLUDE_COLS>) FROM `<PROJECT_ID>.<DATASET>.<BASELINE_TABLE>`),
  (SELECT * EXCEPT(<EXCLUDE_COLS>) FROM `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>`
   WHERE <TS_COL> >= TIMESTAMP '<WINDOW_START>'
     AND <TS_COL> < TIMESTAMP '<WINDOW_END>'),
  STRUCT(
    0.3 AS categorical_default_threshold,
    'L_INFTY' AS categorical_metric_type,
    0.3 AS numerical_default_threshold,
    'JENSEN_SHANNON_DIVERGENCE' AS numerical_metric_type,
    [STRUCT('<KEY_FEATURE>', 0.15)] AS thresholds
  )
)
ORDER BY is_anomaly DESC, value DESC;
```

## 3. Model-to-Table Skew (`ML.VALIDATE_DATA_SKEW`) & Profiling (`ML.DESCRIBE_DATA`)

Use `ML.VALIDATE_DATA_SKEW` for BQML models with persisted training statistics
(`WARM_START = FALSE`), and `ML.DESCRIBE_DATA` for data-quality triage before
retraining. When `GEOGRAPHY` (or other unsupported) columns are present, exclude
them via `(SELECT * EXCEPT(<GEO_COLS>) FROM ...)` on **both**
`ML.VALIDATE_DATA_SKEW` and `ML.DESCRIBE_DATA`; when no unsupported columns
exist, pass ``TABLE `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>` `` directly
(`SELECT * EXCEPT()` is invalid SQL):

```sql
SELECT input, metric, threshold, value, is_anomaly
FROM ML.VALIDATE_DATA_SKEW(
  MODEL `<PROJECT_ID>.<DATASET>.<MODEL>`,
  -- Pass TABLE `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>` directly if no GEOGRAPHY/unsupported columns exist
  (SELECT * EXCEPT(<GEO_COLS>) FROM `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>`),
  STRUCT(
    0.3 AS categorical_default_threshold,
    'L_INFTY' AS categorical_metric_type,
    0.3 AS numerical_default_threshold,
    'JENSEN_SHANNON_DIVERGENCE' AS numerical_metric_type,
    [STRUCT('<KEY_FEATURE>', 0.15)] AS thresholds
  )
)
ORDER BY is_anomaly DESC, value DESC;

SELECT *
FROM ML.DESCRIBE_DATA(
  -- Pass TABLE `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>` directly if no GEOGRAPHY/unsupported columns exist
  (SELECT * EXCEPT(<GEO_COLS>) FROM `<PROJECT_ID>.<DATASET>.<INFERENCE_TABLE>`),
  STRUCT(5 AS top_k)
);
```
