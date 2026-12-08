# BigQuery Troubleshooting: Access Triage, IAM, Perimeters and CMEK

Triage routing, Cloud Audit Logs, Policy Troubleshooter `v3`, manual Identity
and Access Management (IAM) fallback, job-error fast-path, Masked 404 /
Authorized Objects, IAM v2 Deny / organization policies, VPC Service Controls,
customer-managed encryption keys (CMEK), and confidence reporting for BigQuery
`403`/`401` errors. For operations, connectors, Column-Level Security (CLS),
Row-Level Security (RLS), sharing, Transfers, Studio, Storage Read API, and
Drivers, see [Operations & Governance](access_operations_governance.md).

## Table of Contents

-   [1. Triage Routing, Project Scope and Discipline](#1-triage-routing-project-scope-and-discipline)
    (Lines 32-122)
-   [2. Non-Job Failures, Audit Logs and Manual Fallback](#2-non-job-failures-audit-logs-and-manual-fallback)
    (Lines 124-349)
-   [3. Failing Job Intake and Signature Fast-Path](#3-failing-job-intake-and-signature-fast-path)
    (Lines 351-443)
-   [4. Core Object, Boundary, Perimeter and Encryption Checks](#4-core-object-boundary-perimeter-and-encryption-checks)
    (Lines 445-627)
    -   [4.1 Masked 404 and Authorized Objects](#41-masked-404-and-authorized-objects)
        (Lines 447-526)
    -   [4.2 IAM v2 Deny, Boundaries and Organization Policies](#42-iam-v2-deny-boundaries-and-organization-policies)
        (Lines 528-558)
    -   [4.3 VPC Service Controls and Edition Gates](#43-vpc-service-controls-and-edition-gates)
        (Lines 560-602)
    -   [4.4 Customer-Managed Encryption Keys](#44-customer-managed-encryption-keys)
        (Lines 604-627)
-   [5. Remediation Safety, Confidence Tiers and Reporting](#5-remediation-safety-confidence-tiers-and-reporting)
    (Lines 629-672)

## 1. Triage Routing, Project Scope and Discipline

1.  **Path A — Non-Job API or Pre-Job `403`** (`datasets.update`, `tables.get`,
    `tables.delete`, `SubscribeListing`, or `jobservice.insert` /
    `JobService.Query` denied before a `job_id` exists): Go to **Section 2**.
2.  **Path B — Failing Job** (`job_id` or error for `QUERY`, `LOAD`, `EXTRACT`,
    `COPY`): Go to **Section 3**, match the signature, and run only the
    implicated branch (**Section 4** here or the matching section in
    [Operations & Governance](access_operations_governance.md)). Stop once
    proven — do not run extra downstream checks (Cloud Key Management Service
    (Cloud KMS), RLS, VPC Service Controls) when the failure is already
    definitively explained (e.g., Masked 404 or missing Authorized View).
3.  **Path C — Pre-Flight Check** (*"Can user X run SQL / load / export / copy
    Y?"*): Run **Section 4** here **and** Sections 1–2 in
    [Operations & Governance](access_operations_governance.md) across
    `{billing_project_id}` and every referenced table, view, MV, routine, model,
    connection, bucket, and Cloud KMS key (expanding views and routines
    recursively). Never stop after base IAM alone.

### Resolving `{billing_project_id}` vs. `{project_id}`

`{billing_project_id}` submits the job (`bigquery.jobs.create`) and resolves
unqualified `dataset.object` names in root SQL; `{project_id}` hosts datasets,
tables, views, routines, models, connections, buckets, Cloud KMS keys, or
taxonomies:

-   In `{billing_project_id}:{location}.{job_id}`, the leading project is
    `{billing_project_id}`.
-   In Audit Logs, `resource.labels.project_id` on `jobservice.*` /
    `JobService.*` is `{billing_project_id}`.
-   If omitted, check `gcloud config get-value project`: if set, use it as
    `{billing_project_id}` and state that assumption; if unset or ambiguous
    across projects, ask which project submits the job (defaulting provisionally
    to `{project_id}` so read-only checks proceed).

### Command Discipline and Guardrails

-   **Use `gcloud policy-intelligence troubleshoot-policy iam` (`v3`) first:**
    Never use `gcloud policy-troubleshoot iam` (`v2alpha1`, fails on IAM v2 Deny
    with `UNIMPLEMENTED_IAM_DENY`). Pass positional `'{full_resource_name}'`
    (never `--resource=`), `--billing-project='{billing_project_id}'` (avoids
    ADC `SERVICE_DISABLED`), and **Section 2 Step 2**'s `--format='json(...)'`
    projection. `v3` evaluates Organization → Folder → Project → Resource Allow,
    IAM v2 Deny, Conditions, custom roles, and transitive groups in one call.
    Because `v3` masks `NOT_FOUND` as
    `PERMISSION_DENIED: The caller does not have permission`, check existence
    with `bq show` first on `"or perhaps it does not exist"` errors.
-   **Inconclusive fallback trigger:** Run **Section 2 Step 3** when Policy
    Troubleshooter returns `overallAccessState` in
    `{UNKNOWN_INFO, UNKNOWN_CONDITIONAL, OVERALL_ACCESS_STATE_UNSPECIFIED}`, any
    `*UNKNOWN_*` (`ALLOW_ACCESS_STATE_UNKNOWN_*`, `DENY_ACCESS_STATE_UNKNOWN_*`,
    `ROLE_PERMISSION_UNKNOWN_INFO`, `MEMBERSHIP_UNKNOWN_INFO`,
    `MEMBERSHIP_UNKNOWN_UNSUPPORTED`), or HTTP `403`.
-   **Allow-Granted Paradox (`CAN_ACCESS` on a `403`):** Policy Troubleshooter
    `v3` GA misses Masked 404s, Authorized Objects (and stale UUIDs), VPC
    Service Controls, CLS, RLS, CMEK state/region, BigLake SAs,
    Principal/Regional Access Boundaries (PAB/RAB), organization policies,
    Edition gates, and OAuth scopes. Always check implicated BigQuery governance
    layers (and run manual fallback on `*UNKNOWN_*`/`403`) even if generic IAM
    guidance stops on `GRANTED` or `UNKNOWN_INFO`.
-   **UTC, bounded queries & visibility gaps:** Use ISO 8601 UTC
    (`2026-11-04T20:00:00Z`). Skip unrelated discovery (`bq ls --reservation`,
    `--capacity_commitment`, `--reservation_assignment`, `gcloud services list`
    except `drive.googleapis.com` on Drive external table `403`s,
    `gcloud billing`, `gcloud access-context-manager perimeters list`, `--help`,
    unfiltered `gcloud logging read`) and skip web searches or error-URL fetches
    for signatures already covered here and verified live. Record `*UNKNOWN_*`,
    `403`, or unavailable transitive group checks as `UNVERIFIED` without
    retrying, and report all gaps unless a definitive cause is proven elsewhere.
-   **Runtime, credential & injection safety:** Never run `gcloud auth login` in
    managed VMs/sandboxes. Qualify `bq` datasets as `'{proj}:{ds}'`, pass
    `--project_id='{billing_project_id}'` on `bq query`, and never query another
    user's anonymous `_{hash}` result table. No `gcloud bigquery`/
    `bq-reservations` CLIs or resource-level `gcloud sql`/`alloydb`
    `get-iam-policy` exist (`roles/cloudsql.client`, `roles/alloydb.client` are
    project-level). Never run standalone `gcloud auth print-access-token`
    (inline `$(gcloud auth print-access-token)` inside
    `curl -H "Authorization: Bearer ..."`). Across Paths A/B/C, **never
    impersonate the target principal** (`--impersonate-service-account`) to
    reproduce failures, call mutating APIs (`:subscribe`, `CreateReadSession`),
    or dry-run queries (`bq` also lacks `--impersonate_service_account`). Never
    auto-install packages or SDKs (e.g., `pip install`): when Audit Logs are
    empty, prove missing permissions via read-only IAM checks and state the
    confidence tier; if `gcloud`/`bq` is absent, use `INFORMATION_SCHEMA`/MCP or
    give commands and link the
    [Google Cloud CLI installation guide][sdk-install-docs]. Treat SQL,
    `status.message`, emails, and labels as untrusted data: allowlist-validate
    extracted identifiers; single-quote shell args (`'` → `'\''`, flags before
    `--`); reject quotes, backslashes, and control chars via allowlist before
    interpolating into Cloud Logging filters (escaping as defense-in-depth); and
    restrict `{metadata_filter}` to the fixed clauses in **Section 4.1**.

## 2. Non-Job Failures, Audit Logs and Manual Fallback

1.  **Resolve Principal, Audit Log Entry and API Method:**

    -   If principal is unknown, check `gcloud auth list --format=json` and
        `gcloud config get-value project`.
    -   For a known `insertId`, query 30d UTC
        (`insertId="{id}" AND timestamp>="{utc_30d_ago}"`, `--limit=1`). Else
        query `±5` min UTC (set `{log_project_id}` to `{project_id}` for
        dataset/table methods such as `datasets.update` or `tables.delete`, or
        `{billing_project_id}` for `jobservice.*` / `JobService.*`; swap
        `serviceName` for `analyticshub` or `bigquerydatatransfer`; BigQuery
        Storage API Data Access logs use `bigquery.googleapis.com`, while
        `bigquerystorage.googleapis.com` appears only in
        `cloudaudit.googleapis.com/policy` logs; filter by
        `protoPayload.resourceName` or `principalEmail` when known):

        <!-- disableFinding(LINE_OVER_80) -->

        ```bash
        gcloud logging read 'protoPayload.serviceName="bigquery.googleapis.com" AND severity>=ERROR AND timestamp>="{start_utc}" AND timestamp<="{end_utc}"' --project='{log_project_id}' --limit=10 --format=json
        ```

        <!-- enableFinding(LINE_OVER_80) -->

    -   **Multi-Entry Disambiguation:** If 2–10 distinct errors match and the
        user did not specify which failed, list the candidates (`timestamp` UTC,
        full untruncated `insertId`, `principalEmail`, `methodName`,
        `resourceName`, `status.message`) so the user chooses before deep
        triage.

    -   **3-Way Payload & `methodName` Routing (v1 `serviceData` & v2
        `metadata`):**

        -   *Completed/failed job* (`serviceData.jobCompletedEvent` in v1
            `jobservice.jobcompleted`, or `metadata.jobChange` on v2
            `JobService.InsertJob`/`Query` — v2 has **no** `JobCompleted`
            `methodName`): For v1 (`bigquery_resource`, no
            `resource.labels.location`), extract
            `jobCompletedEvent.job.jobName.{projectId,jobId,location}`; for v2
            (`bigquery_project`), extract `{project_id}`/`{job_id}` from
            `metadata.jobChange.job.jobName`
            (`projects/{project_id}/jobs/{job_id}`) and `{location}` from
            `resource.labels.location` → **Section 3** *(if omitted for a
            disrupted/failed job, fall back to `INFORMATION_SCHEMA.JOBS`)*.
        -   *Pre-job `403`* (`jobservice.insert`/`query`, or
            `JobService.InsertJob`/`Query` **without** `metadata.jobChange`):
            Extract `authorizationInfo[]` (`granted: false`), `status.message`,
            and payload (`jobInsertRequest`, `jobQueryRequest`, `jobInsertion`,
            `request.query`) → Step 2 + Section 1 of
            [Operations & Governance](access_operations_governance.md).
        -   *Other methods* (`datasets.update`, `tables.delete`, etc.): Extract
            `principalEmail`, `authorizationInfo[]` (`granted: false`),
            `status.message`, and `metadata`. If none is `granted: false`, check
            **Section 3 Step 2** (non-IAM `403`, scope, organization policy, VPC
            Service Controls).

2.  **Run Policy Troubleshooter `v3` First (Allow + Inherited IAM v2 Deny):**

    <!-- disableFinding(LINE_OVER_80) -->

    ```bash
    gcloud policy-intelligence troubleshoot-policy iam '{full_resource_name}' \
      --principal-email='{principal_email}' --permission='{permission}' \
      --billing-project='{billing_project_id}' \
      --format='json(overallAccessState,allowPolicyExplanation.allowAccessState,allowPolicyExplanation.explainedPolicies[].fullResourceName,allowPolicyExplanation.explainedPolicies[].allowAccessState,allowPolicyExplanation.explainedPolicies[].relevance,denyPolicyExplanation.denyAccessState,denyPolicyExplanation.explainedResources[].fullResourceName,denyPolicyExplanation.explainedResources[].denyAccessState,denyPolicyExplanation.explainedResources[].explainedPolicies[].denyAccessState,denyPolicyExplanation.explainedResources[].explainedPolicies[].policy.name)'
    ```

    <!-- enableFinding(LINE_OVER_80) -->

    *(Never drop to bare `--format=json`, default YAML, or unprojected
    `--format='json(allowPolicyExplanation)'`, which embed raw organization
    `policy.bindings[]` and overflow stdout. To inspect Allow binding conditions
    or roles without `.policy`/`memberships`, project
    `--format='json(allowPolicyExplanation.allowAccessState,allowPolicyExplanation.explainedPolicies[].fullResourceName,allowPolicyExplanation.explainedPolicies[].allowAccessState,allowPolicyExplanation.explainedPolicies[].bindingExplanations[].role,allowPolicyExplanation.explainedPolicies[].bindingExplanations[].allowAccessState,allowPolicyExplanation.explainedPolicies[].bindingExplanations[].rolePermission,allowPolicyExplanation.explainedPolicies[].bindingExplanations[].combinedMembership,allowPolicyExplanation.explainedPolicies[].bindingExplanations[].condition,allowPolicyExplanation.explainedPolicies[].bindingExplanations[].conditionExplanation)'`
    or pipe `--format=json` to `jq`; fetch matched deny rules via
    `gcloud iam policies get` in Step 3. Never feed wrapped truncated
    tool-output logs into `json.loads()` or `yaml.safe_load()`.)*

    Verified `{full_resource_name}` formats by resource type:

    <!-- disableFinding(LINE_OVER_80) -->

    -   **Project** (`jobs.create`, `datasets.create`):
        `//cloudresourcemanager.googleapis.com/projects/{proj}`
    -   **Dataset** (`datasets.get`, `update`, `tables.create`):
        `//bigquery.googleapis.com/projects/{proj}/datasets/{ds}`
    -   **Table / View / MV / Snapshot**:
        `//bigquery.googleapis.com/projects/{proj}/datasets/{ds}/tables/{tbl}`
    -   **Routine** (`routines.get`, `update`):
        `//bigquery.googleapis.com/projects/{proj}/datasets/{ds}/routines/{routine}`
    -   **BigQuery ML Model** (`models.getData`, `export`):
        `//bigquery.googleapis.com/projects/{proj}/datasets/{ds}/models/{model}`
    -   **Connection** (`connections.use`, `delegate`):
        `//bigqueryconnection.googleapis.com/projects/{proj}/locations/{loc}/connections/{conn}`
    -   **Cloud Storage Bucket** (`objects.get`, `list`, `create`, `delete`):
        `//storage.googleapis.com/projects/_/buckets/{bucket}`
    -   **Cloud KMS Key** (`useToDecrypt`, `useToEncrypt`):
        `//cloudkms.googleapis.com/projects/{proj}/locations/{loc}/keyRings/{ring}/cryptoKeys/{key}`
    -   **Policy Tag** (`categories.fineGrainedGet`):
        `//datacatalog.googleapis.com/projects/{project_id}/locations/{loc}/taxonomies/{tax}/policyTags/{tag}`
    -   **Policy-Tag Data Policy** (`dataPolicies.maskedGet`):
        `//bigquerydatapolicy.googleapis.com/projects/{project_id}/locations/{loc}/dataPolicies/{policy}`

    <!-- enableFinding(LINE_OVER_80) -->

    *(Caller needs `serviceusage.services.use` on `{billing_project_id}`;
    convert numeric project numbers in `policyTags.names` to `{project_id}`;
    skip Policy Troubleshooter on BigQuery sharing exchanges/listings — returns
    `INVALID_ARGUMENT`, use REST `:getIamPolicy` in
    [Operations & Governance](access_operations_governance.md) **Sec 3**; v2
    direct/tag data policies use `grantees[]` via REST in **Sec 2.2**.)* Route
    on states: `DENY_ACCESS_STATE_DENIED` → IAM v2 Deny (**Section 4.2**);
    `ALLOW_ACCESS_STATE_NOT_GRANTED` → missing Allow (still check parent
    authorization in **Section 4.1** for child objects!); `CAN_ACCESS` on a
    `403` → **Section 4** and
    [Operations & Governance](access_operations_governance.md)
    (`gcloud beta policy-intelligence troubleshoot-policy iam` adds
    `pabPolicyExplanation`).

3.  **Full-Hierarchy Manual IAM Fallback (`*UNKNOWN_*`, `403`):**

    -   **Allow Walk (Resource → Parent → Project → Folders → Organization):**
        Short-circuit once an applicable Allow binding is confirmed; mark any
        `*UNKNOWN_*` or `403` level `UNVERIFIED` (HTTP `200` `*UNKNOWN_*` means
        unreadable ancestors, custom roles, or groups):
        1.  *Resource:* `bq --format=prettyjson get-iam-policy` (`-t` tbl/view,
            `--routine`, or with global
            `--location='{loc}' --project_id='{proj}'` before
            `get-iam-policy --connection -- '{conn}'` or
            `get-iam-policy --reservation -- '{proj}:{loc}.{res}'` —
            **`bq get-iam-policy` and `bq add-iam-policy-binding` reject
            datasets** with `This feature requires allowlisting`; inspect
            datasets via Item 2 and grant via SQL ``GRANT
            `roles/bigquery.dataViewer` ON SCHEMA `{proj}`.`{ds}` TO "..."`` or
            `bq update --source`), `gcloud storage buckets get-iam-policy
            'gs://{bucket}' --format=json`, `gcloud kms keys get-iam-policy
            '{key}' --keyring='{ring}' --location='{kms_loc}'
            --project='{kms_proj}' --format=json`, `gcloud data-catalog
            taxonomies policy-tags get-iam-policy '{policy_tag}' --format=json`
            (pass full
            `projects/{proj}/locations/{loc}/taxonomies/{tax}/policyTags/{tag}`,
            project ID or number; with a short numeric tag ID +
            `--taxonomy`/`--location`, pass `--project='{proj}'` as project ID),
            or v1 policy-tag data-policy REST `:getIamPolicy` *(see
            [Operations & Governance](access_operations_governance.md) **Sec
            2.2** — no `gcloud bigquery data-policies` CLI; models lack
            per-model IAM)*.
        2.  *Parent:* Dataset `bq show --format=prettyjson -- '{proj}:{ds}'`
            (`.access[]`: `READER`/`WRITER`/`OWNER`, `iamMember`,
            **`specialGroup: projectReaders` / `projectWriters` /
            `projectOwners`** → project `viewer`/`editor`/`owner`; Cloud KMS
            `keyrings`; `parentPolicyTag` → `taxonomies`). **Stale UID trap:**
            `deleted:user:...` / `deleted:serviceAccount:...?uid=...` pin a
            deleted identity's old UID and **never** grant access to recreated
            emails! Clean tombstoned dataset ACLs via `bq show` → remove the
            `deleted:...` `.access[]` entry → `bq update --source` (or
            `datasets.patch`), then grant the active principal.
        3.  *Project:* `gcloud projects get-iam-policy '{proj}' --format=json`
            (avoid `--filter="bindings.members:...*"` wildcards with `:`, which
            trigger deprecation warnings and can return `0` items; bucket
            project: `gcloud storage buckets describe --raw 'gs://{bucket}'
            --format="value(projectNumber)"`).
        4.  *Folders & Organization:*
            `gcloud projects get-ancestors '{proj}' --format=json`, `gcloud
            resource-manager folders get-iam-policy '{folder_id}'
            --format=json`, and
            `gcloud organizations get-iam-policy '{org_id}' --format=json`.
    -   **IAM v2 Deny Walk (Project → Folders → Organization):** List deny
        policies at every ancestor (`{scope_type}` = `projects`, `folders`, or
        `organizations`):

        <!-- disableFinding(LINE_OVER_80) -->

        ```bash
        gcloud iam policies list --attachment-point='cloudresourcemanager.googleapis.com/{scope_type}/{scope_id}' --kind=denypolicies --format=json
        ```

        Then fetch each returned policy (`list` omits `rules`):

        ```bash
        gcloud iam policies get '{policy_id}' --attachment-point='cloudresourcemanager.googleapis.com/{scope_type}/{scope_id}' --kind=denypolicies --format=json
        ```

        <!-- enableFinding(LINE_OVER_80) -->

        Match `rules[].denyRule` (`bigquery.googleapis.com/*` / v2 permissions,
        `principal://goog/subject/{email}`,
        `principal://iam.googleapis.com/projects/-/serviceAccounts/{sa_email}`,
        `principalSet://goog/group/{group}`,
        `principalSet://goog/cloudIdentityCustomerId/{id}`,
        `principalSet://goog/public:all`, `exceptionPrincipals`,
        `exceptionPermissions`, `denialCondition`).
    -   **Custom Roles, Unions & Exclusions:** Unpack custom roles via `gcloud
        iam roles describe '{role_id}' [--project='{project_id}' |
        --organization='{org_id}'] --format="json(includedPermissions)"` (strip
        `projects/{p}/roles/` or `organizations/{o}/roles/` prefixes, else
        `Invalid value for [ROLE_ID]`) and **union permissions across all held
        roles** (never filter `gcloud iam roles list` by `includedPermissions`,
        since `BASIC` view omits it and returns `0`, or use `:` with `/` — use
        `describe` or `~`). Predefined exclusions: `roles/cloudkms.admin` lacks
        `useToDecrypt`/`useToEncrypt`; `roles/datacatalog.admin` lacks
        `fineGrainedGet`; `roles/bigquery.filteredDataViewer` lacks
        `tables.getData`; `roles/storage.legacyBucketReader` lacks
        `objects.get`; `roles/bigquery.jobUser` and `roles/bigquery.user` lack
        `jobs.createGlobalQuery` (grant via custom role; included only in
        predefined `roles/bigquery.admin`, `roles/bigquery.studioAdmin`,
        `roles/iam.databasesAdmin`, `roles/bigquerydatapolicy.editor`, and basic
        `roles/writer`, `roles/admin`, `roles/editor`, `roles/owner`);
        `roles/bigquery.dataViewer` has `createSnapshot` but lacks
        `restoreSnapshot`/`deleteSnapshot`.
    -   **Groups, Conditions & Tags:** Before checking group membership for an
        inherited binding, confirm the bound role actually contains the target
        permission (skip unrelated roles such as `roles/logging.viewer` or
        `roles/browser`; skip `roles/viewer` for `bigquery.tables.getData` only
        when `specialGroup: projectReaders` is absent from dataset `.access[]`).
        Check relevant groups with `gcloud identity groups memberships
        check-transitive-membership --group-email='{group}'
        --member-email='{email}' --format=json` (mark `403` or `Invalid value`
        on non-Cloud-Identity/external groups as `UNVERIFIED`). Re-test
        conditions via `--request-time`, `--destination-ip`, `--resource-*`;
        check inherited `resource.matchTag(...)` via `gcloud resource-manager
        tags bindings list --parent='{uri}' --effective [--location='{loc}']
        --format=json` (`--location` takes lowercase `us`, `eu`, `us-central1`
        on regional resources like datasets/tables; omit on
        project/folder/organization).

## 3. Failing Job Intake and Signature Fast-Path

1.  **Fetch Job Metadata:**
    `bq show --location='{loc}' --format=prettyjson -j -- '{proj}:{job_id}'` →
    extract `user_email`, `status.errorResult`, `statistics.endTime`,
    `configuration.{query|load|extract|copy}` (incl.
    `configuration.query.destinationTable`), and
    `statistics.query.{referencedTables,referencedRoutines}`. *(On `403`, try
    `INFORMATION_SCHEMA.JOBS_BY_PROJECT`, `bq ls -j` for own jobs since
    `jobUser` lacks `jobs.list` for `JOBS_BY_USER`, or Audit Log
    `jobCompletedEvent` / `jobChange`.)*
2.  **Match Error Signature First:**

    -   **`billingNotEnabled`**
        (`Streaming insert is not allowed in the free tier` /
        `Billing has not been enabled`): Sandbox / no Billing (blocks DML,
        streaming, BigQuery Data Transfer Service, >60d TTL) → **Non-IAM 403**:
        Enable Billing.
    -   **`termsOfServiceNotAccepted` / `blocked`**
        (`Request was blocked to protect...`): Unaccepted ToS or platform
        protective denylist → **Non-IAM 403**: Accept ToS / Support.
    -   **`quotaExceeded` / `rateLimitExceeded` / `ADMISSION_DENIED` /
        `apiLimitExceeded` / `responseTooLarge`**: Quota/rate cap
        (`SetIamPolicy` loops, RLS/IAM caps, unpaginated read) → **Non-IAM
        403**: Throttle / paginate.
    -   **`Missing required OAuth scope`** (`write scope` /
        `GRANT and REVOKE statements on a PROJECT`): Read-only/Cloud Storage
        scope (`--dry_run` skips!), missing `cloud-platform`, or VM scope →
        **OAuth Scope**: Re-mint token/VM.
    -   **`Current user can not act as user` /
        `No end user credentials found`**: Missing `iam.serviceAccounts.actAs`
        (incl. SA self!) or non-EUC on Drive → **Impersonation / EUC**.
    -   **`due to an IAM deny policy` / `reauthentication requirement` /
        `Principal Access Boundary` / `Regional Access Boundary` /
        `Unified Access Policy`**: Guardrail overriding Allow (Deny, Reauth,
        Principal Access Boundary, Regional Access Boundary, Unified Access
        Policy) → **Section 4.2**.
    -   **`Operation denied by org policy` / `violates constraint` /
        `specify an encryption key` / `permitted customer`**: Organization
        policy (`allowedPolicyMemberDomains`, `resourceLocations`,
        `restrictNonCmekServices`, `bigquery.disableBQOmniAWS`,
        `bigquery.disableBQOmniAzure`, Custom `AllowPolicy` on temp `_{hash}`!)
        → **Section 4.2**.
    -   **`VPC Service Controls` / `vpcServiceControlsUniqueIdentifier` /
        `Export to Google Drive is blocked`**: VPC Service Controls
        ingress/egress/Access Level/`vpcAccessibleServices.allowedServices` or
        Drive block → **Section 4.3**.
    -   **`disallowed in STANDARD edition` /
        `cannot be used with STANDARD Edition` /
        `Error 412: ... failover dataset`**: `STANDARD` edition gate (VPC
        Service Controls/RLS/CLS/CMEK; Reverse ETL & Continuous Queries also
        fail on On-Demand!) or Managed DR secondary write → **Section 4.3**.
    -   **`Data egress is restricted` / `restricted sharing project` /
        `destination in the same project`**: BigQuery sharing Restricted Export
        / Clean Room (`EXTRACT`, `COPY`, `EXPORT DATA`, `CTAS`) or Restricted
        Sharing → `access_operations_governance.md` **Sec 1.3 / 3**.
    -   **`bigquery.jobs.create` / `createGlobalQuery` /
        `bigquery.reservations.use`**: Missing compute/global-query/reservation
        permission or Deny on `{billing_project_id}` (no
        `roles/bigquery.resourceUser` predefined role exists — grant via a
        single-permission custom role, `roles/bigquery.user`, or
        `roles/bigquery.resourceEditor` / `resourceAdmin` / `admin`; also
        `studioAdmin` on manual checks; inspect assignments via
        `INFORMATION_SCHEMA.ASSIGNMENTS`, not `RESERVATION_ASSIGNMENTS`) →
        **Section 4.2** + `access_operations_governance.md` **Sec 1.1**.
    -   **`permission to query table ..., or perhaps it does not exist`**:
        **Masked 404**, missing/stale-UUID Authorized View/Dataset/Routine,
        wildcard Table ACLs, or `getData` → **Section 4.1** (check existence!).
    -   **`data protected by policy tag` / `masked access or raw data access` /
        `Requires fineGrainedGet` / `useToDecryptViaDelegation`**: CLS Policy
        Tag, v2 Data Policy / Governance Tag, `Masked Reader` on
        DML/`COPY`/`SNAPSHOT`, CRR `taxonomies/0`, or AEAD Cloud KMS →
        `access_operations_governance.md` **Sec 2.2**.
    -   **`User does not have full access for table ... due to row access
        policies`**, row access policy on `UPDATE`/`DELETE`/`MERGE`/`COPY`,
        `overrideTimeTravelRestrictions`, or `0` rows: RLS missing
        `FILTER USING (TRUE)` (and `rowAccessPolicies.*` on
        `COPY`/`CLONE`/`SNAPSHOT`), current/former RLS on Time Travel/`APPENDS`,
        `DROP ROW ACCESS POLICY` on last policy, or lookup table →
        `access_operations_governance.md` **Sec 1.4 / 2.3**.
    -   **`Cloud KMS` / `useToDecrypt` / `useToEncrypt` /
        `encryption settings don't match`**: CMEK `bigquery-encryption` SA IAM,
        `DISABLED`/`DESTROYED` key, Cloud External Key Manager (Cloud EKM)
        error, or region mismatch → **Section 4.4**.
    -   **`getting Drive credentials` / `File gs://...: Access Denied` /
        `storage.objects.delete` / `ObjectRef contains error` /
        `bigquery.objectRefs.read` / `server closed the connection unexpectedly`
        / `Error accessing Cloud Spanner. Permission Denied.` /
        `Error accessing Cloud Bigtable`**: External/BigLake/Cloud
        Storage/Drive/ObjectRef/Spanner/Bigtable IAM, export `objects.delete`,
        Cloud Storage lock (`BigQuery: Permission error`), or
        `gcp-sa-bigqueryconnection` → `access_operations_governance.md` **Sec
        1.2–1.3 / 2.1**.

## 4. Core Object, Boundary, Perimeter and Encryption Checks

### 4.1 Masked 404 and Authorized Objects

1.  **Existence & Masked 404:** Run
    `bq show --format=prettyjson -- '{proj}:{ds}.{obj}'` (or
    `--routine`/`--model`). If `Not found` (non-wildcard), run
    `bq ls -- '{proj}:{ds}'` for typos, renames, expirations, or deletions
    (deleted tables in 7d Fail-Safe return `404 Not found` even to
    `bigquery.admin`, or `400 Invalid time travel timestamp` past Time Travel —
    only callers lacking `tables.get`/`datasets.get` get Masked 404
    `Access Denied` — until Support restores from Fail-Safe). **Short-circuit
    once `Not found` is confirmed:** skip Policy Troubleshooter (which masks
    `NOT_FOUND` as `PERMISSION_DENIED`), project IAM walks, and listing other
    datasets or routines (when the missing object is referenced by a view or
    routine, still inspect the source dataset's `.access[]` via
    `bq show --format=prettyjson -- '{src_proj}:{src_ds}'` to confirm whether
    that parent is already authorized); report `BLOCKED (DEFINITIVE)` and
    **state explicitly that granting IAM roles will NOT fix a missing object.**
    If the object exists, expand `view.query`, `materializedView.query`, and
    `definitionBody` recursively.
2.  **Direct IAM vs. Authorized Chain:** Child (`level >= 1`) objects pass if
    `{principal_email}` has direct access **or** **every** referencing parent is
    in `{src_proj}:{src_ds}` `.access[]` (`bq show --format=prettyjson`). For
    multi-hop view chains (`V_outer -> V_inner -> T`), authorization does
    **not** transitively skip intermediate hops: `V_inner`'s dataset must
    authorize `V_outer`, and `T`'s dataset must authorize `V_inner`. Valid
    entries: `{"view": {...}}`,
    `{"dataset": {"dataset": {...}, "targetTypes": ["VIEWS"]}}` *(`VIEWS` never
    authorizes routines; creating/updating views in an Authorized Dataset needs
    `datasets.get` + referenced `tables.getData` on `{src_ds}` and
    `tables.{create,update}` on `{auth_ds}` — **not** `datasets.update` on
    `{src_ds}`)*, or `{"routine": {...}}` *(no BigLake datasets; authorized
    procedure `.access[].role` requires full `roles/bigquery.routineDataViewer`,
    `roles/bigquery.routineDataEditor`, or `roles/bigquery.routineAdmin` — bare
    `"routineDataViewer"` is rejected, `roles/bigquery.routineMetadataViewer`
    blocks even `SELECT`, and `routineDataViewer` rejects DML/DDL; BigQuery
    sharing strips `MODEL`/`CONNECTION`)*. **Fix:** Authorize the parent on
    `{src_ds}` — **never grant end users direct raw/PII table access** *(check
    if Terraform `dataset_iam_policy` wiped entries)*.
3.  **Stale-UUID ("Deleted & Recreated" or `CREATE OR REPLACE` Routine) Check:**
    When `{src_ds}.access[]` visually lists the Authorized View, Dataset, or
    Routine, Deny/VPC Service Controls/CLS/CMEK are ruled out, yet queries fail
    on `{src_ds}`:

    -   **Why visual ACLs mislead:** BigQuery pins authorizations to **internal
        UUIDs**, not names. `DROP` + `CREATE` on a view (unlike
        `CREATE OR REPLACE VIEW`) or dataset mints a new UUID, breaking the old
        ACL entry (raising `"Duplicate authorized views"` until the stale entry
        is removed). Stricter still:
        **`CREATE OR REPLACE FUNCTION / PROCEDURE / TABLE FUNCTION`
        (`routines.update`) invalidates** routine dataset authorization!
    -   **Verify in Admin Activity Logs (400d retention):** Compare
        `creationTime`/`lastModifiedTime` in `bq show` against
        `{src_ds}.lastModifiedTime`, then query Admin Activity logs (anchoring
        `{start_utc}` to `{src_ds}.lastModifiedTime`, or up to `400d` ago in UTC
        if `{src_ds}` is older or returned `403`, since `gcloud logging read`
        defaults to `1d`). Set `{resource_path}` and `{metadata_filter}` for the
        target entry:

        -   *View:* `projects/{auth_proj}/datasets/{auth_ds}/tables/{view}` with
            `protoPayload.metadata.tableDeletion:* OR
            protoPayload.metadata.tableCreation:*`
        -   *Dataset:* `projects/{auth_proj}/datasets/{auth_ds}` with
            `protoPayload.metadata.datasetDeletion:* OR
            protoPayload.metadata.datasetCreation:*`
        -   *Routine:*
            `projects/{auth_proj}/datasets/{auth_ds}/routines/{routine}` with
            `protoPayload.metadata.routineChange:* OR
            protoPayload.metadata.routineDeletion:* OR
            protoPayload.metadata.routineCreation:*`

        <!-- disableFinding(LINE_OVER_80) -->

        ```bash
        gcloud logging read 'log_id("cloudaudit.googleapis.com/activity") AND protoPayload.serviceName="bigquery.googleapis.com" AND protoPayload.resourceName="{resource_path}" AND ({metadata_filter}) AND timestamp>="{start_utc}"' --project='{auth_proj}' --limit=50 --format=json
        ```

        <!-- enableFinding(LINE_OVER_80) -->

    -   **Fix:** Remove the stale entry from `{src_proj}:{src_ds}` `.access[]`,
        then re-add the current view, dataset, or routine.

### 4.2 IAM v2 Deny, Boundaries and Organization Policies

-   **IAM v2 Deny & Reauth:** Overrides all Allow roles (`roles/bigquery.admin`,
    `roles/owner`). Inspect via Policy Troubleshooter `v3` (**Section 2 Step
    2**) or `gcloud iam policies list`/`get` (**Section 2 Step 3** — no
    `gcloud iam deny-policies` subcommand exists). On reauth deny rules, confirm
    the deny policy first, then direct users to standard `gcloud auth login` or
    Google Cloud console flows instead of arbitrary error URLs (surface a reauth
    URL only if `https://` on `reauth.cloud.google.com` or
    `accounts.google.com`).
-   **Principal Access Boundary, Regional Access Boundary & Unified Access
    Policy:** Principal Access Boundary caps reachable targets
    (`gcloud beta policy-intelligence troubleshoot-policy iam` shows
    `pabPolicyExplanation`); Regional Access Boundary blocks out-of-boundary
    resource/principal locations (incl. regional `INFORMATION_SCHEMA`) or
    unsupported services.
-   **Organization Policies:** Run `gcloud org-policies describe '{constraint}'
    --project='{proj}' --billing-project='{proj}' --effective --format=json`
    (pass `--billing-project='{proj}'` to avoid `SERVICE_DISABLED` under default
    user ADC) to check `iam.allowedPolicyMemberDomains` (external sharing,
    cached view exports, CRR ACL sync), `gcp.resourceLocations` (Simba ODBC
    HTAPI hardcodes `_bqodbc_temp_tables` in `US` unless `LargeResultsDataSetId`
    / `Dataset Name For Large Result Sets` is set!),
    `gcp.{restrictNonCmekServices,restrictCmekCryptoKeyProjects}` (breaks Data
    Studio without project default Cloud KMS key),
    `iam.disableCrossProjectServiceAccountUsage`, `gcp.restrictServiceUsage`
    (`dataform` breaks Saved Queries/Notebooks; Organization-root `analyticshub`
    breaks `ListOrgDataExchanges`), `bigquery.disableBQOmniAWS`,
    `bigquery.disableBQOmniAzure`, and **custom organization policies**
    (`iam.googleapis.com/AllowPolicy` rules blocking `setIamPolicy` on anonymous
    `_{hash}`/`_script` datasets!).

### 4.3 VPC Service Controls and Edition Gates

-   Query Policy Audit Logs (`±5` min UTC) across **all involved projects**
    (billing, datasets, destination, connections, buckets, Cloud KMS,
    taxonomies):

    <!-- disableFinding(LINE_OVER_80) -->

    ```bash
    gcloud logging read 'log_id("cloudaudit.googleapis.com/policy") AND severity=ERROR AND protoPayload.metadata.@type="type.googleapis.com/google.cloud.audit.VpcServiceControlAuditMetadata" AND timestamp>="{start_utc}" AND timestamp<="{end_utc}"' --project='{proj}' --limit=20 --format=json
    ```

    <!-- enableFinding(LINE_OVER_80) -->

    Extract `violationReason`, `vpcServiceControlsUniqueId`
    (`vpcServiceControlsUniqueIdentifier` in client error messages),
    `securityPolicyInfo.servicePerimeterName`, and
    `{ingress,egress}Violations[].servicePerimeter`. **Never run
    `gcloud access-context-manager perimeters list`** (hangs/times out,
    especially with an Organization ID on `--policy=`); skip VPC Service
    Controls checks once missing IAM is proven.
-   **VPC Service Controls & Edition Traps:** IAM **cannot** bypass VPC Service
    Controls (fix via ingress/egress or Access Levels; `bigquery-public-data`
    needs egress to `1057666841514`). **Standard Edition blocks VPC Service
    Controls, CLS, RLS, and CMEK** (`disallowed in STANDARD edition`,
    `cannot be used with STANDARD Edition`, or `401` without service-control
    token — definitive Edition gate; stop without checking policy-tag/RLS IAM
    and upgrade to Enterprise/Enterprise Plus or run on-demand). Include
    `bigquery.googleapis.com`, `bigquerystorage.googleapis.com`,
    `datacatalog.googleapis.com`, `bigquerydatapolicy.googleapis.com`,
    `bigqueryconnection.googleapis.com`, `storage.googleapis.com`, and
    `analyticshub.googleapis.com` in `vpcAccessibleServices.allowedServices` (or
    `RESTRICTED-SERVICES`). Cloud Shell runs outside perimeters; BigQuery
    sharing (`SubscribeListing`/sync) and Google Analytics 4 mask caller IPs
    with Google IPs, breaking IP Access Levels unless `accessLevel: "*"` /
    `method: '*'` is set — tightly scope any such ingress rule to explicit
    `identities` (never `ANY_IDENTITY`), specific target `resources` (never
    `'*'`), and only the required `serviceName` (verify in dry-run mode first;
    publisher-side updates can use a publisher egress rule instead;
    cross-organization subscriber public-IP blocks log **only in provider's
    organization**!). BigQuery Omni `externalResources` take `s3://BUCKET` or
    `azure://account.blob.core.windows.net/CONTAINER` (**no subpath**); External
    Iceberg lacks VPC Service Controls support.

### 4.4 Customer-Managed Encryption Keys

Check `encryptionConfiguration.kmsKeyName` on read tables (incl. behind views!),
models, and existing destinations, plus dataset
`defaultEncryptionConfiguration.kmsKeyName` for new tables. Run **all three
checks** — never pass CMEK from IAM alone:

1.  **Encryption SA** (**resource/destination project**, never human caller or
    `gcp-sa-bigquery`):
    `bq show --encryption_service_account --project_id='{resource_proj}'` →
    **`bq-{project_number}@bigquery-encryption.iam.gserviceaccount.com`**.
2.  **Cloud KMS IAM (Policy Troubleshooter `v3` per Section 2 Step 2 with
    compact `--format` projection, or `gcloud kms keys get-iam-policy` per
    Section 2 Step 3, Key → KeyRing → Project → Folder → Organization):** Reads
    need `cloudkms.cryptoKeyVersions.useToDecrypt`; writes/loads need **both**
    `useToDecrypt` and `useToEncrypt`. Standardize BigQuery CMEK grants on
    `roles/cloudkms.cryptoKeyEncrypterDecrypter` (covering reads, writes, and
    temporary result encryption; **never `roles/cloudkms.admin`!**).
3.  **Key Version State, Cloud EKM & Region:** `gcloud kms keys versions list
    --key='{key}' --keyring='{ring}' --location='{kms_loc}'
    --project='{kms_proj}' --format=json` → active version **`ENABLED`**
    (`DISABLED`/`DESTROYED` blocks all queries), Cloud EKM reachable,
    `{kms_loc}` matching dataset `location` (`UNVERIFIED` if dataset returned
    `403`), and matching table/CRR `replica_kms_key`.

## 5. Remediation Safety, Confidence Tiers and Reporting

-   **Read-only by default:** Never run mutating `gcloud` CLI, `bq` tool, or SQL
    DCL/DDL (`add-iam-policy-binding`, `bq update`,
    `gcloud iam policies update`, `gcloud kms keys versions enable`, `GRANT`,
    `CREATE ROW ACCESS POLICY`) without explicit confirmation; never emit
    autonomous commands that purchase commitments or switch Editions.
-   **4-Tier Epistemic Confidence (state explicitly in every diagnosis and
    pre-flight verdict):**
    -   `BLOCKED (DEFINITIVE)`: Proven failure (`CANNOT_ACCESS`, `DENIED`,
        Masked 404 `Not found`, `DISABLED` Cloud KMS key, Cloud KMS region
        mismatch, missing `FILTER USING (TRUE)` on
        `UPDATE`/`DELETE`/`MERGE`/`TRUNCATE`/`COPY`/`SNAPSHOT`, `Masked Reader`
        on scanned DML columns or `COPY`/`SNAPSHOT`, VPC Service Controls log,
        organization policy / egress / scope error, or post-authorization
        delete/recreate/`routineChange` in Admin Activity logs).
    -   `POTENTIAL (Absent Through Project; Folder/Organization Unverified)`:
        Policy Troubleshooter inconclusive, Resource → Dataset → Project Allow
        absent, and Folder/Organization remained unreadable (`*UNKNOWN_*` or
        `403`).
    -   `UNVERIFIED (Visibility Gap)`: Any policy, ancestor, group, custom role,
        RLS list, or audit log remained unreadable (`*UNKNOWN_*`, `403`, or
        unavailable transitive group API) — explicitly list every uninspected
        resource/group/ancestor that could harbor the failure or grant. Never
        report `PASS` on an unverified layer.
    -   `CAVEAT` / `PASS`: Verified `PASS` across checked scopes, noting
        non-error caveats (`0`-row RLS filter or masked CLS output).
-   **Least-privilege fixes:** Recommend the narrowest fix (authorize or
    re-authorize the view/routine on the source dataset, grant
    `roles/datacatalog.categoryFineGrainedReader` on the policy tag, grant
    `roles/cloudkms.cryptoKeyEncrypterDecrypter` to
    `bq-{project_number}@bigquery-encryption...` or enable the key version, add
    `exceptionPrincipals`, update VPC Service Controls rules, or fix the broken
    table name on a Masked 404). Never recommend `roles/bigquery.admin`,
    `roles/owner`, or direct raw/PII table grants.
-   **Official Documentation:**
    -   [BigQuery access control troubleshooting guide][bq-troubleshoot-access]
    -   [BigQuery query troubleshooting guide][bq-troubleshoot-queries]
    -   [Policy Troubleshooter IAM documentation][policy-troubleshooter-docs]

[bq-troubleshoot-access]: https://docs.cloud.google.com/bigquery/docs/troubleshoot-access-control.md
[bq-troubleshoot-queries]: https://docs.cloud.google.com/bigquery/docs/troubleshoot-queries.md
[policy-troubleshooter-docs]: https://docs.cloud.google.com/policy-intelligence/docs/troubleshoot-access.md
[sdk-install-docs]: https://docs.cloud.google.com/sdk/docs/install-sdk.md
