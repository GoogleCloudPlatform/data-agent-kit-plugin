# Orchestration Pipelines (`v1.3.0+`) Templates for ML Drift Monitoring

All templates use `modelVersion: "1.0"`, `runner: "airflow"`, and native Managed
Spark AI functions (`spark.dataproc.ai.functions.enabled: "true"`, zero JARs).

**`v1.3.0+` expression prerequisite:** Net-new `parameters:`, `runIf:`, and
`${...}` CEL expressions (`${parameters[...]}`, `${run['id']}`,
`${run['trigger_time']}`, `${outputs[...]}`) require `gcloud >= 596.0.0`
(`gcloud beta orchestration-pipelines info` shows `1.3.X`) and
`orchestration-pipelines >= 1.3.0` in the target Composer environment (if on
`1.2.x`, use `{{ variable }}` substitutions and `triggerRule: "one_failed"`
instead).

> [!IMPORTANT] **Native `pyspark` vs. `airflowTask`:** Native OP `v1.3.0` `sql`
> and `pyspark` actions run cleanly on Dataproc Serverless when tasks share
> state via tables (no downstream `${outputs['...'].value}`). Only use
> `airflowTask` (`DataprocCreateBatchOperator`) on unpatched OP `1.3.0` when a
> downstream action reads `${outputs['...'].value}` from a Serverless `pyspark`
> task; include `-t{{ ti.try_number }}` in `batch_id` (or omit `batch_id`) so
> retries never re-attach to a failed batch.

## 1. Dataproc Serverless Resource Profile

Save as `resources/profiles/serverless-spark-drift.yaml`. Both Iceberg and AI
functions are built into Dataproc Serverless `2.3.47+`, so set
`spark.dataproc.ai.functions.enabled: "true"` and catalog properties (do not add
an Iceberg-only `spark.sql.extensions` override, which clobbers
`AiFunctionsExtensionsProvider`):

```yaml
name: serverless-spark-drift
type: dataproc.session
definition:
  environmentConfig:
    executionConfig:
      serviceAccount: "{{ batch_service_account }}"
      subnetworkUri: "projects/{{ project }}/regions/{{ region }}/subnetworks/{{ subnetwork }}"
  runtimeConfig:
    version: "2.3"
    properties:
      spark.dataproc.ai.functions.enabled: "true"
      spark.sql.catalog.lakehouse: "org.apache.iceberg.spark.SparkCatalog"
      spark.sql.catalog.lakehouse.type: "rest"
      spark.sql.catalog.lakehouse.uri: "https://biglake.googleapis.com/iceberg/v1/restcatalog"
      spark.sql.catalog.lakehouse.warehouse: "{{ lakehouse_warehouse }}"
      spark.sql.catalog.lakehouse.io-impl: "org.apache.iceberg.gcp.gcs.GCSFileIO"
      spark.sql.catalog.lakehouse.rest.auth.type: "org.apache.iceberg.gcp.auth.GoogleAuthManager"
      spark.sql.catalog.lakehouse.header.x-goog-user-project: "{{ project }}"
```

## 2. Rolling Scheduled Drift Pipeline

Save the single-source-of-truth `ASSERT_TRUE` query from
`references/spark_drift_sql.md` (Section 2) as `sql/detect_drift.sql`.

-   **Security — Keep SQL identifiers out of runtime `parameters:`:** Pass
    `baseline_table`, `inference_table`, `event_ts_column`, and
    `exclude_columns` via deploy-time `deployment.yaml` `{{ ... }}`
    substitutions in `sql.params` so runtime trigger overrides cannot inject SQL
    or redirect queries to unrelated tables. Keep only per-run numeric/boolean
    values (`lookback_hours`, thresholds, `auto_retrain`) in `parameters:`.
-   **Non-empty `exclude_columns`:** Dataproc `sql.params` rejects empty string
    values (`""`). Keep `exclude_columns` non-empty (use a non-matching sentinel
    like `"__none__"` when unused, or omit the param and predicate).
