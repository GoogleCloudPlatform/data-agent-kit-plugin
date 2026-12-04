# Cluster Input Checks & Source Discovery

How to check inputs and discover the source configuration for **Managed Spark cluster** jobs. Which inputs are required, and when, is defined in the Inputs section of SKILL.md; this file covers only how to check or discover them. For Serverless batches, use `serverless_input_validations.md`.

## Access checks (input gate, SKILL.md Step 1.2)

```bash
gcloud projects describe <PROJECT_ID> --format="value(projectId)"
gcloud dataproc clusters list --project=<PROJECT_ID> --region=<REGION> --limit=1
gcloud storage ls gs://<TARGET_BUCKET>/
```

- The second command confirms the region, the Managed Spark API, and your access in one call.
- List the bucket root, not the target prefix: a prefix that doesn't exist yet returns an error even though uploads to it will work.
- If a command fails with `PERMISSION_DENIED` (`403`), `NOT_FOUND`, or an API-not-enabled error, stop and tell the user what failed. The required roles are in the IAM Requirements section of SKILL.md.

## Discover the source (Job ID)

1. Describe the job and keep the full JSON. The job payload sits in a type-specific field (`pysparkJob`, `sparkJob`, `sparkSqlJob`, …), so a narrower `--format` projection silently drops the code URIs, arguments, and properties.

    ```bash
    gcloud dataproc jobs describe <JOB_ID> --region=<REGION> --project=<PROJECT_ID> --format=json
    ```
2. Read the job type from that field and apply the scope gate in SKILL.md: continue only if the job type is supported.
3. From the job, extract:
    -   `placement.clusterName` and `placement.clusterUuid`;
    -   from the type-specific field: the main code, code dependencies,
        arguments, and properties. For PySpark (`pysparkJob`):
        `mainPythonFileUri`, `pythonFileUris`, and `archiveUris` (source code),
        `fileUris` (auxiliary files such as configs or helper scripts, passed
        with `--files` in Step 2), `jarFileUris` (JVM dependencies), `args`, and
        `properties`; for Scala/Java (`sparkJob`): `mainJarFileUri` (or
        `mainClass` with `jarFileUris`), `jarFileUris`, `fileUris`,
        `archiveUris`, `args`, and `properties`; for Spark SQL (`sparkSqlJob`):
        `queryFileUri` (or inline `queryList.queries`), `scriptVariables`,
        `jarFileUris`, and `properties`;
    -   `status.state`, for context (a failed source job doesn't block the
        analysis).
4. Describe the source cluster:

    ```bash
    gcloud dataproc clusters describe <CLUSTER_NAME> --region=<REGION> --project=<PROJECT_ID> --format="json(config)"
    ```
    Extract:

    -   **Source image version:** `config.softwareConfig.imageVersion` and
        `config.softwareConfig.optionalComponents` (note Iceberg/Delta
        activation on image `4.0`).
    - **Subnet:** `config.gceClusterConfig.subnetworkUri`. If only `networkUri` is set, ask the user for a subnet before Step 2.
    - **Service account:** `config.gceClusterConfig.serviceAccount` (absent means the default Compute Engine service account).
    -   **Metastore:** `config.metastoreConfig.dataprocMetastoreService`, if the
        source cluster attached a Dataproc Metastore service (carry it forward
        to Step 2 with `--dataproc-metastore=<METASTORE_SERVICE>`).
    - **Custom image:** a `config.masterConfig.imageUri` outside the `cloud-dataproc` project (`projects/<IMAGE_PROJECT>/global/images/<IMAGE_NAME>`). Inspect its base Managed Spark version with:

        ```bash
        gcloud compute images describe <IMAGE_NAME> --project=<IMAGE_PROJECT> --format="json(name,labels,family,description)"
        ```
        Read `labels.goog-dataproc-version` (and `family` / `description`) to identify the underlying source Managed Spark version, and tell the user that a custom image built for the target version is needed (or that a standard image can be used instead).
    - **Hardware:** machine types, disk configuration, worker count, and accelerators in `config.masterConfig` and `config.workerConfig`, for the Step 2 cluster.
    - **GPU/RAPIDS:** accelerators, GPU-driver or RAPIDS initialization actions, and RAPIDS properties (analyze them with "GPU and RAPIDS Compatibility" in `spark_migration_reference.md`).
    -   **Dependencies outside the code:** `config.initializationActions`, plus
        (for PySpark) the `dataproc:pip.packages` and `dataproc:conda.packages`
        properties, or (for Scala/Java) the `spark:spark.jars` and
        `spark:spark.jars.packages` properties, in
        `config.softwareConfig.properties`. They feed the dependency build
        check. For Scala/Java, also read the initialization actions for steps
        that copy jars into Spark's directories (`jvm_build_reference.md`,
        section 3).
