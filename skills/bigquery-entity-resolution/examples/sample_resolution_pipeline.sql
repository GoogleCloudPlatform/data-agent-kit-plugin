-- =============================================================================
-- Reference implementation: one concrete instance of the skill's pipeline.
--
-- This is an EXAMPLE of what the agent generates after Stage 1 maps a user's
-- columns to field roles. It is not a required schema. This instance is a
-- CRM-style table with NO national ID:
--
--   my_project.customer_mdm.raw_customer_records(
--     cust_ref STRING, first_nm STRING, last_nm STRING, email STRING, phone STRING,
--     birth_date STRING /* mixed YYYY-MM-DD and DD/MM/YYYY */, street STRING, zip STRING,
--     source STRING, modified_at TIMESTAMP)
--
-- Field role map used:
--   record_key   : cust_ref
--   identifier   : email (volatile), phone (volatile)   -- no stable personal ID
--   person_name  : first_nm, last_nm
--   date         : birth_date
--   address      : street, zip
--   source_meta  : source, modified_at
--
-- Because there is no stable identifier, Strict Compliance uses the
-- multi-attribute agreement rule (scoring.md §5) instead of an anchor gate.
-- With a different role map, the agent adds/removes cleaned columns, blocking
-- passes and comparator entries accordingly.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Pipeline: a plain BigQuery multi-statement script (run in the console, bq, or
-- any orchestrator). Settings below are the ones the user confirmed at Stage 2.
-- -----------------------------------------------------------------------------
DECLARE threshold FLOAT64 DEFAULT 0.55;  -- 0.45 Broad · 0.55 Balanced · 0.90 Strict
DECLARE strict_mode BOOL DEFAULT FALSE;  -- this instance: multi-attribute strict rule (no anchors)
DECLARE stability_threshold FLOAT64 DEFAULT 0.70;  -- 1 - epsilon, user-confirmed

DECLARE
  review_delta
    FLOAT64
      DEFAULT
        0.10;  -- borderline band [threshold - review_delta, threshold): 0.45–0.55 at Balanced 0.55

DECLARE max_block_size INT64 DEFAULT 500;
DECLARE max_household_size INT64 DEFAULT 8;

-- -----------------------------------------------------------------------------
-- Similarity UDFs (schema-independent; scoring.md §1)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION `my_project.customer_mdm.fn_str_similarity`(a STRING, b STRING)
RETURNS FLOAT64
AS (
  IF(
    a IS NULL OR b IS NULL OR a = '' OR b = '',
    0.0,
    GREATEST(
      0.0,
      1.0
        - EDIT_DISTANCE(LOWER(TRIM(a)), LOWER(TRIM(b)))
          / GREATEST(LENGTH(TRIM(a)), LENGTH(TRIM(b)), 1)))
);

CREATE OR REPLACE FUNCTION `my_project.customer_mdm.fn_person_name_similarity`(
  fn_a STRING, ln_a STRING, fn_b STRING, ln_b STRING)
RETURNS FLOAT64
AS (
  GREATEST(
    (
      `my_project.customer_mdm.fn_str_similarity`(fn_a, fn_b)
      + `my_project.customer_mdm.fn_str_similarity`(ln_a, ln_b))
      / 2,
    (
      `my_project.customer_mdm.fn_str_similarity`(fn_a, ln_b)  -- swapped first/last
      + `my_project.customer_mdm.fn_str_similarity`(ln_a, fn_b))
      / 2)
);

CREATE OR REPLACE FUNCTION `my_project.customer_mdm.fn_token_jaccard`(a STRING, b STRING)
RETURNS FLOAT64
AS (
  (
    SELECT
      IF(
        ARRAY_LENGTH(ta) = 0 OR ARRAY_LENGTH(tb) = 0,
        0.0,
        (SELECT COUNT(DISTINCT t) FROM UNNEST(ta) AS t WHERE t IN UNNEST(tb))
          / (SELECT COUNT(DISTINCT t) FROM UNNEST(ARRAY_CONCAT(ta, tb)) AS t))
    FROM
      (
        SELECT
          ARRAY(SELECT t FROM UNNEST(SPLIT(LOWER(TRIM(IFNULL(a, ''))), ' ')) AS t WHERE t != '')
            AS ta,
          ARRAY(SELECT t FROM UNNEST(SPLIT(LOWER(TRIM(IFNULL(b, ''))), ' ')) AS t WHERE t != '')
            AS tb
      )
  )
);

