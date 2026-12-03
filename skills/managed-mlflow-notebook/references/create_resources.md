# Creating a Managed MLflow Namespace or Model Registry

When the user wants to create a new Managed Service for MLflow **namespace**
(for training experiments and run artifacts) and/or **model registry** (for
registered models and model version artifacts), call the Managed Service for
MLflow REST API directly.

## What to Ask the User

Ask the user only for:

-   **`PROJECT_ID`**: the Google Cloud project ID.
-   **`LOCATION`**: a supported Private Preview region (`asia-east1`,
    `europe-north1`, or `us-east5`).

Resolve the remaining inputs without extra prompts unless needed:

-   **`BUCKET_NAME`**: an existing Cloud Storage bucket in `PROJECT_ID`. If the
    user did not name a bucket, list existing buckets in the project (for
    example
    `gcloud storage buckets list --project=<PROJECT_ID> --format="value(name)"`)
    and pick an existing bucket in that project (preferring one in `LOCATION` if
    available). Only ask the user if the project has no existing buckets or if
    it is ambiguous which bucket to use.
-   **`NAMESPACE_ID`** and **`REGISTRY_ID`**: use the user's chosen IDs if
    provided; otherwise choose clear, valid IDs (for example `default` or
    project/workload-based names). Both IDs must be **1 to 63 letters, digits,
    underscores, or hyphens, starting and ending with a letter or digit, with no
    dots**.

## Prerequisites

1.  **Check that `mlflow.googleapis.com` is enabled** in `PROJECT_ID` before
    calling the REST API by probing `mlflow.googleapis.com` directly (do **not**
    use `gcloud services list`, which fails if `serviceusage.googleapis.com` is
    disabled or the caller lacks `serviceusage.services.list`):

    ```bash
    TOKEN="$(gcloud auth application-default print-access-token 2>/dev/null || gcloud auth print-access-token)"
    curl -sS -w "\nHTTP_STATUS:%{http_code}\n" \
      -H "Authorization: Bearer $TOKEN" \
      -H "x-goog-user-project: PROJECT_ID" \
      "https://mlflow.googleapis.com/v1alpha/projects/PROJECT_ID/locations"
    ```

    -   If `HTTP_STATUS:200`, `mlflow.googleapis.com` is enabled — continue.
    -   If the response reports `SERVICE_DISABLED` for `mlflow.googleapis.com`
        (or "MLflow API has not been used in project ... before or it is
        disabled"), **tell the user and STOP** — do NOT enable the API yourself
        or continue with resource creation. Tell them to run
        `gcloud services enable mlflow.googleapis.com --project=PROJECT_ID` once
        their organization or project is allowlisted for Private Preview (they
        can check their org ID with `gcloud organizations list`; see
        [Private Preview access errors](../SKILL.md#private-preview-access-errors)).
    -   If `USER_PROJECT_DENIED` is returned, retry once without
        `-H "x-goog-user-project: PROJECT_ID"`.
    -   For other `401` / `403` errors (not `SERVICE_DISABLED` on
        `mlflow.googleapis.com`), report the auth/IAM error and stop.

2.  **Ensure Application Default Credentials (ADC) are configured** on the
    machine running `curl`. If ADC is not configured yet, have the user run
    once:

    ```bash
    gcloud auth application-default login
    ```

    (Add `--no-launch-browser` on a remote Linux host without a local browser.)

3.  **Cloud Storage service agent permissions**: the Managed Service for MLflow
    service agent
    (`service-PROJECT_NUMBER@gcp-sa-mlflow.iam.gserviceaccount.com`) and the
    user/workload principal need `roles/storage.objectUser` on
    `gs://BUCKET_NAME`. If bucket access fails, the user can create the service
    identity and grant access with:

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

```bash
curl -X POST \
  -H "Authorization: Bearer $(gcloud auth application-default print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{"storageUri": "gs://BUCKET_NAME/mlflow-artifacts"}' \
  "https://mlflow.googleapis.com/v1alpha/projects/PROJECT_ID/locations/LOCATION/namespaces?namespaceId=NAMESPACE_ID"
```

## Create a Model Registry

```bash
curl -X POST \
  -H "Authorization: Bearer $(gcloud auth application-default print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{"storageUri": "gs://BUCKET_NAME/mlflow-models"}' \
  "https://mlflow.googleapis.com/v1alpha/projects/PROJECT_ID/locations/LOCATION/registries?registryId=REGISTRY_ID"
```

## Poll the Long-Running Operation

Both create requests return a long-running operation JSON object with a `name`
field (`projects/PROJECT_ID/locations/LOCATION/operations/OPERATION_ID`). Poll
the operation until `"done": true`:

```bash
curl -H "Authorization: Bearer $(gcloud auth application-default print-access-token)" \
  "https://mlflow.googleapis.com/v1alpha/OPERATION_NAME"
```

Replace `OPERATION_NAME` with the `name` value returned by the create request.

-   If the response returns a `SERVICE_DISABLED`, `PERMISSION_DENIED`, `401`, or
    `403` error, follow the **Private Preview access errors** guidance in
    [SKILL.md](../SKILL.md#private-preview-access-errors).
-   Once `"done": true` with no `"error"` field, report the created resource IDs
    and continue with Mode B in [SKILL.md](../SKILL.md#mode-b-fresh-folder)
    using `PROJECT_ID`, `LOCATION`, `NAMESPACE_ID`, and `REGISTRY_ID`.
