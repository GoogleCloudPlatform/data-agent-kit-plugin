# Blocking — Narrowing Candidate Pairs (Stage 4)

Comparing every record with every other is `N·(N−1)/2` pairs: 100k rows ≈ 5
billion. Blocking keeps only pairs that share *something* plausible. **Passes
are generated from the field role map** — build only the passes whose roles
exist.

## 1. Why never `OR` in the join

```sql
-- ❌ DO NOT DO THIS
FROM nodes a JOIN nodes b
  ON a.id_email = b.id_email OR (a.name_last_sdx = b.name_last_sdx AND a.addr_postcode = b.addr_postcode)
```

BigQuery runs equi-joins as hash/shuffle joins on the join key. A disjunction
has no single key, so the engine falls back to a nested-loop / cross join and
evaluates the predicate on all N² pairs — cost and runtime explode, and large
tables may fail. **Each rule must be its own equi-join pass**, combined with
`UNION DISTINCT`.

## 2. Pass catalogue (pick by available roles)

Pass                              | Needs roles                            | Join key                                                  | Catches
--------------------------------- | -------------------------------------- | --------------------------------------------------------- | -------
`EXACT_<ID>` (one per identifier) | each `identifier`                      | `id_x`                                                    | Same entity, different spelling elsewhere
`NAME_GEO`                        | `person_name` + `address`              | `name_last_sdx` + `addr_postcode`                         | Typos, same area
`NAME_DATE`                       | `person_name` + `date`                 | `name_first_sdx` + `dt_birth`                             | Moved house, changed surname
`SWAPPED_NAME`                    | `person_name` + (`date` or `address`)  | `a.name_first_sdx = b.name_last_sdx` + date/postcode      | First/last swapped
`ORG_GEO`                         | `org_name` + `address`                 | first 2 normalized tokens of `org_name` + `addr_postcode` | Company name variants
`NAME_ONLY_STRICT`                | `person_name` only                     | `name_first_sdx` + `name_last_sdx` (small blocks only)    | Last resort when nothing else exists
`GEO_CELL`                        | `geo_point`                            | `S2_CELLIDFROMPOINT(geo, 14)`                             | Same location
`VECTOR`                          | any descriptive roles (`profile_text`) | `VECTOR_SEARCH` top-K                                     | Nicknames, transliterations, multi-field typos

Rules of thumb:

-   Every pass key should be **selective** (few records per key). A single
    low-cardinality field (state, gender, birth year) is never a pass on its
    own.
-   **Placeholders** on the Stage 1 placeholder list are already `NULL` after
    cleaning, so they never form blocks. Use an address pass only on well-formed
    addresses (street line present, not just a postcode).
-   **Shared identifiers** flagged in Stage 1 (family emails, generic phones)
    still make good blocking keys — the scorer decides — but watch block sizes.
-   If the map has only one comparable role, use `VECTOR` + that role's pass and
    warn the user (see Stage 1 "enough signal").

## 3. Template

**Hot-key guard**: a key shared by thousands of records (common surname + big
city postcode, a default date, a call-centre phone) recreates the cross join
inside one block. Compute block sizes with window functions and skip blocks
larger than `{max_block_size}` (default 500); report what was skipped.

The pattern below shows three passes; generate one CTE per pass chosen from §2.

```sql
CREATE OR REPLACE TABLE `{p}.{d}.candidate_pairs` AS
WITH n AS (
  SELECT *,
    -- one block-size column per pass key
    COUNT(*) OVER (PARTITION BY id_email)                     AS blk_email,
    COUNT(*) OVER (PARTITION BY name_last_sdx, addr_postcode) AS blk_name_geo,
    COUNT(*) OVER (PARTITION BY name_first_sdx, dt_birth)     AS blk_name_date
  FROM `{p}.{d}.customer_nodes_cleaned`
),
pass_exact_email AS (                    -- repeat per identifier role
  SELECT a.rec_id AS source_id, b.rec_id AS target_id, 'EXACT_EMAIL' AS block_rule
  FROM n a JOIN n b ON a.id_email = b.id_email
  WHERE a.rec_id < b.rec_id AND a.blk_email <= {max_block_size}
),
pass_name_geo AS (
  SELECT a.rec_id AS source_id, b.rec_id AS target_id, 'NAME_GEO' AS block_rule
  FROM n a JOIN n b
    ON a.name_last_sdx = b.name_last_sdx AND a.addr_postcode = b.addr_postcode
  WHERE a.rec_id < b.rec_id AND a.blk_name_geo <= {max_block_size}
),
pass_name_date AS (
  SELECT a.rec_id AS source_id, b.rec_id AS target_id, 'NAME_DATE' AS block_rule
  FROM n a JOIN n b
    ON a.name_first_sdx = b.name_first_sdx AND a.dt_birth = b.dt_birth
  WHERE a.rec_id < b.rec_id AND a.blk_name_date <= {max_block_size}
)
-- , pass_swapped AS (...), pass_vector AS (SELECT source_id, target_id, 'VECTOR' FROM vector_candidate_edges)
SELECT source_id, target_id, ARRAY_AGG(DISTINCT block_rule) AS block_rules
FROM (
  SELECT * FROM pass_exact_email
  UNION ALL SELECT * FROM pass_name_geo
  UNION ALL SELECT * FROM pass_name_date
)
GROUP BY source_id, target_id;
```

