# Daily Incremental Delta Matching (Stage 9)

Match only today's new records against existing customers. Don't rebuild the
graph. Target: a few thousand new records resolved in seconds to a minute,
dominated by the embedding calls.

## Inputs

Table                      | Contents
-------------------------- | --------
`daily_new_records`        | Today's raw records (same schema as the original source)
`historical_resolved_base` | One row per already-resolved record: `rec_id`, cleaned fields, `embedding` (if vector is on), `customer_id`

`customer_id` is `persistent_canonical_customer_id` when Stage 10 is used
(recommended), otherwise `canonical_customer_id`.

**Bootstrap the base once** after the first full run:

```sql
CREATE OR REPLACE TABLE `{p}.{d}.historical_resolved_base` AS
SELECT c.*, e.embedding, m.persistent_canonical_customer_id AS customer_id
FROM `{p}.{d}.customer_nodes_cleaned` c
JOIN `{p}.{d}.previous_record_id_map` m USING (rec_id)
LEFT JOIN `{p}.{d}.node_embeddings` e USING (rec_id);

-- Without Stage 10, join against resolved_customers instead of previous_record_id_map:
-- SELECT c.*, e.embedding, r.canonical_customer_id AS customer_id
-- FROM `{p}.{d}.customer_nodes_cleaned` c
-- JOIN (SELECT canonical_customer_id, rec_id
--       FROM `{p}.{d}.resolved_customers`, UNNEST(customer_records) AS rec_id) r USING (rec_id)
-- LEFT JOIN `{p}.{d}.node_embeddings` e USING (rec_id);

-- (Large tables) ANN index on the base table; skip under ~1M rows
CREATE VECTOR INDEX IF NOT EXISTS historical_resolved_base_idx
ON `{p}.{d}.historical_resolved_base`(embedding)
OPTIONS (index_type = 'IVF', distance_type = 'COSINE');
```

## Steps

Run Steps 1–6 as standalone single-statement jobs over materialized staging
tables (`{p}.{d}.incr_*` with a 2-day table expiration so cleaned PII does not
linger if a daily run pauses). Run Step 7 inside
`BEGIN TRANSACTION ... COMMIT TRANSACTION` so all four `INSERT` statements
commit or roll back atomically. If Step 7 fails after committing or needs to be
retried, **restart from Step 1** — the `ASSERT` guard before Step 7 blocks
re-inserting an already-applied batch.

