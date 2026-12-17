---
name: gcp-spark-msg
description: |
  Authors, submits, monitors, audits, and troubleshoots Apache Spark workloads
  on Google Cloud Managed Spark on GKE (MSG v2) using the Dataproc v2 REST APIs
  (KubernetesAttachments, ExecutionTargets, Workloads, and Runs).
  Use when:
  - Submitting, configuring, or benchmarking PySpark, Spark SQL, or Spark JAR
    jobs on Managed Spark on GKE (MSG v2) targeting an ExecutionTarget.
  - Onboarding a GKE Standard cluster to MSG v2 (KubernetesAttachment,
    ExecutionTarget, custom GSA, Workload Identity binding, split driver/executor
    nodePoolId or ComputeClass placement).
  - Auditing MSG v2 fleet resources (KubernetesAttachments, ExecutionTargets,
    Workloads, Runs) or troubleshooting stuck pods (ContainerCreating,
    Unschedulable) and OOM failures (exit code 137 vs Java heap) via Cloud Logging.
  Do NOT use when:
  - Running Dataproc Serverless batches/sessions or Dataproc on GCE clusters
    (use @skill:gcp-spark).
license: Apache-2.0
metadata:
  version: v1
  publisher: google
---

# Managed Spark on GKE (MSG v2)

> [!IMPORTANT] Managed Spark on GKE (MSG v2) uses the **Dataproc v2 REST API**
> (`https://dataproc.googleapis.com/v2/...`) with `curl` +
> `gcloud auth print-access-token`. Do **NOT** use `gcloud dataproc batches`,
> `gcloud dataproc clusters`, Spark Connect, or SparkR for MSG v2 tasks — they
> are unsupported or target different products.

## Step 0: Environment Verification

Before executing any mutating `POST`/`DELETE` request, verify CLI authentication
and target environment readiness:

```bash
PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project)}"
REGION="${REGION:-us-central1}"
BASE="https://dataproc.googleapis.com/v2/projects/${PROJECT_ID}/locations/${REGION}"
TOKEN="$(gcloud auth print-access-token)"

# Verify Managed Spark on GKE (Dataproc v2) Private Preview access and list existing attachments (read-only)
printf 'header = "Authorization: Bearer %s"\n' "${TOKEN}" | \
  curl -sS -K - "${BASE}/kubernetesAttachments"
```

-   If `GET .../kubernetesAttachments` returns
    `404 Method not visible to labels: {PUBLIC}`, stop and report that the
    project is not allowlisted for Managed Spark on GKE (Dataproc v2) Private
    Preview.
-   When submitting jobs to an existing `ExecutionTarget`, verify it is `ACTIVE`
    and confirm any GCS staging bucket exists before uploading scripts. You
    **MUST NOT** create a new GCS bucket (`gcloud storage buckets create`)
    without explicit user confirmation — if a required staging bucket does not
    exist, STOP and ask the user. Similarly, high-stakes infrastructure
    mutations (creating GKE clusters, `KubernetesAttachment` / `ExecutionTarget`
    resources, IAM bindings, or `DELETE` requests) require explicit user
    confirmation unless live execution was explicitly requested.
-   **Credential hygiene**: Always pass the `Authorization` header to `curl` via
    stdin (`printf 'header = "Authorization: Bearer %s"\n' "${TOKEN}" | curl -sS
    -K - ...`) so the bearer token never appears in process arguments
    (`/proc/<pid>/cmdline`).
-   **Safe JSON encoding**: Always build JSON request bodies with `jq -n --arg`
    (or `python3` `json.dumps`) rather than shell string concatenation.

--------------------------------------------------------------------------------

## 1. Key Constraints & Guardrails

1.  **Non-domain-scoped project & Private Preview access**: Project must be
    non-domain-scoped (legacy domain-scoped projects such as
    `example.com:my-project` cannot enable GKE Workload Identity) and
    allowlisted for Managed Spark on GKE (Dataproc v2) Private Preview on
    `dataproc.googleapis.com`.
2.  **Standard GKE cluster only**: Control plane version `>= 1.36` (Autopilot is
    unsupported), Workload Identity (`${PROJECT_ID}.svc.id.goog`),
    `--workload-metadata=GKE_METADATA`, and `--addons=GcsFuseCsiDriver`. Ensure
    `service-${PROJECT_NUMBER}@dataproc-accounts.iam.gserviceaccount.com` has
    `roles/dataproc.serviceAgent`.
