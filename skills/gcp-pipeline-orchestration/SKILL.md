---
name: gcp-pipeline-orchestration
description: This skill helps the agent generate or update orchestration pipeline
  definitions for Google Cloud Composer to initialize orchestration pipeline or update
  the orchestration definition for orchestration of various data pipelines, like dbt
  pipelines, notebooks, Spark jobs, Dataform, Python scripts, Vertex AI custom jobs,
  Machine Learning training, Apache Airflow operators, or inline BigQuery SQL queries.
  This skill also helps deploy and trigger orchestration pipelines.
license: Apache-2.0
metadata:
  version: v11
  publisher: google
---

## Mandatory Reference Routing

If relevant, read the associated reference file(s) before taking actions. **DO
NOT GUESS filenames**—use only the exact paths below.

-   **orchestration-pipelines schema**
    -   Required reference: `references/orchestration-pipelines-schema.md`
    -   Capabilities & intent keywords: orchestrate, generate, create, update
-   **Vertex AI batch prediction export & SQL**
    -   Required reference: `references/vertex-ai-batch-prediction.md`
    -   Capabilities & intent keywords: `batchInference`, TF/Keras serving
        signature, scalar prediction output

## How to Use This Skill

Orchestration pipelines maintain two files together at the workspace root:

1.  **Orchestration File** (e.g., `orchestration-pipeline.yaml`,
    `test-pipeline.yaml`): Defines the pipeline logic, tasks, and schedule.
    **IMPORTANT:** If `deployment.yaml` exists and references an orchestration
    file, **update that existing file** instead of creating a new one.
2.  **`deployment.yaml`**: Environment-specific configs (e.g., `dev`, `prod`);
    must be named `deployment.yaml` and live only at the repository root.

### Step 1: Assess Status and Initialize if Necessary

Check the repository root for `deployment.yaml`. If it is missing, you **MUST**
initialize via CLI (do **not** create files manually):

1.  Ask for the pipeline name (default: `"orchestration_pipeline"`) and
    environment name (default: `dev`).
2.  Run:

```bash
gcloud beta orchestration-pipelines init <ORCHESTRATION_PIPELINE_NAME> \
  --environment=<ENV_NAME>
```

### Step 2: Review Pipeline and Deployment YAML Syntax

> [!IMPORTANT]
>
> Internal pipeline models use `snake_case` protobuf fields, but **YAML expects
> `camelCase`** for almost all fields (e.g., `pipeline_id` -> `pipelineId`). See
> `references/orchestration-pipelines-schema.md` for the full schema.

**Required Top-Level `tags`:** Always include `tags` based on the IDE/client:

-   Antigravity: `["job:datacloud:antigravity"]`
-   VS Code: `["job:datacloud:vscode"]`
-   Gemini CLI: `["job:datacloud:gemini-cli"]`
-   Claude Code: `["job:datacloud:claude"]`
-   Codex: `["job:datacloud:codex"]`
-   Other: `["job:datacloud:other"]`

**`deployment.yaml` Structure (format MUST match; adapt values to the user's
project, region, and environment):**

```yaml
environments:
  <environment_name>: # e.g., dev, prod
    project: <PROJECT_ID>
    region: <REGION>
    composer_environment: <COMPOSER_ENVIRONMENT_NAME> # Required; real name, not a placeholder
    gcs_bucket: "" # Optional
    artifact_storage:
      bucket: <ARTIFACT_BUCKET_NAME>
      path_prefix: "<prefix>-" # e.g., namespace or username prefix
    pipelines:
      - source: '<orchestration-pipeline.yaml>' # one or more pipeline YAMLs
    variables: {} # Optional key-value pairs (string, number, or boolean)
```

> [!TIP]
>
> If the user omits script/dbt paths or GCP details (Project ID, Region), use
> `find_by_name` and `gcloud` (e.g., `gcloud config get-value project`) to
> discover them.

### Step 3: Generate the Pipeline Files

-   **Existing files:** If an orchestration YAML and `deployment.yaml` already
    exist, ask whether to update them or create new ones; do not overwrite
    without confirmation.
