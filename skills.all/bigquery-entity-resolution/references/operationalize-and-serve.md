# Operationalize & Serve (Stage 8, optional — only when the user asks)

This skill's job ends with **approved BigQuery SQL, tables and a property
graph**. How the user schedules or serves them is their choice; don't impose a
deployment pattern. Offer this stage only if the user wants the run repeated or
the results consumed by other systems.

## 1. Hand over the approved SQL

Give the user the statements that actually ran in the interactive session, in
order, with `{p}.{d}`, column names and every confirmed choice resolved:

Order | Statement(s)                                                           | Stage
----- | ---------------------------------------------------------------------- | -----
1     | `customer_nodes_cleaned`                                               | 3
2     | `node_embeddings`, `vector_candidate_edges` (if approved)              | 4
3     | `candidate_pairs`                                                      | 4
4     | `scored_pairs`, `final_matched_edges`, `review_queue_edges`            | 5
5     | Property graph + `resolved_customers`                                  | 6
6     | `stable_resolved_customers`, `previous_record_id_map` (if ε confirmed) | 10
7     | `household_clusters`, `golden_customer_profiles` (if approved)         | 7
—     | Daily: `incremental-matching.md` script                                | 9

Record the confirmed settings next to the SQL (threshold, preset, strict
anchors, review band, `max_block_size`, ε, survivorship rules) so a later run
can't silently drift from what was approved. A small config table or a header
comment both work — ask which the user prefers.

## 2. Orchestration — match the user's stack, don't prescribe

If the user wants it scheduled, ask what they already use and structure the
handover to fit:

User already uses                  | Recommended approach
---------------------------------- | --------------------
Dataform / SQLX                    | One Dataform action / SQLX definition per statement group, chaining dependencies with `ref()`
dbt                                | One dbt model per statement group (materialized as `table`, with a post-hook or macro for `CREATE OR REPLACE PROPERTY GRAPH`)
Airflow / Cloud Composer           | A DAG of `BigQueryInsertJobOperator` tasks in statement order
Nothing; wants the simplest option | A BigQuery scheduled query running the multi-statement script (with appropriate job/resource labels on `bq` CLI runs)

Whatever they pick, pass on these guardrails:

-   Full refresh and incremental runs must never overlap (both write
    `historical_resolved_base` / `previous_record_id_map`).
-   After each full refresh, rebuild `historical_resolved_base` from
    `stable_resolved_customers` (`incremental-matching.md` "Bootstrap").
-   Alert when review-queue size or largest cluster grows > 2× run over run.
-   Changing preset, weights or blocking passes ⇒ full refresh with ID
    stability, never an incremental run.

## 3. Serving the identity graph

Need                                                                                                                              | Serve from
--------------------------------------------------------------------------------------------------------------------------------- | ----------
Analytics, segmentation, batch joins, BI                                                                                          | **BigQuery Graph** (default) — the graph and tables already exist
Privacy-preserving partner overlap / MarTech activation                                                                           | **Analytics Hub Data Clean Room** — see `clean-room-activation.md`
Low-latency lookups or traversals from an application ("who is this email?", "what else connects to this phone?" in milliseconds) | **Spanner Graph** — pointer below

**Spanner Graph (pointer only).** Keep resolution in BigQuery; load the results
into Spanner for online serving. Spanner Graph uses the same ISO GQL, so the
graph schema and `MATCH` queries carry over largely as is. BigQuery can write to
Spanner with `EXPORT DATA … OPTIONS (format = 'CLOUD_SPANNER', …)` (reverse
ETL). Point the user to the Spanner Graph and BigQuery-to-Spanner export
documentation; this skill does not design the Spanner schema or the serving API.

## 4. Optional: use-case views over one base graph

Different consumers want different views of the same identity. Keep one base
graph and add views instead of re-running resolution.

Example: a phone or email linked to many unrelated records. Risk / fraud teams
want it surfaced (possible account farm); marketing wants it ignored as a join
key.

```sql
-- High-degree connectors, measured on the cleaned nodes (one per identifier role)
CREATE OR REPLACE VIEW `{p}.{d}.high_degree_identifiers` AS
SELECT 'id_phone' AS id_role, id_phone AS id_value,
       COUNT(*) AS records,
       COUNT(DISTINCT r.canonical_customer_id) AS customers
FROM `{p}.{d}.customer_nodes_cleaned` c
JOIN (SELECT canonical_customer_id, rid AS rec_id
      FROM `{p}.{d}.resolved_customers`, UNNEST(customer_records) AS rid) r USING (rec_id)
WHERE id_phone IS NOT NULL
GROUP BY id_value
HAVING customers > {degree_threshold};          -- e.g. 5; confirm with the user
-- UNION ALL the same block for each other identifier role
```

-   **Risk view**: join `high_degree_identifiers` to customers as a flag.
-   **Marketing view**: rerun Stage 5 with those identifiers excluded from
    blocking/scoring, or filter edges whose only evidence is a high-degree
    identifier.

Only build these if the user describes more than one consumer.