3.  **Custom GSA required**:
    `ExecutionTarget.workloadIdentityConfig.googleServiceAccount` MUST match
    `*@*.iam.gserviceaccount.com` (never `@developer.gserviceaccount.com`). Bind
    `roles/iam.workloadIdentityUser` on that GSA to:
    `serviceAccount:${PROJECT_ID}.svc.id.goog[msg-${EXECUTION_TARGET_ID}/msg-sa]`.
4.  **Pod security guardrails**: Non-root only (`runAsNonRoot: true`,
    `runAsUser: 1099`), no `privileged: true`, no `hostPath` volumes. Sidecars
    have a 45-second termination grace period after the driver exits.
5.  **Known gaps**: No hosted Managed Spark UI and no hosted Persistent History
    Server (use Cloud Logging for driver/executor logs; external PHS is
    optional).
6.  **Supported runtimes**: `"2.3"` (Spark 3.5.9 / Python 3.11) and `"4.0"`
    (Spark 4.2.0). Supported payloads: `pyspark`, `sparkSql`, `sparkJar`.

--------------------------------------------------------------------------------

## 2. Dataproc v2 REST API Reference

### 2.1 Create `KubernetesAttachment` (1:1 with GKE cluster)

```bash
PAYLOAD="$(jq -n \
  --arg cluster "projects/${PROJECT_ID}/locations/${REGION}/clusters/${CLUSTER_NAME}" \
  '{gkeCluster: $cluster}')"

printf 'header = "Authorization: Bearer %s"\n' "${TOKEN}" | \
  curl -sS -K - -X POST "${BASE}/kubernetesAttachments?kubernetesAttachmentId=${ATTACHMENT_ID}" \
    -H "Content-Type: application/json; charset=utf-8" \
    -d "${PAYLOAD}"
```

Poll `GET https://dataproc.googleapis.com/v2/${OP_NAME}` (with `-K -`) until
`"done": true` (`state: "ACTIVE"`).

### 2.2 Create `ExecutionTarget` + Bind Workload Identity

```bash
PAYLOAD="$(jq -n --arg gsa "${GSA_EMAIL}" \
  '{workloadIdentityConfig: {googleServiceAccount: $gsa}}')"

printf 'header = "Authorization: Bearer %s"\n' "${TOKEN}" | \
  curl -sS -K - -X POST "${BASE}/kubernetesAttachments/${ATTACHMENT_ID}/executionTargets?executionTargetId=${ET_ID}" \
    -H "Content-Type: application/json; charset=utf-8" \
    -d "${PAYLOAD}"
```

Poll LRO to `done: true` (provisions namespace `msg-${ET_ID}` and KSA `msg-sa`),
then:

```bash
gcloud iam service-accounts add-iam-policy-binding "${GSA_EMAIL}" \
  --project="${PROJECT_ID}" \
  --role="roles/iam.workloadIdentityUser" \
  --member="serviceAccount:${PROJECT_ID}.svc.id.goog[msg-${ET_ID}/msg-sa]"
```

### 2.3 Submit an Ad-hoc `Run` (`CreateRun`)

Always pass a unique `requestId` UUID query parameter. Stage local `.py`/`.sql`
files to an existing GCS bucket first (`gcloud storage cp script.py gs://...`).

```bash
REQ_ID="$(python3 -c 'import uuid; print(uuid.uuid4())')"
PAYLOAD="$(jq -n \
  --arg et "${EXECUTION_TARGET}" \
  --arg main_py "gs://bucket/path/job.py" \
  '{
    config: {
      maxRunDuration: "1800s",
      kubernetes: {
        executionTarget: $et,
        config: {
          version: "2.3",
          properties: {
            "spark.driver.cores": "1",
            "spark.driver.memory": "2g",
            "spark.executor.cores": "1",
            "spark.executor.memory": "2g",
            "spark.executor.instances": "2"
          },
          driverConfig: { nodePoolId: "spark-driver-pool" },
          executorConfig: { computeClass: "spark-spot-executors" }
        }
      },
      pyspark: {
        mainPythonFileUri: $main_py,
        args: ["--output=gs://bucket/out"],
        jarFileUris: []
      }
    }
  }')"

printf 'header = "Authorization: Bearer %s"\n' "${TOKEN}" | \
  curl -sS -K - -X POST "${BASE}/runs?requestId=${REQ_ID}" \
    -H "Content-Type: application/json; charset=utf-8" \
    -d "${PAYLOAD}"
```

*(Omit `driverConfig`/`executorConfig` when using default cluster node pools.)*

**Payload variants under `config`:**

-   **PySpark**: `"pyspark": { "mainPythonFileUri": "gs://...", "args": [...],
    "pythonFileUris": [...], "jarFileUris": [...], "fileUris": [...],
    "archiveUris": [...], "properties": {...} }`
