# Graph Clustering into Canonical Customers (Stage 6)

Pairwise matching says A~B and B~C. Clustering connects the dots so A, B and C
roll up to one **Canonical Customer**.

Clustering is **k-hop traversal in GQL**. Graph algorithms (weakly connected
components, label propagation) are not yet available in BigQuery Graph; don't
emulate them with procedural SQL loops.

## 1. Property graph DDL

Check `INFORMATION_SCHEMA.PROPERTY_GRAPHS` first; if the name exists, the plan
must have said it will be replaced. If the user jumped straight to Stage 6 with
**pre-scored pairs** (Stage 0) and never ran Stage 3, first build
`final_matched_edges(source_id, target_id, edge_weight)` (`LEAST/GREATEST`
ordering, `score >= {threshold}`) and a minimal `customer_nodes_cleaned(rec_id)`
table from their source record table (or the distinct IDs in their
**unfiltered** pair table) so the node table exists and singletons still come
out.

Always scope `PROPERTIES (...)` on `NODE TABLES` and `EDGE TABLES` so wide
columns (such as `profile_text` or raw PII) are not implicitly exposed in the
graph.

```sql
CREATE OR REPLACE PROPERTY GRAPH `{p}.{d}.customer_identity_graph`
  NODE TABLES (
    `{p}.{d}.customer_nodes_cleaned` AS Customer
      KEY (rec_id)
      PROPERTIES (rec_id)
  )
  EDGE TABLES (
    `{p}.{d}.final_matched_edges` AS MatchedTo
      KEY (source_id, target_id)
      SOURCE KEY (source_id) REFERENCES Customer (rec_id)
      DESTINATION KEY (target_id) REFERENCES Customer (rec_id)
      LABEL MATCHED_TO
      PROPERTIES (source_id, target_id, edge_weight)
  );
```

## 2. Cluster via GQL (k-hop, undirected; default k = 2)

Edges are stored `LEAST → GREATEST`, which is arbitrary, so traverse **without
direction** (`-[e]-`). A directed pattern would miss `A ← B → C`.

```sql
CREATE OR REPLACE TABLE `{p}.{d}.resolved_customers` AS
WITH graph_paths AS (
  SELECT src, dst
  FROM GRAPH_TABLE(
    `{p}.{d}.customer_identity_graph`
    MATCH (c1:Customer)-[e:MATCHED_TO]-{1,{max_hops}}(c2:Customer)   -- default 2
    COLUMNS (c1.rec_id AS src, c2.rec_id AS dst)
  )
),
links AS (
  SELECT src AS node_id, dst AS connected_id FROM graph_paths
  UNION DISTINCT
  SELECT rec_id, rec_id FROM `{p}.{d}.customer_nodes_cleaned`   -- singletons
),
membership AS (
  SELECT node_id, MIN(connected_id) AS canonical_customer_id
  FROM links GROUP BY node_id
)
SELECT
  canonical_customer_id,
  ARRAY_AGG(node_id ORDER BY node_id) AS customer_records,
  COUNT(*)                            AS record_count,
  CURRENT_TIMESTAMP()                 AS resolved_at
FROM membership
GROUP BY canonical_customer_id;
```

**Explain the hop limit to the user**: k = 2 follows the codelab design and
handles the common `A → B → C` case (A–B matched on an identifier, B–C on name +
new address). Records linked only through a longer chain may land in different
clusters. If the user expects long chains, or the `record_count` distribution
looks fragmented, raise `{max_hops}` (e.g. 3–4) — path counts grow quickly with
k, so dry-run first and keep the hot-key guard tight. Confirm k with the user.

`canonical_customer_id` here is a **run-local** ID (`MIN(rec_id)`); it changes
when a smaller record joins. For IDs that downstream systems can rely on, run
Stage 10 (`id-stability.md`).

## 3. Optional: identifier nodes for explainability

Downstream users often ask connection-first questions: *which identifier linked
these records?*, *what else shares this phone?* Add identifiers as their own
nodes next to the `MATCHED_TO` edges. Clustering (§2) is unchanged — it only
follows `MATCHED_TO`.

```sql
-- One row per (record, identifier value); one UNION ALL branch per identifier role
CREATE OR REPLACE TABLE `{p}.{d}.record_identifiers` AS
SELECT rec_id, CONCAT('email:', id_email) AS id_key, 'email' AS id_role
FROM `{p}.{d}.customer_nodes_cleaned` WHERE id_email IS NOT NULL
UNION ALL
SELECT rec_id, CONCAT('phone:', id_phone), 'phone'
FROM `{p}.{d}.customer_nodes_cleaned` WHERE id_phone IS NOT NULL;

CREATE OR REPLACE TABLE `{p}.{d}.identifier_nodes` AS
SELECT id_key, ANY_VALUE(id_role) AS id_role, COUNT(*) AS degree
FROM `{p}.{d}.record_identifiers` GROUP BY id_key;

CREATE OR REPLACE PROPERTY GRAPH `{p}.{d}.customer_identity_graph`
  NODE TABLES (
    `{p}.{d}.customer_nodes_cleaned` AS Customer
      KEY (rec_id)
      PROPERTIES (rec_id),
    `{p}.{d}.identifier_nodes`       AS Identifier
      KEY (id_key)
      PROPERTIES (id_key, id_role, degree)
  )
  EDGE TABLES (
    `{p}.{d}.final_matched_edges` AS MatchedTo
      KEY (source_id, target_id)
      SOURCE KEY (source_id) REFERENCES Customer (rec_id)
      DESTINATION KEY (target_id) REFERENCES Customer (rec_id)
      LABEL MATCHED_TO
      PROPERTIES (source_id, target_id, edge_weight),
    `{p}.{d}.record_identifiers` AS HasIdentifier
      KEY (rec_id, id_key)
      SOURCE KEY (rec_id) REFERENCES Customer (rec_id)
      DESTINATION KEY (id_key) REFERENCES Identifier (id_key)
      LABEL HAS_IDENTIFIER
      PROPERTIES (rec_id, id_key)
  );

-- Which identifiers connect the records of one customer? (mask values in chat)
SELECT *
FROM GRAPH_TABLE(
  `{p}.{d}.customer_identity_graph`
  MATCH (a:Customer)-[:HAS_IDENTIFIER]->(i:Identifier)<-[:HAS_IDENTIFIER]-(b:Customer)
  WHERE a.rec_id IN UNNEST(@cluster_records) AND a.rec_id < b.rec_id
  COLUMNS (a.rec_id AS record_a, b.rec_id AS record_b, i.id_role, i.degree)
);
```

`degree` doubles as a connector-risk signal: an identifier node with a very high
degree is a shared or placeholder value (see the degree profile in
`data-discovery-and-cleaning.md` §2).

## 4. Report to the user

```sql
SELECT
  COUNT(*)                         AS canonical_customers,
  SUM(record_count)                AS records,
  COUNTIF(record_count > 1)        AS merged_clusters,
  MAX(record_count)                AS largest_cluster,
  APPROX_QUANTILES(record_count, 10) AS size_deciles
FROM `{p}.{d}.resolved_customers`;
```

🚩 A single cluster with a very large `record_count` usually means a bad blocking
key or a junk identifier (e.g. shared placeholder phone). Show its top shared
attribute values and stop before downstream stages.
