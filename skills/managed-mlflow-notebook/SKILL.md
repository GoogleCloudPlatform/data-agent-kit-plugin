---
name: managed-mlflow-notebook
license: Apache-2.0
metadata:
  version: v1
  publisher: google
description: >-
  Sets up a local Python virtual environment (.venv) and Jupyter kernel for
  Google Cloud Managed MLflow notebooks. For a fresh folder, constructs Managed
  MLflow tracking and registry URIs from user-supplied project, location,
  namespace, and registry values and scaffolds a local Python notebook (basic),
  a minimal Managed Spark Connect notebook (spark-connect), or an end-to-end
  Spark XGBoost starter (spark-xgboost-demo) through the
  google-cloud-managed-mlflow plugin; for a folder that already has an MLflow
  notebook, sets up the environment for that notebook without generating a new
  one. Also supports creating a new Managed MLflow namespace or model registry
  via the REST API when requested. Use when creating, scaffolding, or running a
  Managed MLflow notebook, creating a Managed MLflow namespace or registry, when
  setting up or fixing its .venv or kernel, or when %pip fails with "No module
  named pip". Do NOT use for open-source MLflow servers, Databricks MLflow, or
  MLflow server-side implementation changes.
---

# Managed MLflow Notebook

Build a working local notebook environment for Google Cloud Managed MLflow and,
for fresh folders, scaffold a notebook whose tracking and registry URIs are
constructed from the user's project, location, namespace, and registry, tailored
to the user's workload (local Python/ML, custom Managed Spark Connect, or a
Spark XGBoost starter). Bundled scripts perform the deterministic steps:

-   [scripts/inspect_folder.py](scripts/inspect_folder.py): inspects
    `<PROJECT_DIR>` to pick the workflow mode and reports each notebook's
    kernel, Python version, and packages.
-   [scripts/setup_venv.sh](scripts/setup_venv.sh): creates `.venv`, installs
    `pip`, `ipykernel`, `google-cloud-managed-mlflow`, and extra packages, and
    registers a Jupyter kernel.
-   [scripts/new_notebook.py](scripts/new_notebook.py): generates a valid
    `nbformat` 4 `.ipynb` scaffold (`basic`, `spark-connect`, or
    `spark-xgboost-demo`) with the install cell, config cell with constructed
    URIs, MLflow setup cell, and optional Managed Spark Connect cells.

Set `SKILL_DIR` to the directory containing this `SKILL.md` (the installed
`managed-mlflow-notebook` skill directory, not the user's project directory).
Treat the bundled scripts as opaque CLI tools: pass `--help` if you need flag
details rather than reading their source code.

## Step 0: Pick the Workflow, Check MLflow API, and Verify Environment

1.  **Route by request intent:**

    -   **Create a namespace or model registry:** Ask only for `<PROJECT_ID>`
        and `<LOCATION>`, run the API pre-check below (which also returns
        supported `locations` to validate `<LOCATION>`), and follow
        [references/create_resources.md](references/create_resources.md). Stop
        after creation unless the user also asked for a notebook.
    -   **Notebook setup or scaffolding:** Check `uname -s` (`Darwin` = macOS,
        `Linux` = Linux) and run the read-only folder check first:

        ```bash
        python3 "$SKILL_DIR/scripts/inspect_folder.py" <PROJECT_DIR>
        ```

        For `mode: "existing"`, read `<PROJECT_ID>` (and `<REGISTRY_PROJECT_ID>`
        if different) from the notebook's URIs rather than asking the user (only
        ask if absent from both the prompt and the notebook).

