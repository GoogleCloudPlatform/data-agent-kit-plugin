# Pre- and Post-Upgrade Data & Parity Validation Guide

How to run **Pre- and Post-Upgrade Validation** (Baseline Twin on
`<source_version>` vs. Target Twin on `<target_version>`) in Step 2 using
event-log-driven synthetic input data
([synthetic_data_generation.md](synthetic_data_generation.md)) and
`<skill_dir>/scripts/certify_upgrade_parity.py` to certify structural, semantic,
and operational output parity (`G0.1`–`G0.4` and `C1`–`C10`).

## Prerequisite: Event-Log-Driven Synthetic Input Data

Pre- and post-upgrade output parity validation always runs against isolated
synthetic input datasets generated from a historical Spark event log of the
source workload:

-   Follow [synthetic_data_generation.md](synthetic_data_generation.md) (Steps
    S1–S2): enforce the mandatory historical Spark event log gate (stop and ask
    if no readable Spark event log is available; never fabricate schemas or
    borrow unrelated jobs' logs), extract schemas, join keys, and selectivities
    with `synthesize_from_event_log.py` at the requested scale
    (`--scale=1mb|10mb|100mb|1gb|10gb|100gb|1tb` or `--scale=<FLOAT>`), and
    materialize isolated synthetic inputs under
    `<target_path>/synth-input_<app_id>_<run_id>_temp/`.
-   Confirm `<target_path>/synth-input_<app_id>_<run_id>_temp/manifest.json`
    exists and reports `"status": "PASSED"` before proceeding to V-Val 1.

--------------------------------------------------------------------------------

## V-Val 1. Execute Pre-Upgrade (Baseline Twin) & Post-Upgrade (Target Twin)

Confirm the full verification plan at Checkpoint 2 (`SKILL.md` rule 5), showing
the synthetic input location, the requested `--scale`, the Pre-Upgrade Baseline
Twin (`<source_version>` + original code), and the Post-Upgrade Target Twin
(`<target_version>` + upgraded code).

Reuse the same mandatory `<run_id>` from Step 1 across every local file,
directory, GCS prefix, and GCP resource name. First, pre-create `.keep`
directory markers for both GCS event-log prefixes using an empty file inside the
run-isolated directory (never bare `.keep` in CWD or Unix-only `/dev/null`;
Serverless `3.0+` / Spark `4.0+` `RollingEventLogFilesWriter` requires
`spark.eventLog.dir` to exist before `SparkContext` starts):

```bash
python3 -c "import os; os.makedirs('synth_<app_id>_<run_id>_temp', exist_ok=True); open('synth_<app_id>_<run_id>_temp/.keep', 'wb').close()"
gcloud storage cp synth_<app_id>_<run_id>_temp/.keep <target_path>/eventlogs-source_<app_id>_<run_id>_temp/.keep
gcloud storage cp synth_<app_id>_<run_id>_temp/.keep <target_path>/eventlogs-target_<app_id>_<run_id>_temp/.keep
python3 -c "import os; os.remove('synth_<app_id>_<run_id>_temp/.keep')"
```

1.  **Pre-Upgrade Baseline Twin (`<source_version>` + original un-upgraded
    code)**:
    -   Inputs: `<target_path>/synth-input_<app_id>_<run_id>_temp/`.
    -   Outputs: redirect to `<target_path>/out-source_<app_id>_<run_id>_temp/`
        (via `<script>_io_shim_<app_id>_<run_id>_temp.py` from
        `synthetic_data_generation.md` for PySpark, or redirected CLI
        arguments/properties/temporary `_temp` artifacts). Never modify the
        working copy's production paths.
    -   Enable event logging by adding to `--properties`:
        `spark.eventLog.enabled=true,spark.eventLog.dir=<target_path>/eventlogs-source_<app_id>_<run_id>_temp`
    -   Use resource ID `upg-verify-src-<run_id>` with
        `--labels=purpose=upgrade-validation,run-id=<run_id>` (delete only this
        run's temporary source cluster immediately once the job finishes).
2.  **Post-Upgrade Target Twin (`<target_version>` + upgraded code)**:
    -   Inputs: the **exact same** synthetic dataset at
        `<target_path>/synth-input_<app_id>_<run_id>_temp/`.
    -   Outputs: redirect to `<target_path>/out-target_<app_id>_<run_id>_temp/`.
    -   Enable event logging by adding to `--properties`:
        `spark.eventLog.enabled=true,spark.eventLog.dir=<target_path>/eventlogs-target_<app_id>_<run_id>_temp`
    -   Use resource ID `upg-verify-tgt-<run_id>` with
        `--labels=purpose=upgrade-validation,run-id=<run_id>`.

For PySpark workloads using the non-invasive I/O shim from
`synthetic_data_generation.md`, pass the shim as the main PySpark file, include
the target script (original for Baseline Twin, upgraded for Target Twin) via
`--py-files` and `--files`, and pass:

```text
-- '--synth-input-base=<target_path>/synth-input_<app_id>_<run_id>_temp' \
   '--test-output-base=<target_path>/out-<source|target>_<app_id>_<run_id>_temp' \
   '--target-script=<SCRIPT_FILENAME>' \
   -- <ORIGINAL_JOB_ARGS>
```

--------------------------------------------------------------------------------

## V-Val 2. Run Distributed Sink Comparison & C1–C10 Certification

1.  **Emit the distributed PySpark sink comparator**:

    ```bash
    uv run <skill_dir>/scripts/certify_upgrade_parity.py \
        --dataspec=synth_<app_id>_<run_id>_temp/dataspec_<app_id>_<run_id>_temp.json \
        --emit-spark-parity-job=synth_<app_id>_<run_id>_temp/parity_check_<app_id>_<run_id>_temp.py
    ```

2.  **Stage and run `parity_check_<app_id>_<run_id>_temp.py` on
    `<target_version>`** (`upg-verify-parity-<run_id>`, or on the target
    verification cluster `upg-verify-tgt-<run_id>` before deleting it):

    ```bash
    gcloud storage cp synth_<app_id>_<run_id>_temp/parity_check_<app_id>_<run_id>_temp.py \
        <target_path>/upg-verify_<app_id>_<run_id>_temp/parity_check_<app_id>_<run_id>_temp.py

    gcloud dataproc batches submit pyspark \
        <target_path>/upg-verify_<app_id>_<run_id>_temp/parity_check_<app_id>_<run_id>_temp.py \
        --batch=upg-verify-parity-<run_id> \
        --project=<PROJECT_ID> \
        --region=<REGION> \
        --version=<TARGET_RUNTIME> \
        --subnet=<SUBNET> \
        --ttl=1h \
        --labels=purpose=upgrade-parity-check,run-id=<run_id> \
        [--service-account=<SA_EMAIL>] \
        [--jars=<URIS>] \
        [--properties=<KEY=VALUE,...>] \
        [--staging-bucket=<TARGET_BUCKET_NAME>] \
        -- '--baseline-output=<target_path>/out-source_<app_id>_<run_id>_temp' \
           '--target-output=<target_path>/out-target_<app_id>_<run_id>_temp' \
           '--results-uri=<target_path>/upg-verify_<app_id>_<run_id>_temp/sink_parity_results.json'
    ```

    Carry forward format `--jars`/`--properties` from V1 when comparing Delta or
    Avro sinks, and pass `--staging-bucket=<TARGET_BUCKET_NAME>` on Serverless
    1.x/2.x targets (per
    [serverless_verifications.md](serverless_verifications.md)).

    *(For local smoke/unit runs where outputs are local JSON/CSV/Text,
    `certify_upgrade_parity.py` can compare `--baseline-output` and
    `--target-output` directly without `--parity-results`.)*

3.  **Certify Pre-Flight Non-Vacuity (`G0.1`–`G0.4`) and Multi-Axis Parity
    (`C1`–`C10`)**:

    ```bash
    uv run <skill_dir>/scripts/certify_upgrade_parity.py \
        --dataspec=synth_<app_id>_<run_id>_temp/dataspec_<app_id>_<run_id>_temp.json \
        --manifest=<target_path>/synth-input_<app_id>_<run_id>_temp/manifest.json \
        --parity-results=<target_path>/upg-verify_<app_id>_<run_id>_temp/sink_parity_results.json \
        --baseline-event-log=<target_path>/eventlogs-source_<app_id>_<run_id>_temp \
        --target-event-log=<target_path>/eventlogs-target_<app_id>_<run_id>_temp \
        --report-json=synth_<app_id>_<run_id>_temp/certification_scorecard.json \
        --report-md=synth_<app_id>_<run_id>_temp/certification_report.md
    ```

4.  **Certification Contract**:

    -   **Pre-Flight Gates**: `G0.1` (synthetic spec & storage conformance,
        verifying `manifest.json` status `PASSED` and non-zero rows across all
        dataspec tables) and `G0.2` (operator & sink non-vacuity—confirming
        scans, filters, joins, and sinks processed `> 0` rows so two empty runs
        never produce a false `0 == 0` pass) are **hard blockers**. `G0.3`
        (selectivity & scale fidelity) and `G0.4` (upgrade-hazard canary
        coverage) are advisory.
    -   **Blocking Parity Checks (`C1`–`C6`, `C8`–`C9`)**:
        -   `C1`: Schema, data types, `Decimal(p, s)` precision/scale, and
            nullability parity.
        -   `C2`: Sink and partition directory completeness.
        -   `C3`: Exact row count parity across deterministic sinks.
        -   `C4`: Column-level minimalist invariants (`null_count`, `nan_count`
            with `NULL != NaN`, `inf_count`, `distinct_count`, `min`, `max`,
            `sum`/`mean`).
        -   `C5`: Order-invariant float-tolerant multiset equality (`1e-6`
            `FLOAT`, `1e-9` `DOUBLE`, `1e-12` `atol`, nested `Map` key sorting,
            `Array`/`Struct` canonicalization).
        -   `C6`: Conditional positional row order when top-level `ORDER BY` /
            `Sort` is present.
        -   `C8`: Zero failed tasks and zero abnormal/OOM executor removals on
            target.
        -   `C9`: Non-zero target scan flow and zero increase in native fallback
            nodes (advisory `WARN` if `input_records` shifts while `C1`–`C6`
            pass, e.g. from DPP/AQE/pushdown).
    -   **Advisory Checks**: `C7` (explicit volatile column exemptions) and
        `C10` (runtime duration ratio, JVM GC overhead, and disk spill
        guardrails).

--------------------------------------------------------------------------------

## V-Val 3. Remediate Divergences & Clean Up

-   If `certify_upgrade_parity.py` exits `1` (`FAILED`), inspect
    `synth_<app_id>_<run_id>_temp/certification_scorecard.json` to pinpoint the
    failing gate (`C1` decimal/nullability drift, `C4` extra `NULL`s from ANSI
    casts or datetime pattern changes, `C9` native execution fallback, etc.),
    fix the compatibility issue in the working copy, rebuild if needed,
    pre-create the `.keep` directory marker at the new retry event-log prefix
    `<target_path>/eventlogs-target_<app_id>_<run_id>_r<attempt>_temp/.keep`
    using the same run-isolated command from V-Val 1 (required on Serverless
    `3.0+` / Spark `4.0+` so `RollingEventLogFilesWriter` does not fail at
    `SparkContext` startup), re-run the Target Twin + comparator with fresh
    attempt-suffixed IDs and paths (`upg-verify-tgt-<run_id>-r<attempt>`,
    `upg-verify-parity-<run_id>-r<attempt>`,
    `out-target_<app_id>_<run_id>_r<attempt>_temp/`,
    `eventlogs-target_<app_id>_<run_id>_r<attempt>_temp/`, and
    `sink_parity_results_r<attempt>.json`, where `<attempt>` is `2`, `3`, `4`
    for up to 3 retries after the initial run) while keeping the original
    Baseline Twin outputs and event logs unchanged, and re-certify with the
    new retry prefixes/URIs so failed-attempt logs and outputs never
    contaminate `C8` or `parse_event_log`.
-   Delete **only** the temporary verification clusters created for this
    `<run_id>` (`upg-verify-src-<run_id>`, `upg-verify-tgt-<run_id>`, and any
    `-r<attempt>` retry clusters of this run) immediately after execution
    (`gcloud dataproc clusters delete ... --quiet`; never wildcard-delete
    clusters belonging to other concurrent runs).
-   Include the full Markdown scorecard from
    `synth_<app_id>_<run_id>_temp/certification_report.md` in the Step 3
    handover report, and ensure no `_temp` paths appear in the delivered
    production code.
