---
name: gcp-managed-spark-workloads
description: >-
  Creates, runs and monitors workloads and runs of Google Cloud Managed Service
  for Apache Spark (Managed Spark, formerly known as Dataproc). The API is the
  Dataproc v2 API, in Private Preview. A workload is a saved Spark job
  (PySpark, Spark SQL, JAR or notebook) with named parameters; a run is one
  execution of it; an ad-hoc run executes a file once without a workload. Use
  when the user asks to create a Managed Spark or Dataproc workload, run a
  workload with parameter values, run a Spark file once as an ad-hoc run, list
  workloads or runs, check or wait for a run, cancel a run, or disable, enable
  or delete a workload. Do NOT use for Serverless batches, interactive sessions
  or cluster jobs, or for writing the Spark code itself (use @skill:gcp-spark),
  or for troubleshooting batches and cluster jobs (use
  @skill:gcp-spark-troubleshooting).
license: Apache-2.0
metadata:
  version: v1
  publisher: google
---

# Managed Spark Workloads and Runs

This skill manages the workloads and runs of Managed Spark with the helper
script `scripts/workloads.py`.

-   A **workload** is a saved Spark job definition: the code file, the compute
    that it runs on, and named parameters.
-   A **run** is one execution of a workload, with values for its parameters.
-   An **ad-hoc run** executes a file once, without a workload. Ad-hoc runs are
    temporary: the service deletes them after a retention period, 14 days by
    default.

Say "Managed Spark" to the user, not "Dataproc". Only the API keeps the Dataproc
name: the host is `dataproc.googleapis.com/v2`.

Managed Spark Workloads is in **Private Preview**. The v2 API serves allowlisted
projects only. For another project, the API answers `404 Method not found`.

--------------------------------------------------------------------------------

### CRITICAL RULES (MUST FOLLOW):

-   **ALWAYS run `check` first** for a project that you did not check in this
    conversation. If it prints `NOT_ALLOWLISTED` (exit code 4), stop. Tell the
    user that Managed Spark Workloads is in Private Preview and that their
    Google Cloud account team can request access for the project. Do not try
    other endpoints, API versions or projects.
-   **ALWAYS use `scripts/workloads.py`.** Never call the API with `curl`, and
    never write your own client.
-   **ALWAYS dry run a change first, and get a yes.** Before `create`, `run`,
    `adhoc`, `enable`, `cancel`, `disable` or `delete`, run the same command
    with `--dry-run` and show the request to the user. A run uses compute and
    costs money. Deleting a workload stops new runs and marks it deleted for 30
    days before purge.
    -   `delete`, `cancel` and `disable`: always stop after the dry run and ask,
        even if the user named the resource.
    -   `create`, `run`, `adhoc` and `enable`: if the user's request names every
        value (project, region, file, parameter values, staging location and
        compute) and asks you to start it, the request is the yes. Show the dry
        run in your reply and continue. If you chose any value yourself, stop
        after the dry run and ask.
-   **NEVER guess** a project, region, Cloud Storage bucket or GKE execution
    target. Ask the user, or find candidates with the commands in this file and
    let the user choose.
-   **ASK where to stage a local file.** A local code file must go to Cloud
    Storage before the service can run it. If the user did not give a staging
    location, ask for one before the dry run, in the same message as your other
    questions. Never choose a bucket yourself, and never create one. If the
    script prints `NEEDS_STAGING` (exit code 5), ask the user, then run the
    command again with `--staging`.
-   **NEVER print access tokens.**
-   Use only the commands and flags that this file or `--help` lists. Run
    `python3 scripts/workloads.py <command> --help` for the details.

--------------------------------------------------------------------------------

## Tooling Prerequisites

-   **Required**: Python 3.8+ and an authenticated `gcloud` CLI. The script uses
    only the Python standard library. Do not `pip install` anything.
-   **Access token**: the script tries, in order, the
    `CLOUDSDK_AUTH_ACCESS_TOKEN` environment variable, Application Default
    Credentials, and the `gcloud` user. If all fail, ask the user to run
    `gcloud auth application-default login`.
-   **Project and region**: the defaults come from the Data Agent Kit settings
    (`~/.config/data-agent-kit/config.json`), then from `gcloud config`. If the
    user names a project or region, pass `--project` and `--region`.
-   **Permissions**: reads need the Viewer role on the project. Create, run,
    cancel, disable, enable and delete need the Editor role, or a custom role
    with the same `dataproc` permissions.
-   **Exit codes**: `0` success, `1` error, `2` the run failed, `3` the run was
    cancelled, `4` the project is not allowlisted, `5` a local file needs a
    staging location, `6` `wait` timed out before the run ended.

## Commands

All commands accept `--project`, `--region`, `--json` (raw API output) and
`--dry-run` (print the request, change nothing).

-   `check`: shows whether the v2 API serves the project.
-   `staging-buckets`: lists the staging buckets of Managed Spark
    (`dataproc-staging-REGION-...`) in the project, to suggest a staging
    location.