-   **Rolling window:** Scheduled runs derive the window dynamically from
    `${run['trigger_time']}` minus `lookback_hours`; reserve explicit
    `window_start`/`window_end` bounds for ad-hoc backfills.
-   **Client tag & schedule placeholders:** Replace `<client>` with the active
    IDE/client tag (`antigravity`, `vscode`, `gemini-cli`, `claude`, `codex`,
    `other`), and set `<START_TIME>` (default: current date) and `<END_TIME>` as
    `"YYYY-MM-DDTHH:MM:SS"` (no trailing `Z`).
-   **Post-inference chaining (Topology B):** To run drift immediately after an
    existing inference action in the same pipeline, add
    `dependsOn: ["<existing_inference_action>"]` to `detect_drift`.

```yaml
modelVersion: "1.0"
pipelineId: "ml_drift_monitoring"
description: "Scheduled Spark SQL model drift monitoring."
runner: "airflow"
owner: "mlops-team"
tags: ["job:datacloud:<client>", "ml-monitoring"]
notifications:
  onPipelineFailure:
    email: ["{{ alert_email }}"]
defaults:
  projectId: "{{ project }}"
  location: "{{ region }}"
  retryPolicy:
    maxRetries: 1
    fixedDelay: { retryDelay: "1m" }
parameters:
  lookback_hours: { type: number, default: 24 }
  psi_threshold: { type: number, default: 0.20 }
  ks_threshold: { type: number, default: 0.15 }
  l_inf_threshold: { type: number, default: 0.15 }
  null_delta_threshold: { type: number, default: 5.0 }
  auto_retrain: { type: boolean, default: false }
triggers:
  - schedule:
      interval: "0 2 * * *"
      startTime: "<START_TIME>"
      endTime: "<END_TIME>"
      catchup: false
      timezone: "UTC"
actions:
  - sql:
      name: "detect_drift"
      retryPolicy: { maxRetries: 0 }
      query: { path: "sql/detect_drift.sql" }
      params:
        baseline_table: "{{ baseline_table }}"
        inference_table: "{{ inference_table }}"
        event_ts_column: "{{ event_ts_column }}"
        exclude_columns: "{{ exclude_columns }}"
        run_time: "${run['trigger_time']}"
        lookback_hours: "${string(parameters['lookback_hours'])}"
        psi_threshold: "${string(parameters['psi_threshold'])}"
        ks_threshold: "${string(parameters['ks_threshold'])}"
        l_inf_threshold: "${string(parameters['l_inf_threshold'])}"
        null_delta_threshold: "${string(parameters['null_delta_threshold'])}"
      engine:
        dataprocServerless:
          location: "{{ region }}"
          resourceProfile: { path: "resources/profiles/serverless-spark-drift.yaml" }
```

**`sql/detect_drift.sql` `params` contract:** Deploy-time `{{ ... }}`
identifiers (`baseline_table`, `inference_table`, `event_ts_column`,
`exclude_columns`) plus runtime CEL strings (`run_time`, `lookback_hours`,
`psi_threshold`, `ks_threshold`, `l_inf_threshold`, `null_delta_threshold`).

## 3. Composable Drift Reactions (Choose Pattern A or Pattern B)

> [!IMPORTANT] **`onPipelineFailure` Leaf-Task Caveat:** In Airflow, a DAG run
> fails only when a **leaf** task fails. If you attach a downstream
> `triggerRule: "one_failed"` task that succeeds after `detect_drift` fails,
> `detect_drift` is no longer a leaf task and top-level
> `notifications.onPipelineFailure.email` will **not** fire automatically—send
> alerts directly from a reaction task (or keep a failing leaf step) when email
> alerts are required.

### Pattern A: Fail-Fast `ASSERT_TRUE` Alerting & Append-Safe Audit (`one_failed`)

Pair with `detect_drift` above (confirm Composer provider packages and
connections exist before using `airflowTask`):