-   **Spark SQL**:
    `"sparkSql": { "queryFileUri": "gs://.../query.sql", "properties": {...} }`
    (or `"queryText": "SELECT ..."` — note: Dataproc v2 uses `queryText`, NOT
    legacy v1 `queryList`)
-   **Spark JAR**: `"sparkJar": { "mainClass":
    "org.apache.spark.examples.SparkPi", "jarFileUris":
    ["/usr/lib/spark/examples/jars/spark-examples.jar"], "args": ["10"],
    "properties": {...} }`

**Polling to completion**: Extract `RUN_NAME` from `metadata.target` in the LRO
response and poll `GET https://dataproc.googleapis.com/v2/${RUN_NAME}` every
10–15s until `state` is `SUCCEEDED`, `FAILED`, or `CANCELLED`.

### 2.4 Saved `Workload` + `RunWorkload` (Repeatable Jobs)

```bash
# 1. CreateWorkload (returns a Long-Running Operation)
WORKLOAD_PAYLOAD="$(jq -n --arg name "my-workload" --argjson cfg "${CONFIG_JSON}" \
  '{displayName: $name, config: $cfg}')"
printf 'header = "Authorization: Bearer %s"\n' "${TOKEN}" | \
  curl -sS -K - -X POST "${BASE}/workloads?workloadId=${WORKLOAD_ID}" \
    -H "Content-Type: application/json; charset=utf-8" \
    -d "${WORKLOAD_PAYLOAD}"

# Poll the returned LRO (GET https://dataproc.googleapis.com/v2/${OP_NAME} with -K -)
# until "done": true ("state": "ACTIVE") before calling :run.

# 2. RunWorkload (use a fresh requestId UUID per invocation)
REQ_ID="$(python3 -c 'import uuid; print(uuid.uuid4())')"
RUN_PAYLOAD="$(jq -n --arg req_id "${REQ_ID}" '{requestId: $req_id}')"
printf 'header = "Authorization: Bearer %s"\n' "${TOKEN}" | \
  curl -sS -K - -X POST "${BASE}/workloads/${WORKLOAD_ID}:run" \
    -H "Content-Type: application/json; charset=utf-8" \
    -d "${RUN_PAYLOAD}"
```

--------------------------------------------------------------------------------

## 3. Fetching Real Driver Logs (Cloud Logging)

NEVER fabricate local log files with `write_file`/`echo`/heredoc. Always fetch
real container logs via `gcloud logging read` using the `RUN_ID` (UUID suffix of
`RUN_NAME`):

```bash
gcloud logging read \
  'resource.type="k8s_container" AND labels."k8s-pod/dataproc_googleapis_com/owner-resource-id"="'"${RUN_ID}"'" AND labels."k8s-pod/dataproc_googleapis_com/role"="driver"' \
  --project="${PROJECT_ID}" \
  --order=asc \
  --limit=5000 \
  --format="value(textPayload)" > driver_logs.txt
```

*(For very verbose runs where you only need final metrics or failure tracebacks,
use `--order=desc --limit=500` piped through `tac`.)*

Verify `driver_logs.txt` is non-empty (`wc -l driver_logs.txt`).

--------------------------------------------------------------------------------

## 4. Spark Sizing, Packaging, Code Quality & Lakehouse Tips on MSG `2.3`

-   **Right-size pods for GKE nodes**: On standard `e2-standard-4` nodes (4 vCPU
    / 16 GB RAM), keep per-pod requests modest (`spark.driver.cores=1`,
    `spark.driver.memory=2g`, `spark.executor.cores=1`,
    `spark.executor.memory=2g`) so pods fit cleanly without sitting
    `Unschedulable`; for large datasets (e.g., TPC-DS SF1000), scale
    `spark.executor.instances` (`4`–`6` on multi-node/autoscaling clusters)
    rather than capping at `1`–`2`.
-   **Cache reused DataFrames**: Whenever a DataFrame is consumed multiple times
    (e.g., `randomSplit` into train/test writes, or `Pipeline.fit()` followed by
    `.write()`), call `.persist(StorageLevel.MEMORY_AND_DISK)` first so Spark
    does not re-scan large Parquet inputs 2–3×.
