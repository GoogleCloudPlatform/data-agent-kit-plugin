# Serverless Input Checks & Source Discovery

How to check inputs and discover the source configuration for **Managed Spark Serverless** batches. Which inputs are required, and when, is defined in the Inputs section of SKILL.md; this file covers only how to check or discover them. For clusters, use `cluster_input_validations.md`.

> [!IMPORTANT]
> **Runtime versions are `<major>.<minor>` only** (see "Serverless" in the SKILL.md Terminology). Never ask for, require, or submit a sub-minor version or OS distro. If the user supplies one (e.g. `2.2.45`), use `2.2` and explain why. If the user supplies a cluster image version (e.g. `2.2-debian12`), confirm the deployment type before proceeding.

## Access checks (input gate, SKILL.md Step 1.2)

```bash
gcloud projects describe <PROJECT_ID> --format="value(projectId)"
gcloud dataproc batches list --project=<PROJECT_ID> --region=<REGION> --limit=1
gcloud storage ls gs://<TARGET_BUCKET>/
```

List the bucket root, not the target prefix: a prefix that doesn't exist yet returns an error even though uploads to it will work. If a command fails with `PERMISSION_DENIED` (`403`), `NOT_FOUND`, or an API-not-enabled error, stop and tell the user what failed. The required roles are in the IAM Requirements section of SKILL.md.

## Discover the source (Batch ID)

```bash
gcloud dataproc batches describe <BATCH_ID> --region=<REGION> --project=<PROJECT_ID> --format=json
```

Extract:

-   **Job type:** read it from the type-specific field (`pysparkBatch`,
    `sparkBatch`, `sparkSqlBatch`, …) and apply the scope gate in SKILL.md:
    continue only if the job type is supported.
-   **Code:** the main code, code dependencies, and arguments from the
    type-specific field. For PySpark (`pysparkBatch`): `mainPythonFileUri` and
    `pythonFileUris` (`.py`, `.zip`, `.egg`), plus `jarFileUris`, `fileUris`,
    `archiveUris` (archives may contain packed Python environments), and `args`;
    archives that contain compiled extensions must be rebuilt for the target
    Python (`pyspark_analysis.md`, section 4.2). For Scala/Java (`sparkBatch`):
    `mainJarFileUri` (or `mainClass` with `jarFileUris`), `jarFileUris`,
    `fileUris`, `archiveUris`, and `args`; JARs compiled for incompatible Scala
    binary versions (e.g. `_2.12` vs `_2.13`) or Java bytecode targets must be
    rebuilt for the target runtime (`jvm_build_reference.md`, section 1). For
    Spark SQL (`sparkSqlBatch`): `queryFileUri`, `queryVariables`, and
    `jarFileUris`.