-   **BigQuery audit log (append-safe):** Avoid the native BigQuery `sql` action
    for append-only audit logs—Orchestration Pipelines sets
    `writeDisposition: "WRITE_TRUNCATE"` /
    `createDisposition: "CREATE_IF_NEEDED"` on non-`CREATE` queries even when
    `destinationTable` is omitted, which overwrites prior audit history on
    `SELECT` queries and fails BigQuery job validation on `INSERT INTO` DML.
    Instead use `BigQueryInsertJobOperator` either with a `SELECT` +
    `destinationTable` + `writeDisposition: "WRITE_APPEND"`, or with DML
    `INSERT INTO` omitting `destinationTable`, `writeDisposition`, and
    `createDisposition`.
-   **Webhook notifications:** Serialize JSON payloads in Python with
    `json.dumps` rather than CEL string concatenation so quotes or special
    characters cannot corrupt or inject JSON fields.
-   **Mode 1 simple retraining warning:** `triggerRule: "one_failed"` fires on
    **any** upstream failure (including empty windows, data-quality regressions,
    or transient Spark errors). Keep `auto_retrain` defaulted to `false`, gate
    with `runIf: "${parameters['auto_retrain']}"`, and drop
    data-quality/empty-window predicates (`study_rows = 0`, missing columns,
    `percent_null_delta`) from `detect_drift` if enabling Mode 1—otherwise route
    all automated retraining through **Pattern B** for data-quality triage.

```yaml
  # Append-safe BigQuery audit insert (WRITE_APPEND, never destinationTable WRITE_TRUNCATE)
  - airflowTask:
      name: "record_drift_audit_bq"
      dependsOn: ["detect_drift"]
      triggerRule: "one_failed"
      operatorClass: "airflow.providers.google.cloud.operators.bigquery.BigQueryInsertJobOperator"
      params:
        project_id: "{{ project }}"
        location: "{{ bq_location }}"
        configuration:
          query:
            query: >-
              INSERT INTO `{{ project }}.{{ monitoring_dataset }}.drift_audit_log`
              (run_id, model_id, detected_at)
              VALUES (@run_id, @model_id, CURRENT_TIMESTAMP())
            useLegacySql: false
            parameterMode: "NAMED"
            queryParameters:
              - name: "run_id"
                parameterType: { type: "STRING" }
                parameterValue: { value: "${run['id']}" }
              - name: "model_id"
                parameterType: { type: "STRING" }
                parameterValue: { value: "{{ model_id }}" }

  # Pub/Sub alert
  - airflowTask:
      name: "publish_drift_pubsub"
      dependsOn: ["detect_drift"]
      triggerRule: "one_failed"
      executionTimeout: "5m"
      operatorClass: "airflow.providers.google.cloud.operators.pubsub.PubSubPublishMessageOperator"
      params:
        project_id: "{{ project }}"
        topic: "{{ drift_pubsub_topic }}"
        messages:
          - attributes:
              event_type: "MODEL_DRIFT_DETECTED"
              model_id: "{{ model_id }}"
              pipeline_run_id: "${run['id']}"

  # JSON-safe webhook notification (src/drift_reactions.py uses json.dumps)
  - python:
      name: "notify_drift_webhook"
      dependsOn: ["detect_drift"]
      triggerRule: "one_failed"
      executionTimeout: "PT2M"
      mainFilePath: "src/drift_reactions.py"
      pythonCallable: "send_drift_webhook"
      opKwargs:
        http_conn_id: "{{ webhook_http_conn_id }}"
        endpoint: "{{ webhook_endpoint }}"
        model_id: "{{ model_id }}"
        run_id: "${run['id']}"
      engine: { local: {} }

  # Mode 1: Simple fail-fast retrain (use Pattern B if data-quality triage is required)
  - orchestrationPipeline:
      name: "trigger_retraining"
      dependsOn: ["detect_drift"]
      triggerRule: "one_failed"
      runIf: "${parameters['auto_retrain']}"
      pipelineId: "{{ retraining_pipeline_id }}"
      bundleId: "{{ bundle_id }}"
      waitForCompletion: true
      params:
        model_id: "{{ model_id }}"
        triggered_by_run: "${run['id']}"
```