CREATE OR REPLACE FUNCTION `my_project.customer_mdm.fn_date_similarity`(a DATE, b DATE)
RETURNS FLOAT64
AS (
  CASE
    WHEN a IS NULL OR b IS NULL THEN 0.0
    WHEN a = b THEN 1.0
    WHEN
      EXTRACT(YEAR FROM a) = EXTRACT(YEAR FROM b)
      AND EXTRACT(DAY FROM a) = EXTRACT(MONTH FROM b)
      AND EXTRACT(MONTH FROM a) = EXTRACT(DAY FROM b)
      THEN 0.5
    WHEN EDIT_DISTANCE(FORMAT_DATE('%Y%m%d', a), FORMAT_DATE('%Y%m%d', b)) = 1 THEN 0.5
    ELSE 0.0
    END
);

-- ---------------------------------------------------------------------------
-- Stage 3: Clean into canonical columns (only roles present in this dataset)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE `my_project.customer_mdm.customer_nodes_cleaned`
AS
SELECT
  CAST(cust_ref AS STRING) AS rec_id,
  NULLIF(LOWER(TRIM(email)), '') AS id_email,
  NULLIF(RIGHT(REGEXP_REPLACE(phone, r'[^0-9]', ''), 10), '') AS id_phone,
  NULLIF(LOWER(TRIM(REGEXP_REPLACE(first_nm, r"[^\p{L}\p{M} \-']", ''))), '') AS name_first,
  NULLIF(
    TRIM(
      REGEXP_REPLACE(  -- suffix removed
        LOWER(TRIM(REGEXP_REPLACE(last_nm, r"[^\p{L}\p{M} \-']", ''))),
        r'\s+(jr|sr|ii|iii|iv)$',
        '')),
    '') AS name_last,
  NULLIF(
    SOUNDEX(LOWER(TRIM(REGEXP_REPLACE(first_nm, r"[^\p{L}\p{M} \-']", '')))),
    '') AS name_first_sdx,
  NULLIF(
    SOUNDEX(
      TRIM(
        REGEXP_REPLACE(
          LOWER(TRIM(REGEXP_REPLACE(last_nm, r"[^\p{L}\p{M} \-']", ''))),
          r'\s+(jr|sr|ii|iii|iv)$',
          ''))),
    '') AS name_last_sdx,
  REGEXP_EXTRACT(LOWER(last_nm), r'\b(jr|sr|ii|iii|iv)\.?$') AS name_suffix,
  COALESCE(
    SAFE.PARSE_DATE('%Y-%m-%d', TRIM(birth_date)),
    SAFE.PARSE_DATE('%d/%m/%Y', TRIM(birth_date))) AS dt_birth,
  NULLIF(LOWER(TRIM(REGEXP_REPLACE(street, r'\s+', ' '))), '') AS addr_line,
  NULLIF(UPPER(REPLACE(zip, ' ', '')), '') AS addr_postcode,
  source AS src_system,
  modified_at AS src_updated_at
FROM `my_project.customer_mdm.raw_customer_records`;

-- ---------------------------------------------------------------------------
-- Stage 4: Blocking — one equi-join pass per role combination, never OR
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE `my_project.customer_mdm.candidate_pairs`
AS
WITH
  n AS (
    SELECT
      *,
      COUNT(*) OVER (PARTITION BY id_email) AS blk_email,
      COUNT(*) OVER (PARTITION BY id_phone) AS blk_phone,
      COUNT(*) OVER (PARTITION BY name_last_sdx, addr_postcode) AS blk_name_geo,
      COUNT(*) OVER (PARTITION BY name_first_sdx, dt_birth) AS blk_name_date,
      COUNT(*) OVER (PARTITION BY name_last_sdx, dt_birth) AS blk_last_date
    FROM `my_project.customer_mdm.customer_nodes_cleaned`
  )