-   **Discover Dataproc clusters first:** Run before writing the orchestration
    YAML to avoid placeholders (omit `--format=yaml` for clear tabular output):

    ```bash
    gcloud dataproc clusters list --project <PROJECT_ID> --region <REGION>
    ```

-   **Schedules & History Server:** Every schedule **must** include `endTime`
    and use the current date as `startTime` if unspecified. **Time Format:** Do
    NOT include a `Z` suffix—use `"YYYY-MM-DDTHH:MM:SS"` (e.g.,
    `"2025-10-01T00:00:00"`). A Composer environment is **not** a Dataproc
    cluster: omit `sparkHistoryServerConfig` when no dedicated Spark History
    Server exists.

-   **Python Actions (`python`):** Inspect the script first; if it is a Spark
    job, use `pyspark` instead. The `environment` field is **optional**: omit it
    to run as `PythonOperator` using pre-installed Composer packages, and only
    set `environment.requirements` (`path: requirements.txt` or
    `inline: { list: [...] }`, compiling to `PythonVirtualenvOperator`) when
    isolated third-party packages are needed.

-   **SQL Actions (`sql`):**

    -   **BigQuery Dataset Location:** Always inspect referenced BigQuery
        datasets via `bq show --format=prettyjson <PROJECT_ID>:<DATASET_ID>`,
        extract `location` (e.g., `US`, `EU`, `us-central1`), and set
        `actions[].sql.engine.bigquery.location: <LOCATION>` (or
        `actions[].dataIngestion.bigqueryDts.location: <LOCATION>`). Do NOT omit
        it or assume `defaults.location` matches.
    -   **Query Syntax:** For BigQuery (`engine.bigquery`), set
        `destinationTable: project.dataset.table_name` with a standard `SELECT`
        query only (no `CREATE TABLE` / `INSERT INTO`). For Dataproc
        (`engine.dataprocServerless` / `engine.dataprocOnGce`),
        `destinationTable` is unsupported—embed `CREATE TABLE ... AS SELECT ...`
        or `INSERT OVERWRITE` directly in the SQL.

-   **AI / Vertex AI Actions (`ai`):** `agentPlatform` supports `modelUpload`,
    `batchInference`, and `createAndRunCustomJob` (Spark training uses
    `pyspark`).

    -   `createAndRunCustomJob`: follow `run_vertex_custom_job` and Reminder 7
        in `references/orchestration-pipelines-schema.md`; **REQUIRES** a
        Composer environment with Airflow 2.11+ or 3.x.
    -   `batchInference`: export TensorFlow/Keras models with an explicit
        serving signature accepting `"instances"` and returning
        `{"prediction": ...}`, and read scalar BigQuery outputs directly with
        `SAFE_CAST(prediction AS FLOAT64)` (never `prediction[OFFSET(0)]`). See
        `references/vertex-ai-batch-prediction.md` for full templates.

-   **Notifications (`notifications`):** Optional top-level email lists under
    `notifications.onPipelineSuccess.email` and
    `notifications.onPipelineFailure.email`.

-   **Typed Parameters, CEL `runIf`, and Task `outputs` (`v1.3.0+`):** Supports
    top-level `parameters`, `${parameters['<key>']}` / `${run['id']}` /
    `${outputs['<task>'].value['<key>']}`, `runIf`, and child
    `orchestrationPipeline.params`. See Reminder 11 in
    `references/orchestration-pipelines-schema.md`.

-   **ML Model Drift Monitoring:** For Spark ML (`sql` on `dataprocServerless`
    with `spark.dataproc.ai.functions.enabled: "true"`, zero custom JARs) or
    BigQuery drift monitoring and retraining reactions, use
    `@skill:model-drift-detection`
    (`references/orchestration_pipelines_drift.md`).

-   **Retry Policies (`retryPolicy`):** Optional under `defaults.retryPolicy`
    and/or `<action>.retryPolicy` (`maxRetries` required, strategy optional).
    **MUST NOT** use deprecated `defaults.executionConfig`. See Reminder 9 in
    `references/orchestration-pipelines-schema.md`.

