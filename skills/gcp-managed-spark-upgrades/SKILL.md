---
name: gcp-managed-spark-upgrades
description: |
  Upgrades Spark workloads on Google Cloud Managed Service for Apache Spark (formerly known as Dataproc) clusters and Serverless to a newer image or runtime version. Supports static compatibility analysis, code upgrade, build checks against the target version, optional verification runs, event-log-driven synthetic input data generation at configurable scale (1mb to 1tb), and optional pre- and post-upgrade output parity validation using event-log-driven synthetic data.
  Use when:
  - Upgrading Managed Spark versions (major, minor, or sub-minor) or assessing upgrade readiness.
  Example prompt:
  "Upgrade Managed Spark job [job_id] in project [project_id], region [region] to target version [target_version]. Code location: [local path or GCS path]. Target GCS path: [gcs_target_path]"
  Don't use when:
  - Writing new Spark code.
  - Migrating non-Spark workloads (e.g., Hive/Flink to Spark).
  - Troubleshooting a failed Spark job that is not part of an upgrade.

license: Apache-2.0
metadata:
  version: v4
  publisher: google
---

## Scope gate

Supported job types (stop without editing code or creating resources for
unlisted/non-Spark types such as `hiveJob` or `pigJob`, and list supported
types):

-   **PySpark** (`pysparkJob` / `pysparkBatch`):
    [pyspark_analysis.md](references/pyspark_analysis.md).
-   **Scala/Java** (`sparkJob` / `sparkBatch`):
    [scala_analysis.md](references/scala_analysis.md) and/or
    [java_analysis.md](references/java_analysis.md), plus
    [jvm_build_reference.md](references/jvm_build_reference.md) (jars, Java
    runtime, dependencies, packaging, build checks).
-   **Spark SQL** (`sparkSqlJob` / `sparkSqlBatch`):
    [spark_sql_analysis.md](references/spark_sql_analysis.md).

Everything else applies to all supported job types; job-type specifics live in
the analysis references and labeled sections of the other references.

## Terminology

-   **Managed Spark**: Google Cloud Managed Service for Apache Spark (formerly
    Dataproc; `gcloud dataproc …` and many docs URLs still say `dataproc`).
-   **Cluster**: Compute Engine cluster job; **image version** is
    `<major>.<minor>.<sub-minor>-<distro>` (e.g. `2.2.50-debian12`,
    `4.0.0-debian13`).
-   **Serverless**: Serverless batch; **runtime version** is `<major>.<minor>`
    only (e.g. `2.2`, `4.0`; sub-minors cannot be pinned).
-   **Job type / Track**: Workload type from the type-specific field (see scope
    gate); track is `<major>.<minor>` (may map to different Spark versions on
    clusters vs. Serverless).
-   **`<skill_dir>`**: Directory containing this `SKILL.md`; script paths below
    are relative to it.
-   **`<app_id>`**: Sanitized job name for temporary paths—lowercased main file
    stem (`.py`, main JAR or main class simple name, `.sql`, or Job/Batch ID if
    inline) with characters outside `a-z`, `0-9`, `_`, `-` replaced by `_` (e.g.
    `daily_orders`, `order-metrics-app`, `monthly_rollup`).
-   **`<run_id>`**: Unique 12-character lowercase alphanumeric per-run ID
    (`HHMMSS` UTC + 6 random hex chars, e.g. `142305a3f91c`), generated **once
    at the start of Step 1** before creating any local, GCS, or GCP artifact so
    concurrent runs never collide:

    ```bash
    python3 -c "import datetime, secrets; print(datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S') + secrets.token_hex(3))"
    ```

    On Step 2.3 retries (up to 3 retries after the initial run), append
    `-r<attempt>` (`-r2`, `-r3`, `-r4`) to GCP cluster or batch IDs and
    `_r<attempt>` (`_r2`, `_r3`, `_r4`) to retried output/event-log GCS
    prefixes.