-   **Runtime:** `runtimeConfig.version` (the source runtime),
    `runtimeConfig.containerImage` (a custom container, if any), and
    `runtimeConfig.properties` (carry them forward and re-check them against the
    target, including GPU, tier, memory, and off-heap properties—see "Runtime
    4.0 platform changes").
-   **Environment:** `environmentConfig.executionConfig.subnetworkUri` or
    `networkUri`, `serviceAccount`, `networkTags`, `kmsKey`,
    `environmentConfig.peripheralsConfig.metastoreService` (if set), and
    `environmentConfig.peripheralsConfig.sparkHistoryServerConfig` (note PHS is
    unsupported on runtime `4.0`).
- **Status:** `state` and `stateMessage`, for context. A failed source batch doesn't block the analysis.

**Deleted batch:** if `describe` returns `NOT_FOUND`, recover the original request from the Admin Activity audit log, and read the same fields under `protoPayload.request.batch`:

```bash
gcloud logging read 'protoPayload.methodName="google.cloud.dataproc.v1.BatchController.CreateBatch" AND protoPayload.request.batchId="<BATCH_ID>"' --project=<PROJECT_ID> --limit=1 --format=json
```
If nothing is found, ask the user for the source runtime version and code location.

## Source runtime version

Use `runtimeConfig.version`. If it is empty, the batch ran on whichever runtime was the default when it was submitted: ask the user to confirm the source runtime instead of guessing. Without a Batch ID, the user must give `<major>.<minor>`.

## Target runtime version

-   The target must be a supported runtime: check the supported runtimes at
    https://docs.cloud.google.com/managed-spark/docs/concepts/versions/serverless-versions.
    If it isn't supported, stop and ask the user to choose a supported runtime.
- `resolve_version.py --type=serverless` confirms that the runtime's page lists releases and prints `<major>.<minor>` (SKILL.md Step 1.4).
-   Check https://docs.cloud.google.com/managed-spark/docs/release-notes for
    breaking changes, deprecations, and rollbacks that affect the target
    runtime.

## Runtime 3.x platform changes

When upgrading from a 1.x/2.x runtime to 3.x or 4.x (runtime `4.0` inherits all
`3.0` changes below), report these platform changes. They aren't code changes,
but each can break a working job:

-   **Execution identity:** 3.x/4.x runs workloads with the submitting user's
    end-user credentials (EUC) by default; 1.x/2.x run as the Compute Engine
    default service account. Without `--service-account`, the upgraded job
    accesses data as the user, who may lack those permissions. To keep the
    previous identity, pass the source service account explicitly. Automated
    submitters (Cloud Composer, Cloud Scheduler, CI/CD) must always pass
    `--service-account` on 3.x/4.x, because there is no end user.
-   **Staging buckets:** not required on 3.x/4.x (managed internally; omit
    `--staging-bucket`).
-   **Log format:** 3.x/4.x writes structured JSON logs (`jsonPayload`) instead
    of plain text (`textPayload`). Update log-based metrics, alerts, and log
    parsers.
-   **Firewall:** 3.x/4.x automatically creates a regional system firewall
    policy for internal subnet traffic.

## Runtime 4.0 platform changes

When targeting Serverless runtime `4.0`
(https://docs.cloud.google.com/managed-spark/docs/concepts/versions/spark-runtime-4.0),
also check and report these `4.0`-specific changes:

-   **Premium tier & Lightning Engine by default:** Batch workloads run in the
    premium tier (`dataproc.tier=premium`, billed at the premium DCU rate) with
    Lightning Engine enabled by default; opt out of the tier with
    `dataproc.tier=standard` or keep premium without Lightning Engine via
    `spark.dataproc.engine=default`.
-   **Removed compute & disk tier properties:**
    `spark.dataproc.driver.compute.tier`,
    `spark.dataproc.executor.compute.tier`, `spark.dataproc.driver.disk.tier`,
    and `spark.dataproc.executor.disk.tier` are **removed** on `4.0`. Drop them
    and use `dataproc.tier` instead. (In the premium tier, disk sizes no longer
    need to be multiples of `375` GiB; defaults are `100` GiB/vCPU min `375` GiB
    in premium, `75` GiB/vCPU up to `1000` GiB in standard.)
-   **Unsupported off-heap memory properties:** `spark.memory.offHeap.enabled`
    and `spark.memory.offHeap.size` are **not supported** on `4.0`—remove them
    from `--properties`.
-   **Memory shapes (`highmem` default) & conflict rule:** Drivers and executors
    default to `highmem` (`7.75` GiB/vCPU) via
    `spark.dataproc.driver.memory.shape` /
    `spark.dataproc.executor.memory.shape` (`highmem` or `standard` = `3.75`
    GiB/vCPU). **Managed Spark rejects a batch** that sets both a memory shape
    and `spark.{driver,executor}.memory` or `memoryOverhead` for the same
    component (use `memoryOverheadFactor` to adjust the split, or omit the
    memory shape to size via explicit memory properties). Default premium
    drivers (memory shape, 4 vCPUs, disk `<= 450g`, no explicit driver
    memory/overhead/factor/GPU) qualify for fast-startup driver VMs.
-   **Default Lakehouse runtime catalog:** The Lakehouse runtime catalog is the
    default Spark catalog (the pre-configured `bigquery` catalog remains
    available).
-   **IPv4-only subnetwork required:** Subnetwork is mandatory on `4.0`;
    dual-stack (IPv4 + IPv6) and IPv6-only subnetworks are not supported.
-   **Custom BigQuery connector:** Passing a custom Spark BigQuery connector JAR
    requires `dataproc.artifacts.remove=spark-bigquery-connector`, otherwise the
    batch fails.
-   **Unsupported features & defaults:** Persistent History Server (PHS,
    `--history-server-cluster`) is not supported (use the built-in Spark UI);
    SparkR batches are not supported (use `sparklyr`); Jupyter sessions are not
    supported (use Spark Connect); Python uses Pixi instead of Conda
    (`pyspark_analysis.md`, section 3); default character encoding is `UTF-8`;
    and non-GPU workloads consume **Data Compute Units** quota
    (`DataComputeUnitsPerProjectPerRegion`) instead of GCE CPU/disk quotas.

## Step 2 input checks

### Subnet

Use the user's subnet, otherwise the source batch's `environmentConfig.executionConfig.subnetworkUri`. If that field is empty, the source ran on a network or on the region's `default` subnet; don't assume either, ask.

```bash
gcloud compute networks subnets describe <SUBNET_NAME> --region=<REGION> --project=<SUBNET_PROJECT_ID> --format="json(name,network,privateIpGoogleAccess,ipCidrRange,stackType)"
```

For a Shared VPC subnet (`projects/<HOST_PROJECT_ID>/regions/<REGION>/subnetworks/<SUBNET_NAME>`), pass `--project=<HOST_PROJECT_ID>` and `<SUBNET_NAME>` to `subnets describe` and `firewall-rules list` (otherwise use `<PROJECT_ID>`).

1.  **Existence & IP stack:** the subnet exists in `<SUBNET_PROJECT_ID>` and
    `<REGION>`. On runtime `4.0`, confirm `stackType` is `IPV4_ONLY` (dual-stack
    and IPv6-only subnets are unsupported).
2. **Private Google Access:** Serverless VMs have internal IP addresses only and rely on Private Google Access to reach GCS, BigQuery, and Artifact Registry. If `privateIpGoogleAccess` is `false`, warn the user.
3.  **Internal connectivity:** the subnet must allow ingress between its own VMs
    on all ports. Runtimes 3.x and 4.x create this rule automatically. For
    1.x/2.x targets, confirm that a matching ingress rule exists:

    ```bash
    gcloud compute firewall-rules list --project=<SUBNET_PROJECT_ID> --filter="network:<NETWORK_NAME> AND direction=INGRESS"
    ```
4. **Internet egress:** if the job downloads packages or models at runtime, the subnet needs Cloud NAT.

### Service account

Reuse the source batch's `environmentConfig.executionConfig.serviceAccount`. If
none was recorded, the source ran as its runtime's default identity (the Compute
Engine default service account on 1.x/2.x, end-user credentials on 3.x/4.x):
don't ask for one, even for a 3.x/4.x target, and submit the verification batch
without `--service-account`. On a 1.x/2.x target it then runs as the same
default identity; on a 3.x/4.x target it runs with the end-user credentials of
the account that submits it. Show that identity and its source (the Serverless
default) in the V1 configuration. For a 3.x/4.x target, also report the identity
change and that automated production submitters must pass `--service-account`
(see "Runtime 3.x platform changes"); if the verification batch fails with a
permission error on the job's data, ask the user for a service account that has
access instead of changing the code. Without a Batch ID there is no source
identity to reuse: ask whether to provide one for the verification run.

### Custom container image

When a Batch ID is provided and `runtimeConfig.containerImage` is empty, the source batch used the standard Serverless container—don't ask for a custom container image. When **no Batch ID** is provided, ask the user for the Custom container image (noting `NO` is acceptable if using the standard runtime container) alongside the other missing mandatory inputs (`Target Project ID`, `Target Region`, `Temporary GCS staging location`, `Target GCS bucket`, and `Subnet`).

When a custom container image is used, an image built for the source runtime isn't automatically valid for the target, so ask for an image rebuilt for the target runtime, and review its configuration or Dockerfile when available:

- It is hosted in Artifact Registry or Container Registry.
- It contains no Spark and no JRE: the runtime mounts them.
- For PySpark: it contains no installed `pyspark` package (an old `pyspark` in the image shadows the target version), and if it sets `PYSPARK_PYTHON` to its own environment, that Python (not the runtime's) runs the job, so it must meet the target Spark's Python requirement and its packages must be built for it.
- It includes the `procps` and `tini` packages.

## GPU workloads

If `runtimeConfig.properties` sets `spark.dataproc.executor.resource.accelerator.type`:

- Serverless runtimes bundle the Spark RAPIDS library. If the batch supplies its own RAPIDS jar, check it against the target Spark and Scala versions ("GPU and RAPIDS Compatibility" in `spark_migration_reference.md`).
-   XGBoost is bundled on 1.x runtimes, and runtime 4.0 includes the `xgboost`
    Python package (3.4); on 2.x and 3.x, supply XGBoost through dependencies or
    a custom container. Distributed Spark XGBoost on 4.0 needs
    `spark.dynamicAllocation.enabled=false` (new executors from autoscaling stay
    idle).
- The `spark.dataproc.driverEnv.LANG=C.UTF-8` and `spark.executorEnv.LANG=C.UTF-8` properties are required only on runtimes earlier than 2.2.
- Before Step 2, verify the GPU quota (e.g. `NVIDIA_L4_GPUS`) in the target region.
