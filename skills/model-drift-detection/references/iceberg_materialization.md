# Iceberg Materialization & Event-Driven Drift Triggers

Load this reference **only** when the user explicitly requests historical
Iceberg metric materialization, zero-rescan baseline reuse, or automated
event-driven / sensor triggers beyond a single scheduled or post-inference
chained Orchestration Pipelines step.

> [!IMPORTANT] **Discover Existing Tables First:** Before executing any
> `CREATE TABLE` DDL, check whether the project/domain already maintains shared
> `ml_profiles` or `ml_drift_metrics` Iceberg tables (via
> `@skill:discover-assets` or `SHOW TABLES IN <catalog>.<namespace>`), and reuse
> them instead of creating duplicates.

## 1. Customer-Owned Iceberg v2 Schemas (`ml_profiles` & `ml_drift_metrics`)

Always run `CREATE NAMESPACE IF NOT EXISTS <catalog>.<namespace>` before calling
`spark.catalog.tableExists(...)` or `.writeTo(...)` on fresh BigLake Iceberg
namespaces. Omit `LOCATION` so BigLake manages storage paths automatically. Keep
`extra_metrics` in the envelope metadata **before** `p.*` / `d.*` so additive
TVF columns append cleanly at the tail under `mergeSchema=true`:

```sql
CREATE NAMESPACE IF NOT EXISTS ${catalog}.${namespace};

CREATE TABLE IF NOT EXISTS ${catalog}.${namespace}.ml_profiles (
  -- Envelope and lineage metadata (ignored by ml_drift_metrics)
  profile_id        STRING    NOT NULL,
  model_id          STRING    NOT NULL,
  model_version     STRING    NOT NULL,
  dataset_fqn       STRING    NOT NULL,
  dataset_role      STRING    NOT NULL,  -- TRAINING | INFERENCE | VALIDATION
  window_start      TIMESTAMP,
  window_end        TIMESTAMP,
  profile_time      TIMESTAMP NOT NULL,
  producer_version  STRING    NOT NULL,
  schema_version    INT       NOT NULL,
  extra_metrics     MAP<STRING, STRING>,
  -- ml_profile_metrics output columns (25 columns)
  column_name       STRING    NOT NULL,  -- ':table' for dataset summary row
  data_type         STRING,
  count             BIGINT    NOT NULL,
  num_nulls         BIGINT,
  distinct_count    BIGINT,
  avg               DOUBLE,
  stddev            DOUBLE,
  min               DOUBLE,
  max               DOUBLE,
  num_zeros         BIGINT,
  num_nan           BIGINT,
  quantiles         ARRAY<DOUBLE>,
  median            DOUBLE,
  min_len           DOUBLE,
  max_len           DOUBLE,
  avg_len           DOUBLE,
  min_length        DOUBLE,
  max_length        DOUBLE,
  avg_length        DOUBLE,
  frequent_items    ARRAY<STRUCT<item: STRING, count: BIGINT>>,
  non_null_columns  ARRAY<STRING>,
  percent_null      DOUBLE,
  percent_zeros     DOUBLE,
  percent_distinct  DOUBLE,
  percent_nan       DOUBLE
)
USING iceberg
PARTITIONED BY (model_id, days(profile_time))
TBLPROPERTIES (
  'format-version' = '2',
  'write.spark.accept-any-schema' = 'true',
  'write.merge.mode' = 'merge-on-read',
  'write.parquet.compression-codec' = 'zstd',
  'history.expire.max-snapshot-age-ms' = '7776000000'
);

CREATE TABLE IF NOT EXISTS ${catalog}.${namespace}.ml_drift_metrics (
  -- Envelope and lineage metadata
  drift_id                   STRING    NOT NULL,
  model_id                   STRING    NOT NULL,
  model_version              STRING    NOT NULL,
  base_profile_id            STRING    NOT NULL,
  study_profile_id           STRING    NOT NULL,
  base_dataset_fqn           STRING    NOT NULL,
  study_dataset_fqn          STRING    NOT NULL,
  window_start               TIMESTAMP,
  window_end                 TIMESTAMP,
  drift_time                 TIMESTAMP NOT NULL,
  producer_version           STRING    NOT NULL,
  schema_version             INT       NOT NULL,
  extra_metrics              MAP<STRING, STRING>,
  -- ml_drift_metrics output columns (15 columns)
  column_name                STRING    NOT NULL,
  data_type                  STRING,
  count_delta                BIGINT,
  avg_delta                  DOUBLE,
  percent_null_delta         DOUBLE,
  percent_zeros_delta        DOUBLE,
  percent_distinct_delta     DOUBLE,
  non_null_columns_delta     STRUCT<added: INT, missing: INT>,
  ks_test                    STRUCT<statistic: DOUBLE, p_value: DOUBLE>,
  wasserstein_distance       DOUBLE,
  population_stability_index DOUBLE,
  chi_squared_test           STRUCT<statistic: DOUBLE, p_value: DOUBLE>,
  tv_distance                DOUBLE,
  l_infinity_distance        DOUBLE,
  js_distance                DOUBLE
)
USING iceberg
PARTITIONED BY (model_id, days(drift_time))
TBLPROPERTIES (
  'format-version' = '2',
  'write.spark.accept-any-schema' = 'true',
  'write.merge.mode' = 'merge-on-read',
  'write.parquet.compression-codec' = 'zstd',
  'history.expire.max-snapshot-age-ms' = '7776000000'
);
```