-   **`<target_path>`**: Target GCS path (`gs://<TARGET_BUCKET>/<prefix>`) for
    run-scoped final deliverables (`<target_path>/<app_id>_<run_id>/`) and
    staged temporary verification artifacts.
-   **Build checks**: Local checks against target language/Spark/Scala versions
    (defined in each job type's reference).
-   **Verification run**: Optional Step 2 GCP run using existing test inputs or
    event-log-calibrated synthetic inputs
    ([synthetic_data_generation.md](references/synthetic_data_generation.md)).
    For pre/post output parity validation, Step 2 runs Baseline Twin and Target
    Twin on identical synthetic inputs and certifies parity
    ([upgrade_validation.md](references/upgrade_validation.md)).

## Rules

1.  **Zero defaults.** Take every input from the user or the source job/batch
    (`describe` or audit logs)—never from local `gcloud` config, env vars, or
    project defaults like `default` network (a user-supplied or source-recorded
    `default` is not a default). Record every input's source in the report.
2.  **Compatibility changes only.** Edit only what the target requires
    (removed/deprecated APIs, dependencies, Spark properties,
    behavior-preserving defaults/casts). Never alter business logic, filters,
    joins, schemas, or production paths. Prefer code fixes over compatibility
    flags (e.g. `spark.sql.legacy.*`); use flags only when code edits cannot
    preserve behavior, and list every flag in the report.
3.  **Edit a local working copy.** Never overwrite source GCS objects or push to
    a Git remote unless asked. If writing to Target GCS path would replace a
    source object or touch production inputs/outputs, ask for another Target GCS
    path first.
4.  **Isolate verification output.** Never write verification outputs to
    production destinations. Always redirect outputs to `<run_id>`-scoped paths
    under `<target_path>`: `<target_path>/test-output_<app_id>_<run_id>_temp/`
    (or for pre/post validation: `synth-input_<app_id>_<run_id>_temp/`,
    `out-source_<app_id>_<run_id>_temp/`, `out-target_<app_id>_<run_id>_temp/`)
    via args/variables/properties when accepted; otherwise submit an I/O shim
    (`<script>_io_shim_<app_id>_<run_id>_temp.py`) or a redirected copy named
    `<name>_<app_id>_<run_id>_temp` (`.py`, `.jar`, `.sql`). Override inherited
    write-path Spark properties (`spark.eventLog.dir`,
    `spark.sql.warehouse.dir`, `spark.sql.streaming.checkpointLocation`,
    `spark.hadoop.fs.gs.temp.dir`) to `<run_id>`-scoped `_temp` prefixes (or
    strip `spark.eventLog.dir` when event logging is unneeded). For non-storage
    targets (BigQuery/Hive/catalogs), ask for a test destination and namespace
    temporary tables with `_<run_id>_temp` (or redirect to isolated Parquet
    sinks during parity validation), never dropping shared tables. Keep
    temporary paths out of the delivered working copy.
5.  **Approvals.** Two checkpoints require approval: applying code changes
    (before Step 1.6) and running paid GCP verification (Step 2.1). A checkpoint
    is approved if the user explicitly requested that action (e.g. "upgrade the
    code" or "execute the full upgrade, verification, and handover workflow")
    **and** all required inputs are valid, or if the user opted to
    **automatically approve** the workflow. Otherwise ask whether to
    auto-approve remaining steps or confirm per checkpoint and wait. Without
    auto-approval, Checkpoint 2 still requires confirming the Step 2.1
    verification config. With auto-approval, apply changes and run valid Step 2
    configs (retries included) without waiting. Auto-approval never relaxes
    input gates, rule 4, or analysis-only scope.
6.  **Temporary names and concurrency isolation.** Every local or GCS temp
    file/directory MUST include both `<app_id>` and `<run_id>`:
    `<name>_<app_id>_<run_id>_temp` (nested files need no extra suffix). Name
    temporary GCP clusters/batches `upg-verify-<run_id>` (or
    `upg-verify-<role>-<run_id>`, plus `-r<attempt>` on retries; lowercase
    letters, digits, hyphens) and attach `--labels=...,run-id=<run_id>`. Cleanup
    MUST delete or cancel **only** resources and local temp directories matching
    this run's `<run_id>`—never wildcard-delete `upg-verify-*` or `*_temp`.
7.  **One token per flag.** Write long options taking values as `--flag=value`
    (e.g. `--version=2.2`) so wrappers never misread standalone `--version`.

## Inputs

-   **Project ID, Region** *(Step 1, required)*: Ask if omitted.
-   **Target GCS path** *(Step 1, required)*: `gs://<bucket>/<prefix>`; ask if
    omitted.
-   **Target version** *(Step 1, required)*: Cluster
    `<major>.<minor>[.<sub-minor>][-<distro>]` (Step 1.4 resolves/validates);
    Serverless `<major>.<minor>` only. Ask if omitted.
-   **Source code location** *(Step 1, required)*: Local path, `gs://…`, or Git
    URL (optional ref/subdir); take from Job/Batch ID or ask.
-   **Source version** *(Step 1, required)*: Cluster
    `<major>.<minor>.<sub-minor>-<distro>`; Serverless `<major>.<minor>`. Take
    from Job/Batch ID or ask.
-   **Job ID / Batch ID** *(optional)*: Never required; supplies source code,
    version, args/properties, and Step 2 inputs when given.
-   **Subnet** *(Step 2, required)*: Take from Job/Batch ID or ask.
-   **Service account** *(Step 2)*: Reuse the source job/batch's VM/workload SA
    (none recorded means default identity—don't ask; see
    [serverless_input_validations.md](references/serverless_input_validations.md#runtime-3x-platform-changes)
    for Serverless 3.x/4.x identity changes). Without a Job/Batch ID, ask
    whether to provide one.
-   **Custom image** *(Cluster Step 2)*: Image URI or `NO` for standard image
    (see
    [cluster_input_validations.md](references/cluster_input_validations.md));
    ask if omitted.
-   **Custom container image** *(Serverless Step 2)*: Required if the source
    batch used one (must be rebuilt for target) or when no Batch ID is given
    (ask, noting `NO` is acceptable for standard runtime).
-   **Spark event log** *(Step 2 for synthetic data / parity validation only)*:
    Local file/dir or `gs://…` (`.jsonl`, `.txt`, `.gz`, `.zstd`). Take from
    `spark.eventLog.dir` if accessible; otherwise stop before Step 2 and
    ask—never fabricate schemas without one.
-   **Synthetic data scale** *(optional, Step 2 synth/parity)*: Size preset
    (`1mb`–`1tb`) or row multiplier (default `1.0`).
-   **Approval preference** *(optional, before Step 1.6)*: Auto-approve vs.
    per-checkpoint confirmation (rule 5).

## Workflow

> [!IMPORTANT]
>
> All GCP operations require active authentication (`gcloud auth login` and
> `gcloud auth application-default login`). On `403` with an active account,
> diagnose missing IAM roles.

Scripts in `<skill_dir>/scripts/` (`resolve_version.py`,
`fetch_migration_notes.py`, `synthesize_from_event_log.py`,
`certify_upgrade_parity.py`) use only the Python stdlib; run with `uv run` (or
`python3` if `uv` is unavailable). `validate_spark_sql.py` requires `pyspark`
and `sqlparse` (run via `uv run --with` or a temporary `pip` venv; see
[spark_sql_analysis.md](references/spark_sql_analysis.md)). Don't read their
source—use the documented commands or `--help`. Follow
[synthetic_data_generation.md](references/synthetic_data_generation.md) for
synthetic data and [upgrade_validation.md](references/upgrade_validation.md) for
pre/post parity validation.

### Step 1: Analyze & Upgrade (mandatory)

1.  **Classify and discover.** Determine deployment (cluster vs. Serverless; ask
    if unclear) and job type, then apply the scope gate.
    -   With a Job/Batch ID (needs Project ID and Region): follow "Discover the
        source" in
        [cluster_input_validations.md](references/cluster_input_validations.md)
        or
        [serverless_input_validations.md](references/serverless_input_validations.md).
        If the job/batch and audit logs are gone, ask for source code location
        and source version.
    -   Without one: infer type from extension (`.py` PySpark;
        `.scala`/`.java`/`.jar` Scala/Java; `.sql`/`.ql` Spark SQL); a Job/Batch
        ID is never required for static analysis/upgrade.
2.  **Input gate.** Step 2 inputs never block Step 1.
    -   **Local source, source version, and target version already available:**
        Do **not** block local analysis, local build checks (Step 1.5), or
        requested local remediation (Step 1.6) if GCP inputs are missing or the
        user instructed not to run `gcloud`. Complete local analysis/build
        checks first, and in your response: (a) ask without defaults (rule 1)
        for every missing mandatory input—`Target Project ID`, `Target Region`,
        `Temporary GCS staging location`, `Target GCS bucket`
        (`Target GCS path`), `Subnet`, and `Custom image URI` (clusters, `NO`
        acceptable) or `Custom container image` (Serverless without Batch ID,
        `NO` acceptable); (b) if a cluster source version is only
        `<major>.<minor>` without a Job ID, note that
        `<major>.<minor>.<sub-minor>-<distro>` is needed for exact component
        deltas while finishing track-level analysis; (c) note that Step 2 GCP
        verification is optional and a Job/Batch ID is not required for static
        analysis/upgrade.
    -   **GCP discovery or GCP commands needed:** `Project ID`, `Region`,
        `Target GCS path`, `Target version`, `Source code location`, and
        `Source version` must be supplied and pass deployment validation checks
        (skip `gcloud` checks if instructed not to run `gcloud`); stop and ask
        if any required input is missing/inaccessible.
3.  **Get a local working copy** (rules 3, 6). Generate `<run_id>` first before
    creating any local directory or GCS artifact.

    -   **Local path:** Confirm it exists. Create a run-scoped working branch
        `spark-upgrade-<target_version>-<run_id>` if inside a Git repo (outside
        evaluation/staging workspaces). In Step 1.6, apply fixes directly to the
        user-specified local file (keeping production paths intact).
    -   **GCS path:** Download the main file and all referenced code/auxiliary
        files (`pythonFileUris`, `fileUris`, `archiveUris`, `mainJarFileUri`,
        `jarFileUris`, `queryFileUri`—or save inline `queryList.queries` to
        `src_<app_id>_<run_id>_temp/<app_id>.sql`) into
        `src_<app_id>_<run_id>_temp/` with `gcloud storage cp -r`; carry
        `fileUris` to Step 2.
    -   **Git URL:** Clone, check out `<REF>`, and create the working branch:

        ```bash
        git clone <REPO_URL> <repo_name>_<app_id>_<run_id>_temp
        git -C <repo_name>_<app_id>_<run_id>_temp checkout <REF>
        git -C <repo_name>_<app_id>_<run_id>_temp checkout -b spark-upgrade-<target_version>-<run_id>
        ```
    -   Confirm source files and dependency manifests are present; if Git and
        GCS copies both exist and differ, ask which is authoritative.
4.  **Resolve versions.**

    -   **Target version:** Run `resolve_version.py` (never run it on the source
        version):

        ```bash
        uv run <skill_dir>/scripts/resolve_version.py --type=cluster --version=<target_version> --distro=<distro_or_family>
        uv run <skill_dir>/scripts/resolve_version.py --type=serverless --version=<major.minor>
        ```

        -   Cluster: pass user target distro or source OS family (e.g.
            `--distro=ubuntu` for `2.0.85-ubuntu18`); ask if unknown. See
            [cluster_input_validations.md](references/cluster_input_validations.md#target-image-version).
            Pin the resolved version in Step 2.
        -   Serverless: confirms `<major>.<minor>` exists (no sub-minor
            pinning).
    -   Map source/target to Spark and component versions via
        [spark_migration_reference.md](references/spark_migration_reference.md#version-to-spark-mapping)
        and
        [Component Versions](references/spark_migration_reference.md#component-versions).
5.  **Scan and run baseline build checks.**

    -   Scan code, manifests, properties, and args using the job type's analysis
        reference and
        [spark_migration_reference.md](references/spark_migration_reference.md)
        (`fetch_migration_notes.py`, Java runtime, connectors, GPU/RAPIDS). For
        cluster image `4.0` targets, also report
        [Image 4.0 platform changes](references/cluster_input_validations.md#image-40-platform-changes).
        For Serverless 1.x/2.x → 3.x/4.x, also report
        [Runtime 3.x platform changes](references/serverless_input_validations.md#runtime-3x-platform-changes);
        for Serverless `4.0` targets, also report
        [Runtime 4.0 platform changes](references/serverless_input_validations.md#runtime-40-platform-changes).
    -   Run baseline build checks
        ([pyspark_analysis.md](references/pyspark_analysis.md#4-build-checks-against-the-target-version),
        [jvm_build_reference.md](references/jvm_build_reference.md#5-build-checks-against-the-target-version),
        or
        [spark_sql_analysis.md](references/spark_sql_analysis.md#4-build-checks-against-the-target-version));
        record failures as findings and note output paths (rule 4).
    -   Present deltas, `file:line` findings, build results, and planned edits.
        Go to Step 3 for analysis-only; otherwise proceed to Step 1.6 once
        checkpoint 1 is approved (rule 5).
6.  **Upgrade and build against the target.**

    -   Apply compatibility edits (rule 2) and re-run build checks, fixing
        failures up to 3 attempts (if still failing, skip Step 2 and report in
        Step 3).
    -   If Step 2 was not requested or auto-approved, summarize results, offer
        Step 2, and list missing Step 2 inputs; if declined, go to Step 3.

### Step 2: Verify on GCP (optional)

Run only when requested, accepted in Step 1.6, or auto-approved (rule 5).

1.  **Verification gate.** Validate Subnet, Service account, Custom image
    (clusters), and Custom container image (if source batch used one) per the
    deployment's input-validation reference. Without a Job/Batch ID, also ask
    for entry point, args, Spark properties, dependencies, and (clusters)
    machine types/worker count. For synthetic data generation or pre/post parity
    validation, a readable **Spark event log** is mandatory—if
    missing/undiscoverable or `synthesize_from_event_log.py` exits `2`, stop and
    ask without guessing schemas. Obtain checkpoint 2 approval on the full V1
    config before creating resources.
2.  **Run** verification:
    -   Standard run:
        [cluster_verifications.md](references/cluster_verifications.md) or
        [serverless_verifications.md](references/serverless_verifications.md).
    -   Synthetic input data:
        [synthetic_data_generation.md](references/synthetic_data_generation.md)
        (`synthesize_from_event_log.py` at requested `--scale`).
    -   Pre/post output parity validation:
        [upgrade_validation.md](references/upgrade_validation.md) (Baseline Twin
        and Target Twin on identical synthetic inputs, certified via
        `certify_upgrade_parity.py` across `G0.1`–`G0.4` and `C1`–`C10`).
3.  **Debug.** On failure, inspect driver logs or the certification scorecard
    for class-loading/linkage, Java version, duplicate connector, SQL/Catalyst,
    serialization, Python import, GPU/RAPIDS, or parity regressions (see
    `V-Val 3` in [upgrade_validation.md](references/upgrade_validation.md)).
    Fix, rebuild, and retry with an attempt-suffixed cluster/batch ID (`-r2`,
    `-r3`, `-r4`) and fresh attempt-suffixed output and event-log GCS prefixes
    (`_r2_temp`, `_r3_temp`, `_r4_temp`) so failed-attempt artifacts never
    pollute retries (up to 3 retries after the initial run).
4.  **Clean up** per the verification reference.

### Step 3: Handover (mandatory)

1.  **Confirm production paths are untouched.** Diff original vs. final code:
    compatibility changes only, no `_temp` paths or test-only logic.
2.  **Write the report**
    (`<app_id>_<source_version>_<target_version>_<run_id>_spark_upgrade_report.md`,
    secrets redacted) covering: `<run_id>` and final delivery URI; inputs and
    their sources; source/target version and component deltas plus assumptions;
    `file:line` findings/changes and any legacy flags; Spark migration guides
    checked (or not checked); build-check results ("not run" + reason if
    skipped); verification results ("not run", `manifest.json` sizes, and full
    `G0.1`–`G0.4`/`C1`–`C10` parity scorecard if run); recommended production
    config and deployment steps; and any remaining `_temp` resources for this
    `<run_id>`.
3.  **Deliver** to a run-isolated prefix under Target GCS path
    (`<target_path>/<app_id>_<run_id>/`, via `gcloud storage cp`): final code
    preserving relative layout (PySpark main + deps; Scala/Java source + build
    files + clean-named release JAR from `dist_<app_id>_<run_id>_temp/` when
    build passed—see
    [jvm_build_reference.md](references/jvm_build_reference.md#6-verification-and-handover);
    Spark SQL `.sql` + rebuilt UDF/SerDe JARs) and the report—you MUST NOT
    upload any `*_temp*` verification files or directories (such as
    `verify_<app_id>_<run_id>_temp/` or `*_temp.*` artifacts) to
    `<target_path>/<app_id>_<run_id>/`. Delete only this run's
    `migration_notes_<app_id>_<run_id>_temp/` after writing the report; keep
    `src_<app_id>_<run_id>_temp/` (or local files),
    `verify_<app_id>_<run_id>_temp/` (if created),
    `synth_<app_id>_<run_id>_temp/` (if created), `dist_<app_id>_<run_id>_temp/`
    (if created), and the local report unless asked to delete. For
    analysis-only, upload only the report. For Git sources, leave changes on
    `spark-upgrade-<target_version>-<run_id>` (don't push unless asked) and name
    the branch in the report.

## Definition of Done

-   [ ] **Inputs:** Scope gate passed; Step 1 inputs supplied/discovered,
    checked, and recorded with sources, and `<run_id>` generated.
-   [ ] **Upgrade** *(unless analysis-only)*: Compatibility-only edits applied;
    target build checks pass (or reported "not run" with reason).
-   [ ] **Verification** *(if Step 2 ran)*: Ran on target (pinned full image on
    clusters) with `<run_id>`-isolated inputs/outputs/properties, `CERTIFIED` if
    parity validation ran, temporary clusters for this `<run_id>` deleted, no
    active verification batches for this `<run_id>`.
-   [ ] **Handover:** Diff confirms production paths untouched; report (and
    final code, unless analysis-only) uploaded to
    `<target_path>/<app_id>_<run_id>/`.

## IAM Requirements

-   **Discovery & Storage (Step 1):** Cluster & Serverless:
    `roles/dataproc.viewer`, `roles/storage.objectViewer` on target/code
    buckets, `roles/logging.viewer` (audit-log fallback).
-   **Verification (Step 2):** Cluster user: `roles/dataproc.editor`,
    `roles/iam.serviceAccountUser` (VM SA), `roles/storage.objectUser`; VM SA:
    `roles/dataproc.worker` + data roles. Serverless 1.x/2.x user:
    `roles/dataproc.editor`, `roles/iam.serviceAccountUser`; workload SA:
    `roles/dataproc.worker`, `roles/storage.objectAdmin` + data roles.
    Serverless 3.x/4.x user: `roles/dataproc.serverlessEditor` + data roles (or
    `roles/iam.serviceAccountUser` with custom SA holding
    `roles/dataproc.serverlessNode` + data roles).
-   **Delivery (Step 3):** Cluster & Serverless: `roles/storage.objectUser` on
    Target GCS bucket.
