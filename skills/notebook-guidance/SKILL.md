---
name: notebook-guidance
description: |-
  Guides creating, editing, inspecting, and executing Jupyter notebooks (.ipynb) for data analysis, exploration, visualization, BigQuery (%%bqsql and BigFrames), and machine learning workflows.
  Use when:
    1. A data analysis, exploration, visualization, or insights request requires multiple steps, queries, or charts.
    2. The user explicitly requests a Jupyter notebook (.ipynb).
    3. Creating, editing, inspecting, or executing cells in a Jupyter notebook.
    4. Querying BigQuery from within a notebook using %%bqsql magics and BigFrames.
  Do NOT use for single-value lookups (e.g., row count or table last-updated check), schema-only lookups, or standalone .py/.sql scripts.
license: Apache-2.0
metadata:
  version: v12
  publisher: google
---

# Notebook Guidance

## When to Use a Notebook

Before choosing to use a notebook, evaluate the task complexity using these
heuristics.

Use a notebook if you meet at least one of these criteria:

*   📈 **Data Insights & Storytelling**: Use a notebook for any request to "give
    insights", "find trends", "explore data", or "analyze data". These tasks
    benefit from using visualizations to present the data.
*   📊 **Visualizations are requested**: The user explicitly asks for charts or
    plots.
*   🔄 **Stateful / Iterative Exploration**: You need to run a query, inspect
    results, and decide the next query based on those results while keeping
    state in memory.

Do NOT use a notebook ONLY if:

*   📝 **Simple Fact/Status**: The request only requires a single number (e.g.,
    "how many rows") or a status check (e.g., "when was this table updated").
*   🏃‍♂️ **Schema Preview**: The request is only about the schema or field
    types.

**Golden Rule of Data Storytelling:** If any analytical insight, trend, or
comparison is involved, favor a notebook and a visualization. A notebook is the
"standard" environment for our developer workflow; do not avoid it because of
"overhead".

## Notebook Best Practices

> [!CAUTION]
>
> **NO PRE-FLIGHT SHELL PROBING — DISCOVERY HAPPENS IN-CELL**: Do **NOT** run
> speculative shell commands (`pip list`, `gcloud auth`, `python3 -c` probes,
> venv creation), external SQL tools (`execute_sql`, `execute_sql_readonly`), or
> separate Python scripts to test code before creating notebook cells.
>
> *   **When `execute_cell` is available**: Perform schema inspection, data
>     preview, package checks, and model testing inside notebook cells.
> *   **When `execute_cell` is NOT available**: Write the notebook directly
>     without pre-testing code in the shell.
> *   **Fail fast in an early setup cell**: Import required packages (and load
>     `%load_ext bigframes` for BigQuery notebooks) in the initial setup cell(s)
>     so missing dependencies fail immediately before expensive queries or
>     compute.
> *   **Bundle any required probe**: If an environment check is genuinely
>     necessary (for example, after an import error or when setting up a local
>     kernel), combine all checks (Python version, package imports/versions,
>     lockfiles) into a **single** cell or **single** composite shell command —
>     never run sequential 1-line check commands.
> *   **Auth**: Do **NOT** proactively probe credentials
>     (`google.auth.default()`, `gcloud auth list`); assume auth is valid until
>     an operation returns an auth or permission error.

1.  **CONDITIONAL EXECUTION FLOW (`execute_cell`)**:
    *   **If `execute_cell` is available**: Follow the **GENERATE CELL ->
        EXECUTE CELL -> VALIDATE OUTPUT** loop. Insert ONE cell, execute it, and
        verify its output before generating the next step. If the output is data
        (e.g., a DataFrame), inspect it to confirm the logic before continuing.
        Batch generation of an entire notebook is strictly prohibited because
        error propagation in notebooks is expensive to fix. `execute_cell`
        returns outputs inline — do **NOT** follow a completed `execute_cell`
        call with a redundant `get_cell_outputs` call.
    *   **If `execute_cell` is NOT available** (for example, disabled in IDE
        settings):
        *   Create the complete notebook using the notebook MCP editing tools.
        *   Tell the user to run the notebook and let you know when it finishes
            so you can inspect outputs and fix any errors.
2.  **IDENTIFY DATA EARLY**: Use `@skill:discover-assets` or BigQuery list tools
    to find the correct `project.dataset.table` before writing ANY code. If the
    table ID is missing, ask the user.
3.  **CLEAN FINAL STATE**: The final notebook MUST NOT have failed cells. It is
    normal for cells to encounter errors during in-notebook prototyping — fix
    failed cells in-place using `replace_cell` (or delete failed attempts)
    before presenting the notebook to the user, rather than pre-testing code
    outside the notebook.