SELECT source_id, target_id, ARRAY_AGG(DISTINCT block_rule) AS block_rules
FROM
  (
    SELECT a.rec_id AS source_id, b.rec_id AS target_id, 'EXACT_EMAIL' AS block_rule
    FROM n AS a
    INNER JOIN n AS b
      ON a.id_email = b.id_email
    WHERE a.rec_id < b.rec_id AND a.blk_email <= max_block_size
    UNION ALL
    SELECT a.rec_id, b.rec_id, 'EXACT_PHONE'
    FROM n AS a
    INNER JOIN n AS b
      ON a.id_phone = b.id_phone
    WHERE a.rec_id < b.rec_id AND a.blk_phone <= max_block_size
    UNION ALL
    SELECT a.rec_id, b.rec_id, 'NAME_GEO'
    FROM n AS a
    INNER JOIN n AS b
      ON a.name_last_sdx = b.name_last_sdx AND a.addr_postcode = b.addr_postcode
    WHERE a.rec_id < b.rec_id AND a.blk_name_geo <= max_block_size
    UNION ALL
    SELECT a.rec_id, b.rec_id, 'NAME_DATE'
    FROM n AS a
    INNER JOIN n AS b
      ON a.name_first_sdx = b.name_first_sdx AND a.dt_birth = b.dt_birth
    WHERE a.rec_id < b.rec_id AND a.blk_name_date <= max_block_size
    UNION ALL
    SELECT LEAST(a.rec_id, b.rec_id), GREATEST(a.rec_id, b.rec_id), 'SWAPPED_NAME'
    FROM n AS a
    INNER JOIN n AS b
      ON
        a.name_first_sdx = b.name_last_sdx
        AND a.name_last_sdx = b.name_first_sdx
        AND a.dt_birth = b.dt_birth
    WHERE
      a.rec_id != b.rec_id
      AND a.blk_name_date <= max_block_size
      AND b.blk_last_date <= max_block_size
    -- Optional: UNION ALL SELECT source_id, target_id, 'VECTOR' FROM vector_candidate_edges
  )
GROUP BY source_id, target_id;

-- ---------------------------------------------------------------------------
-- Stage 5: Score — one comparator per present role, renormalized, explainable
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE `my_project.customer_mdm.scored_pairs`
AS
WITH
  comps AS (
    SELECT
      cp.source_id,
      cp.target_id,
      cp.block_rules,
      a.name_suffix AS a_suffix,
      b.name_suffix AS b_suffix,
      [
        STRUCT(
          'id_email' AS field,
          1.0 AS sim,
          0.20 AS weight,
          (a.id_email = b.id_email) AS present),  -- volatile: agree-only
        STRUCT('id_phone', 1.0, 0.20, (a.id_phone = b.id_phone)),  -- volatile: agree-only
        STRUCT(
          'name',
          `my_project.customer_mdm.fn_person_name_similarity`(
            a.name_first, a.name_last, b.name_first, b.name_last),
          0.35,
          (a.name_last IS NOT NULL AND b.name_last IS NOT NULL)),
        STRUCT(
          'dt_birth',
          `my_project.customer_mdm.fn_date_similarity`(a.dt_birth, b.dt_birth),
          0.15,
          (a.dt_birth IS NOT NULL AND b.dt_birth IS NOT NULL)),
        STRUCT(
          'address',
          0.7 * `my_project.customer_mdm.fn_token_jaccard`(a.addr_line, b.addr_line)
            + 0.3 * IF(a.addr_postcode = b.addr_postcode, 1.0, 0.0),
          0.15,
          (a.addr_line IS NOT NULL AND b.addr_line IS NOT NULL))] AS comparators
    FROM `my_project.customer_mdm.candidate_pairs` AS cp
    INNER JOIN `my_project.customer_mdm.customer_nodes_cleaned` AS a
      ON a.rec_id = cp.source_id
    INNER JOIN `my_project.customer_mdm.customer_nodes_cleaned` AS b
      ON b.rec_id = cp.target_id
  )
