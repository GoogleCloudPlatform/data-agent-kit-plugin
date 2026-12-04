# Managed MLflow Data Plane API Reference (Tier 2)

Use these subcommands to inspect experiments, runs, metric histories, artifacts,
registered models, model versions, tags, and aliases from the CLI without
opening a Python notebook. For high-frequency training-loop logging
(`mlflow.log_metric`, `mlflow.log_param`, `mlflow.<flavor>.log_model`), use the
`google-cloud-managed-mlflow` Python SDK instead.

## Experiments (Namespace-Scoped)

```bash
# Search experiments
python3 "$SKILL_DIR/scripts/mlflow_api.py" search-experiments \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  [--filter "name LIKE 'fraud%'"] [--max-results 25] \
  [--order-by "last_update_time DESC"] [--view-type ACTIVE_ONLY]

# Get experiment by ID or by name
python3 "$SKILL_DIR/scripts/mlflow_api.py" get-experiment \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --experiment-id <EXP_ID>

python3 "$SKILL_DIR/scripts/mlflow_api.py" get-experiment \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --experiment-name <EXP_NAME>

# Create, rename, tag, delete (requires --yes), or restore an experiment
python3 "$SKILL_DIR/scripts/mlflow_api.py" create-experiment \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --name <EXP_NAME>
# Custom artifact locations are unsupported; experiment artifacts are stored
# under the namespace's storage_uri.

python3 "$SKILL_DIR/scripts/mlflow_api.py" update-experiment \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --experiment-id <EXP_ID> --new-name <NEW_NAME>

python3 "$SKILL_DIR/scripts/mlflow_api.py" set-experiment-tag \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --experiment-id <EXP_ID> --key <KEY> --value <VALUE>

python3 "$SKILL_DIR/scripts/mlflow_api.py" delete-experiment \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --experiment-id <EXP_ID> --yes

python3 "$SKILL_DIR/scripts/mlflow_api.py" restore-experiment \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --experiment-id <EXP_ID>
```

## Runs, Metrics & Artifacts (Namespace-Scoped)

```bash
# Search runs across one or more experiment IDs
python3 "$SKILL_DIR/scripts/mlflow_api.py" search-runs \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --experiment-id <EXP_ID> [--experiment-id <EXP_ID_2>] \
  [--filter "metrics.val_auc > 0.90"] [--order-by "metrics.val_auc DESC"] \
  [--max-results 20] [--view-type ACTIVE_ONLY]

# Get a run, its metric history, or its logged artifacts
python3 "$SKILL_DIR/scripts/mlflow_api.py" get-run \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --run-id <RUN_ID>

python3 "$SKILL_DIR/scripts/mlflow_api.py" get-metric-history \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --run-id <RUN_ID> --metric-key <METRIC_KEY>

python3 "$SKILL_DIR/scripts/mlflow_api.py" list-run-artifacts \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --run-id <RUN_ID> [--path <SUBPATH>]

# Delete (requires --yes) or restore a run
python3 "$SKILL_DIR/scripts/mlflow_api.py" delete-run \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --run-id <RUN_ID> --yes

python3 "$SKILL_DIR/scripts/mlflow_api.py" restore-run \
  --project <PROJECT_ID> --location <LOCATION> --namespace <NAMESPACE_ID> \
  --run-id <RUN_ID>
```

## Registered Models, Versions, Tags & Aliases (Registry-Scoped)

```bash
# Search or get registered models
python3 "$SKILL_DIR/scripts/mlflow_api.py" search-models \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  [--filter "name LIKE 'fraud%'"] [--max-results 25]

python3 "$SKILL_DIR/scripts/mlflow_api.py" get-model \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --name <MODEL_NAME>
# Or pass the exact server-assigned resource name from search-models output:
#   --resource-name projects/<P>/locations/<L>/registries/<R>/registeredModels/<ID>
# Registered models don't expose aliases; check a specific alias with
# get-model-version-by-alias, or a version's aliases with get-model-version.

# Search or get model versions
python3 "$SKILL_DIR/scripts/mlflow_api.py" search-model-versions \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  [--filter "name='<MODEL_NAME>'"] [--max-results 25]

python3 "$SKILL_DIR/scripts/mlflow_api.py" get-model-version \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --name <MODEL_NAME> --version <VERSION>

# Resolve, set, or delete aliases (for example @champion)
python3 "$SKILL_DIR/scripts/mlflow_api.py" get-model-version-by-alias \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --name <MODEL_NAME> --alias champion

# Confirm with the user before moving or deleting an alias
python3 "$SKILL_DIR/scripts/mlflow_api.py" set-model-alias \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --name <MODEL_NAME> --alias champion --version <VERSION>

python3 "$SKILL_DIR/scripts/mlflow_api.py" delete-model-alias \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --name <MODEL_NAME> --alias champion --yes

# Tag a registered model or model version
python3 "$SKILL_DIR/scripts/mlflow_api.py" set-model-tag \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --name <MODEL_NAME> --key <KEY> --value <VALUE>

python3 "$SKILL_DIR/scripts/mlflow_api.py" set-model-version-tag \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --name <MODEL_NAME> --version <VERSION> --key <KEY> --value <VALUE>

# Delete a model version or registered model (destructive - requires --yes)
python3 "$SKILL_DIR/scripts/mlflow_api.py" delete-model-version \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --name <MODEL_NAME> --version <VERSION> --yes

python3 "$SKILL_DIR/scripts/mlflow_api.py" delete-model \
  --project <PROJECT_ID> --location <LOCATION> --registry <REGISTRY_ID> \
  --name <MODEL_NAME> --yes
```