4.  **LOGICAL CHUNK FIDELITY**: Keep cells small. One logical transformation or
    visualization per cell. Group related cells into logical units (e.g., a
    BigQuery `%%bqsql` magic cell followed immediately by a Python visualization
    cell for those results). Use descriptive **markdown cells** to separate and
    document different logical sections.
5.  **GENERATE VISUALIZATIONS**: Always accompany data insights with
    visualizations; charts are often more effective than raw numbers for
    communicating trends and comparisons.

## Kernel & Environment Management

Notebooks run in specific **Kernels** (execution backends). This section is
about which kernel to **execute** a notebook's cells on, not what code to
generate; for Spark session initialization follow `@skill:gcp-spark`.

### Kernel Types

1.  **Local Python**: Standard Python 3 kernel running on the notebook host
    (Managed instance, local machine).
2.  **Cloud Spark Remote (Dataproc Serverless)**: Transient Spark environment
    managed by GCP. Use for large-scale data processing.
3.  **Cloud Spark Remote (Dataproc Cluster)**: Persistent Spark clusters for
    shared or custom configurations.
4.  **Colab (Managed)**: Ephemeral Google-managed runtimes.

### No Active Kernel / Setup Check

1.  **Infer or Ask about Kernel Preferences**:
    -   **Infer from notebook purpose**:
        -   Only "Spark" notebooks may use a **Remote Spark** kernel.
            "BigFrames" and "BigQuery" notebooks MUST use **Local Python**.
    -   **Infer from notebook cells**:
        -   Presence of a Spark Connect session, for example
            `ManagedSparkSession` or `DataprocSparkSession`, indicates **Local
            Python**.
    -   **Infer from notebook metadata**:
        -   Read the `metadata.kernelspec` notebook field. A **Remote Spark**
            kernel name starts with a connection hash.
    -   **Infer from Context**:
        -   When choosing a kernel to **execute** an existing "Spark" notebook's
            cells, evidence of a local Python setup (such as a Spark Connect
            session) means you should lean towards **Local Python**. Without
            such evidence, lean towards **Remote Spark**.
    -   **Ask when Ambiguous**: If multiple options fit, ask if they prefer a
        **Local Python** or a **Remote Kernel**.
2.  **For Local Setup (Only After Kernel Failure or Explicit Request)**: When
    local kernel setup is explicitly requested or confirmed by the user after a
    kernel error, use `@skill:managing-python-dependencies` to check/create a
    project virtual environment and install `ipykernel` and required libraries
    (never run global `pip install`).
    -   **Standalone CLI (without an IDE)**: Headless execution also requires
        `nbclient` in that virtual environment. Do **not** ask for or install
        `nbclient` proactively or when running inside an IDE — only ask the user
        to install `nbclient` (and `ipykernel` if missing) when `execute_cell`
        reports it missing.
    -   **Conflicting local environments (standalone CLI)**: If multiple local
        virtual environments conflict, ask the user which environment to use,
        then register a custom non-`python3` kernelspec (e.g.
        `<venv>/bin/python -m ipykernel install --user --name <name>`) and set
        `metadata.kernelspec.name` in the notebook.
3.  **For Remote Setup**: Advise the user to use the UI to select the
    appropriate remote kernel. (In standalone CLIs without an IDE, remote
    kernels are not yet supported.)

> [!IMPORTANT]
>
> **HARD STOP on kernel failure**: If `execute_cell` or `execute_notebook`
> returns "no active kernel", any kernel-not-found error, conflicting local
> environments, or a kernel startup error (such as missing runtime packages like
> `ipykernel`/`nbclient`/`nbformat` or sandbox/network errors like
> `Operation not permitted`), you MUST **stop immediately**. Do NOT scaffold,
> generate, or insert any further cells; do NOT run global `pip install` or
> retry failing sandboxed shell commands; and do **NOT** fake cell execution by
> running cell code via `python3 -c`/shell or hand-editing `.ipynb` `outputs` /
> `execution_count`. Inform the user which kernel or environment setup is needed
> (asking them to run the install command in their own terminal if your shell is
> sandboxed or offline) and wait for explicit confirmation before following Step
> 2 or resuming notebook execution.

### Reactive Library Installation (Only on Missing Package)

Do **NOT** check or install Python packages proactively before running code.
Only inspect or install libraries when a cell fails with `ModuleNotFoundError` /
`ImportError` (or on an explicit user request):