-   **Python Dependencies (NO inline `pip install`)**: MSG runtime `2.3` (Python
    3.11) does NOT pre-install packages such as `xgboost`, `scikit-learn`,
    `tensorflow`, `torch`, or `google-cloud-storage`. **NEVER** run
    `pip install` or `subprocess` package installs inside a `.py` job script.
    Package dependencies externally before submission:
    -   Build a Linux/Python 3.11 target directory in an isolated temporary
        directory (NOT inside the working directory, and never a fixed `/tmp`
        path that could leak stale packages or collide across runs):
        `WORK_DIR="$(mktemp -d)" && trap 'rm -rf "${WORK_DIR}"' EXIT && pip
        install --target="${WORK_DIR}/py_deps" --platform manylinux2014_x86_64
        --python-version 3.11 --only-binary=:all: <pkgs> && rm -rf
        "${WORK_DIR}/py_deps"/numpy* && tar -czf "${WORK_DIR}/py_deps.tar.gz" -C
        "${WORK_DIR}/py_deps" .`. Upload `"${WORK_DIR}/py_deps.tar.gz"` to GCS
        and pass `"archiveUris": ["gs://<BUCKET>/py_deps.tar.gz#py_deps"]` with
        `"spark.executorEnv.PYTHONPATH": "./py_deps"` (or use `pythonFileUris`
        for pure-Python `.zip`/`.py` modules, or a custom
        `kubernetes.config.containerImage`).
    -   **Driver import path for `archiveUris`**: On MSG v2 K8s driver pods,
        `#py_deps` unpacks into `SparkFiles.getRootDirectory()/py_deps` ONLY
        after `SparkSession.builder.getOrCreate()` (NOT `./py_deps` relative to
        `/home/spark`). Do **NOT** import archived packages (`xgboost`,
        `sklearn`, `tensorflow`, `torch`, `google.cloud`) at module top level;
        initialize `SparkSession` first, call `sys.path.insert(0,
        os.path.join(SparkFiles.getRootDirectory(), "py_deps"))`, and then
        import them.
    -   **Avoid NumPy 2.x / `pyarrow` & `xgboost.spark` pitfalls**: MSG `2.3`
        pre-installs `pyarrow` compiled against `numpy>=2.0`, so always remove
        `"${WORK_DIR}/py_deps"/numpy*` before tarring. For `xgboost.spark`
        (`SparkXGBClassifierModel`), bundle **both `xgboost` and
        `scikit-learn`** into `py_deps`.
-   **PySpark Code Quality & Security**:
    -   **Production logging**: In standalone `.py` scripts, ALWAYS use Python's
        `logging` module (`logging.basicConfig(level=logging.INFO)` +
        `logger.info(...)`) — NEVER naked `print()` statements.
    -   **No hardcoded secrets**: NEVER embed plaintext passwords, tokens, or
        fallback secrets (e.g., no `--fallback_password` default) in source
        code; always fetch credentials from Secret Manager or environment
        variables.
    -   **No repeated actions in loops**: NEVER call `.count()` or `.show()`
        inside `for` loops; combine conditional counts into a single
        `.agg(F.count(...), F.sum(F.when(...)))` pass.
    -   **Driver memory protection**: NEVER call `.collect()` or `.toPandas()`
        on unaggregated DataFrames without `.limit(...)`.
    -   **Dynamic arguments**: Pass project IDs, GCS paths, table names, and
        unique suffixes via `argparse` / `pyspark.args` rather than hardcoding
        them in the script.
