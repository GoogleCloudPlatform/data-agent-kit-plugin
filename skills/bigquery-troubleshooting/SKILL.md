---
name: bigquery-troubleshooting
license: Apache-2.0
metadata:
  version: v2
  publisher: google
description: >-
  Provides diagnostic workflows and step-by-step root-cause analysis
  procedures for actively broken, failing, or slow BigQuery jobs, 403 Access
  Denied, PERMISSION_DENIED, or 401 UNAUTHENTICATED errors (IAM, authorized
  objects, column/row security, organization policy, VPC Service Controls,
  CMEK), execution graph and
  query plan stage bottlenecks, system performance issues, or unexpectedly
  expensive workloads. Use when interpreting symptoms, isolating bottlenecks,
  diagnosing permission failures or verifying pre-flight access, diagnosing cost
  spikes (on-demand query spend, capacity slot autoscaling, storage growth),
  execution graph stages or substep variables, identifying root causes, and
  determining remediation steps. Don't use for writing or optimizing SQL,
  proactive capacity planning, or storage layout design (use
  bigquery-optimization), or when the user already knows which telemetry they
  want and just needs the query (use bigquery-observability).
---

# BigQuery Troubleshooting

## Workflow

1.  **Scope & Symptom Identification:** Identify the primary symptom, target
    `project_id` (and `{billing_project_id}` when distinct), `region`,
    `reservation_id`, or `job_id`, and domain (Identity and Access Management
    (IAM), Performance, Compute Cost, or Storage Cost). If the request falls
    outside incident diagnosis or asks for a sibling domain, follow **Routing
    Boundaries** below.
2.  **Telemetry Tool Selection:** Follow the tool-selection guidance in the
    `@skill:bigquery-observability` skill to select the appropriate telemetry
    interface (REST API `bq show --location={location} -j {project_id}:{job_id}`
    for single-job stage bottlenecks or errors vs. `INFORMATION_SCHEMA` for
    system-wide factors). Diagnostic workflows, symptom-to-cause mappings, key
    tables/fields, CLI triage commands, and remediation levers are fully defined
    in this skill. For pre-composed SQL query templates and full schema
    dictionaries, consult `@skill:bigquery-observability`.
