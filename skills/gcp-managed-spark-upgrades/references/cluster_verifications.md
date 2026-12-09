# Managed Spark Cluster Verification Guide

How to run the optional verification (SKILL.md Step 2) for a cluster job: a temporary cluster on the target image runs the upgraded job with redirected output, and is then deleted. Start only after the Step 2 gate in SKILL.md passes.

> [!NOTE]
>
> When the user asks for pre- and post-upgrade output parity validation, follow
> [upgrade_validation.md](upgrade_validation.md) (generating event-log-driven
> synthetic inputs via
> [synthetic_data_generation.md](synthetic_data_generation.md)) alongside the
> cluster flag rules below. When only synthetic input data generation is
> requested, follow
> [synthetic_data_generation.md](synthetic_data_generation.md).

## V1. Gather and confirm the configuration

- **Project and region:** `--project=<PROJECT_ID> --region=<REGION>`.
- **Image:** `--image-version=<RESOLVED_IMAGE_VERSION>`, the full version from SKILL.md Step 1.4 (e.g. `2.2.88-debian12`). Don't pass a bare track such as `2.2` or `2.2-debian12`: the cluster would get whichever sub-minor is current when it's created, which may differ from the version you analyzed and report. With a custom image, pass `--image=<CUSTOM_IMAGE_URI>` **instead**: `gcloud` accepts only one of `--image` and `--image-version`. Custom image guide: https://docs.cloud.google.com/managed-spark/docs/guides/images
- **Subnet:** `--subnet=<SUBNET>`, checked as described in `cluster_input_validations.md`.
- **Service account:** `--service-account=<SA_EMAIL>` if the source cluster used one or the user gave one.
-   **Metastore:** `--dataproc-metastore=<METASTORE_SERVICE>` if the source
    cluster attached a Dataproc Metastore service
    (`config.metastoreConfig.dataprocMetastoreService`).
-   **Hardware:** match the source cluster's machine types, worker count, disks,
    and accelerators (on image `4.0`, GPU clusters require `4.0.x-ml-ubuntu24`).
-   **Optional components:** carry forward `--optional-components=<COMPONENTS>`,
    excluding components unsupported on the target image (e.g. `HUDI` on image
    `4.0`; pre-installed `ICEBERG` and `DELTA` still require explicit
    activation).
-   **Cluster properties and initialization actions:** carry forward the source
    cluster's (e.g. `dataproc:pip.packages`, Conda settings, GPU or RAPIDS
    initialization actions), with the Step 1 compatibility changes applied (e.g.
    the target `rapids-version` metadata, connector metadata from "Connectors"
    in `spark_migration_reference.md`, and for Scala/Java, leaving out
    initialization actions that copied jars into Spark's directories, as section
    3 of `jvm_build_reference.md` describes).
-   **Job settings:** the source job's entry point, arguments, properties, and
    dependency flags (for PySpark: `--py-files`, `--jars`, `--files`,
    `--archives`; for Scala/Java: `--jar=<MAIN_JAR>` if the source job set
    `mainJarFileUri`, or `--class=<MAIN_CLASS>` with its jar in `--jars` if it
    set `mainClass`, plus `--jars`, `--files`, `--archives`; for Spark SQL:
    `--file=<SQL_SCRIPT_URI>`, `--params=<KEY=VALUE,...>`, `--jars`), with the
    Step 1 changes applied. Isolate inherited write-path Spark properties so
    concurrent or verification runs never write to production or collide: strip
    `spark.eventLog.dir` (or redirect it to a `<run_id>`-scoped `_temp` prefix
    when event logging is required), and override any inherited
    `spark.sql.warehouse.dir`, `spark.sql.streaming.checkpointLocation`, or
    `spark.hadoop.fs.gs.temp.dir` to `<run_id>`-scoped `_temp` prefixes under
    `<target_path>`.
-   **Staged code:** if the job's output paths are hardcoded in the script or
    code (rather than passed via CLI arguments or `--params`), create a separate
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
    initial run, `<attempt>` = `2`, `3`, `4`), use fresh attempt-suffixed output
    and event-log prefixes (`test-output_<app_id>_<run_id>_r<attempt>_temp/`).

**Confirm before you create the cluster (checkpoint 2).** Show the user every value above and where each came from (SKILL.md rule 1). Ask them to confirm the configuration or say what to change, e.g. fewer workers to lower the cost. Apply any changes, and re-check changed inputs as `cluster_input_validations.md` describes. Retries (SKILL.md Step 2.3) reuse the confirmed configuration; ask again only if a fix needs a different one. If the user asked to automatically approve the workflow (SKILL.md rule 5), show the configuration and continue without waiting, here and on retries.

## V2. Create the temporary cluster

Name the cluster `upg-verify-<run_id>` (max 54 chars; lowercase letters, digits,
hyphens; append `-r<attempt>` if recreating on a retry) and attach
`run-id=<run_id>` in `--labels` so concurrent runs never collide or delete each
other's clusters:

