# Managed MLflow Control Plane API Reference (Tier 1)

All commands invoke `python3 "$SKILL_DIR/scripts/mlflow_api.py"` and accept
`--project <PROJECT_ID>`, optional `--endpoint <HOST>` (default
`mlflow.googleapis.com`, must match `*.googleapis.com`), and optional
`--api-version <VER>` (default `v1alpha`).

## Naming Rules & IAM Roles

-   **Namespace / Registry IDs:** 1 to 63 letters, digits, underscores, or
    hyphens, starting and ending with a letter or digit, **no dots**.
-   **Create / Update / Delete permissions:** require
    `mlflow.namespaces.{create,update,delete}` /
    `mlflow.registries.{create,update,delete}` (`roles/mlflow.admin` or
    `roles/owner`; project editors receive `403`).
-   **Read / List permissions:** `roles/mlflow.viewer` (or higher) plus
    `roles/serviceusage.serviceUsageConsumer` (`serviceusage.services.use`).

## Cloud Storage Bucket IAM Setup

-   **Caller permission:** users and workload principals need
    `roles/storage.objectUser` on `gs://<BUCKET_NAME>` for artifact access (and
    for create-time validation once enabled on the service).
-   **Service agent permission (required setup/handoff step):** grant
    `roles/storage.objectUser` on the confirmed bucket to the Managed MLflow
    service agent so artifact uploads/downloads and model version copies
    succeed:

    ```bash
    gcloud beta services identity create \
      --service=mlflow.googleapis.com \
      --project=<PROJECT_ID>
    PROJECT_NUMBER=$(gcloud projects describe <PROJECT_ID> --format="value(projectNumber)")
    gcloud storage buckets add-iam-policy-binding gs://<BUCKET_NAME> \
      --member="serviceAccount:service-${PROJECT_NUMBER}@gcp-sa-mlflow.iam.gserviceaccount.com" \
      --role="roles/storage.objectUser"
    ```

## Locations

```bash
python3 "$SKILL_DIR/scripts/mlflow_api.py" list-locations \
  --project <PROJECT_ID> [--page-size 50] [--page-token <TOKEN>]
```

## Namespaces

```bash
# List namespaces
python3 "$SKILL_DIR/scripts/mlflow_api.py" list-namespaces \
  --project <PROJECT_ID> --location <LOCATION>

# Get a namespace
python3 "$SKILL_DIR/scripts/mlflow_api.py" get-namespace \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID>

# Create a namespace (LRO; --bucket scopes storageUri to gs://BUCKET/mlflow-artifacts/NAMESPACE_ID)
python3 "$SKILL_DIR/scripts/mlflow_api.py" create-namespace \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --bucket <CONFIRMED_BUCKET> [--display-name "My NS"] [--description "..."] \
  [--kms-key-name <KMS_KEY>] --wait

# Update namespace metadata (LRO)
python3 "$SKILL_DIR/scripts/mlflow_api.py" update-namespace \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  [--display-name "New Name"] [--description "New desc"] --wait

# Delete a namespace (LRO, destructive - requires explicit user confirmation)
python3 "$SKILL_DIR/scripts/mlflow_api.py" delete-namespace \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --yes --wait
```

## Model Registries

```bash
# List registries
python3 "$SKILL_DIR/scripts/mlflow_api.py" list-registries \
  --project <PROJECT_ID> --location <LOCATION>

# Get a registry
python3 "$SKILL_DIR/scripts/mlflow_api.py" get-registry \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID>

# Create a registry (LRO; --bucket scopes storageUri to gs://BUCKET/mlflow-models/REGISTRY_ID)
python3 "$SKILL_DIR/scripts/mlflow_api.py" create-registry \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --bucket <CONFIRMED_BUCKET> [--display-name "My Reg"] [--description "..."] \
  [--kms-key-name <KMS_KEY>] --wait

# Update registry metadata (LRO)
python3 "$SKILL_DIR/scripts/mlflow_api.py" update-registry \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  [--display-name "New Name"] [--description "New desc"] --wait

# Delete a registry (LRO, destructive - requires explicit user confirmation)
python3 "$SKILL_DIR/scripts/mlflow_api.py" delete-registry \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --yes --wait
```

## Long-Running Operations

```bash
# List operations in a location
python3 "$SKILL_DIR/scripts/mlflow_api.py" list-operations \
  --project <PROJECT_ID> --location <LOCATION> [--filter <EXPR>]

# Get operation status
python3 "$SKILL_DIR/scripts/mlflow_api.py" get-operation \
  --project <PROJECT_ID> --operation <OPERATION_NAME>

# Poll until done (exits non-zero on error or timeout)
python3 "$SKILL_DIR/scripts/mlflow_api.py" wait-operation \
  --project <PROJECT_ID> --operation <OPERATION_NAME> [--timeout 120]

# Cancel an operation
python3 "$SKILL_DIR/scripts/mlflow_api.py" cancel-operation \
  --project <PROJECT_ID> --operation <OPERATION_NAME>
```
