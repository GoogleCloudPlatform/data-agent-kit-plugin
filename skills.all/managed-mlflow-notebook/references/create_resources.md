# Creating a Managed MLflow Namespace or Model Registry

When the user wants to create a new Managed Service for MLflow **namespace**
(for training experiments and run artifacts) and/or **model registry** (for
registered models and model version artifacts), call the Managed Service for
MLflow REST API directly.

## What to Ask and Confirm

Ask the user for:

-   **`PROJECT_ID`**: the Google Cloud project ID.
-   **`LOCATION`**: a supported Managed Service for MLflow region (validated
    against the `locations` returned by the API pre-check below).

Resolve and confirm the remaining inputs before calling the API:

-   **`BUCKET_NAME`**: an existing Cloud Storage bucket in `PROJECT_ID`. If the
    user did not name a bucket, you may list candidate buckets in the project
    (`gcloud storage buckets list --project=PROJECT_ID --format="value(name)"`),
    but **always confirm the target `BUCKET_NAME` with the user** (or offer to
    use/create a dedicated bucket) before creating resources on it or modifying
    its IAM policy—never silently attach an MLflow resource to an arbitrary
    existing bucket.
-   **`NAMESPACE_ID`** and **`REGISTRY_ID`**: use the user's chosen IDs if
    provided; otherwise propose clear, valid IDs (for example `default` or
    project/workload-based names). Both IDs must be **1 to 63 letters, digits,
    underscores, or hyphens, starting and ending with a letter or digit, with no
    dots**.

## Prerequisites