SELECT
  source_id,
  target_id,
  block_rules,
  IF(
    (SELECT COUNTIF(IFNULL(present, FALSE)) FROM UNNEST(comparators)) < 2,
    0.0,
    ROUND(
      SAFE_DIVIDE(
        (SELECT SUM(sim * weight) FROM UNNEST(comparators) WHERE present),
        (SELECT SUM(weight) FROM UNNEST(comparators) WHERE present)),
      4)) AS score,
  ARRAY(SELECT AS STRUCT field, ROUND(sim, 3) AS sim FROM UNNEST(comparators) WHERE present)
    AS evidence,
  (a_suffix IS NOT NULL AND b_suffix IS NOT NULL AND a_suffix != b_suffix) AS suffix_conflict,
  -- stable-field conflict: birth date confirmed as stable; sim = 0 means not a typo/transposition
  (SELECT LOGICAL_OR(present AND sim = 0) FROM UNNEST(comparators) WHERE field = 'dt_birth')
    AS stable_conflict,
  -- multi-attribute strict rule (no anchor identifiers in this dataset)
  (SELECT COUNTIF(IFNULL(present, FALSE)) FROM UNNEST(comparators)) >= 3
    AND (SELECT MAX(IF(field = 'name', sim, NULL)) FROM UNNEST(comparators) WHERE present) >= 0.9
    AND IFNULL(
      (
        SELECT MAX(IF(field IN ('dt_birth', 'address'), sim, NULL))
        FROM UNNEST(comparators)
        WHERE present
      ),
      0)
      >= 0.9 AS strict_ok
FROM comps;

CREATE OR REPLACE TABLE `my_project.customer_mdm.final_matched_edges`
AS
SELECT source_id, target_id, score AS edge_weight, block_rules, evidence, 'SCORED' AS edge_type
FROM `my_project.customer_mdm.scored_pairs`
WHERE
  score >= threshold
  AND NOT IFNULL(suffix_conflict, FALSE)
  AND NOT IFNULL(stable_conflict, FALSE)
  AND (NOT strict_mode OR IFNULL(strict_ok, FALSE));

CREATE OR REPLACE TABLE `my_project.customer_mdm.review_queue_edges`
AS
SELECT
  *,
  CASE
    WHEN score >= threshold AND IFNULL(stable_conflict, FALSE) THEN 'STABLE_FIELD_CONFLICT'
    WHEN score >= threshold AND IFNULL(suffix_conflict, FALSE) THEN 'NAME_SUFFIX_CONFLICT'
    WHEN strict_mode AND score >= threshold AND NOT IFNULL(strict_ok, FALSE)
      THEN 'PASSED_SCORE_FAILED_STRICT_GATE'
    ELSE 'BORDERLINE_SCORE'
    END AS review_reason
FROM `my_project.customer_mdm.scored_pairs`
WHERE
  (score >= threshold - review_delta AND score < threshold)
  OR (score >= threshold AND (IFNULL(suffix_conflict, FALSE) OR IFNULL(stable_conflict, FALSE)))
  OR (strict_mode AND score >= threshold AND NOT IFNULL(strict_ok, FALSE));

-- ---------------------------------------------------------------------------
-- Stage 6: Cluster into canonical customers
-- ---------------------------------------------------------------------------
CREATE OR REPLACE
  PROPERTY
    GRAPH
      `my_project.customer_mdm.customer_identity_graph`
        NODE
          TABLES(
            `my_project.customer_mdm.customer_nodes_cleaned` AS Customer
                KEY(rec_id)
                  PROPERTIES(rec_id))
            EDGE
              TABLES(
                `my_project.customer_mdm.final_matched_edges` AS MatchedTo
                    KEY(source_id, target_id)
                      SOURCE
                        KEY(source_id)
                          REFERENCES
                            Customer(rec_id)
                              DESTINATION
                                KEY(target_id)
                                  REFERENCES
                                    Customer(rec_id)
                                      LABEL
                                        MATCHED_TO
                                          PROPERTIES(source_id, target_id, edge_weight));

