# Scoring — Exact Rules + Fuzzy Similarity (Stage 5)

Every candidate pair gets a **transparent 0.0–1.0 score**: a weighted average of
per-field similarities, computed **only over the roles present in the user's
data** (the field role map from Stage 1). No field is mandatory.

## 1. Similarity helpers — thin wrappers over built-ins

These are SQL UDFs that only bundle BigQuery built-ins (`EDIT_DISTANCE`,
`SPLIT`, date functions) so the scoring query stays readable. If the user
prefers not to create functions, inline the same expressions.

```sql
-- Normalized Levenshtein (0 = different, 1 = identical)
CREATE OR REPLACE FUNCTION `{p}.{d}.fn_str_similarity`(a STRING, b STRING)
RETURNS FLOAT64 AS (
  IF(a IS NULL OR b IS NULL OR a = '' OR b = '', 0.0,
     GREATEST(0.0, 1.0 - EDIT_DISTANCE(LOWER(TRIM(a)), LOWER(TRIM(b)))
                         / GREATEST(LENGTH(TRIM(a)), LENGTH(TRIM(b)), 1)))
);

-- Swap-aware person name similarity: 'Smith, John' == 'John Smith'
CREATE OR REPLACE FUNCTION `{p}.{d}.fn_person_name_similarity`(
  fn_a STRING, ln_a STRING, fn_b STRING, ln_b STRING)
RETURNS FLOAT64 AS (
  GREATEST(
    (`{p}.{d}.fn_str_similarity`(fn_a, fn_b) + `{p}.{d}.fn_str_similarity`(ln_a, ln_b)) / 2,
    (`{p}.{d}.fn_str_similarity`(fn_a, ln_b) + `{p}.{d}.fn_str_similarity`(ln_a, fn_b)) / 2
  )
);

-- Token Jaccard (order-insensitive: full names, org names, addresses)
CREATE OR REPLACE FUNCTION `{p}.{d}.fn_token_jaccard`(a STRING, b STRING)
RETURNS FLOAT64 AS ((
  SELECT IF(ARRAY_LENGTH(ta) = 0 OR ARRAY_LENGTH(tb) = 0, 0.0,
    (SELECT COUNT(DISTINCT t) FROM UNNEST(ta) t WHERE t IN UNNEST(tb))
    / (SELECT COUNT(DISTINCT t) FROM UNNEST(ARRAY_CONCAT(ta, tb)) t))
  FROM (SELECT ARRAY(SELECT t FROM UNNEST(SPLIT(LOWER(TRIM(IFNULL(a, ''))), ' ')) t WHERE t != '') AS ta,
               ARRAY(SELECT t FROM UNNEST(SPLIT(LOWER(TRIM(IFNULL(b, ''))), ' ')) t WHERE t != '') AS tb)
));

-- Date similarity: exact 1.0; day/month transposed or one-digit typo 0.5
CREATE OR REPLACE FUNCTION `{p}.{d}.fn_date_similarity`(a DATE, b DATE)
RETURNS FLOAT64 AS (
  CASE
    WHEN a IS NULL OR b IS NULL THEN 0.0
    WHEN a = b THEN 1.0
    WHEN EXTRACT(YEAR FROM a) = EXTRACT(YEAR FROM b)
         AND EXTRACT(DAY FROM a) = EXTRACT(MONTH FROM b)
         AND EXTRACT(MONTH FROM a) = EXTRACT(DAY FROM b) THEN 0.5
    WHEN EDIT_DISTANCE(FORMAT_DATE('%Y%m%d', a), FORMAT_DATE('%Y%m%d', b)) = 1 THEN 0.5
    ELSE 0.0
  END
);
```

## 2. Comparator catalogue (one comparator per present role)

Role                                                         | Comparator `sim`                                                   | Evidence mode                                                | Default weight
------------------------------------------------------------ | ------------------------------------------------------------------ | ------------------------------------------------------------ | --------------
Stable identifier (national ID, member / patient ID, tax ID) | `IF(a = b, 1, 0)`                                                  | **symmetric**: disagreement counts against                   | 0.30
Volatile identifier (email, phone, device)                   | `IF(a = b, 1, 0)`                                                  | **agree-only**: counts only when equal (people have several) | 0.20
Shared identifier (flagged in Stage 1)                       | `IF(a = b, 1, 0)`                                                  | agree-only, weight halved                                    | 0.10
`person_name` (first + last)                                 | `fn_person_name_similarity` (swap-aware)                           | symmetric                                                    | 0.35
`person_name` (full only)                                    | `GREATEST(fn_token_jaccard, fn_str_similarity)`                    | symmetric                                                    | 0.35
`org_name`                                                   | `GREATEST(fn_token_jaccard, fn_str_similarity)`                    | symmetric                                                    | 0.35
`date`                                                       | `fn_date_similarity`                                               | symmetric                                                    | 0.15
`address`                                                    | `0.7 * fn_token_jaccard(addr_line) + 0.3 * IF(postcode equal,1,0)` | symmetric                                                    | 0.15
`geo_point`                                                  | `GREATEST(0, 1 - ST_DISTANCE(a, b) / {radius_m})`                  | symmetric                                                    | 0.10
`categorical`                                                | `IF(a = b, 1, 0)`                                                  | symmetric                                                    | 0.05