-   **BigLake Iceberg Catalog (runtime `2.3`)**:

    -   **BigLake Iceberg REST catalog** (recommended — replace `<CATALOG_NAME>`
        with the target BigLake catalog/bucket name, and set `warehouse` to the
        root bucket URI `gs://<BUCKET_NAME>` without a subfolder; use
        `spark_catalog` or set `spark.sql.defaultCatalog` only when explicitly
        overriding Spark's default session catalog):

        ```json
        "spark.sql.extensions": "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
        "spark.sql.catalog.<CATALOG_NAME>": "org.apache.iceberg.spark.SparkCatalog",
        "spark.sql.catalog.<CATALOG_NAME>.type": "rest",
        "spark.sql.catalog.<CATALOG_NAME>.uri": "https://biglake.googleapis.com/iceberg/v1/restcatalog",
        "spark.sql.catalog.<CATALOG_NAME>.warehouse": "gs://<BUCKET_NAME>",
        "spark.sql.catalog.<CATALOG_NAME>.header.x-goog-user-project": "<PROJECT_ID>",
        "spark.sql.catalog.<CATALOG_NAME>.rest.auth.type": "org.apache.iceberg.gcp.auth.GoogleAuthManager",
        "spark.sql.catalog.<CATALOG_NAME>.io-impl": "org.apache.iceberg.gcp.gcs.GCSFileIO"
        ```

    -   **BigQuery Metastore catalog** (uses `warehouse`, NOT `blms_catalog`):
        `"catalog-impl":
        "org.apache.iceberg.gcp.bigquery.BigQueryMetastoreCatalog"`,
        `"gcp_project"`, `"gcp_location"`, `"warehouse": "gs://<BUCKET_NAME>"`.

    -   **Legacy BigLake Metastore v1 catalog** (catalogs under
        `biglake.googleapis.com/v1` using `blms_catalog`): add
        `gs://spark-lib/biglake/biglake-catalog-iceberg1.9.1-0.1.4-with-dependencies.jar`
        to `jarFileUris` and set `"spark.sql.catalog.<CATALOG>.catalog-impl":
        "org.apache.iceberg.gcp.biglake.BigLakeCatalog"`, `"gcp_project"`,
        `"gcp_location"`, `"blms_catalog": "<CATALOG>"`.
-   **BigQuery with Spark SQL (runtime `2.3`)**: There is **NO**
    `com.google.cloud.spark.bigquery.BigQueryCatalog` plugin class, and
    `CREATE TABLE ... USING bigquery ... AS SELECT` (CTAS) on a non-existent
    BigQuery table can fail with `NoSuchElementException` in
    `BigQueryInsertableRelationBase.schema()`. Instead: read via `CREATE
    TEMPORARY VIEW <v> USING bigquery OPTIONS (table
    '<project>.<dataset>.<table>')`, **pre-create the destination BigQuery
    table** (e.g., via `bq`/BigQuery DDL), and write via `CREATE TABLE <out>
    (<schema>) USING bigquery OPTIONS (table '<project>.<dataset>.<table>',
    temporaryGcsBucket '<bucket>')` followed by
    `INSERT OVERWRITE TABLE <out> SELECT ...` (or use PySpark
    `df.write.format("bigquery")`).
-   **1P Connectors (Spark 3.5 / Scala 2.12)**:

    -   Via `spark.jars.packages`:
        `com.google.cloud.spark:spark-bigquery-with-dependencies_2.12:0.42.0`,
        `com.google.cloud:pubsublite-spark-sql-streaming:1.0.0`,
        `com.google.cloud.spark.bigtable:spark-bigtable_2.12:0.4.0`,
        `org.apache.iceberg:iceberg-spark-runtime-3.5_2.12:1.6.1`.
    -   **Cloud Spanner connector**: Pass the pre-built GCS JAR via
        `jarFileUris` (or `spark.jars`):
        `gs://spark-lib/spanner/spark-3.5-spanner-1.5.0.jar` (do NOT put
        `spark-3.5-spanner` in `spark.jars.packages`).
-   **ML Probability Vectors & `SparkXGBClassifierModel` Types**: For
    `SparkXGBClassifierModel` / PySpark MLlib `VectorUDT` `probability` column,
    ALWAYS use `pyspark.ml.functions.vector_to_array(col("probability"))[1]`
    (never `col("probability")[1]`). Also cast any `DecimalType` feature columns
    to `double` before calling `SparkXGBClassifierModel.transform()` (it only
    accepts integral/float/double feature columns).

--------------------------------------------------------------------------------

## 5. Observability & Troubleshooting Checklist

-   **Read-only Fleet Audit**: `GET` `${BASE}/kubernetesAttachments`,
    `${BASE}/kubernetesAttachments/${ATT}/executionTargets`,
    `${BASE}/workloads`, `${BASE}/runs` (ad-hoc runs), AND
    `${BASE}/workloads/-/runs` (workload-triggered runs). Combine with Cloud
    Logging `owner-resource-id` queries.
-   **Driver stuck in `ContainerCreating`**: Node pool lacks Workload Identity
    (`GKE_METADATA`) or `GcsFuseCsiDriver` add-on. Check
    `gcloud container clusters describe`.
-   **`Pod scheduling timed out after 5m: Unschedulable`**: Pod CPU/memory
    requests exceed available node capacity or node taint lacks matching
    toleration/selector.
-   **Container Exit Code `137` (Kubernetes cgroup OOMKill)** vs. **Java Heap
    OOM**:
    -   Exit code `137`: Increase `spark.driver.memoryOverheadFactor` (e.g.,
        `0.25`–`0.4`), `spark.driver.memoryOverhead`, or
        `spark.executor.memoryOverhead`, and eliminate raw `.collect()` /
        `.toPandas()` on unaggregated DataFrames.
    -   `java.lang.OutOfMemoryError: Java heap space`: Increase
        `spark.driver.memory` or `spark.executor.memory` and repartition skewed
        stages (`spark.sql.adaptive.enabled=true`).