## 2. Smart 3-Step Iceberg Delta Resolver

Persist the processed `snapshot_id` in
`ml_profiles.extra_metrics['end_snapshot_id']` so recurring runs handle
append-only commits, overwrites, and Day-0 cold starts cleanly:

1.  **Snapshot watermark (`extra_metrics['end_snapshot_id']`)**:
    -   If `last_snap == cur_snap`: clean **no-op** exit (0 scans, 0
        duplicates).
    -   If `last_snap` differs and `operation == 'append'`: incremental delta
        via `start-snapshot-id` / `end-snapshot-id`.
2.  **Timestamp / `event_date` window fallback**: If the table receives
    `INSERT OVERWRITE`, `UPDATE`, or `DELETE` commits, slice `VERSION AS OF` by
    `event_ts` / `event_date`.
3.  **Full slice fallback**: On Day-0 cold start (`last_snap is None` and no
    window filter), profile `VERSION AS OF <cur_snap>` and record
    `end_snapshot_id`.

```python
spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {catalog}.{namespace}")

snapshots = spark.sql(
    f"SELECT snapshot_id, operation FROM {inference_table}.snapshots "
    "ORDER BY committed_at DESC LIMIT 1"
).collect()
if not snapshots:
    raise SystemExit(0)
cur_snap = str(snapshots[0]["snapshot_id"])
cur_op = snapshots[0]["operation"]

last_snap = None
profiles_tbl = f"{catalog}.{namespace}.ml_profiles"
if spark.catalog.tableExists(profiles_tbl):
    rows = spark.sql(
        f"SELECT extra_metrics['end_snapshot_id'] AS last_snap "
        f"FROM {profiles_tbl} "
        f"WHERE model_id = '{model_id}' AND dataset_role = 'INFERENCE' "
        "ORDER BY profile_time DESC LIMIT 1"
    ).collect()
    last_snap = rows[0]["last_snap"] if rows else None

if last_snap == cur_snap:
    # Step 1a: Unchanged snapshot - clean no-op
    raise SystemExit(0)

if last_snap and cur_op == "append":
    delta_df = (
        spark.read.format("iceberg")
        .option("start-snapshot-id", last_snap)
        .option("end-snapshot-id", cur_snap)
        .load(inference_table)
    )
elif window_start and window_end:
    delta_df = spark.sql(
        f"SELECT * FROM {inference_table} VERSION AS OF {cur_snap} "
        f"WHERE {event_ts_col} >= TIMESTAMP '{window_start}' "
        f"AND {event_ts_col} < TIMESTAMP '{window_end}'"
    )
else:
    delta_df = spark.sql(
        f"SELECT * FROM {inference_table} VERSION AS OF {cur_snap}"
    )

delta_df.createOrReplaceTempView("inference_delta")
```

## 3. Zero-Rescan Baseline Reuse & Forward-Safe Writes

Always write with `INSERT INTO ... BY NAME` (SQL) or
`.writeTo(...).option("mergeSchema", "true").append()` (PySpark)—never
positional `INSERT INTO`. Profile the `TRAINING` baseline once per
`model_version`, then pass saved `ml_profiles` slices directly into
`ml_drift_metrics(TABLE(base_profile), TABLE(new_inf_profile))` (extra metadata
columns are ignored by name):

```sql
CREATE OR REPLACE TEMP VIEW base_profile AS
SELECT *
FROM ${catalog}.${namespace}.ml_profiles
WHERE model_id = '${model_id}'
  AND model_version = '${model_version}'
  AND dataset_role = 'TRAINING'
  AND profile_id = (
    SELECT profile_id FROM ${catalog}.${namespace}.ml_profiles
    WHERE model_id = '${model_id}' AND model_version = '${model_version}'
      AND dataset_role = 'TRAINING'
    ORDER BY profile_time DESC LIMIT 1
  );

CREATE OR REPLACE TEMP VIEW new_drift AS
SELECT
  sha2(concat_ws('|', '${model_id}', b.profile_id, s.profile_id), 256) AS drift_id,
  '${model_id}' AS model_id, '${model_version}' AS model_version,
  b.profile_id AS base_profile_id, s.profile_id AS study_profile_id,
  b.dataset_fqn AS base_dataset_fqn, s.dataset_fqn AS study_dataset_fqn,
  TIMESTAMP '${window_start}' AS window_start,
  TIMESTAMP '${window_end}' AS window_end,
  current_timestamp() AS drift_time,
  'native-spark-ai' AS producer_version, 1 AS schema_version,
  CAST(map('end_snapshot_id', '${cur_snap}') AS MAP<STRING, STRING>) AS extra_metrics,
  d.*
FROM ml_drift_metrics(TABLE(base_profile), TABLE(new_inf_profile)) AS d
CROSS JOIN (SELECT DISTINCT profile_id, dataset_fqn FROM base_profile) AS b
CROSS JOIN (SELECT DISTINCT profile_id, dataset_fqn FROM new_inf_profile) AS s;

INSERT INTO ${catalog}.${namespace}.ml_drift_metrics BY NAME
SELECT * FROM new_drift;
```