-   A comparator is **present** when both sides are non-null (and, for
    agree-only, when they are equal).
-   Weights are re-normalized over present comparators, so missing fields
    neither help nor hurt. Show the weights to the user and let them adjust.
-   **Minimum evidence**: if fewer than 2 comparators are present, score = 0 (a
    lone name match is never enough).

## 3. Scored pairs (generated from the role map)

Each comparator is a `STRUCT(field, sim, weight, present)` in an array. This
keeps the score explainable: you can show *why* any pair matched.

```sql
CREATE OR REPLACE TABLE `{p}.{d}.scored_pairs` AS
WITH pairs AS (
  SELECT cp.source_id, cp.target_id, cp.block_rules,
         a AS ra, b AS rb
  FROM `{p}.{d}.candidate_pairs` cp
  JOIN `{p}.{d}.customer_nodes_cleaned` a ON a.rec_id = cp.source_id
  JOIN `{p}.{d}.customer_nodes_cleaned` b ON b.rec_id = cp.target_id
),
comps AS (
  SELECT source_id, target_id, block_rules, ra, rb,
    [
      -- one entry per comparator in the role map; examples:
      STRUCT('id_member' AS field, IF(ra.id_member = rb.id_member, 1.0, 0.0) AS sim, 0.30 AS weight,
             (ra.id_member IS NOT NULL AND rb.id_member IS NOT NULL) AS present),            -- stable
      STRUCT('id_email', 1.0, 0.20, (ra.id_email = rb.id_email)),                            -- volatile, agree-only
      STRUCT('name', `{p}.{d}.fn_person_name_similarity`(ra.name_first, ra.name_last, rb.name_first, rb.name_last),
             0.35, (ra.name_last IS NOT NULL AND rb.name_last IS NOT NULL)),
      STRUCT('dt_birth', `{p}.{d}.fn_date_similarity`(ra.dt_birth, rb.dt_birth), 0.15,
             (ra.dt_birth IS NOT NULL AND rb.dt_birth IS NOT NULL)),
      STRUCT('address', 0.7 * `{p}.{d}.fn_token_jaccard`(ra.addr_line, rb.addr_line)
                        + 0.3 * IF(ra.addr_postcode = rb.addr_postcode, 1.0, 0.0), 0.15,
             (ra.addr_line IS NOT NULL AND rb.addr_line IS NOT NULL))
    ] AS comparators
  FROM pairs
)
SELECT
  source_id, target_id, block_rules,
  IF((SELECT COUNTIF(IFNULL(present, FALSE)) FROM UNNEST(comparators)) < 2, 0.0,
     ROUND(SAFE_DIVIDE(
       (SELECT SUM(sim * weight) FROM UNNEST(comparators) WHERE present),
       (SELECT SUM(weight)       FROM UNNEST(comparators) WHERE present)), 4)) AS score,
  ARRAY(SELECT AS STRUCT field, ROUND(sim, 3) AS sim FROM UNNEST(comparators) WHERE present) AS evidence,
  -- stable-field conflict: a field that never changes for one person (e.g. birth date)
  -- is present on both sides and fully disagrees (sim = 0; typos/transpositions score 0.5)
  (SELECT LOGICAL_OR(present AND sim = 0) FROM UNNEST(comparators)
     WHERE field IN ({stable_fields}))                                             AS stable_conflict,
  -- generational suffix conflict (only if name_suffix exists): 'John Smith Jr' vs 'John Smith Sr'
  (ra.name_suffix IS NOT NULL AND rb.name_suffix IS NOT NULL
     AND ra.name_suffix != rb.name_suffix)                                         AS suffix_conflict,
  -- strict-mode anchors (§5): anchor_match over all approved anchors (stable + volatile);
  -- anchor_conflict over STABLE anchors only (volatile anchors like email are agree-only)
  (SELECT LOGICAL_OR(ra_v = rb_v) FROM UNNEST([STRUCT(ra.id_member AS ra_v, rb.id_member AS rb_v)])
     WHERE ra_v IS NOT NULL AND rb_v IS NOT NULL)                                  AS anchor_match,
  (SELECT LOGICAL_OR(ra_v != rb_v) FROM UNNEST([STRUCT(ra.id_member AS ra_v, rb.id_member AS rb_v)])
     WHERE ra_v IS NOT NULL AND rb_v IS NOT NULL)                                  AS anchor_conflict
FROM comps;
```

Drop comparator entries (and anchor structs) for roles that aren't in the map;
add entries for roles that are (org name, geo, categorical, extra identifiers).
Include volatile anchors (if approved in §5) in `anchor_match` only, keeping
`anchor_conflict` over **stable** anchors (`FALSE` when no stable anchor
exists). `IFNULL(anchor_match, FALSE)` when no anchor exists on either side.

### Conflict rules (apply in every preset)

Some disagreements veto an auto-merge no matter how high the score, because they
are typical of *relatives at the same address*:

