# Pre-launch checklist for Google-provided templates

Apply before presenting any `gcloud dataflow` launch command for a
Google-provided template. Present **one** command using only user-supplied or
project-verified resource names; never invent names, flags, or parameters.

## 1. Starting command and required flags

For **Flex** templates, start from:

```
gcloud dataflow flex-template run <JOB_NAME> --project=<PROJECT> --region=<REGION> --template-file-gcs-location=gs://dataflow-templates-<REGION>/latest/flex/<TEMPLATE> --service-account-email=<WORKER_ACCOUNT> --subnetwork=regions/<REGION>/subnetworks/<SUBNET> --disable-public-ips --additional-experiments=block_project_ssh_keys --enable-streaming-engine --parameters=<NAME>=<VALUE>,<NAME>=<VALUE>
```

For **Classic** templates, use `gcloud dataflow jobs run <JOB_NAME>
--gcs-location=gs://dataflow-templates-<REGION>/latest/<TEMPLATE>
--staging-location=gs://<BUCKET>/staging` (no `--temp-location`) with the same
flags. Omit `--enable-streaming-engine` for batch templates.

-   **`--region` and regional bucket:** Always pass `--region` and use
    `gs://dataflow-templates-<REGION>/latest/` (omitting `--region` silently
    defaults to `us-central1`).
-   **`--service-account-email`:** Worker account with `roles/dataflow.worker`.
-   **`--subnetwork`:** Use a subnet in `<REGION>`.
-   **`--disable-public-ips`:** Needs Private Google Access on the subnet. If it
    is off, never change the subnet without approval: use another subnet that
    has it, else launch without this flag and say so. If an org policy forbids
    external IPs, stop and report instead.
-   **`--additional-experiments=block_project_ssh_keys`:** Always include;
    prevents SSH-key org policy stalls. Never relax an org policy.
-   **`--enable-streaming-engine`:** Streaming only; off by default on Java
    templates.

## 2. Read-only pre-launch checks

Run only checks for resources the job uses as **separate standalone commands**.
If a check fails or a required role is missing, stop: do not launch, and do not
create or change resources or grant roles, even when you cannot ask. Report
every failed check with the command that would fix it and the launch command to
run afterwards.

-   **Template object:**
    `gcloud storage ls gs://dataflow-templates-<REGION>/latest/flex/<TEMPLATE>`
    (omit `flex/` for Classic). Verify object exists.
-   **Subnets:** `gcloud compute networks subnets list --project=<PROJECT>
    --regions=<REGION>
    --format="table(name,network.basename(),privateIpGoogleAccess)"`. Verify
    subnet exists and `privateIpGoogleAccess=True` for `--disable-public-ips`.
-   **Project Dataflow roles:** `gcloud projects get-iam-policy <PROJECT>
    --flatten="bindings[].members" --filter="bindings.members:(<WORKER_ACCOUNT>
    dataflow-service-producer-prod)"
    --format="table(bindings.role,bindings.members)"`. Verify `<WORKER_ACCOUNT>`
    has `roles/dataflow.worker` and
    `service-<PROJECT_NUMBER>@dataflow-service-producer-prod.iam.gserviceaccount.com`
    has `roles/dataflow.serviceAgent`.
-   **BigQuery table** (sink):
    `bq show --schema --format=prettyjson <PROJECT>:<DATASET>.<TABLE>`. Verify
    table exists and schema matches.
-   **BigQuery dataset** (sink):
    `bq show --format=prettyjson <PROJECT>:<DATASET>`. Verify `access` grants
    `<WORKER_ACCOUNT>` `WRITER`, `OWNER`, or `roles/bigquery.dataEditor`.
-   **Pub/Sub subscription** (source; for `inputTopic`, check topic IAM for
    Pub/Sub Editor): `gcloud pubsub subscriptions describe <SUBSCRIPTION>
    --project=<PROJECT> --format="yaml(name,deadLetterPolicy)"`. Verify it
    exists with no `deadLetterPolicy`.
-   **Pub/Sub IAM** (source): `gcloud pubsub subscriptions get-iam-policy
    <SUBSCRIPTION> --project=<PROJECT> --flatten="bindings[].members"
    --format="table(bindings.role,bindings.members)"`. Verify `<WORKER_ACCOUNT>`
    has `roles/pubsub.subscriber`.

## 3. Parameter and flag traps

-   **Flags and parameters:** Take CLI flags only from `--help` and template
    parameters only from template metadata; pass other Beam pipeline options
    (not already a CLI flag) via `--additional-pipeline-options`.
-   **`PubSub_to_BigQuery_Flex`:** Set one of `inputSubscription` or
    `inputTopic`; prefer a dedicated subscription
    (`gcloud pubsub topics list-subscriptions projects/<PROJECT>/topics/<TOPIC>`),
    as `inputTopic` drops downtime messages and shared subscriptions split them.
    Do not pre-create the error table (auto-created on first bad record) and do
    not rely on a Pub/Sub dead-letter policy. Leave Storage Write API off unless
    asked; for exactly-once, set
    `useStorageWriteApi=true,storageWriteApiTriggeringFrequencySec=5` with
    `--enable-streaming-engine`.
-   **UDFs:** Avoid `?.` and `??` in JavaScript UDFs (unsupported by the
    template JS engine); Python UDFs returning `None` route records to the error
    table instead of dropping them.
-   **`BigQuery_to_Parquet`:** Inspect spec with `gcloud storage cat`; if
    `image` names `bigquery-to-parquet`, warn it fails on the retired BigQuery
    Storage `v1beta1` API and offer `EXPORT DATA` (`format='PARQUET'`) or
    `bq extract --destination_format=PARQUET` first.
-   **Worker region:** With Streaming Engine, keep `--worker-region` unset or
    equal to `--region`.