-   **Airflow Task Actions (`airflowTask`):** Prefer built-in actions (`sql`,
    `python`, `pyspark`, `notebook`, `pipeline`, `dataIngestion`, `ai`). Use
    `- airflowTask:` only when no native action fits: set `operatorClass` to the
    FQCN (e.g., `"airflow.providers.http.operators.http.HttpOperator"`) and pass
    `snake_case` keyword args under `params` (e.g., `http_conn_id`,
    `log_response`). Confirm connection IDs and installed provider packages with
    the user (do NOT invent them; `validate` cannot verify either). See
    `air_simple_http` and Reminder 10 in
    `references/orchestration-pipelines-schema.md`.

-   **Discover Composer & Update `deployment.yaml`:** List environments and
    inspect image versions / PyPI packages before editing `deployment.yaml`:

    ```bash
    gcloud composer environments list --project <PROJECT_ID> --locations <REGION>
    gcloud composer environments describe <ENVIRONMENT_NAME> --location <REGION> \
      --format="json(config.softwareConfig.imageVersion, config.softwareConfig.pypiPackages)"
    ```

    Choose an environment whose `imageVersion` is one of
    `composer-3-airflow-3.1.7-build.x`, `composer-3-airflow-2.11.1-build.x`,
    `composer-3-airflow-2.10.5-build.x`, `composer-3-airflow-2.9.3-build.x`,
    `composer-2.16.11-airflow-2.11.1`, `composer-2.16.11-airflow-2.10.5`, or
    `composer-2.16.11-airflow-2.9.3`, or that lists `orchestration-pipelines` in
    `pypiPackages`. Pipelines using v1.2.0 features (`createAndRunCustomJob`,
    `onPipelineSuccess`, `retryPolicy`, `airflowTask`) **MUST** target
    `orchestration-pipelines >= 1.2.0` (and `>= 1.3.0` for `parameters`,
    `runIf`, `outputs`, and `orchestrationPipeline.params`), otherwise DAG
    parsing fails at runtime (e.g., `no field named "retryPolicy"`).

    **`composer_environment` is required for orchestration pipelines:** Every
    orchestration environment entry in `deployment.yaml` (any entry defining
    `pipelines:`) **MUST** set a real, non-empty `composer_environment`. If no
    compatible Cloud Composer environment is found, **stop** and ask the user to
    provide or create one—do **not** omit `composer_environment` or leave it
    empty, `null`, or a placeholder like `YOUR_COMPOSER`. *(Only
    `resources:`-only provisioning entries without `pipelines:` may omit
    `composer_environment` for `validate` and `deploy --local`.)*

-   **Artifact Storage & Placeholders:** Always **ask the user** for the
    `artifact_storage` bucket name (replacing `YOUR_BUCKET` and all `"<YOUR_*>"`
    placeholders from `init`) and remove associated `# TODO:` comments.

-   **Renaming Pipelines:** Rename the orchestration YAML file (e.g.,
    `dbt_clean_pipeline.yaml` -> `new_name.yaml`) and update `source` in
    `deployment.yaml` to match.

### Step 4: Validate the Content (REQUIRED)

Read `deployment.yaml` and run validation for **each** defined environment:

```bash
gcloud beta orchestration-pipelines validate --environment=<ENV_NAME>
```

### Step 5: Handle Validation Errors

1.  Read errors carefully and fix the orchestration or deployment YAML.
2.  If the error is `has no field named "<field>"` for a field in
    `references/orchestration-pipelines-schema.md`, check CLI `model_version`
    via `gcloud beta orchestration-pipelines info` (`createAndRunCustomJob`,
    `onPipelineSuccess` [v1.2.0+; `onPipelineFailure` is v1.0+], `retryPolicy`,
    and `airflowTask` require `model_version` `1.2.X`+; `parameters`, `runIf`,
    `outputs`, and `orchestrationPipeline.params` require `1.3.X`+; do NOT
    change YAML `modelVersion: "1.0"`). Ask the user to run
    `gcloud components update` and re-validate—do NOT rewrite the action into a
    different type.
