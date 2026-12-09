# Event-Log-Driven Synthetic Data Generation Guide

How to generate **event-log-calibrated synthetic input datasets** in Step 2
using `<skill_dir>/scripts/synthesize_from_event_log.py` when production input
datasets are inaccessible (for example, in test or staging environments) or when
the user asks to generate synthetic test data at a target size (`1mb`, `10mb`,
`100mb`, `1gb`, `10gb`, `100gb`, `1tb`) for upgrade verification.

## Mandatory Spark Event Log Gate

Synthetic data generation **strictly requires a Spark event log** (`.jsonl`,
`.txt`, `.gz`, `.zstd`, or a directory/`gs://` prefix of event logs) recorded
from a run of the source workload:

-   **Never fabricate schemas or cardinalities without an event log.** If the
    user asks for synthetic data generation and hasn't supplied a Spark event
    log (and none can be read from the source job/batch's `spark.eventLog.dir`),
    **stop before Step 2** and ask the user for the Spark event log path or
    `gs://` URI.
-   **Never borrow an unrelated job's event log or recursively crawl shared
    buckets.** Check ONLY the user-provided event-log path or the source
    job/batch's configured `spark.eventLog.dir` — do NOT recursively list or
    download unrelated job-history directories across a shared GCS bucket.
    Verify that the event log's extracted `source_tables` match the target
    workload's actual source paths and schemas, and never manually rewrite
    generated I/O shim routes to bridge mismatched bucket URIs; if no matching
    event log exists for this workload, stop immediately and ask the user for
    one.
-   If the user has access to test inputs and does not need synthetic data
    generation, use `cluster_verifications.md` or `serverless_verifications.md`
    directly.

--------------------------------------------------------------------------------

## S1. Extract Telemetry & Emit Synthetic Data Artifacts

Run `<skill_dir>/scripts/synthesize_from_event_log.py` locally with `uv run` (or
`python3` if `uv` isn't installed) against the user-provided Spark event log
(pass `--source-script=<LOCAL_MAIN_PY>` for PySpark workloads whose input/output
paths are hardcoded in the script):

```bash
uv run <skill_dir>/scripts/synthesize_from_event_log.py \
    --event-log=<EVENT_LOG_PATH_OR_GS_URI> \
    --output-dir=synth_<app_id>_<run_id>_temp \
    --app-id=<app_id> \
    --run-id=<run_id> \
    [--scale=<1mb|10mb|100mb|1gb|10gb|100gb|1tb|FLOAT>] \
    [--min-rows=50] \
    [--no-hazards] \
    [--source-script=<LOCAL_WORKING_MAIN_PY>]
```

-   **Configurable Scale (`--scale`)**:
    -   **Size-targeted mode (recommended)**: Pass `--scale=<SIZE>` with any of
        `1mb`, `10mb`, `100mb`, `1gb`, `10gb`, `100gb`, `1tb` (or any
        `<N>[kb|mb|gb|tb]` literal, e.g. `--scale=100mb`). The script
        distributes the total byte budget across all discovered input tables
        proportionally to their observed event-log byte weights, calculates
        adaptive partition counts (~128 MiB per part file at `>= 128 MiB`,
        scaling cleanly from `1mb` to `1tb`), and embeds a two-point marginal
        on-disk calibration probe in `datagen_<app_id>_<run_id>_temp.py` so
        compressed formats (Parquet/ORC) and text formats (CSV/JSON) closely
        match the requested target size.
    -   **Row-multiplier mode**: Pass `--scale=<FLOAT>` (default `1.0`, e.g.
        `--scale=0.5`) and `--min-rows=<INT>` (default `50`) to scale each
        table's observed event-log scan row count (`base_rows * scale`).
    -   Users can also override `--scale=<VALUE>` (either a size preset or a
        float multiplier) at runtime when submitting
        `datagen_<app_id>_<run_id>_temp.py` on Spark.
-   Exit code `2` indicates a missing, unreadable, or scan-free Spark event
    log—report the exact gate message to the user and ask for a valid Spark
    event log containing the workload's input scans.
-   On exit code `0`, the script writes into `synth_<app_id>_<run_id>_temp/`:
    -   `dataspec_<app_id>_<run_id>_temp.json`: extracted input table schemas
        (from untruncated `SparkPlanInfo.metadata` and formatted plans), storage
        formats, `Union`-propagated join-key domains, `HashAggregate`
        grouping-key cardinalities, filter anchors & selectivities,
        `CAST`/`TRY_CAST` semantic hints, adaptive partition plans, and sink
        contracts.
    -   `datagen_<app_id>_<run_id>_temp.py`: standalone PySpark generator that
        calibrates on-disk bytes per row, harmonizes join-key domains across
        tables, synthesizes relational + upgrade-hazard canary datasets, and
        writes `dataspec.json` and `manifest.json` (recording `target_bytes`,
        `actual_bytes`, `size_ratio`, `rows_written`, and `files_written`).
    -   `<script>_io_shim_<app_id>_<run_id>_temp.py` (when `--source-script` is
        given): non-invasive runtime wrapper that redirects `DataFrameReader`,
        `DataFrameWriter`, and `SparkSession.sql` paths to `_temp` locations
        while leaving the working copy's production paths untouched.

Reuse the mandatory `<run_id>` generated in `SKILL.md` Step 1 across every local
directory, GCS prefix, and GCP resource name so concurrent runs sharing the same
workspace or `<target_path>` never collide. Stage
`datagen_<app_id>_<run_id>_temp.py` and (for PySpark)
`<script>_io_shim_<app_id>_<run_id>_temp.py` alongside the verification code
under `<target_path>/upg-verify_<app_id>_<run_id>_temp/`.

--------------------------------------------------------------------------------

## S2. Generate the Isolated Synthetic Input Dataset

Confirm the full verification plan at Checkpoint 2 (`SKILL.md` rule 5), showing
the synthetic input location, the requested `--scale` (`1mb`–`1tb` or float
multiplier), and the target Spark version.

Submit `datagen_<app_id>_<run_id>_temp.py` on `<target_version>` (Serverless
batch `upg-verify-datagen-<run_id>` or the temporary target cluster
`upg-verify-<run_id>`) to materialize all synthetic input tables under
`<target_path>/synth-input_<app_id>_<run_id>_temp/` (pass `--scale=<SIZE>` such
as `'--scale=100mb'`, or `--scale=<FLOAT>` such as `'--scale=0.5'` for
row-multiplier mode):

```bash
# Serverless example:
gcloud dataproc batches submit pyspark \
    <target_path>/upg-verify_<app_id>_<run_id>_temp/datagen_<app_id>_<run_id>_temp.py \
    --batch=upg-verify-datagen-<run_id> \
    --project=<PROJECT_ID> \
    --region=<REGION> \
    --version=<TARGET_RUNTIME> \
    --subnet=<SUBNET> \
    --ttl=1h \
    --labels=purpose=upgrade-synth-datagen,run-id=<run_id> \
    [--service-account=<SA_EMAIL>] \
    -- '--output-base=<target_path>/synth-input_<app_id>_<run_id>_temp' '--scale=<SCALE>'
```

Confirm `<target_path>/synth-input_<app_id>_<run_id>_temp/manifest.json` exists
and reports `"status": "PASSED"`. Record each table's `rows_written`,
`actual_bytes`, `target_bytes`, and `size_ratio` for the upgrade report.

--------------------------------------------------------------------------------

## S3. Verify the Upgraded Workload on Synthetic Inputs & Check Fidelity

Run the upgraded workload on `<target_version>` against
`<target_path>/synth-input_<app_id>_<run_id>_temp/`, writing outputs to
`<target_path>/test-output_<app_id>_<run_id>_temp/` and recording a Spark event
log under `<target_path>/eventlogs-synth_<app_id>_<run_id>_temp/`:

First, pre-create a `.keep` directory marker for the GCS event-log prefix inside
the run-isolated local directory (never a bare `.keep` in the current working
directory, which collides across concurrent runs; Serverless `3.0+` / Spark
`4.0+` `RollingEventLogFilesWriter` requires `spark.eventLog.dir` to exist
before `SparkContext` starts):

```bash
python3 -c "import os; os.makedirs('synth_<app_id>_<run_id>_temp', exist_ok=True); open('synth_<app_id>_<run_id>_temp/.keep', 'wb').close()"
gcloud storage cp synth_<app_id>_<run_id>_temp/.keep <target_path>/eventlogs-synth_<app_id>_<run_id>_temp/.keep
python3 -c "import os; os.remove('synth_<app_id>_<run_id>_temp/.keep')"
```

For PySpark jobs using the non-invasive I/O shim, pass the shim as the main
PySpark file, include the upgraded script via `--py-files` and `--files`, add
`spark.eventLog.enabled=true,spark.eventLog.dir=<target_path>/eventlogs-synth_<app_id>_<run_id>_temp`
to `--properties`, and pass:

```text
-- '--synth-input-base=<target_path>/synth-input_<app_id>_<run_id>_temp' \
   '--test-output-base=<target_path>/test-output_<app_id>_<run_id>_temp' \
   '--target-script=<SCRIPT_FILENAME>' \
   -- <ORIGINAL_JOB_ARGS>
```

Optionally measure how closely the synthetic run reproduces the source event
log's schemas, storage formats, filter selectivities, and non-vacuous operator
flow:

```bash
uv run <skill_dir>/scripts/synthesize_from_event_log.py \
    --event-log=<ORIGINAL_EVENT_LOG_PATH_OR_GS_URI> \
    --compare-synthetic-log=<target_path>/eventlogs-synth_<app_id>_<run_id>_temp \
    --manifest=<target_path>/synth-input_<app_id>_<run_id>_temp/manifest.json \
    --output-dir=synth_<app_id>_<run_id>_temp \
    --app-id=<app_id> \
    --run-id=<run_id>
```

Delete **only** the temporary verification cluster(s) created for this
`<run_id>` immediately after execution
(`gcloud dataproc clusters delete upg-verify-<run_id> ... --quiet`; never
wildcard-delete `upg-verify-*` clusters belonging to other concurrent runs).
Include the synthetic dataset summary (`manifest.json` table counts, sizes,
`size_ratio`, and fidelity check results if run) in the Step 3 handover report,
while ensuring no `_temp` paths appear in the delivered production code.