3.  **Open-Ended Triage (Stage 1 Baseline Scan & Conversational Gate):** When
    the user inquiry is open-ended or vague (e.g. *"Why is BigQuery slow
    today?"* or *"Why did my bill spike?"*), execute a bounded high-level
    baseline scan to isolate the affected domain before drilling into deep-dive
    diagnostics:
    *   **Bounded Initial Scan:** Follow the baseline scan guidance in the
        corresponding domain reference under **Domain References**. Ensure
        initial queries are strictly bounded (e.g. 7-day Period-over-Period with
        partition and job-type filters; `±5` min UTC window with `--limit=10`
        and multi-entry disambiguation for unspecified Cloud Audit Logs errors;
        for unspecified cost spikes, scan the 3 primary vectors: On-Demand TiB,
        Capacity slot-hours, and Storage GiB) to keep diagnostic telemetry
        overhead minimal.
    *   **Conversational Gate:** Factually summarize high-level baseline
        findings first and propose 2–3 focused drill-down options rather than
        dumping downstream sub-vector queries unsolicited.
4.  **Domain Deep Dive & Comparative Analysis:** Execute the step-by-step
    diagnostic workflow defined in the corresponding domain reference file
    listed under **Domain References** below, then run the corresponding query
    from the `@skill:bigquery-observability` skill following its
    `INFORMATION_SCHEMA` best practices to isolate the root cause via
    comparative analysis against a normal baseline.

## Access & IAM Context: Policy Troubleshooter Plus 7 Governance Layers

For `403 Access Denied`, `PERMISSION_DENIED`, or `401 UNAUTHENTICATED` failures
and pre-flight access checks (*"Can user X run SQL / load / export / copy Y?"*),
start with the
[Access Triage, IAM, Perimeters & CMEK guide](references/access_triage_iam.md),
and load the
[Operations, Data Governance & Connectors guide](references/access_operations_governance.md)
**only** when the error or pre-flight check involves operation-specific `QUERY`,
`LOAD`, `EXTRACT` (`EXPORT`), or `COPY` (`CLONE`/`SNAPSHOT`) rules,
External/BigLake/Iceberg/Omni connections, Column-Level Security, Row-Level
Security, Transfers, Studio, Sharing, or Drivers:

-   **Inconclusive Base IAM:** Whenever IAM policy evaluation returns
    `*UNKNOWN_*` or `403`, walk the accessible hierarchy manually (Resource →
    Parent → Project → Folder → Org) and record any unreadable scopes, groups,
    or roles (`*UNKNOWN_*` or `403`) as `UNVERIFIED`.
-   **Beyond Base IAM (`CAN_ACCESS` Paradox):** IAM `CAN_ACCESS` does not
    guarantee BigQuery will allow the request. Always check the implicated
    BigQuery governance layers across Masked 404s, Authorized Objects (and stale
    UUIDs), IAM v2 Deny / Boundaries / organization policies, VPC Service
    Controls / Edition gates, CMEK, External/BigLake/ObjectRef connections, CLS
    Policy Tags / Data Policies, and RLS in the two references.

## Performance Context: The Relativity of "Slow"

Performance is relative. Always approach performance troubleshooting as a
comparative exercise: identify a comparable past execution, compare the
statistics, and isolate which dimension shifted between a fast baseline and the
slow execution:

-   **Data Processed:** Data volume increase, partition/cluster pruning changes,
    data skew, input record amplification.
-   **Underlying Definitions:** View changes, schema modifications.
-   **System Contention:** Noisy neighbors, saturated capacity (>95% slot
    utilization), idle slot availability, concurrent query spikes.
-   **Configuration Changes:** Slot capacity/autoscale max slots changes,
    expired capacity commitments, idle slot setting changes, or reservation
    reassignments.

## Cost Context: The 4-Step Diagnostic Funnel

Cost troubleshooting requires tracing physical resource consumption (Slot-Hours,
TiB Billed, GiB Stored) rather than fluctuating contract rates:

1.  **Gather:** Determine scope and pull 7-day PoP (or explicit MoM / 180-day)
    baseline metrics.
2.  **Isolate:** Pinpoint whether spend surged from query volume, a single
    "Bully Query", BigQuery ML 50x multipliers, uncovered PAYG baselines,
    autoscaling bursts, 90-day storage timer resets, or physical Fail-Safe
    retention drain.
3.  **Explain:** Correlate with administrative events
    (`INFORMATION_SCHEMA.RESERVATION_CHANGES`,
    `INFORMATION_SCHEMA.CAPACITY_COMMITMENT_CHANGES_BY_PROJECT`,
    `INFORMATION_SCHEMA.SCHEMATA_OPTIONS`, or actor `user_email` /
    `query_hash`).
4.  **Remediate:** Deliver actionable levers (partition filter enforcement,
    query caps, commitment purchases, or Time Travel reduction).

## Domain References

### Access & IAM Troubleshooting

-   **[Access Triage, IAM, Perimeters & CMEK](references/access_triage_iam.md)**:
    Intake routing (Path A/B/C), Cloud Audit Logs correlation,
    `gcloud policy-intelligence troubleshoot-policy iam` (`v3`), full-hierarchy
    manual IAM/Deny/custom-role/group fallback, failing-job signature fast-path,
    Masked 404s, Authorized Views/Datasets/Routines (and stale UUIDs), IAM v2
    Deny / Principal Access Boundary / Regional Access Boundary / organization
    policies, VPC Service Controls, Edition gates, CMEK, and 4-tier epistemic
    confidence reporting.
-   **[Operations, Data Governance & Connectors](references/access_operations_governance.md)**:
    Operation-specific access checklists
    (`QUERY`/`DML`/`DDL`/`INFORMATION_SCHEMA`, `LOAD`/Streaming/CDC/Push Sinks,
    `EXTRACT`/`EXPORT DATA`/Models/Reverse ETL, `COPY`/`CLONE`/`SNAPSHOT`),
    External/BigLake/Iceberg/ObjectRef/Omni connectors, Column-Level Security
    (Policy Tags, v2 Data Policies, Masking, AEAD), Row-Level Security
    (`INFORMATION_SCHEMA.ROW_ACCESS_POLICIES`, `bq ls --row_access_policies` /
    `rowAccessPolicies.getIamPolicy` for grantees, and Time Travel), and
    Scheduled Queries/BigQuery Data Transfer Service/Continuous Queries, Remote
    Functions/GenAI/Spark, BigQuery sharing (formerly Analytics Hub)/data clean
    rooms, BigQuery Studio, BigQuery Storage Read API, and Drivers.

### Performance Troubleshooting

-   **Resource Contention & Performance Slowness**
    (`references/performance_resource_contention.md`): Diagnostic workflows for
    isolating single-job stage bottlenecks (`slot_contention`, `spill_to_disk`),
    cohort baseline comparisons (`normalized_literals`), incident window
    discovery, 1-second reservation slot saturation, timeframe contention
    comparisons, fleet performance variance, and table-level concurrency.
-   **Capacity & Configuration Changes**
    (`references/performance_config_changed.md`): Diagnostic workflows for
    auditing reservation `slot_capacity` and `autoscale.max_slots` edits,
    tracking active capacity commitment timelines, diagnosing reservation
    assignment modifications, and evaluating autoscaling headroom saturation.
-   **Execution Graph & Query Plan Troubleshooting**
    (`references/query_plan_execution_graph.md`): Diagnostic workflows for
    investigating single-job stage bottlenecks (`bq show` point-lookups),
    isolating slowest stages (`end_ms - start_ms`), diagnosing join explosions
    (`records_written >> records_read`, `high_cardinality_joins`), shuffle
    spills (`shuffle_output_bytes_spilled`), and partition skew, substep
    intermediate variable disambiguation (`$1`, `$2`), mandatory bytes scanned
    vs records read corrections, and UI execution graph grounding concepts.

### Cost Troubleshooting

-   **On-Demand Compute Costs** (`references/cost_compute_ondemand.md`):
    Diagnostic workflows for unpartitioned runaway scans (the "Bully Query"),
    hidden Row-Level Security (RLS) redaction gaps, BigQuery ML 50x model
    training rate multipliers, and user/service account query quotas.
-   **Capacity (Editions) Compute Costs**
    (`references/cost_compute_capacity.md`): Diagnostic workflows for uncovered
    baseline slot penalties (baseline > commitments), reservation baseline
    reductions triggering autoscale surges (`RESERVATION_BASELINE_CHANGED`),
    autoscaler thrashing from batch cron spikes, and serverless Apache Spark
    stored procedure slot-hours.
-   **Storage Footprint & Retention Costs** (`references/cost_storage.md`):
    Diagnostic workflows for historical partition 90-day timer resets (the DML
    trap), unpartitioned table active data traps, physical Time Travel and
    Fail-Safe churn on daily overwrites, and dropped table Fail-Safe drain
    periods.

## Routing Boundaries

If a user request shifts outside incident diagnosis during troubleshooting,
execute the corresponding handoff:

*   **SQL Query Optimizations:** When the user asks to optimize the SQL query
    (e.g., rewriting joins or eliminating `SELECT *`), hand off to
    `@skill:bigquery-optimization`.
*   **Raw Telemetry & Schema Retrieval:** When the user asks for standalone
    `INFORMATION_SCHEMA` queries without an active performance regression or
    incident (e.g. general telemetry queries), hand off to
    `@skill:bigquery-observability`.
*   **Proactive Capacity & Storage Planning:** When the user requests future
    reservation sizing, commitment purchasing, or storage billing model
    evaluations, hand off to `@skill:bigquery-optimization`.
*   **Non-BigQuery IAM Troubleshooting, Policy Management & Privileged Access
    Manager:** Outside BigQuery-specific access layers, hand off general Google
    Cloud access-denial troubleshooting to `iam-helper-for-troubleshooting`,
    standalone IAM allow/deny policy provisioning to
    `iam-helper-for-policy-management`, and standalone Privileged Access Manager
    entitlement or JIT grant workflows to
    `iam-helper-for-privileged-access-management` (if installed).
*   **Cross-Cloud Lakehouse Catalog Setup:** When the user asks to provision or
    configure a new federated lakehouse catalog (e.g., AWS Glue or Databricks
    Unity Catalog) rather than diagnose an access failure, hand off to
    `federate-lakehouse-catalog` (if installed).
*   **Standalone Cloud Storage Bucket Access Diagnostics:** When an access
    denial is isolated to standalone Cloud Storage bucket policies (such as
    Cloud Storage IP filtering or legacy object ACLs) outside BigQuery job or
    connection semantics, hand off to `google-cloud-storage-diagnostic` (if
    installed).