5. **Deleted (ephemeral) cluster:** if the cluster `describe` returns `NOT_FOUND`, recover the configuration from the Admin Activity audit log, using the cluster UUID (cluster names can be reused; UUIDs can't):

    ```bash
    gcloud logging read 'resource.type="cloud_dataproc_cluster" AND resource.labels.cluster_uuid="<CLUSTER_UUID>" AND protoPayload.methodName="google.cloud.dataproc.v1.ClusterController.CreateCluster"' --project=<PROJECT_ID> --limit=1 --format="json(protoPayload.request.cluster.config)"
    ```
    Read the same fields under `protoPayload.request.cluster.config`. If the audit logs have expired or are inaccessible, ask the user for the source image version (Step 1 needs it); ask for the Step 2 inputs only when Step 2 is about to run.

## Source image version

- Expected format: `<major>.<minor>.<sub-minor>-<distro>` (e.g. `1.5.8-debian10`, `2.0.35-debian10`).
- If the user gives only `<major>.<minor>` (e.g. `1.5`), handle it as SKILL.md Step 1.2 describes.

## Target image version

-   Accepted formats: `<major>.<minor>[.<sub-minor>][-<distro>]` (e.g. `2.2`,
    `2.2-debian12`, `2.2.88-debian12`, `4.0`, `4.0-debian13`, `4.0.0-debian13`).
- Run `resolve_version.py --type=cluster` on every target, with or without a sub-minor, and with the `--distro` that SKILL.md Step 1.4 describes. Without a sub-minor, it resolves the newest one that hasn't been rolled back. With a sub-minor, it validates that version instead: it rejects a rolled-back version or one that isn't on the track's release page, and appends a missing distro (e.g. `--version=2.2.88 --distro=debian12` prints `2.2.88-debian12`). The release page lists only recent sub-minors; for an older one, the script needs a specific distro (e.g. `--distro=debian12`) and keeps the version with a warning, so check it in the release notes.
-   Distros change between tracks (e.g. `debian12`/`ubuntu22` on 2.3,
    `debian13`/`ubuntu24` on 3.0 and 4.0): pass the source's OS family (e.g.
    `--distro=debian`), not its exact distro. The GPU image is its own family
    (`--distro=ml-ubuntu`), and an OS family never selects it.