*   **Local Kernels**: Use `@skill:managing-python-dependencies` to follow the
    project's dependency manager (or `%pip install` inside a cell when
    `execute_cell` is available).
*   **Remote Kernels (Spark/Colab)**: Managed runtimes pre-install many common
    packages. If checking multiple imports, bundle the check into a single cell,
    then install only confirmed missing packages together in one
    `%pip install <pkg1> <pkg2>` cell.

When in doubt about the kernel type or preferred installation method, ask the
user for clarification.

## Data Analysis & Visualization Rules

Guidelines for performing exploratory data analysis, data cleaning, and
visualization in notebooks.

### Notebook Layout

The notebook should read like a story. While you have flexibility (e.g.,
multiple visualizations for one data cell, or data cells building on each
other), aim for this general flow:

1.  **Title & Objective** (Markdown Cell): What is this notebook for? (e.g.,
    `# Retention Analysis`).
2.  **Section Header** (Markdown Cell): What are we looking at now? (e.g.,
    `## Exploring User Retention`).
3.  **Data Acquisition/Transformation** (Python cell, may contain `%%bqsql`
    magics): Query BigQuery or transform data.
4.  **Verification (Optional but Recommended)** (Python Cell): `df.head()` or
    assert sanity checks.
5.  **Visualization (The Goal)** (Python Cell): Plot the insight (e.g.,
    `df.plot()`).

*Repeat steps 2–5 for each new sub-topic or insight. You can have multiple Data
cells before a Visualization, or multiple Visualizations from one Data cell.
Keep them grouped logically and separated by Markdown headers.*

6.  **Final Summary** (Markdown Cell): At the end of the notebook, add a
    markdown cell summarizing the findings. The summary **MUST** follow these
    guidelines:
    *   MUST NOT add Python code or start with a code block.
    *   MUST be strictly grounded in the numerical data verified in the
        notebook.
    *   MUST ONLY contain the following three sections:
        *   `### Q&A`: Answer explicit or implied questions from the analysis
            task. Skip this section if there are no questions to answer.
        *   `### Data Analysis Key Findings`: Summarize high-value findings in
            bullet points, quoting verified numbers from earlier steps (skip
            obvious ones).
        *   `### Insights or Next Steps`: Provide 1–2 concise insights or next
            steps in bullet points.
7.  **Next Steps**: After the notebook has been executed, verified, and
    summarized, notify the user and propose next step suggestions.

### Plotting Rules

1.  You MUST use different colors for different features to ensure plots are
    readable for humans.
2.  When creating a plot, you MUST adjust the figure size based on the number of
    features. The labels and legends MUST NOT overlap.
3.  You SHOULD arrange the layout wisely. Using subplots CAN help in placing
    different plots effectively.
4.  You MUST use inline figures to present figures and plots along with code and
    text in the notebook.
5.  For clustering, use PCA to reduce to 2D before scatter plotting.
6.  Use **Line Charts** ONLY for continuous data (e.g., time series) where
    interpolation between points is meaningful.

### Data Cleaning Rules

1.  You MUST be careful about missing values and duplicated values.
2.  You MUST NOT drop columns unless absolutely necessary. Dropping columns is
    irreversible.
3.  You SHOULD focus on columns directly related to accomplishing the task; not
    every column NEEDS to be cleaned.

## Cell Execution

Whenever notebook MCP tools are available (in an IDE or standalone CLI, even
when `execute_cell` is unavailable), you **MUST** use them to create, edit, and
inspect notebooks:

*   You **MUST NOT** generate `.ipynb` files programmatically (for example with
    `nbformat`), hand-edit raw `.ipynb` JSON (except setting
    `metadata.kernelspec.name` when resolving a local environment conflict), or
    execute notebooks in batch from the shell (for example
    `jupyter nbconvert --execute` or `papermill`).
*   You **MUST NOT** read executed `.ipynb` files in full with generic file-read
    tools (base64 image outputs bloat context); use cell-scoped notebook MCP
    tools (`get_notebook_info`, `list_cells`, `read_cell`, `get_cell_range`,
    `search_cells`, `get_cell_outputs`) instead.

## Cell Execution Failure Handling

> [!CAUTION]
>
> When a cell fails, the agent MUST follow the protocol below. The agent MUST
> NEVER silently work around failures by fabricating data, substituting models,
> or changing infrastructure. **Fake outputs that look correct are worse than a
> visible error.**

### 1. Handle Timeouts & Retry Transient Failures

*   **MCP timeout on `execute_cell`**: The cell continues running in the
    background — you **MUST NOT** call `execute_cell` again. Call
    `get_cell_outputs` with the same `path` and `index` to wait for completion
    (and keep calling `get_cell_outputs` if it times out again).
