# Managed Spark Serverless Verification Guide

How to run the optional verification (SKILL.md Step 2) for a Serverless workload: a temporary batch on the target runtime runs the upgraded job with redirected output. Start only after the Step 2 gate in SKILL.md passes.

> [!NOTE]
>
> When the user asks for pre- and post-upgrade output parity validation, follow
> [upgrade_validation.md](upgrade_validation.md) (generating event-log-driven
> synthetic inputs via
> [synthetic_data_generation.md](synthetic_data_generation.md)) alongside the
> Serverless flag rules below. When only synthetic input data generation is
> requested, follow
> [synthetic_data_generation.md](synthetic_data_generation.md).

## V1. Gather and confirm the configuration

- **Project and region:** `--project=<PROJECT_ID> --region=<REGION>`.
-   **Runtime:** `--version=<MAJOR.MINOR>` (e.g. `--version=3.0` or
    `--version=4.0`), never a sub-minor.
-   **Batch ID:** `--batch=upg-verify-<run_id>` (4–63 characters: lowercase
    letters, digits, and hyphens; always reuse the `<run_id>` from Step 1 and
    append `-r2`, `-r3`, `-r4` on Step 2.3 retries—up to 3 retries after the
    initial run). Always attach
    `--labels=purpose=upgrade-verification,run-id=<run_id>`.
-   **Subnet:** `--subnet=<SUBNET>`, checked as described in
    `serverless_input_validations.md` (must be IPv4-only on `4.0`). Always pass
    it: omitting it silently uses the region's `default` subnet.
- **Network tags and encryption key:** `--tags=<TAGS>` and `--kms-key=<KMS_KEY>` if the source batch set them (`networkTags`, `kmsKey`).
-   **Service account:** `--service-account=<SA_EMAIL>` if the source batch used
    one or the user gave one. Otherwise leave it out (see "Service account" in
    `serverless_input_validations.md`): on 1.x/2.x the batch then runs as the
    Compute Engine default service account, and on 3.x/4.x with the submitting
    user's credentials.
-   **Metastore:** `--metastore-service=<METASTORE_SERVICE>` if the source batch
    set `environmentConfig.peripheralsConfig.metastoreService`. Do **not** pass
    `--history-server-cluster` on runtime `4.0` (Persistent History Server is
    unsupported on `4.0`).
- **Custom container image:** `--container-image=<TARGET_IMAGE_URI>` only if the source batch used a custom container; the image must be rebuilt for the target runtime.
-   **Carry forward from the source batch:** the entry point, job arguments,
    properties, and dependency flags (for PySpark: `--py-files`, `--jars`,
    `--files`, `--archives`; for Scala/Java: `--jar=<MAIN_JAR>` if the source
    batch set `mainJarFileUri`, or `--class=<MAIN_CLASS>` with its jar in
    `--jars` if it set `mainClass`, plus `--jars`, `--files`, `--archives`; for
    Spark SQL: positional `<SQL_SCRIPT_URI>`, `--vars=<KEY=VALUE,...>`, and
    `--jars`), with the Step 1 changes applied. Isolate inherited write-path
    Spark properties per SKILL.md rule 4: strip `spark.eventLog.dir` (or
    redirect it to a `<run_id>`-scoped `_temp` prefix when event logging is
    requested), and redirect any inherited `spark.sql.warehouse.dir`,
    `spark.sql.streaming.checkpointLocation`, or `spark.hadoop.fs.gs.temp.dir`
    to `<run_id>`-scoped `_temp` prefixes under `<target_path>` so concurrent
    runs and production paths never collide.
-   **Resources:** Serverless has no machine types: the source batch's
    [resource allocation properties](https://docs.cloud.google.com/managed-spark/docs/concepts/spark-properties-serverless#resource_allocation_properties),
    passed with `--properties`, set the hardware. Keep them as the source set
    them (driver and executor cores, memory, and memory overhead; disk size and
    tier; compute tier and `dataproc.tier`; `spark.executor.instances`; and
    `spark.dynamicAllocation.*`), **removing** properties unsupported on the
    target: on runtime `4.0`, drop
    `spark.dataproc.{driver,executor}.{compute,disk}.tier` and
    `spark.memory.offHeap.{enabled,size}`, and never combine
    `spark.dataproc.{driver,executor}.memory.shape` with explicit
    `spark.{driver,executor}.memory` or `memoryOverhead` for the same component
    (`serverless_input_validations.md`, "Runtime 4.0 platform changes").
    Anything the source didn't set uses the Serverless default (e.g. 4 cores per
    executor, `highmem` memory shape on `4.0`, autoscaling up to 1000
    executors).
