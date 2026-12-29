# Orchestration Pipelines (`v1.3.0+`) Templates for ML Drift Monitoring

All templates use `modelVersion: "1.0"`, `runner: "airflow"`, and native Managed
Spark AI functions (`spark.dataproc.ai.functions.enabled: "true"`, zero JARs).

**`v1.3.0+` expression prerequisite:** Net-new `parameters:`, `runIf:`, and
`${...}` CEL expressions (`${parameters[...]}`, `${run['id']}`,
`${outputs[...]}`) require `gcloud >= 596.0.0`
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

## 2. Drift Monitoring Pipeline & `sql/detect_drift.sql`

Standalone scheduled pipeline (for **post-inference chaining / Topology B**, add
`dependsOn: ["<existing_inference_action>"]` to `detect_drift`):

```yaml
modelVersion: "1.0"
pipelineId: "ml_drift_monitoring"
description: "Scheduled Spark SQL model drift monitoring with email alerts."
runner: "airflow"
owner: "mlops-team"
tags: ["job:datacloud:antigravity", "ml-monitoring"]
notifications:
  onPipelineFailure:
    email: ["mlops-alerts@example.com"]
defaults:
  projectId: "{{ project }}"
  location: "{{ region }}"
  retryPolicy:
    maxRetries: 1
    fixedDelay: { retryDelay: "1m" }
parameters:
  model_id: { type: string, default: "{{ model_id }}" }
  baseline_table: { type: string, default: "{{ lakehouse_catalog }}.{{ lakehouse_namespace }}.training_data" }
  inference_table: { type: string, default: "{{ lakehouse_catalog }}.{{ lakehouse_namespace }}.inference_predictions" }
  event_ts_column: { type: string, default: "event_ts" }
  window_start: { type: string, default: "2026-01-01T00:00:00" }
  window_end: { type: string, default: "2026-01-02T00:00:00" }
  exclude_columns: { type: string, default: "record_id,event_ts,label,prediction" }
  psi_threshold: { type: number, default: 0.20 }
  ks_threshold: { type: number, default: 0.15 }
  l_inf_threshold: { type: number, default: 0.15 }
  null_delta_threshold: { type: number, default: 5.0 }
  auto_retrain: { type: boolean, default: true }
triggers:
  - schedule:
      interval: "0 2 * * *"
      startTime: "2026-01-01T00:00:00"
      catchup: false
      timezone: "UTC"
actions:
  - sql:
      name: "detect_drift"
      retryPolicy: { maxRetries: 0 }
      query: { path: "sql/detect_drift.sql" }
      params:
        baseline_table: "${parameters['baseline_table']}"
        inference_table: "${parameters['inference_table']}"
        event_ts_column: "${parameters['event_ts_column']}"
        window_start: "${parameters['window_start']}"
        window_end: "${parameters['window_end']}"
        exclude_columns: "${parameters['exclude_columns']}"
        psi_threshold: "${string(parameters['psi_threshold'])}"
        ks_threshold: "${string(parameters['ks_threshold'])}"
        l_inf_threshold: "${string(parameters['l_inf_threshold'])}"
        null_delta_threshold: "${string(parameters['null_delta_threshold'])}"
      engine:
        dataprocServerless:
          location: "{{ region }}"
          resourceProfile: { path: "resources/profiles/serverless-spark-drift.yaml" }
```

Save the column-agnostic `ASSERT_TRUE` drift gate referenced above as
`sql/detect_drift.sql`:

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

## 3. Composable Drift Reactions

Append any combination of these actions to `actions:` (confirm Composer
providers and connections exist for `airflowTask` operators):

```yaml
  # Audit insert (BigQuery; sql.query.inline is not CEL-parameterizable)
  - sql:
      name: "record_drift_audit_bq"
      dependsOn: ["detect_drift"]
      triggerRule: "one_failed"
      query: { path: "sql/record_drift_audit_bq.sql" }
      params:
        run_id: "${run['id']}"
        model_id: "${parameters['model_id']}"
      engine:
        bigquery:
          location: "{{ bq_location }}"
          destinationTable: "{{ project }}.{{ monitoring_dataset }}.drift_audit_log"

  # Pub/Sub alert (or use a python action for custom JSON payloads)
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
              model_id: "${parameters['model_id']}"
              pipeline_run_id: "${run['id']}"

  # Webhook notification (top-level notifications.onPipelineFailure handles email)
  - airflowTask:
      name: "notify_drift_webhook"
      dependsOn: ["detect_drift"]
      triggerRule: "one_failed"
      executionTimeout: "2m"
      operatorClass: "airflow.providers.http.operators.http.HttpOperator"
      params:
        http_conn_id: "{{ webhook_http_conn_id }}"
        endpoint: "{{ webhook_endpoint }}"
        method: "POST"
        headers: { Content-Type: "application/json" }
        data: >-
          ${'{"event":"MODEL_DRIFT_DETECTED","model_id":"' + parameters['model_id'] + '","run_id":"' + run['id'] + '"}'}
        log_response: true

  # Mode 1: Retrain on ASSERT_TRUE failure (triggerRule: "one_failed")
  - orchestrationPipeline:
      name: "trigger_retraining"
      dependsOn: ["detect_drift"]
      triggerRule: "one_failed"
      pipelineId: "{{ retraining_pipeline_id }}"
      bundleId: "{{ bundle_id }}"
      waitForCompletion: true
      params:
        model_id: "${parameters['model_id']}"
        auto_retrain: "${parameters['auto_retrain']}"

  # Mode 2: Retrain via CEL runIf after a python data-quality triage step
  - python:
      name: "evaluate_drift_metrics"
      dependsOn: ["detect_drift"]
      mainFilePath: "src/drift_reactions.py"
      pythonCallable: "evaluate_drift_metrics"
      opKwargs:
        model_id: "${parameters['model_id']}"
        psi_threshold: "${parameters['psi_threshold']}"
      engine: { local: {} }

  - orchestrationPipeline:
      name: "trigger_retraining_cel"
      dependsOn: ["evaluate_drift_metrics"]
      runIf: >-
        ${parameters['auto_retrain'] &&
        bool(outputs['evaluate_drift_metrics'].value['genuine_drift']) &&
        !bool(outputs['evaluate_drift_metrics'].value['data_quality_incident'])}
      pipelineId: "{{ retraining_pipeline_id }}"
      bundleId: "{{ bundle_id }}"
      waitForCompletion: true
      params:
        model_id: "${parameters['model_id']}"
        triggered_by_run: "${run['id']}"
```

## 4. Validation & Deployment Commands

```bash
gcloud beta orchestration-pipelines info
gcloud beta orchestration-pipelines validate --environment=<ENV_NAME>
gcloud beta orchestration-pipelines deploy --environment=<ENV_NAME> --local
gcloud beta orchestration-pipelines trigger --environment=<ENV_NAME> \
  --bundle=<BUNDLE_ID> --pipeline=<PIPELINE_ID>
```