3.  Re-run `validate` until exit code `0`. Do **not** fall back to writing a
    Python Airflow DAG if validation fails.

### Step 6: Deploy the Orchestration Pipeline (Optional)

1.  Ask which environment to deploy to (list options from `deployment.yaml`,
    defaulting to `dev` if present) and read `pipelineId` from the orchestration
    YAML.
2.  Deploy with `--local` (uploads DAG paused without running it; `--local`
    defaults to `--paused=true`—use Step 7 to trigger):

    ```bash
    gcloud beta orchestration-pipelines deploy --environment=<ENV_NAME> --local
    ```

3.  Extract the **bundle ID** (version) from output such as
    `Pipeline deployment successful for version local-b32d15e307b5` (here:
    `local-b32d15e307b5`).

### Step 7: Trigger the Orchestration Pipeline Run (Optional)

Follow the **Deploy -> Poll -> Trigger** flow (for trigger-only on an
already-deployed pipeline, skip Step 6 and find `<BUNDLE_ID>` via
`gcloud beta orchestration-pipelines list --environment=<ENV_NAME>`):

1.  Ask for environment (default `dev` if in `deployment.yaml`) and deploy first
    (Step 6) to extract `<BUNDLE_ID>` and `<PIPELINE_ID>`.
2.  **Poll for DAG readiness** (wait 30s, then poll every 15s up to 2 min until
    listed; if missing after 2 min, report failure and advise checking YAML
    validity):

    ```bash
    sleep 30
    gcloud beta orchestration-pipelines list --environment=<ENV_NAME> --bundle=<BUNDLE_ID>
    ```

3.  **Trigger and verify the run started:**

    ```bash
    gcloud beta orchestration-pipelines trigger --environment=<ENV_NAME> \
      --bundle=<BUNDLE_ID> --pipeline=<PIPELINE_ID>
    gcloud beta orchestration-pipelines runs list --environment=<ENV_NAME> \
      --bundle=<BUNDLE_ID> --pipeline=<PIPELINE_ID>
    ```

> [!IMPORTANT]
>
> **Fallback:** If `gcloud trigger` fails, inspect `--help` and use the bundled
> script (reading `project`, `region`, and `composer_environment` from
> `deployment.yaml`):
>
> ```bash
> python scripts/trigger/airflow_trigger.py \
>   --project <PROJECT_ID> --location <REGION> \
>   --environment <COMPOSER_ENV> --dag_id <PIPELINE_ID>
> ```
>
> All identifier arguments (`project`, `location`, `environment`, `dag_id`) must
> match `^[A-Za-z0-9._-]+$` (never `.`, `..`, or path-traversal sequences). The
> script only sends credentials over HTTPS to `composer.googleapis.com` and
> Cloud Composer Inverting Proxy hosts (`*.composer.googleusercontent.com` /
> `*.composer.byoid.googleusercontent.com`) with redirects disabled, and exits
> non-zero on validation or trigger failure.

## Definition of Done

-   `deployment.yaml` (with a real, non-empty `composer_environment` on every
    orchestration entry defining `pipelines:`) and the orchestration pipeline
    YAML exist at workspace root, every schedule includes `endTime`, and
    `gcloud beta orchestration-pipelines validate --environment=<ENV_NAME>`
    passes (exit code `0`).
-   If **deploy** requested: `deploy --local` returned a version/bundle ID.
-   If **trigger/run** requested: deploy succeeded, DAG appeared in `list`
    within 2 min, `trigger` succeeded, and the run appears in `runs list`.

## Other Actions (Pause / Unpause)

```bash
gcloud beta orchestration-pipelines pause \
  --environment=<ENV_NAME> --bundle=<BUNDLE_ID> --pipeline=<PIPELINE_ID>
gcloud beta orchestration-pipelines unpause \
  --environment=<ENV_NAME> --bundle=<BUNDLE_ID> --pipeline=<PIPELINE_ID>
```
