---
name: managed-mlflow-cli
license: Apache-2.0
metadata:
  version: v1
  publisher: google
description: >-
  CLI workflow for Google Cloud Managed Service for MLflow REST APIs (since
  there is no gcloud mlflow command group). Manages Managed MLflow namespaces,
  model registries, locations, and long-running operations, and inspects or
  governs experiments, runs, metric history, artifacts, registered models, model
  versions, tags, and aliases (such as @champion) via the bundled
  scripts/mlflow_api.py tool. Use when listing, creating, updating, or deleting
  Managed MLflow namespaces or registries, polling operations, searching
  experiments/runs/models, or resolving/setting model aliases from the CLI. Do
  NOT use for setting up local .venv/Jupyter notebooks (use the
  managed-mlflow-notebook skill), training-loop metric/model logging (use the
  google-cloud-managed-mlflow Python SDK), or open-source/Databricks MLflow.
---

# Managed MLflow CLI

Operate Google Cloud Managed Service for MLflow from the terminal using the
bundled stdlib-only Python CLI [scripts/mlflow_api.py](scripts/mlflow_api.py)
(Python 3.9+, no extra dependencies). It acquires OAuth tokens in-process via
`gcloud` (never exposing tokens in process arguments), sets
`x-goog-user-project`, validates inputs, and polls long-running operations.

Set `SKILL_DIR` to the directory containing this `SKILL.md`. Treat
`scripts/mlflow_api.py` as an opaque CLI tool: run `--help` or
`<subcommand> --help` for flags rather than reading its source code.

## Step 0: Mandatory API Pre-Check and Region Discovery

> [!IMPORTANT] Before any create, update, delete, or query call, you MUST verify
> that `mlflow.googleapis.com` is enabled in `<PROJECT_ID>` by listing supported
> locations.

```bash
python3 "$SKILL_DIR/scripts/mlflow_api.py" list-locations --project <PROJECT_ID>
```

-   **Success:** `mlflow.googleapis.com` is enabled. You MUST validate
    `<LOCATION>` against the returned `locations` list before running regional
    commands.
-   **`SERVICE_DISABLED` for `mlflow.googleapis.com`** (matching
    `<PROJECT_ID>`): you MUST tell the user and STOP. You MUST NOT run the
    following steps or enable APIs yourself. Instruct them to run
    `gcloud services enable mlflow.googleapis.com --project=<PROJECT_ID>` once
    their organization or project is allowlisted for Private Preview
    (`gcloud organizations list`).
-   **`USER_PROJECT_DENIED`:** you MUST stop and tell the user they need
    `serviceusage.services.use` (`roles/serviceusage.serviceUsageConsumer`) on
    `<PROJECT_ID>` (`roles/mlflow.*` do not include it).
-   **Auth / token error:** ask the user to run
    `gcloud auth application-default login` once (add `--no-launch-browser` on
    headless remote Linux) and retry.

## Safety Rules (Mandatory)

> [!CAUTION] Rules 1, 2, and 4 are stop-and-confirm gates. You MUST get explicit
> user confirmation before creating resources on a bucket, deleting anything, or
> moving or deleting a model alias.

1.  **Confirm Cloud Storage bucket before creating resources:** You MUST NOT
    silently attach a new namespace or registry to an arbitrary existing bucket.
    You MAY list candidate buckets
    (`gcloud storage buckets list --project=<PROJECT_ID>`), but you MUST confirm
    `BUCKET_NAME` with the user first. Passing `--bucket <BUCKET_NAME>`
    automatically scopes the immutable `storageUri` by resource ID
    (`gs://<BUCKET>/mlflow-artifacts/<NAMESPACE>` or
    `gs://<BUCKET>/mlflow-models/<REGISTRY>`).
2.  **Explicit user confirmation for destructive actions:** All delete
    subcommands (`delete-namespace`, `delete-registry`, `delete-experiment`,
    `delete-run`, `delete-model`, `delete-model-version`) and
    `delete-model-alias` require `--yes` and refuse to run without it. You MUST
    confirm the exact resource ID with the user before passing `--yes`.