In PySpark, evolve schema automatically on append:

```python
(
    spark.table("new_drift")
    .writeTo(f"{catalog}.{namespace}.ml_drift_metrics")
    .option("mergeSchema", "true")
    .append()
)
```

## 4. Automated Event-Driven & Sensor Trigger Patterns

### 4.1 GCS / Eventarc + Cloud Workflows (Decoupled External Writers)

Trigger a Cloud Run Function -> Cloud Workflows -> Dataproc Serverless batch on
Iceberg metadata commits in GCS:

-   **BigLake Iceberg 16-char base36 UID path layout**: BigLake Iceberg REST
    Catalog inserts a 16-character lowercase base36 UID directory between
    `<table>/` and `/metadata/`:
    `<ns>/<table>/<uid16>/metadata/<seq>-<uuid>.metadata.json`. Event parsers
    **must** support both BigLake `<uid16>`/UUID paths and classic
    `<ns>/<table>/metadata/...` paths.
-   **Exclude output/reference tables**: Explicitly ignore `ml_profiles`,
    `ml_drift_metrics`, `training_data`, and `eval_data` so drift commits never
    self-trigger recursive Eventarc loops.
-   **Debounce with GCS CAS**: Guard launches using a GCS lock object with
    `if_generation_match` and treat HTTP `412 PreconditionFailed` cleanly as
    lock contention / cooldown active.
-   **Cloud Workflows stdlib**: Use `text.match_regex(subnetwork, "^projects/")`
    (`text.starts_with` does not exist in Cloud Workflows).

### 4.2 Iceberg Structured Streaming (`foreachBatch` + `availableNow`)

Use `spark.readStream.format("iceberg")` **strictly for append-only inference
sinks** (`INSERT INTO` / `.writeTo(...).append()`):

-   Overwrite sinks (`createOrReplace` / `INSERT OVERWRITE`) fail `readStream`
    with `IllegalStateException: Cannot process overwrite snapshot` unless
    `streaming-skip-overwrite-snapshots=true` (which skips them with 0 rows).
    Use OP chaining, Eventarc, or a Composer Sensor for overwrite sinks.
-   **Always set `.queryName(...)`** on `writeStream` on Dataproc Serverless to
    prevent `StreamingQueryData$Builder.setName` `NullPointerException`.

```python
stream_df = (
    spark.readStream.format("iceberg")
    .option("streaming-skip-overwrite-snapshots", "true")
    .load(inference_table)
)

query = (
    stream_df.writeStream
    .queryName(f"drift_monitor_{model_id}")
    .option("checkpointLocation", checkpoint_uri)
    .trigger(availableNow=True)
    .foreachBatch(materialize_microbatch_drift)
    .start()
)
query.awaitTermination()
```

### 4.3 Cloud Composer Dataset & BigLake REST Snapshot Sensor

-   **Airflow Dataset-driven**: Producer DAG emits
    `Dataset("iceberg://<catalog>/<ns>/<table>")` via `outlets=[...]` to
    auto-trigger the consumer drift DAG with zero polling.
-   **BigLake Iceberg REST Snapshot Sensor**: Poll BigLake REST metadata in a
    `ShortCircuitOperator` (~0.5s RTT) before launching Spark:
    -   **URL requires `/catalogs/{catalog}`**: `GET
        https://biglake.googleapis.com/iceberg/v1/restcatalog/v1/projects/{project}/catalogs/{catalog}/namespaces/{ns}/tables/{table}`
        (or discover via `GET
        https://biglake.googleapis.com/iceberg/v1/restcatalog/v1/config?warehouse=<gcs_warehouse>`
        -> `overrides.prefix`), with header `X-Goog-User-Project: <project>` and
        ADC Bearer token. Omitting `/catalogs/{catalog}` returns HTTP 404.
    -   **Worker SA IAM**: Grant `roles/biglake.viewer` to the Composer worker
        SA via `gcloud beta biglake iceberg catalogs set-iam-policy`
        (`add-iam-policy-binding` is not available yet).
    -   **Graceful Day-0 HTTP 404**: Catch HTTP 404 and return `False` (clean
        short-circuit) instead of raising—raising marks downstream tasks
        `upstream_failed`, which falsely fires `TriggerRule.ONE_FAILED`
        retraining tasks.
    -   **Materialize & exit 0 before advancing watermark**: Materialize drift
        metrics to Iceberg and exit `0` rather than failing via `ASSERT_TRUE`,
        so `persist_watermark` (`all_success`) advances the watermark and avoids
        infinite re-alerting.
    -   **Retry-safe `batch_id`**: Include `-t{{ ti.try_number }}` (or omit
        `batch_id`) in `DataprocCreateBatchOperator` so retries never collide
        with a prior failed batch.