*   **Completed transient error**: Retry `execute_cell` once **only if** the
    cell finished with a plausibly transient error (`DEADLINE_EXCEEDED`,
    `UNAVAILABLE`, kernel restart, rate limit). Re-invoke with the exact same
    parameters: do NOT edit the code, change the kernel, or alter arguments
    first. If it fails again with the **same or substantially similar error**,
    the failure is confirmed. For deterministic errors (`SyntaxError`,
    `NameError`, `ModuleNotFoundError`, `PERMISSION_DENIED`, `NotFound`), skip
    the retry entirely and proceed to step 2.

> [!WARNING]
>
> Before retrying, you **MUST** consider whether the cell is safe to re-run. If
> the cell has side effects (writes or appends to a table or bucket, `INSERT`,
> DDL, an incrementing counter, a mutating API call) it may have partially
> succeeded before failing. In that case you **MUST NOT** blindly retry: report
> the situation to the user, or first verify or undo the partial effect.

### 2. Classify the Failure

Categorize the confirmed failure to determine whether the agent is allowed to
fix it autonomously:

#### Syntax / Logic Error

*   Examples: `SyntaxError`, `NameError`, typos in column names, wrong API
    usage.
*   Agent May Fix: **YES** — fix the code in-place with `replace_cell`.

#### Missing Library

*   Examples: `ModuleNotFoundError`, `ImportError`.
*   Agent May Fix: **YES** — install it reactively using
    `@skill:managing-python-dependencies` (or `%pip install` in-cell).

#### Infrastructure / Access Failure

*   Examples: permission denied on GCS/S3, unreachable Spark cluster manager,
    missing credentials, VPC/firewall errors.
*   Agent May Fix: **NO** — STOP and ask the user.

#### Missing Data or Model Artifact

*   Examples: file/table/bucket not found, model path does not exist, empty
    dataset.
*   Agent May Fix: **NO** — STOP and ask the user.

#### Kernel / Runtime Incompatibility

*   Examples: Java version mismatch, unsupported Python version, class version
    errors.
*   Agent May Fix: **NO** — STOP and ask the user.

### 3. Prohibited Workarounds (NEVER DO THESE)

The following actions are **strictly forbidden** as remediation for a failing
cell. Violating any of these produces misleading outputs that the user cannot
trust.

1.  **No Fabricating Data** — Never generate synthetic/sample data to replace a
    dataset that failed to load. Never use `spark.createDataFrame(...)` or
    `pd.DataFrame(...)` with made-up rows as a substitute for real data sources.
2.  **No Substituting Models** — Never train a placeholder/dummy model to
    replace a pre-trained model that failed to load. Never swap model types
    (e.g., `RandomForestClassifier` for `XGBClassifier`) just to make the cell
    pass.
3.  **No Silently Changing Infrastructure** — Never switch
    `master("spark://...")` → `master("local[*]")`. Never replace `gs://` /
    `s3://` paths with local filesystem paths. Never swap a remote database
    connection for a local file.
4.  **No Downgrading the Execution Environment** — Never replace a
    remote/managed Spark session with a local PySpark session.
5.  **No Rewriting Cell Intent** — Never change what a cell fundamentally does
    (e.g., turning "load from GCS" into "generate locally"). Minor syntax/API
    fixes are allowed; replacing the data source is not.
6.  **No Silently Reducing Data Scope** — Never add or lower `LIMIT` clauses,
    filter predicates, or sampling to work around timeouts or resource errors
    without explicit user approval.
7.  **No Shipping Commented-Out Code** — Never leave failing lines commented out
    or deleted in order to make the cell "succeed". Temporary bisection to
    isolate a bug is a valid debugging step, but the delivered cell MUST execute
    its intended logic or not at all.

### 4. Required User Interaction on Unresolvable Failures

When a failure falls into a "STOP" category above, the agent MUST:

