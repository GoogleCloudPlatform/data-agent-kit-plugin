# Evaluation — Precision / Recall / F1 (Stage 7c, optional)

Run before production. Requires a labelled sample of known truth. Never quote
accuracy numbers without running this.

## 1. Ground truth input

Accept either shape (ask which the user has):

-   **Pairs**: `ground_truth_links(source_id, target_id)` — records known to be
    the same person.
-   **Labels**: `ground_truth_labels(rec_id, true_entity_id)` — convert to
    pairs:

```sql
CREATE OR REPLACE TABLE `{p}.{d}.ground_truth_links` AS
SELECT a.rec_id AS source_id, b.rec_id AS target_id
FROM `{p}.{d}.ground_truth_labels` a
JOIN `{p}.{d}.ground_truth_labels` b
  ON a.true_entity_id = b.true_entity_id AND a.rec_id < b.rec_id;
```

If no ground truth exists, offer to build a labelled sample: draw ~200 pairs
across score bands from `scored_pairs` for the user (or a data steward) to mark
match / non-match.

## 2. `evaluation_metrics` view

Compare **cluster-implied pairs** (every pair inside a resolved cluster) with
truth, restricted to the **labelled universe**: every record whose truth is
known, *including singletons*. Singletons matter — a family member who is
correctly alone in the truth but merged by the pipeline is a false positive. If
the universe is built only from records that appear in a truth pair, those false
merges are invisible and precision is overstated.

```sql
CREATE OR REPLACE VIEW `{p}.{d}.evaluation_metrics` AS
WITH labelled AS (
  -- Labels shape: every labelled record (includes singletons)
  SELECT rec_id FROM `{p}.{d}.ground_truth_labels`
  -- Pairs-only shape: ask the user for the list of reviewed record IDs;
  -- if they don't have one, warn that precision will be overstated and use
  -- SELECT source_id FROM ground_truth_links UNION DISTINCT SELECT target_id ...
),
membership AS (
  SELECT r.canonical_customer_id, rid AS rec_id
  FROM `{p}.{d}.resolved_customers` r, UNNEST(r.customer_records) AS rid
  WHERE rid IN (SELECT rec_id FROM labelled)
),
predicted AS (
  SELECT a.rec_id AS source_id, b.rec_id AS target_id
  FROM membership a JOIN membership b
    ON a.canonical_customer_id = b.canonical_customer_id AND a.rec_id < b.rec_id
),
truth AS (
  SELECT LEAST(source_id, target_id) AS source_id, GREATEST(source_id, target_id) AS target_id
  FROM `{p}.{d}.ground_truth_links`
),
joined AS (
  SELECT p.source_id IS NOT NULL AS is_pred, t.source_id IS NOT NULL AS is_true
  FROM predicted p
  FULL OUTER JOIN truth t ON p.source_id = t.source_id AND p.target_id = t.target_id
),
counts AS (
  SELECT COUNTIF(is_pred AND is_true)     AS true_positives,
         COUNTIF(is_pred AND NOT is_true) AS false_positives,
         COUNTIF(NOT is_pred AND is_true) AS false_negatives
  FROM joined
)
SELECT
  true_positives, false_positives, false_negatives,
  ROUND(SAFE_DIVIDE(true_positives, true_positives + false_positives), 4) AS precision,
  ROUND(SAFE_DIVIDE(true_positives, true_positives + false_negatives), 4) AS recall,
  ROUND(SAFE_DIVIDE(2 * true_positives, 2 * true_positives + false_positives + false_negatives), 4) AS f1_score
FROM counts;
```

> Pair counting is quadratic in cluster size; restricted to labelled records it
> is cheap. Don't run it unrestricted on full production clusters.

## 3. Interpret against the user's targets

Targets are a business decision, not a constant: a wrong merge costs very
different amounts in billing vs. marketing. **Confirm targets with the user at
Stage 2** (one primary metric plus a floor on the other). If they're unsure,
suggest the default for their matching preset and say it's a starting point:

Preset                | Primary metric | Suggested default
--------------------- | -------------- | -----------------------------
Strict Compliance     | Precision      | Precision ≥ 98%, recall ≥ 85%
Balanced Customer 360 | F1             | F1 ≥ 95% (≈ 97% P / 93% R)
Broad Discovery       | Recall         | Recall ≥ 95%, precision ≥ 85%

Report the measured numbers next to the confirmed targets. If a metric misses:

Metric below target | Try
------------------- | ---
Precision           | Raise threshold / switch preset; check giant clusters & golden-record conflict report; tighten hot-key guard
Recall              | Add blocking passes (vector, swapped-name); lower threshold; check hop limit → raise `{max_hops}`
F1                  | Fix whichever of the two above is further from its target

Show 5 false positives and 5 false negatives (masked) so the user can see *why*,
then offer one concrete tuning change and re-run.

## 4. Ongoing Production Monitoring: Longitudinal Cluster Stability

Ground-truth accuracy evaluation (Sections 1–3) requires labelled pairs and is
typically run during pipeline calibration or auditing. For production pipelines
running on a recurring schedule (daily, weekly, or monthly), track **Cluster
Stability & Drift Metrics** across consecutive runs without needing ground
truth:

-   **Cluster Preservation Rate** (target **~90% – 95%+**): percentage of
    baseline customer clusters from the prior period that remained intact as
    stable evolutions (`STABLE_EVOLUTION`).
-   **Cluster Churn / Disappeared** (target **~2% – 5%**): percentage of
    previous clusters that dissolved, retired, or merged into larger clusters.
-   **New Cluster Rate** (target **~2% – 5%**): percentage of current clusters
    representing newly formed customer entities (`NEW_CLUSTER`).
-   **Record Continuity Rate** (target **~95%+**): percentage of individual
    records that preserved their previous persistent ID.

Use the `cluster_stability_metrics` view defined in the
[ID stability reference](id-stability.md#4-ongoing-cluster-stability-metrics-report-to-the-user)
to compute these rates. A sudden dip in cluster preservation (e.g. dropping
below 85%) or a surge in cluster churn immediately flags pipeline drift (such as
over-shared identifiers creating mega-clusters or unintended threshold shifts)
before corrupted IDs propagate to downstream analytics.