3.  **Service-agent bucket IAM handoff:** Managed Service for MLflow does not
    validate service-agent bucket permissions at creation time. After creating a
    namespace or registry, you MUST remind the user to grant
    `roles/storage.objectUser` on `gs://<BUCKET_NAME>` to
    `service-${PROJECT_NUMBER}@gcp-sa-mlflow.iam.gserviceaccount.com` (see
    [references/control_plane_api.md](references/control_plane_api.md)) so
    subsequent artifact uploads/downloads succeed.
4.  **Confirm alias changes:** `set-model-alias` and `delete-model-alias` change
    what downstream serving loads via `models:/<NAME>@<ALIAS>`. You MUST show
    the current target (`get-model-version-by-alias`) and confirm with the user
    before moving or deleting an alias such as `champion`.
5.  **Never build registered model resource names by hand:** the
    `registeredModels/{id}` segment is server-assigned and doesn't change on
    rename. You MUST NOT construct it yourself. Pass
    `--name <MLFLOW_MODEL_NAME>` (resolved via search) or `--resource-name`
    exactly as returned by `search-models`.

## Common Intents

-   **"List registered models":** `search-models`
-   **"Which version has `@champion`?":**
    `get-model-version-by-alias --alias champion`
-   **"List versions of a model":**
    `search-model-versions --filter "name='<NAME>'"`
-   **"Compare runs by a metric":**
    `search-runs --order-by "metrics.<KEY> DESC"`
-   **"Promote version N to champion":** confirm, then `set-model-alias`
-   **"Set up a local notebook or .venv":** use the managed-mlflow-notebook
    skill

## Workflow Routing

### Tier 1 — GCP Control Plane (Locations, Namespaces, Registries, Operations)

See [references/control_plane_api.md](references/control_plane_api.md) for all
flags, IAM roles, and examples:

-   **Locations:** `list-locations`
-   **Namespaces:** `list-namespaces`, `get-namespace`, `create-namespace`,
    `update-namespace`, `delete-namespace` (pass `--wait` to poll LROs)
-   **Model Registries:** `list-registries`, `get-registry`, `create-registry`,
    `update-registry`, `delete-registry` (pass `--wait` to poll LROs)
-   **Operations:** `list-operations`, `get-operation`, `wait-operation`,
    `cancel-operation`

### Tier 2 — MLflow Data Plane (Experiments, Runs, Models, Aliases)

See [references/data_plane_api.md](references/data_plane_api.md) for all flags,
filter syntax, and examples:

-   **Experiments:** `search-experiments`, `get-experiment`,
    `create-experiment`, `update-experiment`, `set-experiment-tag`,
    `delete-experiment`, `restore-experiment`
-   **Runs & Metrics:** `search-runs`, `get-run`, `get-metric-history`,
    `list-run-artifacts`, `delete-run`, `restore-run`
-   **Models, Versions & Aliases:** `search-models`, `get-model`,
    `delete-model`, `search-model-versions`, `get-model-version`,
    `get-model-version-by-alias`, `set-model-alias`, `delete-model-alias`,
    `set-model-tag`, `set-model-version-tag`, `delete-model-version`

## Common Quick Examples

```bash
# List namespaces in a region
python3 "$SKILL_DIR/scripts/mlflow_api.py" list-namespaces \
  --project <PROJECT_ID> --location <LOCATION>

# Create a namespace and wait for the LRO to finish
python3 "$SKILL_DIR/scripts/mlflow_api.py" create-namespace \
  --project <PROJECT_ID> --location <LOCATION> \
  --namespace <NAMESPACE_ID> --bucket <CONFIRMED_BUCKET> --wait

# Check which model version currently has the @champion alias
python3 "$SKILL_DIR/scripts/mlflow_api.py" get-model-version-by-alias \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --name <MODEL_NAME> --alias champion
```