The final `GROUP BY` is equivalent to `UNION DISTINCT` (each pair once) and
records **which rules** found each pair. Equality on `NULL` never matches, so
null keys drop out automatically. For the swapped-name pass, use
`LEAST/GREATEST(a.rec_id, b.rec_id)` and `a.rec_id != b.rec_id`, because the
join is asymmetric.

## 4. Vector pass (AI Meaning Search)

Rules miss `Bill` ↔ `William`, `Peggy` ↔ `Margaret`, `IBM` ↔
`International Business Machines`, transliterations and multi-field typos.
Embeddings of `profile_text` (built from whatever descriptive roles exist) catch
them.

```sql
-- 1. Embed (one Vertex AI call per row -- approved at Stage 2;
--    connection_id is required unless a default connection is configured)
CREATE OR REPLACE TABLE `{p}.{d}.node_embeddings` AS
SELECT rec_id,
       AI.EMBED(
         profile_text,
         connection_id => '{p}.{region}.{connection_id}',
         endpoint => 'text-embedding-005').result AS embedding
FROM `{p}.{d}.customer_nodes_cleaned`
WHERE profile_text IS NOT NULL AND profile_text != '';

-- 2. (Large tables) ANN index; skip under ~1M rows
CREATE VECTOR INDEX IF NOT EXISTS node_embeddings_idx
ON `{p}.{d}.node_embeddings`(embedding)
OPTIONS (index_type = 'IVF', distance_type = 'COSINE');

-- 3. Top-K neighbours per record
CREATE OR REPLACE TABLE `{p}.{d}.vector_candidate_edges` AS
SELECT DISTINCT
  LEAST(query.rec_id, base.rec_id)    AS source_id,
  GREATEST(query.rec_id, base.rec_id) AS target_id,
  distance                            AS vector_distance
FROM VECTOR_SEARCH(
  TABLE `{p}.{d}.node_embeddings`, 'embedding',
  TABLE `{p}.{d}.node_embeddings`,
  top_k => 10, distance_type => 'COSINE')
WHERE query.rec_id != base.rec_id
  AND distance <= {max_vector_distance};   -- default 0.25; tune on a sample
```

Vector candidates are **only candidates**: always re-scored by the deterministic
scorer. Embeddings are blind to digits (house numbers, IDs, dates).

**Tune before trusting the defaults.** Profile strings built from the same
template (`name: …; dob: …; address: …`) all look alike to an embedding model,
so a fixed cutoff can let almost every top-K neighbour through. After the first
run, compare the vector pass with the rule passes:

```sql
SELECT
  (SELECT COUNT(*) FROM `{p}.{d}.vector_candidate_edges`) AS vector_pairs,
  (SELECT COUNT(*) FROM `{p}.{d}.vector_candidate_edges` v
     LEFT JOIN `{p}.{d}.candidate_pairs` c USING (source_id, target_id)
     WHERE c.source_id IS NULL)                            AS vector_only_pairs,
  APPROX_QUANTILES(vector_distance, 10)                    AS distance_deciles
FROM `{p}.{d}.vector_candidate_edges`;
```

If vector-only pairs outnumber rule pairs, or few of them score above the review
band, tighten: lower `{max_vector_distance}` to just past the distances of
high-scoring pairs, cut `top_k` to 3–5, or embed a narrower text (e.g. names
only for nickname detection). Report what the vector pass added.

## 5. Report pair reduction (always)

```sql
SELECT
  c.candidate_pairs,
  n.n * (n.n - 1) / 2 AS all_pairs,
  ROUND(100 * (1 - c.candidate_pairs / (n.n * (n.n - 1) / 2)), 4) AS pct_reduction
FROM (SELECT COUNT(*) AS candidate_pairs FROM `{p}.{d}.candidate_pairs`) c,
     (SELECT COUNT(*) AS n FROM `{p}.{d}.customer_nodes_cleaned`) n;

SELECT rule, COUNT(*) AS pairs
FROM `{p}.{d}.candidate_pairs`, UNNEST(block_rules) AS rule
GROUP BY rule ORDER BY pairs DESC;
```

Target **>99% reduction**. If lower, tighten the loosest pass or lower
`{max_block_size}`; drop passes that contribute almost nothing.
