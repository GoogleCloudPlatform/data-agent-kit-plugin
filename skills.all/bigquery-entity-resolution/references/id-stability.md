# (1 − ε) Cluster ID Stability on Full Refresh (Stage 10)

Full re-clustering (weekly / monthly) produces run-local cluster IDs that can
change whenever a record joins or leaves a cluster, which breaks dashboards, CRM
syncs and joins downstream. This stage gives each cluster a
**`persistent_canonical_customer_id`** that survives normal evolution.

## Definition

Consider a cluster **C** in the new clustering computed offline. As long as at
least a **(1 − ε)** fraction of the nodes in C were also part of a **single**
cluster **D** in the preceding clustering, C keeps D's ID and is treated as an
evolution of an already-known cluster.

```
overlap(C, D) = |C ∩ D| / |C|        -- denominator is the NEW cluster's node count
C inherits id(D)  ⇔  overlap(C, D) ≥ 1 − ε
```

-   New records in C (not present in the previous run) count in `|C|`, so a
    cluster that grows a lot gets a new ID.
-   **ε is set by the user.** Always ask, suggesting `1 − ε = 0.70` (ε = 0.30),
    and explain the trade-off: higher `1 − ε` gives stricter continuity and more
    new IDs; lower gives more stable IDs and occasionally inherits through
    larger changes.
-   If `1 − ε > 0.5`, at most one D can qualify for a given C. If the user picks
    ≤ 0.5, choose the D with the largest overlap.
-   **One heir per old ID.** If D split and several new clusters qualify, the
    one with the largest `|C ∩ D|` keeps D's ID (ties broken by the smaller new
    cluster ID). The others get new IDs with status `SPLIT`.

## Inputs

Table                    | Contents
------------------------ | --------
`resolved_customers`     | This run's clusters (`canonical_customer_id`, `customer_records`) from Stage 6
`previous_record_id_map` | Last run's `rec_id → persistent_canonical_customer_id` (absent on the first run), **plus every record attached by incremental runs since then** (Stage 9 step 7 appends them)

> [!IMPORTANT] The "preceding clustering" is the last full run **plus**
> incremental attachments. If incremental records are missing from the map they
> count against the overlap: a 1-record customer that gained one daily duplicate
> would score 1/2 = 0.5 and lose its ID.

**First run (bootstrap):** no previous map, so every cluster gets
`GENERATE_UUID()`, status `NEW_CLUSTER`.

## SQL (multi-statement script)

```sql
DECLARE stability_threshold FLOAT64 DEFAULT {one_minus_epsilon};   -- user-confirmed, e.g. 0.70

CREATE TABLE IF NOT EXISTS `{p}.{d}.previous_record_id_map` (
  rec_id STRING,
  persistent_canonical_customer_id STRING
);

CREATE TEMP TABLE new_membership AS
SELECT canonical_customer_id AS new_cluster, rid AS rec_id
FROM `{p}.{d}.resolved_customers`, UNNEST(customer_records) AS rid;

CREATE TEMP TABLE overlap AS
WITH new_sizes AS (
  SELECT new_cluster, COUNT(*) AS new_size FROM new_membership GROUP BY new_cluster
),
shared AS (
  SELECT n.new_cluster, o.persistent_canonical_customer_id AS old_id, COUNT(*) AS shared_nodes
  FROM new_membership n
  JOIN `{p}.{d}.previous_record_id_map` o USING (rec_id)
  GROUP BY n.new_cluster, old_id
)
SELECT s.*, ns.new_size, s.shared_nodes / ns.new_size AS overlap_ratio
FROM shared s JOIN new_sizes ns USING (new_cluster);

-- Best qualifying old cluster per new cluster, then one heir per old ID
CREATE TEMP TABLE heirs AS
WITH qualifying AS (
  SELECT * FROM overlap
  WHERE overlap_ratio >= stability_threshold
  QUALIFY ROW_NUMBER() OVER (PARTITION BY new_cluster
                             ORDER BY overlap_ratio DESC, shared_nodes DESC, old_id) = 1
)
SELECT *,
  ROW_NUMBER() OVER (PARTITION BY old_id ORDER BY shared_nodes DESC, new_cluster) = 1 AS is_heir
FROM qualifying;

-- Assign IDs (materialized so each UUID is generated exactly once)
CREATE OR REPLACE TABLE `{p}.{d}.stable_resolved_customers` AS
SELECT
  r.canonical_customer_id AS run_cluster_id,
  IF(h.is_heir, h.old_id, GENERATE_UUID()) AS persistent_canonical_customer_id,
  CASE
    WHEN h.is_heir             THEN 'STABLE_EVOLUTION'
    WHEN h.old_id IS NOT NULL  THEN 'SPLIT'           -- qualified, but a larger piece inherited
    ELSE 'NEW_CLUSTER'
  END AS id_status,
  h.old_id        AS evolved_from_id,
  h.overlap_ratio,
  r.customer_records,
  r.record_count,
  CURRENT_TIMESTAMP() AS resolved_at
FROM `{p}.{d}.resolved_customers` r
LEFT JOIN heirs h ON h.new_cluster = r.canonical_customer_id;

-- Lineage: what happened to every old ID that has no heir
CREATE OR REPLACE TABLE `{p}.{d}.id_lineage_{run_date}` AS
WITH old_ids AS (
  SELECT DISTINCT persistent_canonical_customer_id AS old_id FROM `{p}.{d}.previous_record_id_map`
),
absorbed_by AS (   -- where most of D's nodes went
  SELECT o.old_id, s.persistent_canonical_customer_id AS new_id
  FROM overlap o
  JOIN `{p}.{d}.stable_resolved_customers` s ON s.run_cluster_id = o.new_cluster
  QUALIFY ROW_NUMBER() OVER (PARTITION BY o.old_id ORDER BY o.shared_nodes DESC) = 1
)
SELECT oi.old_id, ab.new_id,
       IF(ab.new_id IS NULL, 'RETIRED', 'MERGED_OR_RESTRUCTURED_INTO') AS lineage_status
FROM old_ids oi
LEFT JOIN absorbed_by ab USING (old_id)
WHERE oi.old_id NOT IN (SELECT evolved_from_id FROM `{p}.{d}.stable_resolved_customers`
                        WHERE id_status = 'STABLE_EVOLUTION');

-- Snapshot previous map before overwriting (used for rollback and stability metrics)
CREATE OR REPLACE TABLE `{p}.{d}.previous_record_id_map_backup` AS
SELECT * FROM `{p}.{d}.previous_record_id_map`;

-- Roll the map forward for the next run
CREATE OR REPLACE TABLE `{p}.{d}.previous_record_id_map` AS
SELECT rid AS rec_id, persistent_canonical_customer_id
FROM `{p}.{d}.stable_resolved_customers`, UNNEST(customer_records) AS rid;
```