-   If the script can't run, read the version columns on
    `https://docs.cloud.google.com/managed-spark/docs/concepts/versioning/image-release-<major.minor>`
    and take the newest one for the chosen distro (for a target with a
    sub-minor, confirm instead that it's listed for that distro).
-   Skim the release notes
    (https://docs.cloud.google.com/managed-spark/docs/release-notes) for the
    chosen version. If a version the script resolved has a known critical issue,
    pick the previous sub-minor and explain why in the report. If the user named
    the sub-minor and the script rejects it or it has a known issue, tell the
    user and offer the newest sub-minor that hasn't been rolled back, instead of
    switching on your own.

## Image 4.0 platform changes

When targeting cluster image `4.0`
(https://docs.cloud.google.com/managed-spark/docs/concepts/versioning/image-release-4.0),
report these platform changes alongside the Spark 4.2 migration notes:

-   **Java 25 default (Java 21 backward compatibility):** Image `4.0` runs Spark
    workloads on Java 25 and also includes Java 21 for backward compatibility.
    Check JVM options, bytecode, and libraries against JDK 25 (or note if an
    explicit `JAVA_HOME` override to Java 21 is needed temporarily).
-   **Python 3.13 with Pixi:** Image `4.0` uses Pixi instead of Conda
    (`pyspark_analysis.md`, section 3).
-   **Pre-installed optional components (Iceberg & Delta Lake):** Apache Iceberg
    (`1.12.0`) and Delta Lake (`4.4.0`) are pre-installed in `4.0` images, but
    must still be activated at cluster creation via
    `--optional-components=ICEBERG` / `--optional-components=DELTA`. On standard
    `4.0` clusters, omitting the `ICEBERG` optional component automatically
    filters Iceberg session extensions and default catalogs from
    `spark-defaults.conf` during cluster activation.
-   **Unsupported components & Hive 4.2 limitations:**
    -   **Apache Hudi** is not supported in image `4.0` (report as a blocker if
        the workload depends on Hudi).
    -   Direct **Hive 4.2** queries using BigQuery Metastore, BigLake Metastore,
        or Dataproc Metastore are not supported on image `4.0`.
    -   **Delta Lake `4.x`** does not support Hive queries (queries on Delta
        Lake 4.4 tables cannot execute on Hive).
-   **GPU clusters require `4.0-ml-ubuntu24`:** All `4.0` images except
    `4.0-ml-ubuntu24` enable `cgroups V2`, which YARN GPU discovery does not
    support. Always use `--distro=ml-ubuntu` (`4.0.x-ml-ubuntu24`) for GPU
    clusters.
-   **YARN DominantResourceCalculator:** Default YARN resource calculator
    changed from `DefaultResourceCalculator` to `DominantResourceCalculator`
    (scales on dominant CPU/memory resource, affecting Autoscaler behavior).
-   **Flexible VM machine types:** Creating a `4.0` cluster without specifying a
    machine type assigns a ranked list of flexible VM machine types (N4/N2/E2);
    Step 2 still matches the source cluster's machine types when known.

## Subnet checks (before Step 2)

A cluster needs a subnet in the job's region that can reach Google APIs (GCS, BigQuery, Artifact Registry). Use the user's subnet, otherwise the source cluster's; if neither exists, ask. Don't fall back to the project's `default` network on your own.

```bash
gcloud compute networks subnets describe <SUBNET_NAME> --region=<REGION> --project=<SUBNET_PROJECT_ID> --format="json(name,network,privateIpGoogleAccess,ipCidrRange)"
```

For a Shared VPC subnet (`projects/<HOST_PROJECT_ID>/regions/<REGION>/subnetworks/<SUBNET_NAME>`), pass `--project=<HOST_PROJECT_ID>` and `<SUBNET_NAME>` to `subnets describe` (otherwise use `<PROJECT_ID>`).

1. **Existence and region:** the command succeeds, and the subnet is in `<REGION>`.
2. **Private Google Access:** internal-IP-only clusters need `privateIpGoogleAccess: true` to reach GCS and the Managed Spark control plane. If it is `false`, warn the user and recommend enabling it or confirming that Cloud NAT is configured.
3. **Internal traffic (advisory):** cluster nodes need open internal TCP/UDP/ICMP traffic within the subnet. If the verification job fails with heartbeat or master–worker connection timeouts, check the firewall rules on the network.

## GPU checks (before Step 2)

If the source uses GPUs, confirm that the target region offers the GPU type (e.g. `nvidia-tesla-t4`, `nvidia-l4`): `gcloud compute accelerator-types list --filter="name=<GPU_TYPE>"` lists the zones that have it. If cluster creation fails, check the regional GPU quota. Compatibility of the image, CUDA, driver, and RAPIDS versions belongs to the analysis ("GPU and RAPIDS Compatibility" in `spark_migration_reference.md`).