-   **Staged code:** if the job's output paths are hardcoded in the script or
    code (rather than passed via CLI arguments or `--vars`), create a separate
    temporary file `<script>_<app_id>_<run_id>_temp.py` or
    `<script>_<app_id>_<run_id>_temp.sql` inside a dedicated run-scoped
    temporary directory `verify_<app_id>_<run_id>_temp/` (outside
    `src_<app_id>_<run_id>_temp/` and any local/Git working copy)—or, for
    Scala/Java, recompile a temporary JAR `<jar_name>_<app_id>_<run_id>_temp.jar`
    inside `verify_<app_id>_<run_id>_temp/` from a temporary source copy—in
    which every output path is redirected to
    `<target_path>/test-output_<app_id>_<run_id>_temp/` (while keeping the
    original production output path untouched in `<script>.py`, `<script>.sql`,
    or the release JAR). Upload the verification artifact
    (`<script>_<app_id>_<run_id>_temp.py`, `<script>.py`,
    `<script>_<app_id>_<run_id>_temp.sql`, `<script>.sql`, or the JAR) and its
    dependencies to `<target_path>/upg-verify_<app_id>_<run_id>_temp/`.
-   **Output:** every output, redirected as SKILL.md rule 4 describes: list each
    job argument or property you changed, or the `_temp` copy of the code. Never
    submit the un-redirected script that writes to production output paths
    during Step 2 verification. On Step 2.3 retries (up to 3 retries after the
    initial run, `<attempt>` = `2`, `3`, `4`), use fresh attempt-suffixed batch
    IDs (`upg-verify-<run_id>-r<attempt>`) and output/event-log prefixes
    (`test-output_<app_id>_<run_id>_r<attempt>_temp/`).

**Confirm before you submit the batch (checkpoint 2).** Show the user every value above, resource properties included, and where each came from (SKILL.md rule 1): the user, the source batch, or the Serverless default. Ask them to confirm the configuration or say what to change, e.g. a lower `spark.dynamicAllocation.maxExecutors` to cap the cost. Apply any changes, and re-check changed inputs as `serverless_input_validations.md` describes. Retries (SKILL.md Step 2.3) reuse the confirmed configuration; ask again only if a fix needs a different one. If the user asked to automatically approve the workflow (SKILL.md rule 5), show the configuration and continue without waiting, here and on retries.

## V2. Submit the test batch

Submit with the `gcloud dataproc batches submit` subcommand for the job type,
keeping the flags shown here.

For PySpark (using the `_temp` script copy if outputs were hardcoded in the
script):

```bash
gcloud dataproc batches submit pyspark <STAGED_VERIFY_SCRIPT_GCS_URI> \
    --batch=upg-verify-<run_id> \
    --project=<PROJECT_ID> \
    --region=<REGION> \
    --version=<MAJOR.MINOR> \
    --subnet=<SUBNET> \
    --ttl=<DURATION> \
    --labels=purpose=upgrade-verification,run-id=<run_id> \
    [--service-account=<SA_EMAIL>] \
    [--tags=<TAGS>] [--kms-key=<KMS_KEY>] \
    [--container-image=<TARGET_IMAGE_URI>] \
    [--py-files=<URIS>] [--jars=<URIS>] [--files=<URIS>] [--archives=<URIS>] \
    [--metastore-service=<METASTORE_SERVICE>] \
    [--properties=<KEY=VALUE,...>] \
    [--staging-bucket=<TARGET_BUCKET_NAME>] \
    [-- <JOB_ARGS>]
```

For Scala/Java:

```bash
gcloud dataproc batches submit spark \
    --jar=<STAGED_VERIFY_JAR_GCS_URI> \
    --batch=upg-verify-<run_id> \
    --project=<PROJECT_ID> \
    --region=<REGION> \
    --version=<MAJOR.MINOR> \
    --subnet=<SUBNET> \
    --ttl=<DURATION> \
    --labels=purpose=upgrade-verification,run-id=<run_id> \
    [--service-account=<SA_EMAIL>] \
    [--tags=<TAGS>] [--kms-key=<KMS_KEY>] \
    [--container-image=<TARGET_IMAGE_URI>] \
    [--jars=<URIS>] [--files=<URIS>] [--archives=<URIS>] \
    [--metastore-service=<METASTORE_SERVICE>] \
    [--properties=<KEY=VALUE,...>] \
    [--staging-bucket=<TARGET_BUCKET_NAME>] \
    [-- <JOB_ARGS>]
```