```bash
gcloud dataproc clusters create upg-verify-<run_id> \
    --project=<PROJECT_ID> \
    --region=<REGION> \
    --image-version=<RESOLVED_IMAGE_VERSION> \
    --subnet=<SUBNET> \
    --labels=purpose=upgrade-verification,run-id=<run_id> \
    [--service-account=<SA_EMAIL>] \
    [--dataproc-metastore=<METASTORE_SERVICE>] \
    [--master-machine-type=<TYPE>] [--worker-machine-type=<TYPE>] [--num-workers=<N>] \
    [--master-accelerator=type=<GPU_TYPE>,count=<N>] [--worker-accelerator=type=<GPU_TYPE>,count=<N>] \
    [--optional-components=<COMPONENTS>] \
    [--initialization-actions=<URIS>] [--metadata=<KEY=VALUE,...>] \
    [--properties=<PREFIX:PROPERTY=VALUE,...>]
```

## V3. Submit the job and confirm the result

Submit with the `gcloud dataproc jobs submit` subcommand for the job type,
keeping the cluster, project, region, label, and output redirection shown here.
Omit `--id` (let Dataproc generate a unique job UUID) or include `<run_id>` and
the retry suffix so concurrent submissions never collide.

For PySpark (using the `_temp` script copy if outputs were hardcoded in the
script):

```bash
gcloud dataproc jobs submit pyspark <STAGED_VERIFY_SCRIPT_GCS_URI> \
    --cluster=upg-verify-<run_id> \
    --project=<PROJECT_ID> \
    --region=<REGION> \
    --labels=purpose=upgrade-verification,run-id=<run_id> \
    [--py-files=<URIS>] [--jars=<URIS>] [--files=<URIS>] [--archives=<URIS>] \
    [--properties=<KEY=VALUE,...>] \
    [-- <JOB_ARGS>]
```

For Scala/Java:

```bash
gcloud dataproc jobs submit spark \
    --jar=<STAGED_VERIFY_JAR_GCS_URI> \
    --cluster=upg-verify-<run_id> \
    --project=<PROJECT_ID> \
    --region=<REGION> \
    --labels=purpose=upgrade-verification,run-id=<run_id> \
    [--jars=<URIS>] [--files=<URIS>] [--archives=<URIS>] \
    [--properties=<KEY=VALUE,...>] \
    [-- <JOB_ARGS>]
```

-   If the source job set `mainClass` instead of `mainJarFileUri`, replace
    `--jar=<STAGED_VERIFY_JAR_GCS_URI>` with `--class=<MAIN_CLASS>`, and put the
    staged jar first in `--jars`
    (`--jars=<STAGED_VERIFY_JAR_GCS_URI>[,<OTHER_URIS>]`, or keep the
    `file:///usr/lib/...` URI if `mainClass` runs an image-provided jar per
    `jvm_build_reference.md`, section 1): the command takes exactly one of
    `--jar` and `--class`, and no positional jar.

For Spark SQL (using the `_temp` SQL file copy if outputs were hardcoded in the
script, or redirecting output path variables in `--params`):

```bash
gcloud dataproc jobs submit spark-sql \
    --file=<STAGED_VERIFY_SQL_GCS_URI> \
    --cluster=upg-verify-<run_id> \
    --project=<PROJECT_ID> \
    --region=<REGION> \
    --labels=purpose=upgrade-verification,run-id=<run_id> \
    [--params=<KEY=VALUE,...>] \
    [--jars=<URIS>] \
    [--properties=<KEY=VALUE,...>]
```

-   `<JOB_ARGS>`: the job arguments gathered in V1, in their original order and
    with output paths redirected; if there are none, leave out `--` as well.
    Write each argument as its own single-quoted shell token so the shell
    doesn't split or expand it (write a single quote inside an argument as
    `'\''`). For example, source `args` of
    `["--date=2026-10-01", "--output=gs://prod/curated/rollup"]` become `--
    '--date=2026-10-01'
    '--output=<target_path>/test-output_<app_id>_<run_id>_temp/rollup'`.
- The command prints the job ID and streams the driver output until the job finishes. If the stream is lost, run `gcloud dataproc jobs wait <JOB_ID> --project=<PROJECT_ID> --region=<REGION>`.
-   Verification passes only if `gcloud dataproc jobs describe <JOB_ID>
    --project=<PROJECT_ID> --region=<REGION> --format="value(status.state)"`
    returns `DONE` and the expected test output exists under
    `<target_path>/test-output_<app_id>_<run_id>_temp/`.
- If the job fails, its driver output is at the `driverOutputResourceUri` shown by `gcloud dataproc jobs describe`.

## V4. Clean up

> [!CAUTION] A cluster is billed until it is deleted. Delete **only** the
> temporary cluster(s) created for this `<run_id>` once the job finishes
> successfully or after 3 retries (SKILL.md Step 2.3)—never wildcard-delete
> `upg-verify-*` clusters belonging to other concurrent runs: `gcloud dataproc
> clusters delete upg-verify-<run_id> --project=<PROJECT_ID> --region=<REGION>
> --quiet` (`--quiet` skips the interactive confirmation prompt).

Leave the staged `_temp` code (`verify_<app_id>_<run_id>_temp/`, if created),
test output, local working copy (`src_<app_id>_<run_id>_temp/`), and local
upgrade report in place and list them in the report; delete them only if the
user asks.