1.  **Diagnose**: determine the most likely root cause from the error message
    and context (e.g., "The GCS bucket returned a 403 — this is a permissions
    issue or the bucket may not exist in this project"). Base the diagnosis on
    the symptoms you actually observe; do not invent details.
2.  **Report**: show the user the exact error message, which cell failed, and
    the diagnosis.
3.  **Suggest**: propose concrete actions the user can take to resolve it (e.g.,
    "Please verify the bucket exists with
    `gcloud storage ls gs://<BUCKET_NAME>/` and that your account has
    `storage.objectViewer` on it").
4.  **Wait**: do NOT proceed to subsequent cells. Wait for the user to resolve
    the issue and explicitly confirm before retrying.

## Specialized Notebook Guidance

Refer to the following resources for guidance on specific notebook topics:

### 1. BigQuery in Notebooks

Use BigFrames magics `%%bqsql` for BigQuery SQL queries. These cells support
native BigQuery SQL execution and data export to BigFrames DataFrames.

> [!IMPORTANT]
>
> *   Unless specified by the user, **always use SQL for querying BigQuery.**
> *   DO NOT use the standard BigQuery Python client library
>     (`google.cloud.bigquery`) or `pandas.read_gbq`.
> *   **Mandatory dataframe export**: Always provide a dataframe name e.g.
>     `%%bqsql <df_name>`. This makes it easy to use results in follow-up Python
>     cells.
> *   **`bigframes` version (`>= 2.38.0`)**: Do **NOT** pre-check the version in
>     the shell before creating cells. Only check `bigframes.__version__`
>     in-cell if `%load_ext bigframes` or `%%bqsql` fails, and ask the user
>     before upgrading if it is missing or below `2.38.0`.

**Example `%%bqsql` magic usage:**

```python
# Initialize BigFrames and load %%bqsql magics
import bigframes
import bigframes.pandas as bpd
%load_ext bigframes
```

> [!CAUTION]
>
> Always use `%load_ext bigframes` exactly as shown. Do not load submodules —
> for example, `%load_ext bigframes.magics` or `%load_ext bigframes.bigquery`
> are not valid and must not be used.

```python
%%bqsql df_sample
SELECT * FROM `<PROJECT_ID>.<DATASET>.<TABLE>` LIMIT 10
```

#### Anti-patterns (NEVER DO THESE)

> [!CAUTION]
>
> 1.  **NO Python SDK for Queries**: Do not switch to
>     `client.query(sql).to_dataframe()` if SQL fails. Fix the SQL syntax
>     instead.
> 2.  **NO Mixing Logic**: Do not put Python code in the same cell as `%%bqsql`
>     magics.

#### Working with SQL Results in Python

Magic cells with `%%bqsql <df_name>` produce a **BigQuery DataFrame**. In
subsequent cells, you can use `<df_name>` directly.

> [!IMPORTANT]
>
> You MUST use BigFrames for data exploration, manipulation, splitting, etc. You
> MUST use BQML SQL or `bigframes.ml` for machine learning tasks. You MUST NOT
> use pandas or Scikit-learn.

##### BigQuery DataFrame Tips

*   **Avoid `.to_pandas()`**: You MUST NOT use `.to_pandas()` to download the
    entire dataset into memory. There are some exceptions:
    *   An error message explicitly requests `.to_pandas()`.
    *   You are going to visualize the data, **and** the visualization library
        does not accept BigFrames DataFrame/Series instances. In this case,
        reduce the amount of data you are going to download before calling
        `.to_pandas()`.
*   **Avoid `read_gbq()` for SQL**: Do not write SQL queries and execute them
    with `read_gbq()`. Use BigFrames DataFrame/Series methods instead.
*   **Use BigFrames ML package for Machine Learning Tasks**: Do not use
    Scikit-learn or other ML libraries with BigFrames DataFrames. Import your
    tools/classes from `bigframes.ml`.
*   **Stay in the Cloud**: Perform data cleaning, transformation, and analysis
    via BigFrames methods to leverage BigQuery's scale.
*   **Accessors over UDFs/Lambdas**:
    *   Prefer built-in accessors (e.g., `df.col.str.*`, `df.col.dt.*`) over
        remote UDFs.
    *   **Do not use lambdas** with `Series.map()` or `DataFrame.apply()`.
*   **Schema Verification**: Do not assume schema of intermediate outputs. Check
    `.dtypes` after loading, and use `display()` with `.head()` or `.peek()`.
*   **Visualization**: BigFrames DataFrames mostly work directly with
    Matplotlib, Seaborn, and other plotting libraries. If your attempt fails,
    try using the `.plot` accessor. If that fails too, you MUST sample or
    aggregate your data before calling `.to_pandas()`.
*   **Model Persistence**: To persist a model, use `model.to_gbq()`. To load a
    persisted model, use `bpd.read_gbq_model()`.

### 2. Machine Learning in Notebooks

Integration with machine learning workflows and best practices:

*   **Guide**: Use `@skill:ml-best-practices`.
*   **MUST READ WHEN**: The task involves machine learning, training a model,
    clustering, classification, regression, or time-series forecasting.

If any "MUST READ WHEN" condition is met, you MUST read the corresponding guide
before proceeding.