```sql
-- 1. Clean only new records (same expressions as Stage 3); skip already-known IDs
CREATE OR REPLACE TABLE `{p}.{d}.incr_new_cleaned`
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)) AS
SELECT *
FROM (
  SELECT /* Stage 3 expressions */ *
  FROM `{p}.{d}.daily_new_records`
)
WHERE rec_id NOT IN (SELECT rec_id FROM `{p}.{d}.historical_resolved_base`);

-- 2. Embed only new records (vector blocking on; connection_id required unless
--    a default connection is configured)
CREATE OR REPLACE TABLE `{p}.{d}.incr_new_embeddings`
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)) AS
SELECT rec_id,
       AI.EMBED(
         profile_text,
         connection_id => '{p}.{region}.{connection_id}',
         endpoint => 'text-embedding-005').result AS embedding
FROM `{p}.{d}.incr_new_cleaned`
WHERE profile_text IS NOT NULL AND profile_text != '';

-- 3a. Combine new + base records for delta blocking
CREATE OR REPLACE TABLE `{p}.{d}.incr_delta_nodes`
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)) AS
SELECT *, TRUE AS is_new, CAST(NULL AS STRING) AS customer_id
FROM `{p}.{d}.incr_new_cleaned`
UNION ALL
SELECT * EXCEPT (embedding, customer_id), FALSE, customer_id
FROM `{p}.{d}.historical_resolved_base`;

-- 3b. Candidates. Reuse the SAME blocking passes chosen for this dataset at
--     Stage 4 (generated from the field role map), keeping only pairs that
--     involve at least one new record.
CREATE OR REPLACE TABLE `{p}.{d}.incr_delta_candidates`
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)) AS
WITH n AS (
  SELECT *,
    -- one block-size column per pass key (hot-key guard, same as Stage 4)
    COUNT(*) OVER (PARTITION BY id_email) AS blk_email
    -- , COUNT(*) OVER (PARTITION BY ...) AS blk_...
  FROM `{p}.{d}.incr_delta_nodes`
),
-- one CTE per Stage 4 pass, with the hot-key guard and (a.is_new OR b.is_new). Example:
pass_exact_email AS (
  SELECT a.rec_id AS source_id, b.rec_id AS target_id, 'EXACT_EMAIL' AS block_rule
  FROM n a JOIN n b ON a.id_email = b.id_email
  WHERE a.rec_id < b.rec_id AND (a.is_new OR b.is_new) AND a.blk_email <= {max_block_size}
),
-- ... remaining passes from the role map ...
-- Query historical_resolved_base directly to preserve its vector index,
-- and UNION ALL with incr_new_embeddings for new×new vector pairs.
pass_vector AS (
  SELECT LEAST(query.rec_id, base.rec_id) AS source_id, GREATEST(query.rec_id, base.rec_id) AS target_id,
         'VECTOR' AS block_rule
  FROM VECTOR_SEARCH(
    TABLE `{p}.{d}.historical_resolved_base`, 'embedding',
    TABLE `{p}.{d}.incr_new_embeddings`, top_k => 10, distance_type => 'COSINE')
  WHERE query.rec_id != base.rec_id AND distance <= {max_vector_distance}
  UNION ALL
  SELECT LEAST(query.rec_id, base.rec_id) AS source_id, GREATEST(query.rec_id, base.rec_id) AS target_id,
         'VECTOR' AS block_rule
  FROM VECTOR_SEARCH(
    TABLE `{p}.{d}.incr_new_embeddings`, 'embedding',
    TABLE `{p}.{d}.incr_new_embeddings`, top_k => 10, distance_type => 'COSINE')
  WHERE query.rec_id != base.rec_id AND distance <= {max_vector_distance}
)
SELECT source_id, target_id, ARRAY_AGG(DISTINCT block_rule) AS block_rules
FROM (SELECT * FROM pass_exact_email /* UNION ALL other passes */ UNION ALL SELECT * FROM pass_vector)
GROUP BY source_id, target_id;

-- 4a. Score `{p}.{d}.incr_delta_candidates` into `{p}.{d}.incr_delta_scored`
--     using the SAME comparator array, threshold and strict gate as Stage 5
--     (scoring.md §3, §6), joining candidates to `{p}.{d}.incr_delta_nodes`
--     instead of `customer_nodes_cleaned`.

-- 4b. Orient each edge as (new_id, other_id) and attach the existing customer.
CREATE OR REPLACE TABLE `{p}.{d}.incr_delta_edges`
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)) AS
SELECT
  IF(a.is_new, s.source_id, s.target_id) AS new_id,
  IF(a.is_new, s.target_id, s.source_id) AS other_id,
  IF(a.is_new AND b.is_new, 'NEW', 'BASE') AS other_kind,
  IF(a.is_new, b.customer_id, a.customer_id) AS other_customer_id,
  s.score
FROM `{p}.{d}.incr_delta_scored` s
JOIN `{p}.{d}.incr_delta_nodes` a ON a.rec_id = s.source_id
JOIN `{p}.{d}.incr_delta_nodes` b ON b.rec_id = s.target_id;
```