-- 1-to-2 hop, UNDIRECTED traversal
CREATE OR REPLACE TABLE `my_project.customer_mdm.resolved_customers`
AS
WITH
  graph_paths AS (
    SELECT src, dst
    FROM
      GRAPH_TABLE(
        `my_project.customer_mdm.customer_identity_graph`
          MATCH(c1:Customer)
        - [e:MATCHED_TO]
        -{1,2}(c2:Customer)
          COLUMNS(c1.rec_id AS src, c2.rec_id AS dst))
  ),
  links AS (
    SELECT src AS node_id, dst AS connected_id FROM graph_paths
    UNION DISTINCT
    SELECT rec_id AS node_id, rec_id AS connected_id
    FROM `my_project.customer_mdm.customer_nodes_cleaned`
  ),
  membership AS (
    SELECT node_id, MIN(connected_id) AS canonical_customer_id FROM links GROUP BY node_id
  )
SELECT
  canonical_customer_id,
  ARRAY_AGG(node_id ORDER BY node_id) AS customer_records,
  COUNT(*) AS record_count,
  CURRENT_TIMESTAMP() AS resolved_at
FROM membership
GROUP BY canonical_customer_id;

-- ---------------------------------------------------------------------------
-- Stage 10: (1 - epsilon) ID stability   — overlap = |C ∩ D| / |C|
-- ---------------------------------------------------------------------------
-- (skip this section if the user did not confirm an epsilon)
CREATE TABLE IF NOT EXISTS `my_project.customer_mdm.previous_record_id_map`(
  rec_id STRING, persistent_canonical_customer_id STRING);  -- empty on first run

CREATE TEMP TABLE new_membership
AS
SELECT canonical_customer_id AS new_cluster, rid AS rec_id
FROM `my_project.customer_mdm.resolved_customers`
CROSS JOIN UNNEST(customer_records) AS rid;

CREATE TEMP TABLE overlap
AS
WITH
  new_sizes AS (
    SELECT new_cluster, COUNT(*) AS new_size FROM new_membership GROUP BY new_cluster
  ),
  shared AS (
    SELECT n.new_cluster, o.persistent_canonical_customer_id AS old_id, COUNT(*) AS shared_nodes
    FROM new_membership AS n
    INNER JOIN `my_project.customer_mdm.previous_record_id_map` AS o
      USING (rec_id)
    GROUP BY n.new_cluster, old_id
  )
SELECT s.*, ns.new_size, s.shared_nodes / ns.new_size AS overlap_ratio
FROM shared AS s
INNER JOIN new_sizes AS ns
  USING (new_cluster);

CREATE TEMP TABLE heirs
AS
WITH
  qualifying AS (
    SELECT *
    FROM overlap
    WHERE overlap_ratio >= stability_threshold
    QUALIFY
      ROW_NUMBER()
        OVER (PARTITION BY new_cluster ORDER BY overlap_ratio DESC, shared_nodes DESC, old_id)
      = 1
  )
SELECT
  *,
  ROW_NUMBER() OVER (PARTITION BY old_id ORDER BY shared_nodes DESC, new_cluster) = 1 AS is_heir
FROM qualifying;

CREATE OR REPLACE TABLE `my_project.customer_mdm.stable_resolved_customers`
AS
SELECT
  r.canonical_customer_id AS run_cluster_id,
  IF(h.is_heir, h.old_id, GENERATE_UUID()) AS persistent_canonical_customer_id,
  CASE
    WHEN h.is_heir THEN 'STABLE_EVOLUTION'
    WHEN h.old_id IS NOT NULL THEN 'SPLIT'
    ELSE 'NEW_CLUSTER'
    END AS id_status,
  h.old_id AS evolved_from_id,
  h.overlap_ratio,
  r.customer_records,
  r.record_count,
  CURRENT_TIMESTAMP() AS resolved_at
FROM `my_project.customer_mdm.resolved_customers` AS r
LEFT JOIN heirs AS h
  ON h.new_cluster = r.canonical_customer_id;

CREATE OR REPLACE TABLE `my_project.customer_mdm.previous_record_id_map_backup`
AS
SELECT * FROM `my_project.customer_mdm.previous_record_id_map`;

