# Dataflow launch failures

Diagnosing a job is read-only: do not cancel, drain, update, relaunch, or
rebuild a launch command unless asked. Verify the exact error text in the job
logs before recommending a fix; if an error is not listed here, diagnose from
the log itself rather than forcing a match. Never relax an organization policy
or enable an API to bypass a failure.

## Read the error logs

The job message is often generic; check error-level logs first as standalone
commands (widen `--freshness` if the job is older than 1 day):

```
gcloud dataflow jobs list --region=<REGION> --project=<PROJECT> --filter="name=<JOB_NAME>" --format="table(id,name,state,creationTime)"
```

```
gcloud logging read 'resource.type="dataflow_step" AND resource.labels.job_id="<JOB_ID>" AND severity>=ERROR' --project=<PROJECT> --freshness=1d --limit=20 --format="value(textPayload,jsonPayload.message)"
```

## Failed jobs

-   **`constraints/compute.managed.blockProjectSshKeys`**
    -   **Cause:** Org policy blocks project-wide SSH keys.
    -   **Fix:** Add `--additional-experiments=block_project_ssh_keys`.
-   **`likely a quota issue or a Compute Engine stockout`**
    -   **Cause:** Generic wrapper message.
    -   **Fix:** Read the specific cause (often an org policy constraint) later
        in the same message.

## Jobs showing `RUNNING` with no progress

-   **No workers start; repeating
    `constraints/compute.managed.blockProjectSshKeys`**
    -   **Cause:** SSH-key org policy (Classic retries instead of failing). For
        any other `constraints/compute.*` constraint, read and report the exact
        constraint name instead of assuming this one.
    -   **Fix:** Add `--additional-experiments=block_project_ssh_keys` (or
        report the named constraint if different).