```sql
-- 5. Group new records among themselves (new×new edges) with the same k-hop GQL
--    as Stage 6, over a small graph of today's records.
CREATE OR REPLACE TABLE `{p}.{d}.incr_new_nodes`
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)) AS
SELECT rec_id FROM `{p}.{d}.incr_delta_nodes` WHERE is_new;

CREATE OR REPLACE TABLE `{p}.{d}.incr_new_edges`
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)) AS
SELECT s.source_id, s.target_id
FROM `{p}.{d}.incr_delta_scored` s
JOIN `{p}.{d}.incr_delta_nodes` a ON a.rec_id = s.source_id AND a.is_new
JOIN `{p}.{d}.incr_delta_nodes` b ON b.rec_id = s.target_id AND b.is_new;

CREATE OR REPLACE PROPERTY GRAPH `{p}.{d}.incr_new_graph`
  NODE TABLES (
    `{p}.{d}.incr_new_nodes` AS NewRecord
      KEY (rec_id)
      PROPERTIES (rec_id)
  )
  EDGE TABLES (
    `{p}.{d}.incr_new_edges` AS NewMatch
      KEY (source_id, target_id)
      SOURCE KEY (source_id) REFERENCES NewRecord (rec_id)
      DESTINATION KEY (target_id) REFERENCES NewRecord (rec_id)
      LABEL NEW_MATCH
      PROPERTIES (source_id, target_id)
  );

CREATE OR REPLACE TABLE `{p}.{d}.incr_new_components`
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)) AS
WITH links AS (
  SELECT src AS rec_id, dst AS other
  FROM GRAPH_TABLE(`{p}.{d}.incr_new_graph`
    MATCH (a:NewRecord)-[:NEW_MATCH]-{1,{max_hops}}(b:NewRecord)
    COLUMNS (a.rec_id AS src, b.rec_id AS dst))
  UNION DISTINCT
  SELECT rec_id, rec_id FROM `{p}.{d}.incr_new_nodes`
)
SELECT rec_id, MIN(other) AS comp_id FROM links GROUP BY rec_id;

-- 6a. Decide one customer per component
CREATE OR REPLACE TABLE `{p}.{d}.incr_component_best`
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)) AS
SELECT nc.comp_id,
       ARRAY_AGG(e.other_customer_id IGNORE NULLS ORDER BY e.score DESC, e.other_customer_id ASC LIMIT 1)[SAFE_OFFSET(0)] AS customer_id,
       COUNT(DISTINCT e.other_customer_id) AS matched_customers
FROM `{p}.{d}.incr_new_components` nc
LEFT JOIN `{p}.{d}.incr_delta_edges` e ON e.new_id = nc.rec_id AND e.other_kind = 'BASE'
GROUP BY nc.comp_id;

-- 6b. Mint one UUID per unmatched component (materialized so it is generated once)
CREATE OR REPLACE TABLE `{p}.{d}.incr_component_ids`
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)) AS
SELECT comp_id,
       IFNULL(customer_id, GENERATE_UUID()) AS customer_id,
       CASE WHEN customer_id IS NULL THEN 'NEW_CUSTOMER'
            WHEN matched_customers > 1 THEN 'ATTACHED_BRIDGE'
            ELSE 'ATTACHED' END AS match_status
FROM `{p}.{d}.incr_component_best`;

-- 7. Persist atomically (idempotency guard + transaction; if retrying after a
--    partial/ambiguous failure, restart from Step 1)
ASSERT NOT EXISTS (
  SELECT 1
  FROM `{p}.{d}.historical_resolved_base`
  WHERE rec_id IN (SELECT rec_id FROM `{p}.{d}.incr_new_cleaned`)
) AS 'Staging batch already applied; rerun from Step 1.';

BEGIN TRANSACTION;

INSERT INTO `{p}.{d}.incremental_resolved_customers` (rec_id, customer_id, match_status, run_date)
SELECT nc.rec_id, ci.customer_id, ci.match_status, CURRENT_DATE()
FROM `{p}.{d}.incr_new_components` nc
JOIN `{p}.{d}.incr_component_ids` ci USING (comp_id);

-- Column list = the canonical columns of customer_nodes_cleaned for THIS dataset
-- (from the role map), then embedding, customer_id. List them explicitly.
INSERT INTO `{p}.{d}.historical_resolved_base` ({cleaned_columns}, embedding, customer_id)
SELECT {n_dot_cleaned_columns}, e.embedding, ci.customer_id
FROM `{p}.{d}.incr_new_cleaned` n
JOIN `{p}.{d}.incr_new_components` nc USING (rec_id)
JOIN `{p}.{d}.incr_component_ids` ci USING (comp_id)
LEFT JOIN `{p}.{d}.incr_new_embeddings` e USING (rec_id);

-- Incremental assignments are part of the "preceding clustering" for (1−ε)
-- ID stability. Without this, attached records count as "not in D" at the next
-- full refresh, dilute the overlap, and their customer gets a new ID.
INSERT INTO `{p}.{d}.previous_record_id_map` (rec_id, persistent_canonical_customer_id)
SELECT nc.rec_id, ci.customer_id
FROM `{p}.{d}.incr_new_components` nc
JOIN `{p}.{d}.incr_component_ids` ci USING (comp_id);

-- Bridge components: one new component links two or more *existing* customers.
INSERT INTO `{p}.{d}.pending_cluster_merges` (comp_id, customer_ids, run_date)
SELECT nc.comp_id, ARRAY_AGG(DISTINCT e.other_customer_id), CURRENT_DATE()
FROM `{p}.{d}.incr_delta_edges` e
JOIN `{p}.{d}.incr_new_components` nc ON nc.rec_id = e.new_id
WHERE e.other_kind = 'BASE'
GROUP BY nc.comp_id HAVING COUNT(DISTINCT e.other_customer_id) > 1;

COMMIT TRANSACTION;
```

Create `incremental_resolved_customers` and `pending_cluster_merges` once
(empty, with the column list above) as part of the Stage 2 plan.

## Rules & caveats

-   **Incremental mode never merges two existing customers.** A bridge component
    is attached to its best match and logged in `pending_cluster_merges`; the
    next full refresh (Stage 6 + Stage 10) decides the merge.
-   Same threshold, gates and UDFs as the full run, or results drift. If the
    user changes the preset, schedule a full refresh.
-   Corrections or deletes to existing records aren't handled here; they go
    through the full refresh.
-   Recommend a cadence: **daily incremental** + **weekly or monthly full
    refresh with ID stability**.

## Report

New records, `ATTACHED` / `NEW_CUSTOMER` / `ATTACHED_BRIDGE` counts, runtime,
embedding calls made.