CREATE OR REPLACE TABLE `my_project.customer_mdm.previous_record_id_map`
AS
SELECT rid AS rec_id, persistent_canonical_customer_id
FROM `my_project.customer_mdm.stable_resolved_customers`
CROSS JOIN UNNEST(customer_records) AS rid;

-- Ongoing cluster stability monitoring (week-over-week or month-over-month)
CREATE OR REPLACE VIEW `my_project.customer_mdm.cluster_stability_metrics`
AS
WITH
  prev_totals AS (
    SELECT
      COUNT(DISTINCT persistent_canonical_customer_id) AS total_prev_clusters,
      COUNT(*) AS total_prev_records
    FROM `my_project.customer_mdm.previous_record_id_map_backup`
  ),
  curr_totals AS (
    SELECT
      COUNT(*) AS total_curr_clusters,
      COUNTIF(id_status = 'STABLE_EVOLUTION') AS preserved_clusters,
      COUNTIF(id_status = 'NEW_CLUSTER') AS new_clusters,
      COUNTIF(id_status = 'SPLIT') AS split_clusters
    FROM `my_project.customer_mdm.stable_resolved_customers`
  ),
  record_continuity AS (
    SELECT
      COUNTIF(
        s.persistent_canonical_customer_id = o.persistent_canonical_customer_id)
        AS preserved_records
    FROM `my_project.customer_mdm.stable_resolved_customers` AS s
    CROSS JOIN UNNEST(s.customer_records) AS rec_id
    INNER JOIN `my_project.customer_mdm.previous_record_id_map_backup` AS o
      USING (rec_id)
  )
SELECT
  p.total_prev_clusters,
  c.total_curr_clusters,
  ROUND(SAFE_DIVIDE(c.preserved_clusters, p.total_prev_clusters), 4)
    AS cluster_preservation_rate,  -- target ~95%
  ROUND(SAFE_DIVIDE(c.new_clusters, c.total_curr_clusters), 4) AS new_cluster_rate,  -- target ~2-5%
  ROUND(SAFE_DIVIDE(r.preserved_records, p.total_prev_records), 4) AS record_continuity_rate
FROM prev_totals AS p
CROSS JOIN curr_totals AS c
CROSS JOIN record_continuity AS r;

-- ---------------------------------------------------------------------------
-- Stage 7a: Households (this dataset has an address role: street + zip)
-- ---------------------------------------------------------------------------
-- (skip this section if households were not approved)
CREATE OR REPLACE TABLE `my_project.customer_mdm.household_clusters`
AS
WITH
  customer_addresses AS (
    SELECT DISTINCT
      r.persistent_canonical_customer_id AS customer_id,
      CONCAT(c.addr_line, '|', IFNULL(c.addr_postcode, '')) AS addr_key
    FROM `my_project.customer_mdm.stable_resolved_customers` AS r
    CROSS JOIN UNNEST(r.customer_records) AS rid
    INNER JOIN `my_project.customer_mdm.customer_nodes_cleaned` AS c
      ON c.rec_id = rid
    WHERE c.addr_line IS NOT NULL
  ),
  address_stats AS (
    SELECT
      addr_key,
      COUNT(DISTINCT customer_id) AS residents,
      1.0 / LN(GREATEST(COUNT(DISTINCT customer_id), 2)) AS aa_weight
    FROM customer_addresses
    GROUP BY addr_key
  ),
  ranked AS (
    SELECT
      ca.customer_id,
      ca.addr_key,
      s.residents,
      SAFE_DIVIDE(s.aa_weight, SUM(s.aa_weight) OVER (PARTITION BY ca.customer_id))
        AS household_confidence,
      ROW_NUMBER() OVER (PARTITION BY ca.customer_id ORDER BY s.aa_weight DESC, ca.addr_key) AS rk
    FROM customer_addresses AS ca
    INNER JOIN address_stats AS s
      USING (addr_key)
    WHERE s.residents <= max_household_size
  )
SELECT
  CONCAT('hh-', TO_HEX(SHA256(addr_key))) AS canonical_household_id,
  customer_id,
  addr_key AS household_address,
  residents AS household_size,
  ROUND(household_confidence, 4) AS household_confidence
FROM ranked
WHERE rk = 1;