1.  **Check that `mlflow.googleapis.com` is enabled** in `PROJECT_ID` before
    calling the REST API by probing `mlflow.googleapis.com` directly (do **not**
    use `gcloud services list`, which fails if `serviceusage.googleapis.com` is
    disabled or the caller lacks `serviceusage.services.list`). Pass the OAuth
    bearer token via `curl` stdin (`-K -`) so it is never exposed in process
    arguments:

    ```bash
    TOKEN="$(gcloud auth application-default print-access-token 2>/dev/null || gcloud auth print-access-token)"
    printf 'header = "Authorization: Bearer %s"\n' "$TOKEN" | \
      curl -sS -K - -w "\nHTTP_STATUS:%{http_code}\n" \
        -H "x-goog-user-project: PROJECT_ID" \
        "https://mlflow.googleapis.com/v1alpha/projects/PROJECT_ID/locations"
    ```

    -   If `HTTP_STATUS:200`, `mlflow.googleapis.com` is enabled — validate
        `LOCATION` against the returned `locations` list and continue.
    -   If the response reports `SERVICE_DISABLED` for `mlflow.googleapis.com`
        **and `ErrorInfo.metadata.consumer` matches `PROJECT_ID`'s project
        number**, **tell the user and STOP** — do NOT enable the API yourself or
        continue with resource creation. Tell them to run
        `gcloud services enable mlflow.googleapis.com --project=PROJECT_ID` once
        their organization or project is allowlisted for Private Preview (they
        can check their org ID with `gcloud organizations list`; see
        [Private Preview access errors](../SKILL.md#private-preview-access-errors)).
    -   If `USER_PROJECT_DENIED` is returned, do **not** retry without
        `-H "x-goog-user-project: PROJECT_ID"` (omitting it bills the OAuth
        client's project and can misleadingly return `SERVICE_DISABLED`). Stop
        and tell the user they need `serviceusage.services.use` on `PROJECT_ID`
        (`roles/serviceusage.serviceUsageConsumer`; `roles/mlflow.*` do not
        include it).
    -   For other `401` / `403` errors (not `SERVICE_DISABLED` on
        `mlflow.googleapis.com`), report the auth/IAM error and stop.

2.  **Ensure Application Default Credentials (ADC) are configured** on the
    machine running `curl`. If ADC is not configured yet, have the user run
    once:

    ```bash
    gcloud auth application-default login
    ```

    (Add `--no-launch-browser` on a remote Linux host without a local browser.)

3.  **Cloud Storage IAM requirements (caller vs. service agent)**:

    -   **Caller permission:** users and workload principals need
        `roles/storage.objectUser` on `gs://BUCKET_NAME` for artifact access.
        Once create-time bucket validation is enabled on the service, `POST`
        will fail with `STORAGE_BUCKET_PERMISSION_DENIED` if the calling user's
        own credentials lack bucket object permissions (binding only the service
        agent will not unblock creation).
    -   **Service agent permission (required setup/handoff step for artifact
        operations):** Managed Service for MLflow does not validate service
        agent permissions at resource creation time, so creation can succeed
        while later artifact uploads/downloads fail with `FAILED_PRECONDITION` /
        `PERMISSION_DENIED`. Ensure the service identity exists and holds
        `roles/storage.objectUser` on the confirmed `gs://BUCKET_NAME`:

        ```bash
        gcloud beta services identity create \
          --service=mlflow.googleapis.com \
          --project=PROJECT_ID
        PROJECT_NUMBER=$(gcloud projects describe PROJECT_ID --format="value(projectNumber)")
        gcloud storage buckets add-iam-policy-binding gs://BUCKET_NAME \
          --member="serviceAccount:service-${PROJECT_NUMBER}@gcp-sa-mlflow.iam.gserviceaccount.com" \
          --role="roles/storage.objectUser"
        ```

## Create a Namespace

Scope the default `storageUri` prefix by `NAMESPACE_ID` (unless the user
specifies an explicit `storageUri`) so multiple namespaces in the same bucket do
not share an immutable artifact root. Pass `$TOKEN` via `-K -` and keep
`-H "x-goog-user-project: PROJECT_ID"`:

```bash
TOKEN="$(gcloud auth application-default print-access-token 2>/dev/null || gcloud auth print-access-token)"
printf 'header = "Authorization: Bearer %s"\n' "$TOKEN" | \
  curl -sS -K - -w "\nHTTP_STATUS:%{http_code}\n" -X POST \
    -H "x-goog-user-project: PROJECT_ID" \
    -H "Content-Type: application/json" \
    -d '{"storageUri": "gs://BUCKET_NAME/mlflow-artifacts/NAMESPACE_ID"}' \
    "https://mlflow.googleapis.com/v1alpha/projects/PROJECT_ID/locations/LOCATION/namespaces?namespaceId=NAMESPACE_ID"
```

## Create a Model Registry

Scope the default `storageUri` prefix by `REGISTRY_ID` (unless the user
specifies an explicit `storageUri`):

```bash
TOKEN="$(gcloud auth application-default print-access-token 2>/dev/null || gcloud auth print-access-token)"
printf 'header = "Authorization: Bearer %s"\n' "$TOKEN" | \
  curl -sS -K - -w "\nHTTP_STATUS:%{http_code}\n" -X POST \
    -H "x-goog-user-project: PROJECT_ID" \
    -H "Content-Type: application/json" \
    -d '{"storageUri": "gs://BUCKET_NAME/mlflow-models/REGISTRY_ID"}' \
    "https://mlflow.googleapis.com/v1alpha/projects/PROJECT_ID/locations/LOCATION/registries?registryId=REGISTRY_ID"
```

Before polling, inspect the `POST` HTTP status and JSON body. Several distinct
failures share HTTP `403` (`PERMISSION_DENIED`), so match on the
`ErrorInfo.reason` in `error.details` and check them in this order:

-   If `HTTP_STATUS` is `409` (`ALREADY_EXISTS`), report that the ID already
    exists and ask whether to reuse it or choose another ID.
-   If the reason is `SERVICE_DISABLED` (matching `PROJECT_ID`), or the status
    is `401`, follow
    [Private Preview access errors](../SKILL.md#private-preview-access-errors).
-   If the reason is `USER_PROJECT_DENIED`, stop and point the user to
    `roles/serviceusage.serviceUsageConsumer`.
-   If the reason is `STORAGE_BUCKET_PERMISSION_DENIED`, the caller lacks Cloud
    Storage object permissions on the bucket; point them to
    `roles/storage.objectUser` on `gs://BUCKET_NAME`.
-   If the reason is `IAM_PERMISSION_DENIED` and `metadata.permission` names
    `mlflow.namespaces.create` or `mlflow.registries.create`, tell the user that
    creating namespaces/registries requires `roles/mlflow.admin` or
    `roles/owner` (project editors receive `403`).
-   For any other non-`2xx` status or JSON `"error"` response (for example `400`
    or `404` for a missing bucket, or a `403` with a different reason), report
    the error as returned and stop.

## Poll the Long-Running Operation

A successful `2xx` create request returns a long-running operation JSON object
with a `name` field
(`projects/PROJECT_ID/locations/LOCATION/operations/OPERATION_ID`). Fetch the
token once before the loop and poll in a bounded loop, breaking on non-`2xx`, a
top-level `"error"`, or `"done": true`:

```bash
OPERATION_NAME="<name-from-create-response>"
TOKEN="$(gcloud auth application-default print-access-token 2>/dev/null || gcloud auth print-access-token)"
for _ in $(seq 1 30); do
  RESP="$(printf 'header = "Authorization: Bearer %s"\n' "$TOKEN" | \
    curl -sS -K - -w "\nHTTP_STATUS:%{http_code}\n" \
      -H "x-goog-user-project: PROJECT_ID" \
      "https://mlflow.googleapis.com/v1alpha/${OPERATION_NAME}")"
  STATUS="$(printf '%s\n' "$RESP" | sed -n 's/^HTTP_STATUS://p')"
  BODY="$(printf '%s\n' "$RESP" | sed '/^HTTP_STATUS:/d')"
  echo "$BODY"
  if [[ "$STATUS" != 2* ]] || echo "$BODY" | grep -qE '"(done"[[:space:]]*:[[:space:]]*true|error"[[:space:]]*:)'; then
    break
  fi
  sleep 2
done
```

Handle the terminal state:

-   If `STATUS` is non-`2xx`, the response contains an `"error"` field, or the
    operation does not finish within the polling window, report the error or
    operation name and stop.
-   Once `"done": true` with no `"error"` field, report the created resource
    ID(s) and remind the user of the service agent bucket IAM step above if not
    yet granted.
-   **If the user also requested a notebook**, continue with
    [Mode B: Fresh folder](../SKILL.md#mode-b-fresh-folder) (asking for any
    remaining namespace or registry ID not created here); **otherwise stop**.