-   `list [--no-runs]`: lists the workloads with their last run.
-   `get WORKLOAD`: shows a workload, with its parameters and defaults.
-   `create --workload-id ID --file FILE ...`: creates a workload.
-   `run WORKLOAD [--set NAME=VALUE ...] [--wait]`: starts a run now.
-   `adhoc --file FILE [--set NAME=VALUE ...] [--wait]`: runs a file once.
-   `runs [WORKLOAD] [--limit N]`: lists the runs of a workload. Without a
    workload, it lists the ad-hoc runs.
-   `status RUN [--workload WORKLOAD]`: shows the state, times, parameters,
    error messages and logs link of a run.
-   `wait RUN [--workload WORKLOAD] [--timeout SECONDS]`: waits until the run
    ends, then shows it.
-   `cancel RUN [--workload WORKLOAD]`: cancels a pending or running run.
-   `disable WORKLOAD` and `enable WORKLOAD`: a disabled workload starts no new
    runs.
-   `delete WORKLOAD`: deletes a workload.

`RUN` is a full run name, or a run ID. For a run ID of a workload run, also give
`--workload`. A run ID without `--workload` means an ad-hoc run.

## Workflow: Create a Workload

1.  **Check the project.** Run `python3 scripts/workloads.py check`.
2.  **Get the code.** Use the user's PySpark (`.py`), Spark SQL (`.sql`), JAR
    (`.jar`) or notebook (`.ipynb`) file, local or `gs://`. If the user has no
    code yet, write it first with @skill:gcp-spark.
3.  **Choose the parameters.** A parameter is a value that changes from run to
    run, such as a date. Declare each with `--param NAME` (a value is required
    at each run) or `--param NAME=DEFAULT`. Add a description with
    `--param-description NAME=TEXT`. The code must read the parameters:
    -   PySpark and JAR: at each run, the service adds `--NAME VALUE` to the
        arguments. Parse them, for example with `argparse` and
        `parser.add_argument("--run_date", required=True)`.
    -   Spark SQL: each parameter is a query variable. Refer to it as `${NAME}`
        in the query.
    -   Notebook: each parameter is passed as a notebook parameter (`params`).
4.  **Ask for the staging location.** If the file is on the user's machine, the
    script must upload it to Cloud Storage first. If the user did not give a
    location, ask: "Where in Cloud Storage do you want me to stage FILE?" Ask
    this together with the compute question in the next step. To give choices,
    run `staging-buckets`: it lists the staging buckets that Managed Spark made
    for the project in the region. Do not list all the buckets of the project: a
    project can have thousands. Let the user choose; do not pick one. Pass the
    answer as `--staging gs://BUCKET/PREFIX`. The script uploads the file to
    `STAGING/workloads/WORKLOAD_ID/FILE_NAME`. A `gs://` file needs no staging.
5.  **Choose the compute.** Ask the user where the workload runs:
    -   GKE: `--execution-target
        projects/P/locations/R/attachments/A/virtualClusters/V`. The project
        administrator knows this path.
    -   Serverless: the default. `--runtime-profile` is optional.
    -   During the Private Preview, some projects can run only on GKE. In such a
        project, a Serverless workload is created, but each run fails with
        `serverless placement is not supported`. If you see this error, tell the
        user, ask for a GKE execution target, and offer to delete and create the
        workload again with `--execution-target`.
6.  **Dry run, confirm, create.** Run the full `create` command with `--dry-run`
    and show the request. Get a yes as the critical rules say, then run it
    without `--dry-run`.
7.  **Offer a first run.** Follow the next workflow.

## Workflow: Run a Workload

1.  Run `get WORKLOAD` to see the parameters and their defaults. A workload must
    be `ACTIVE` to run. If it is `DISABLED`, ask before you `enable` it.
2.  Ask the user for each parameter that has no default. Show the defaults that
    the run will use.
3.  Run `run WORKLOAD --set NAME=VALUE ... --dry-run`, show it, and get a yes as
    the critical rules say. Then start the run. Add `--wait` if the user wants
    to wait for the result.
4.  Report the run ID. Use `status` or `wait` to follow it.

## Workflow: Ad-hoc Run

Use an ad-hoc run to test a file before you save it as a workload, or for a
one-time job.

1.  Ask for the staging location and the compute as in the create workflow. The
    script uploads a local file to `STAGING/adhoc/RANDOM_ID/FILE_NAME`.
2.  Give values with `--set NAME=VALUE`. For PySpark and JAR, each becomes
    `--NAME VALUE` in the arguments. For Spark SQL, each becomes a query
    variable. For a notebook, each becomes a notebook parameter (`params`).
3.  Dry run, confirm as the critical rules say, then run `adhoc`.
4.  Tell the user that the ad-hoc run is temporary. If the user will run the
    file again, offer to create a workload.

## Monitor and Troubleshoot a Run

-   `status` shows the state, the start and end times, the parameter values, the
    state messages and a link to the run logs in the Cloud console (`Logs:`).
    Read the state messages first: they usually name the cause.
-   `wait` ends with exit code `2` if the run failed, `3` if it was cancelled,
    and `6` if `--timeout` elapsed before the run ended.
-   A run in `PENDING` or `RUNNING` can be cancelled with `cancel`. Ask first.
-   For a deeper diagnosis, give the user the `Logs:` link. After you fix the
    code, offer an ad-hoc run to test the fix.