> Snapshot `previous_record_id_map` to `previous_record_id_map_backup` (or a
> run-dated `previous_record_id_map_{run_date}` so running the pipeline twice
> does not overwrite the only rollback snapshot) before overwriting it so
> stability metrics can query the prior cluster count and a bad run can be
> rolled back. Mention this in the Stage 2 plan.

Downstream (golden record, households, incremental base) should key on
`persistent_canonical_customer_id` from here on.

## 4. Ongoing Cluster Stability Metrics (Report to the user)

Track cluster stability week-over-week or month-over-month to monitor pipeline
health and identify cluster drift without needing ground truth:

```sql
CREATE OR REPLACE VIEW `{p}.{d}.cluster_stability_metrics` AS
WITH prev_totals AS (
  SELECT
    COUNT(DISTINCT persistent_canonical_customer_id) AS total_prev_clusters,
    COUNT(*) AS total_prev_records
  FROM `{p}.{d}.previous_record_id_map_backup`
),
curr_totals AS (
  SELECT
    COUNT(*) AS total_curr_clusters,
    COUNTIF(id_status = 'STABLE_EVOLUTION') AS preserved_clusters,
    COUNTIF(id_status = 'NEW_CLUSTER') AS new_clusters,
    COUNTIF(id_status = 'SPLIT') AS split_clusters
  FROM `{p}.{d}.stable_resolved_customers`
),
record_continuity AS (
  SELECT
    COUNTIF(s.persistent_canonical_customer_id = o.persistent_canonical_customer_id) AS preserved_records
  FROM `{p}.{d}.stable_resolved_customers` s
  CROSS JOIN UNNEST(s.customer_records) AS rec_id
  JOIN `{p}.{d}.previous_record_id_map_backup` o USING (rec_id)
),
lineage_totals AS (
  SELECT
    COUNTIF(lineage_status = 'RETIRED') AS retired_clusters,
    COUNTIF(lineage_status = 'MERGED_OR_RESTRUCTURED_INTO') AS merged_clusters
  FROM `{p}.{d}.id_lineage_{run_date}`
)
SELECT
  p.total_prev_clusters,
  c.total_curr_clusters,
  -- Cluster continuity
  ROUND(SAFE_DIVIDE(c.preserved_clusters, p.total_prev_clusters), 4) AS cluster_preservation_rate,
  -- Churn: disappeared / retired / merged clusters
  ROUND(SAFE_DIVIDE(l.retired_clusters + l.merged_clusters, p.total_prev_clusters), 4) AS cluster_churn_rate,
  -- Expansion: newly added clusters
  ROUND(SAFE_DIVIDE(c.new_clusters, c.total_curr_clusters), 4) AS new_cluster_rate,
  -- Record-level stability
  ROUND(SAFE_DIVIDE(r.preserved_records, p.total_prev_records), 4) AS record_continuity_rate
FROM prev_totals p, curr_totals c, record_continuity r, lineage_totals l;
```

### Interpretation & Drift Monitoring

Metric                      | Healthy Baseline | What it signals
--------------------------- | ---------------- | ---------------
`cluster_preservation_rate` | **~90% – 95%+**  | Share of previous customer clusters preserved (`STABLE_EVOLUTION`).
`cluster_churn_rate`        | **~2% – 5%**     | Share of previous clusters that dissolved, retired, or merged into larger entities.
`new_cluster_rate`          | **~2% – 5%**     | Share of current clusters formed as brand-new entities (`NEW_CLUSTER`).
`record_continuity_rate`    | **~95%+**        | Share of customer records that kept their exact previous persistent ID.

A sudden dip in `cluster_preservation_rate` (e.g. dropping below 85%) or a spike
in `cluster_churn_rate` signals pipeline drift: an upstream schema change, an
over-shared identifier creating giant mega-clusters, or an unintended change in
matching thresholds. Alert the user if preservation drops unexpectedly.