-   **Stable-field conflict** — a field that should never change for one person
    (birth date, incorporation date, a stable identifier) is present on both
    records and fully disagrees. Shared contact details plus a shared surname
    and address but a different birth date is the classic *family member*
    pattern. Route to the review queue. Ask the user which date / identifier
    roles count as stable (`{stable_fields}`); none is fine.
-   **Name suffix conflict** — both records carry a generational suffix and they
    differ (`jr` vs `sr`, `ii` vs `iii`). Route to the review queue.
-   **Stable-anchor conflict** in Strict Compliance (§5).

A suffix on only one side is not a conflict (people often drop it), but show it
in the evidence.

## 4. Thresholds by industry preset

Preset                                   | Threshold                  | Borderline review band `[threshold - review_delta, threshold)` | Extra rule
---------------------------------------- | -------------------------- | -------------------------------------------------------------- | ----------
Broad Discovery (Marketing & Ads)        | 0.40 – 0.50 (default 0.45) | 0.35 – 0.45 (default `review_delta = 0.10`)                    | —
Balanced Customer 360 (Retail & CRM)     | 0.55                       | 0.45 – 0.55 (default `review_delta = 0.10`)                    | —
Strict Compliance (Healthcare & Finance) | 0.85 – 0.95 (default 0.90) | 0.80 – 0.90 (or widen `review_delta` to review down to 0.45)   | Exact match on an **anchor identifier** required; stable-anchor conflict blocks the merge

## 5. Strict mode anchors — whatever the user has

An **anchor** is an identifier the user confirms is *personal and stable* (one
value per real person). Typical: national ID, patient / member number, tax ID.
Choose from the role map at Stage 2 — never assume a specific one.

Data situation                    | Strict mode behaviour
--------------------------------- | ---------------------
≥1 stable personal identifier     | Require exact match on ≥1 anchor; any stable-anchor conflict → no merge
Only volatile IDs (email / phone) | Ask the user whether they are personal in their context. If yes → use as anchors in `anchor_match` only (`anchor_conflict = FALSE`, since people change email). If shared/uncertain → treat as no anchor
No identifiers at all             | Tell the user an exact-ID gate isn't possible. Offer **strict multi-attribute agreement** instead: threshold ≥ 0.90 **and** ≥ 3 present comparators **and** name sim ≥ 0.9 **and** (date exact or address sim ≥ 0.9); everything else → review queue

## 6. Edges + review queue

```sql
CREATE OR REPLACE TABLE `{p}.{d}.final_matched_edges` AS
SELECT source_id, target_id, score AS edge_weight, block_rules, evidence, 'SCORED' AS edge_type
FROM `{p}.{d}.scored_pairs`
WHERE score >= {threshold}
  AND NOT IFNULL(suffix_conflict, FALSE)
  AND NOT IFNULL(stable_conflict, FALSE)
  AND ({strict_mode} = FALSE
       OR (IFNULL(anchor_match, FALSE) AND NOT IFNULL(anchor_conflict, FALSE)));
       -- or the multi-attribute rule from §5 when no anchors exist

CREATE OR REPLACE TABLE `{p}.{d}.review_queue_edges` AS
SELECT *,
  CASE WHEN score >= {threshold} AND IFNULL(stable_conflict, FALSE) THEN 'STABLE_FIELD_CONFLICT'
       WHEN score >= {threshold} AND IFNULL(suffix_conflict, FALSE) THEN 'NAME_SUFFIX_CONFLICT'
       WHEN {strict_mode} AND score >= {threshold} THEN 'PASSED_SCORE_FAILED_STRICT_GATE'
       ELSE 'BORDERLINE_SCORE' END AS review_reason
FROM `{p}.{d}.scored_pairs`
WHERE (score >= {threshold} - {review_delta} AND score < {threshold})     -- default review_delta = 0.10 (0.45-0.55 at 0.55)
   OR (score >= {threshold} AND (IFNULL(suffix_conflict, FALSE) OR IFNULL(stable_conflict, FALSE)))
   OR ({strict_mode} AND score >= {threshold}
       AND NOT (IFNULL(anchor_match, FALSE) AND NOT IFNULL(anchor_conflict, FALSE)));
```

If the user arrived with **pre-scored pairs** (Stage 0), map their table to
`final_matched_edges(source_id, target_id, edge_weight)` with `LEAST/GREATEST`
ordering and the chosen threshold, and build a minimal
`customer_nodes_cleaned(rec_id)` node table from their source record table (or,
if none was provided, the distinct IDs across the **unfiltered** pair table) so
the Stage 6 graph DDL succeeds and singletons are preserved, then go to Stage 6.

## 7. Report to the user

```sql
SELECT
  COUNT(*)                                             AS scored_pairs,
  (SELECT COUNT(*) FROM `{p}.{d}.final_matched_edges`) AS edges_kept,
  (SELECT COUNT(*) FROM `{p}.{d}.review_queue_edges`)  AS review_queue,
  APPROX_QUANTILES(score, 10)                          AS score_deciles
FROM `{p}.{d}.scored_pairs`;
```

Show ~5 pairs just above and below the threshold with their `evidence` array
(identifiers masked) so the user can sanity-check the cutoff before clustering.