-   If the source batch set `mainClass` instead of `mainJarFileUri`, replace
    `--jar=<STAGED_VERIFY_JAR_GCS_URI>` with `--class=<MAIN_CLASS>`, and put the
    staged jar first in `--jars`
    (`--jars=<STAGED_VERIFY_JAR_GCS_URI>[,<OTHER_URIS>]`, or keep the
    `file:///usr/lib/...` URI if `mainClass` runs an image-provided jar per
    `jvm_build_reference.md`, section 1): the command takes exactly one of
    `--jar` and `--class`, and no positional jar.

For Spark SQL (using the `_temp` SQL file copy if outputs were hardcoded in the
script, or redirecting output path variables in `--vars`):

```bash
gcloud dataproc batches submit spark-sql <STAGED_VERIFY_SQL_GCS_URI> \
    --batch=upg-verify-<run_id> \
    --project=<PROJECT_ID> \
    --region=<REGION> \
    --version=<MAJOR.MINOR> \
    --subnet=<SUBNET> \
    --ttl=<DURATION> \
    --labels=purpose=upgrade-verification,run-id=<run_id> \
    [--service-account=<SA_EMAIL>] \
    [--tags=<TAGS>] [--kms-key=<KMS_KEY>] \
    [--container-image=<TARGET_IMAGE_URI>] \
    [--vars=<KEY=VALUE,...>] \
    [--jars=<URIS>] \
    [--metastore-service=<METASTORE_SERVICE>] \
    [--properties=<KEY=VALUE,...>] \
    [--staging-bucket=<TARGET_BUCKET_NAME>]
```

- `--ttl` (e.g. `2h`) unconditionally terminates a runaway batch. Set it to about 2–3 times the source batch's run time.
-   `--staging-bucket` takes a bucket name, not a `gs://` path. Use it on
    1.x/2.x runtimes so that dependencies and driver output stay in your bucket;
    3.x and 4.x manage staging internally (omit `--staging-bucket`).
-   `<JOB_ARGS>`: the job arguments gathered in V1, in their original order and
    with output paths redirected; if there are none, leave out `--` as well.
    Write each argument as its own single-quoted shell token so the shell
    doesn't split or expand it (write a single quote inside an argument as
    `'\''`). For example, source `args` of
    `["--date=2026-10-01", "--output=gs://prod/curated/rollup"]` become `--
    '--date=2026-10-01'
    '--output=<target_path>/test-output_<app_id>_<run_id>_temp/rollup'`.

## V3. Monitor and confirm the result

-   The submit command streams the driver output until the batch finishes. If
    you used `--async` or lost the stream, run `gcloud dataproc batches wait
    upg-verify-<run_id> --project=<PROJECT_ID> --region=<REGION>`.
- Confirm the final state:

    ```bash
    gcloud dataproc batches describe upg-verify-<run_id> \
        --project=<PROJECT_ID> \
        --region=<REGION> \
        --format="value(state,stateMessage)"
    ```

    Verification passes only if the state is `SUCCEEDED` and the expected test
    output exists under `<target_path>/test-output_<app_id>_<run_id>_temp/`.
- If the batch fails, read the driver output:

    ```bash
    gcloud logging read \
        'resource.type="cloud_dataproc_batch" AND resource.labels.batch_id="upg-verify-<run_id>" AND logName="projects/<PROJECT_ID>/logs/dataproc.googleapis.com%2Foutput"' \
        --project=<PROJECT_ID> \
        --limit=200
    ```

    Runtime 3.x and 4.x log messages are in `jsonPayload`; 1.x/2.x messages are
    in `textPayload`.

## V4. Clean up

> [!CAUTION] A running batch is billed until it finishes. If you stop monitoring
> before the batch reaches a terminal state, cancel **only** the batch ID(s)
> created for this `<run_id>` (never cancel batches belonging to other
> concurrent runs): `gcloud dataproc batches cancel upg-verify-<run_id>
> --project=<PROJECT_ID> --region=<REGION>`

-   A finished batch uses no compute. Keep it, so that its details and logs stay
    available for the report, unless the user asks you to delete it (`gcloud
    dataproc batches delete upg-verify-<run_id> --project=<PROJECT_ID>
    --region=<REGION> --quiet`).
-   Leave the staged `_temp` code (`verify_<app_id>_<run_id>_temp/`, if
    created), test output, local working copy (`src_<app_id>_<run_id>_temp/`),
    and local upgrade report in place and list them in the report; delete them
    only if the user asks.