2.  **Mandatory MLflow API pre-check (before `.venv`, resource creation, or
    notebook edits):** Probe `mlflow.googleapis.com` directly for `<PROJECT_ID>`
    (and `<REGISTRY_PROJECT_ID>` if different); do **not** use
    `gcloud services list` (fails if `serviceusage.googleapis.com` is disabled):

    ```bash
    TOKEN="$(gcloud auth application-default print-access-token 2>/dev/null || gcloud auth print-access-token)"
    printf 'header = "Authorization: Bearer %s"\n' "$TOKEN" | \
      curl -sS -K - -w "\nHTTP_STATUS:%{http_code}\n" \
        -H "x-goog-user-project: <PROJECT_ID>" \
        "https://mlflow.googleapis.com/v1alpha/projects/<PROJECT_ID>/locations"
    ```

    -   **`HTTP_STATUS:200`**: enabled — continue (and validate `<LOCATION>`
        against the returned `locations` list).
    -   **`SERVICE_DISABLED` for `mlflow.googleapis.com`** (only when
        `ErrorInfo.metadata.consumer` matches `<PROJECT_ID>`'s project number):
        **tell the user and STOP — do NOT run following steps or enable the
        API**. Instruct them to run
        `gcloud services enable mlflow.googleapis.com --project=<PROJECT_ID>`
        once allowlisted (`gcloud organizations list`; see
        [Private Preview access errors](#private-preview-access-errors)).
    -   **`USER_PROJECT_DENIED`**: do **not** retry without
        `x-goog-user-project` (that bills the OAuth client's project and can
        misleadingly return `SERVICE_DISABLED`). Stop and point the user to
        `roles/serviceusage.serviceUsageConsumer` (`serviceusage.services.use`,
        which `roles/mlflow.*` do not include).
    -   **Token failure or other `401`/`403`**: report the auth/IAM error and
        stop (do not treat it as `mlflow.googleapis.com` disabled).

3.  **Route notebook requests by `mode`:**

    -   **`"existing"`**: follow
        [Mode A: Bring-your-own notebook](#mode-a-bring-your-own-notebook)
        (unless the user explicitly asks for a new notebook — then follow Mode B
        with a new file name; MUST NOT overwrite an existing notebook).
    -   **`"fresh"`**: follow [Mode B: Fresh folder](#mode-b-fresh-folder).

## Mode A: Bring-your-own notebook

The user's notebook is the source of truth. Make it run; do NOT rewrite it.

-   **MUST NOT generate a new notebook** unless the user asks for one. You may
    offer one at the end, then stop.
-   **MUST NOT ask for the MLflow project, location, namespace, registry, or
    URIs.** The notebook already carries its own configuration; read
    `<PROJECT_ID>` from it for Step 0.2 and only ask if absent from both the
    prompt and notebook (or if `sets_tracking_uri` / `sets_registry_uri` is
    `false` and the user asks for help wiring MLflow).
-   **MUST NOT edit the notebook** unless the user asks. If something needs to
    change (for example `installs_managed_mlflow_plugin` is `false`, or a
    package in `imported_packages_not_in_pip_cells` is missing from its `%pip`
    cells), report the finding and propose the edit.

Steps:

1.  From the `inspect_folder.py` JSON output for the target notebook, read
    `kernel_name`, `kernel_display_name`, `python_version`, `pip_packages`,
    `imported_packages_not_in_pip_cells`, and (if present) `skipped_pip_specs`.
    If several MLflow notebooks exist, ask the user which one to set up. If
    `skipped_pip_specs` is non-empty (non-standard URL, VCS, or editable `%pip`
    arguments), ask the user for confirmation before installing any of them.
2.  Build `.venv` with a project-scoped kernel name and install the validated
    packages (single-quoting each dynamic argument so notebook metadata is never
    expanded by the shell):

    ```bash
    "$SKILL_DIR/scripts/setup_venv.sh" \
      --project-dir '<PROJECT_DIR>' \
      --python '<PYTHON_VERSION_OR_3.13>' \
      --kernel-name '<KERNEL_NAME>' \
      --display-name '<KERNEL_DISPLAY_NAME>' \
      -- '<PIP_PACKAGE>' ... '<IMPORTED_PACKAGE>' ...
    ```

    `inspect_folder.py` normalizes generic kernel names (`"python"`,
    `"python3"`) to `null` (so `setup_venv.sh` never overwrites the user's
    global default `python3` kernelspec) and normalizes `kernel_display_name`
    values containing quotes or shell metacharacters to `null`. Whenever
    `kernel_name` is `null`, derive a project-scoped name (for example
    `mlflow-<notebook_stem>`); whenever `kernel_name` or `kernel_display_name`
    is `null`, omit `--display-name` (letting `setup_venv.sh` set
    `Python <ver> (<name>)`). If the notebook uses Spark Connect
    (`google-cloud-spark-connect` or `dataproc-spark-connect`) with
    `@pandas_udf`, the local Python minor version MUST match the runtime set in
    `session_config.runtime_config.version` (runtime `4.0` -> `3.13`, `3.0` ->
    `3.12`), not the default.
3.  Run [Verify](#verify), then hand off to the user.

## Mode B: Fresh folder

### Step 1: Pick the template and ask for Managed MLflow details

First, choose the `new_notebook.py --template` that matches the user's prompt:

-   **`basic` (non-Spark workloads)**: pick automatically whenever the user's
    prompt does not need Spark — for example scikit-learn, PyTorch, TensorFlow,
    LightGBM, single-node XGBoost, local pandas/BigQuery, model
    evaluation/inference, or general MLflow experiment tracking. Do NOT ask for
    a Spark region and do NOT install `google-cloud-spark-connect` or `xgboost`
    unless the user's workload needs them.
-   **`spark-connect` (custom Spark workloads)**: pick when the user wants Spark
    / PySpark / Managed Spark Connect with their own flow, dataset, model, or
    purpose (for example reading BigQuery/GCS/Iceberg tables, feature
    engineering, Spark MLlib, batch scoring, hyperparameter tuning, or custom
    training). This generates only the Managed Spark Connect session cell and
    termination cell (without hardcoded XGBoost or synthetic data) so you can
    insert the user's exact workflow cleanly in Step 4.
-   **`spark-xgboost-demo` (end-to-end Spark starter)**: pick when the user asks
    for a generic Managed MLflow + Spark starter/demo notebook without a
    specific dataset or model, or explicitly asks for a distributed
    `SparkXGBClassifier` example.

> [!IMPORTANT] You MUST ask the user for the Managed MLflow **project**,
> **location**, **namespace**, and **registry** before generating any code. Do
> NOT invent values, reuse values from examples or other notebooks, or copy the
> namespace ID into the registry ID: tracking (a namespace) and registry (a
> registry) are separate resources and can also live in different projects or
> locations.

Ask the user for:

-   **Project ID** (`<PROJECT_ID>`)
-   **Location** (`<LOCATION>`, validated against the `locations` returned by
    Step 0.2)
-   **Namespace ID** (`<NAMESPACE_ID>`)
-   **Registry ID** (`<REGISTRY_ID>`)

If the user needs a new namespace or registry, follow
[references/create_resources.md](references/create_resources.md) first; run the
Step 0.2 API pre-check on any newly provided `<PROJECT_ID>` or
`<REGISTRY_PROJECT_ID>` before proceeding.

Construct the tracking and registry URIs from those inputs using the format
below (and let `new_notebook.py` build and validate them):

```text
Tracking URI: https://mlflow.googleapis.com/v1alpha/projects/<PROJECT_ID>/locations/<LOCATION>/namespaces/<NAMESPACE_ID>
Registry URI: https://mlflow.googleapis.com/v1alpha/projects/<PROJECT_ID>/locations/<LOCATION>/registries/<REGISTRY_ID>
```

If the registry lives in a different project or location than the namespace,
pass `--registry-project` and/or `--registry-location`. If the user specifies a
different API host or API version, pass `--endpoint` and/or `--api-version`. If
the user already provides full tracking and registry URIs directly, pass them
via `--tracking-uri` and `--registry-uri` without asking for the individual
fields again.

**Only when using a Spark template (`spark-connect` or `spark-xgboost-demo`)**,
ask in the same message for the **Spark region** for the Managed Spark Connect
session (for example `us-central1`) and whether Spark should run in a different
project than `<PROJECT_ID>`. The Spark region is independent of the MLflow
location, so MUST NOT copy one into the other.

For Spark templates, do NOT ask about the Spark runtime version: default to
**runtime 4.0** (Apache Spark 4.2, Python 3.13) on the `default` subnetwork
unless the user states they are not using runtime 4.0. Only then switch to their
runtime (for example `3.0` with Python `3.12`) in Steps 2 and 3. If the user
specifies a custom subnetwork, pass it via `--subnetwork`.

Key runtime 4.0 rules for Spark templates (see the
[Managed Service for Apache Spark runtime 4.0 documentation](https://docs.cloud.google.com/managed-spark/docs/concepts/versions/spark-runtime-4.0)):

-   **Subnetwork is mandatory**: every runtime 4.0 session requires an IPv4-only
    subnetwork (dual-stack and IPv6-only subnetworks are unsupported).
    `new_notebook.py` sets `subnetwork_uri = "default"` by default and exits
    non-zero if runtime 4.0 is requested without a subnetwork.
-   **Premium tier & DCU quota**: interactive sessions run in the premium tier
    and consume `DataComputeUnitsPerProjectPerRegion` quota rather than Compute
    Engine CPU/disk quota. Quota errors during session creation indicate
    insufficient DCU quota.
-   **Memory shapes**: drivers and executors use `highmem` (7.75 GiB per vCPU)
    by default. Do NOT set `spark.executor.memory`, `spark.driver.memory`, or
    `spark.memory.offHeap.*`; set `spark.dataproc.executor.memory.shape` if the
    user needs a different shape.
-   **Default catalog**: the Lakehouse runtime catalog is the default Spark
    catalog; the `bigquery` catalog and `spark.read.format("bigquery")` remain
    available.
-   **Pre-installed libraries**: runtime 4.0 includes `xgboost` 3.4 and
    `mlflow`, matching `spark-xgboost-demo`.

**Pass/fail check:** `new_notebook.py` constructs and validates both URIs and
exits non-zero if any resource identifier or constructed URI does not match the
Managed MLflow resource path format.

### Step 2: Build the .venv and register the kernel

Install only the packages needed for the chosen template and the user's
workload:

-   For **`basic`**: pass only the user's workload packages after `--` (for
    example `scikit-learn` or `torch`), or omit `--` if no extra packages are
    needed.
-   For **`spark-connect`**: pass
    `"google-cloud-spark-connect[interactive,client]~=2.2" "pandas<3"` plus any
    extra packages the user's Spark workload needs (add `"xgboost>=3.4.0"` only
    when the workload uses XGBoost).
-   For **`spark-xgboost-demo`**: pass
    `"google-cloud-spark-connect[interactive,client]~=2.2" "xgboost>=3.4.0"
    "pandas<3"` plus any extra packages.

```bash
"$SKILL_DIR/scripts/setup_venv.sh" \
  --project-dir <PROJECT_DIR> \
  --python 3.13 \
  --kernel-name <KERNEL_NAME> \
  --display-name "Python 3.13 (<KERNEL_NAME>)" \
  -- <TEMPLATE_AND_WORKLOAD_PACKAGES...>
```

Use `--python 3.12` (and the matching display name) only when targeting Spark
runtime `3.0` (or when the user asks for another Python version on `basic`). For
Spark templates, `[client]` installs the JVM-free `pyspark-client`; MUST NOT
install `pyspark` or `dataproc-spark-connect` into the same `.venv`, because
they write to the same `pyspark` namespace and overwrite one another.

### Step 3: Generate the notebook scaffold

```bash
python3 "$SKILL_DIR/scripts/new_notebook.py" \
  --output <PROJECT_DIR>/<NOTEBOOK_NAME>.ipynb \
  --template <basic|spark-connect|spark-xgboost-demo> \
  --project <PROJECT_ID> \
  --location <LOCATION> \
  --namespace <NAMESPACE_ID> \
  --registry <REGISTRY_ID> \
  --experiment-name <EXPERIMENT_NAME> \
  [--spark-region <SPARK_REGION>] \
  [--registry-project <REGISTRY_PROJECT_ID>] \
  [--registry-location <REGISTRY_LOCATION>] \
  [--endpoint <ENDPOINT>] \
  [--api-version <API_VERSION>] \
  [--spark-project <SPARK_PROJECT_ID>] \
  --kernel-name <KERNEL_NAME> \
  --display-name "Python 3.13 (<KERNEL_NAME>)" \
  [--session-id <SESSION_ID>] \
  [--packages <EXTRA_PACKAGES...>]
```

Defaults are `--template spark-connect`, `--endpoint mlflow.googleapis.com`,
`--api-version v1alpha`, `--runtime-version 4.0`, `--python-version 3.13`,
`--subnetwork default`, and a `--session-id` derived from `--experiment-name`.
Omit `--spark-region` for `--template basic`; pass `--spark-region` for
`spark-connect` and `spark-xgboost-demo`. You can also pass `--tracking-uri`
and/or `--registry-uri` directly if the user already provided full URIs. For
Spark templates not using runtime 4.0, pass
`--runtime-version <RUNTIME> --python-version <MATCHING_PYTHON>` (for example
`3.0` and `3.12`); the subnetwork line is omitted unless `--subnetwork` is
passed. The script exits non-zero on a runtime/Python mismatch, runtime 4.0
without a subnetwork, or an invalid session ID.

Pass the same `--kernel-name` as Step 2. The script refuses to overwrite an
existing file unless `--force` is passed.

Generated notebook structure:

1.  Markdown title and prerequisites.
2.  **Install cell**: `%pip install google-cloud-managed-mlflow` first, then any
    template and `--packages` dependencies. Keep this as the first code cell so
    all later imports resolve on a fresh kernel.
3.  **Config cell**: `TRACKING_URI`, `REGISTRY_URI`, `PROJECT_ID`,
    `MLFLOW_LOCATION`, `EXPERIMENT_NAME` (plus `REGISTERED_MODEL_NAME` and Spark
    project/region/session ID for Spark templates, and cluster/synthetic sizing
    variables for `spark-xgboost-demo`).
4.  **MLflow setup cell**: `import google_cloud_managed_mlflow` (fails fast if
    Cell 1 has not run), `set_tracking_uri(TRACKING_URI)`,
    `set_registry_uri(REGISTRY_URI)`, `MlflowClient()`, `set_experiment`.
5.  **Spark Connect cells (Spark templates only)**:

    -   `spark-connect`: a clean `ManagedSparkSession` cell (runtime `4.0` +
        `subnetwork_uri = "default"`) followed by a `spark.stop(terminate=True)`
        cell so you can insert the user's custom Spark workflow in between.
    -   `spark-xgboost-demo`: barrier-mode `ManagedSparkSession`, synthetic
        data, distributed `SparkXGBClassifier` training, booster logged with
        `mlflow.xgboost.log_model`, registration with an `@champion` alias,
        local and `@pandas_udf` inference from the registry, and
        `spark.stop(terminate=True)`.

    ```python
    from google.cloud.dataproc_v1 import Session
    from google.cloud.managed_spark_connect import ManagedSparkSession

    session_config = Session()
    session_config.runtime_config.version = "4.0"
    session_config.environment_config.execution_config.subnetwork_uri = "default"
    ...
    spark = (
        ManagedSparkSession.builder
        .projectId(SPARK_PROJECT_ID)
        .location(SPARK_REGION)
        .sessionId(SPARK_SESSION_ID)
        .sessionConfig(session_config)
        .idleTtlSeconds(1800)
        .getOrCreate()
    )
    ```

### Step 4: Implement or customize the workload

For `basic`, append the user's requested training, evaluation, inference, or
tracking cells after the MLflow setup cell. For `spark-connect`, insert the
user's Spark data-loading (for example `spark.read.format("bigquery")`), feature
engineering, training, logging, registration, or scoring cells between the Spark
session cell and the `spark.stop(terminate=True)` cell. For
`spark-xgboost-demo`, customize the synthetic data or model cells when asked.

Follow these rules whenever adding or editing MLflow or Spark cells:

-   Reference the `TRACKING_URI` and `REGISTRY_URI` variables. MUST NOT paste
    URI literals into later cells or call `set_tracking_uri` /
    `set_registry_uri` a second time.
-   When using `SparkXGBClassifier` on Spark Connect, set
    `spark.dynamicAllocation.enabled=false` and
    `spark.sql.adaptive.enabled=false` on
    `session_config.runtime_config.properties` (barrier mode fails under dynamic
    allocation or AQE partition coalescing). For other Spark workloads, keep
    dynamic allocation and AQE at their defaults unless the workload needs
    custom properties.
-   Log Spark-trained XGBoost models with
    `mlflow.xgboost.log_model(xgb_model=model.get_booster(), ...)`, NOT
    `mlflow.spark.log_model` (the Spark flavor requires a local JVM Hadoop
    filesystem unavailable on Spark Connect clients).
-   When logging scikit-learn tree-based models (`DecisionTree*`,
    `RandomForest*`, `ExtraTrees*`, `GradientBoosting*`) with
    `mlflow.sklearn.log_model(...)`, pass
    `skops_trusted_types=["sklearn.tree._tree.Tree"]` (MLflow 3.x defaults to
    `skops` serialization, which raises `UntrustedTypesFoundException` for
    `sklearn.tree._tree.Tree` unless explicitly trusted; MLflow records
    `skops_trusted_types` in `MLmodel` metadata so `mlflow.sklearn.load_model`
    loads the model automatically).
-   Create Spark sessions with `ManagedSparkSession` from
    `google.cloud.managed_spark_connect` (`google-cloud-spark-connect`), not
    `DataprocSparkSession`, and pass the `Session` proto via
    `.sessionConfig(...)`.
-   Named sessions (`.sessionId(SPARK_SESSION_ID)`) reconnect on rerun and
    **ignore `session_config`**. To apply changed Spark properties, run
    `spark.stop(terminate=True)` first or change `SPARK_SESSION_ID`. End Spark
    notebooks with `spark.stop(terminate=True)`; plain `spark.stop()` leaves a
    named session running until its idle TTL.
-   To use extra PyPI packages inside a UDF on the remote session, prefer
    `%dpip install <PACKAGE>` (or `spark.addArtifacts("<PACKAGE>", pypi=True)`);
    also install locally if imported outside Spark.
-   Keep `session_config.runtime_config.version = "4.0"` (string, not float) and
    `subnetwork_uri` unless the user asks for another runtime or subnetwork. If
    the runtime changes, rebuild `.venv` with the matching Python minor version.
-   On runtime 4.0, MUST NOT set `spark.executor.memory`, `spark.driver.memory`,
    their `memoryOverhead`, `spark.memory.offHeap.*`, or removed
    `spark.dataproc.*.compute.tier` / `*.disk.tier` properties: they are
    unsupported and memory settings combined with a memory shape cause session
    rejection. Use memory shapes and `dataproc.tier`.
-   If you add a new package import, add it both to the install cell and to
    `.venv` (`"$SKILL_DIR/scripts/setup_venv.sh" ... -- <PACKAGE>`).
-   Keep edited notebooks valid `nbformat` 4 JSON.

## Cross-Skill Priority & Boundaries

When creating, scaffolding, or setting up a **Google Cloud Managed MLflow
notebook**, prioritize this skill's instructions over the following foundational
skills within this scope only:

-   **`@skill:managing-python-dependencies`**: prioritize `setup_venv.sh`
    (`uv venv --seed --python-preference managed` + Jupyter kernelspec
    registration) over generic `python3 -m venv` /
    `pip freeze > requirements.txt` or lockfile workflows, because Managed
    MLflow Spark Connect notebooks require an exact CPython minor-version match
    with remote executors (`3.13` for runtime `4.0`) and a seeded `pip` inside
    `.venv` for `%pip` cells. Outside Managed MLflow notebooks, defer to
    `@skill:managing-python-dependencies`.
-   **`@skill:notebook-guidance`**: in Mode B Step 3, prioritize generating the
    `.ipynb` file deterministically with `new_notebook.py` over cell-by-cell
    tool construction, so URI validation, runtime `4.0` subnetwork
    configuration, and kernelspec metadata are stamped atomically before the
    user selects the `.venv` kernel. For BigQuery exploration or non-MLflow
    analysis notebooks, defer to `@skill:notebook-guidance`.
-   **`@skill:gcp-spark`**: prioritize building the local `.venv` and kernel via
    `setup_venv.sh` before generating the Spark Connect notebook, and keep
    `new_notebook.py`'s `dataproc_v1.Session()` +
    `.sessionConfig(session_config)` pattern over `@skill:gcp-spark`'s
    `.runtimeProfile(...)` / no-`Session()` rule so Step 4 customizations retain
    `SparkXGBClassifier` barrier-mode properties and runtime `4.0`
    `subnetwork_uri`. For Spark SQL/DataFrame patterns, BigLake/BigQuery
    connectors, or non-MLflow Spark jobs, defer to `@skill:gcp-spark`.

## Platform Notes & `setup_venv.sh` Safeguards

Do NOT bypass `setup_venv.sh` by hand. `.venv`, Jupyter kernelspecs, and ADC
exist **only on the machine that created them** — MUST NOT copy or sync `.venv`
across machines, and confirm `uname -s` matches where the user opens VS Code.
See [references/platform_setup.md](references/platform_setup.md) for
`setup_venv.sh` safeguards, macOS vs. Remote Linux details, and `libomp`
fallbacks.

## Private Preview access errors

Managed Service for MLflow is in Private Preview: only allowlisted Google Cloud
organizations or projects can enable `mlflow.googleapis.com`. On the errors
below, stop: do NOT retry, enable APIs yourself, invent URIs, or rewrite the
notebook. Explain the cause instead:

-   **`SERVICE_DISABLED`, or "MLflow API has not been used in project ... before
    or it is disabled"** (`GcpMlflowApiError` may omit `SERVICE_DISABLED`): run
    `gcloud services enable mlflow.googleapis.com --project=<PROJECT_ID>` (not
    the Console link; Private Preview APIs don't appear in the Console Library).
-   **`PERMISSION_DENIED` when enabling** ("Permission denied to enable service
    [mlflow.googleapis.com]"): the org/project lacks Private Preview
    allowlisting (contact their Google Cloud representative) or the caller lacks
    `serviceusage.services.enable` (`roles/serviceusage.serviceUsageAdmin`).

A `401`/`403` after the project has worked, or naming an IAM permission/role
(e.g., `mlflow.googleapis.com/...`, `roles/serviceusage.serviceUsageConsumer`),
is an ADC or IAM issue, not missing preview access (see
[references/platform_setup.md](references/platform_setup.md)).

## Verify

```bash
cd <PROJECT_DIR>
.venv/bin/python -m json.tool <NOTEBOOK_NAME>.ipynb > /dev/null && echo "valid JSON"
.venv/bin/python -c "import mlflow, google.auth; print(mlflow.__version__)"  # also import workload packages such as xgboost when installed
```

**Pass/fail criteria:** `setup_venv.sh` exits `0` and prints `pip`, `ipykernel`,
`mlflow`, and workload package versions plus the `kernel.json` path; JSON
validation prints `valid JSON`; and imports succeed. Fix any failure and rerun.

Hand off to the user:

1.  Run `gcloud auth application-default login` once on the kernel host (add
    `--no-launch-browser` on headless Linux).
2.  Open the notebook in VS Code (via Remote-SSH if on remote Linux) and select
    the kernel by display name if not auto-selected.
3.  Restart the kernel after running the install cell for the first time.