### Pattern B: Non-Failing Drift Materialization + Data-Quality Triage + CEL `runIf` (Recommended for Automated Retraining)

Replace the failing `ASSERT_TRUE` query in `detect_drift` with a non-failing
Spark `sql` step (`materialize_drift_metrics`) that writes `ml_drift_metrics`
rows (`INSERT INTO ...`) for the current `${run['id']}`. Then run
`evaluate_drift_metrics` on `all_success` (or set `triggerRule: "one_failed"` if
paired with an `ASSERT_TRUE` step that persisted diagnostics before failing) to
distinguish genuine covariate shift from upstream data-quality incidents:

```yaml
  - sql:
      name: "materialize_drift_metrics"
      query: { path: "sql/materialize_drift_metrics.sql" }
      params:
        baseline_table: "{{ baseline_table }}"
        inference_table: "{{ inference_table }}"
        event_ts_column: "{{ event_ts_column }}"
        exclude_columns: "{{ exclude_columns }}"
        metrics_table: "{{ metrics_table }}"
        run_id: "${run['id']}"
        run_time: "${run['trigger_time']}"
        lookback_hours: "${string(parameters['lookback_hours'])}"
      engine:
        dataprocServerless:
          location: "{{ region }}"
          resourceProfile: { path: "resources/profiles/serverless-spark-drift.yaml" }

  - python:
      name: "evaluate_drift_metrics"
      dependsOn: ["materialize_drift_metrics"]
      mainFilePath: "src/drift_reactions.py"
      pythonCallable: "evaluate_drift_metrics"
      opKwargs:
        model_id: "{{ model_id }}"
        metrics_table: "{{ metrics_table }}"
        run_id: "${run['id']}"
        psi_threshold: "${parameters['psi_threshold']}"
        ks_threshold: "${parameters['ks_threshold']}"
        l_inf_threshold: "${parameters['l_inf_threshold']}"
        null_delta_threshold: "${parameters['null_delta_threshold']}"
      engine: { local: {} }

  - orchestrationPipeline:
      name: "trigger_retraining_cel"
      dependsOn: ["evaluate_drift_metrics"]
      runIf: >-
        ${parameters['auto_retrain'] &&
        has(outputs['evaluate_drift_metrics'].value) &&
        bool(outputs['evaluate_drift_metrics'].value['genuine_drift']) &&
        !bool(outputs['evaluate_drift_metrics'].value['data_quality_incident'])}
      pipelineId: "{{ retraining_pipeline_id }}"
      bundleId: "{{ bundle_id }}"
      waitForCompletion: true
      params:
        model_id: "{{ model_id }}"
        triggered_by_run: "${run['id']}"
```

## 4. Initialization, Validation & Deployment Commands

Follow the **Deploy -> Poll -> Trigger -> Verify** flow (`deploy --local`
uploads paused; wait for Cloud Composer to parse the DAG before triggering):

```bash
gcloud beta orchestration-pipelines info
gcloud beta orchestration-pipelines init <PIPELINE_NAME> --environment=<ENV_NAME>
gcloud beta orchestration-pipelines validate --environment=<ENV_NAME>
gcloud beta orchestration-pipelines deploy --environment=<ENV_NAME> --local

# Poll until the deployed DAG appears (wait 30s, then retry up to 2 min)
sleep 30
gcloud beta orchestration-pipelines list --environment=<ENV_NAME> \
  --bundle=<BUNDLE_ID>

# Trigger and verify the run started
gcloud beta orchestration-pipelines trigger --environment=<ENV_NAME> \
  --bundle=<BUNDLE_ID> --pipeline=<PIPELINE_ID>
gcloud beta orchestration-pipelines runs list --environment=<ENV_NAME> \
  --bundle=<BUNDLE_ID> --pipeline=<PIPELINE_ID>
```
