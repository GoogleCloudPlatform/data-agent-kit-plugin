# Execution Plan & Approval Gate (Stage 2)

🛑 **Nothing that creates objects or costs money runs before the user approves
this plan.** Metadata reads, sampling and dry runs are allowed before it.

## 1. Pre-checks (run before rendering the plan)

Build the `IN`-lists from **every object the chosen plan will create or
replace** so no existing user table, view, rollback snapshot, or routine is
silently overwritten:

```sql
-- 1. Tables & views: generate the IN-list from the objects the chosen plan will create.
--    Core (Stages 3-6): customer_nodes_cleaned, candidate_pairs, scored_pairs,
--      final_matched_edges, review_queue_edges, resolved_customers
--    Vector blocking (Stage 4): node_embeddings, vector_candidate_edges
--    Address validation (Stage 3): validated_addresses
--    Identifier nodes (Stage 6): record_identifiers, identifier_nodes
--    Optional modules (Stage 7): household_clusters, source_priority,
--      golden_customer_profiles, ground_truth_links, evaluation_metrics
--    Serving / monitoring (Stage 8): high_degree_identifiers
--    Incremental mode (Stage 9): historical_resolved_base, incr_new_cleaned,
--      incr_new_embeddings, incr_delta_nodes, incr_delta_candidates,
--      incr_delta_scored, incr_delta_edges, incr_new_nodes, incr_new_edges,
--      incr_new_components, incr_component_best, incr_component_ids,
--      incremental_resolved_customers, pending_cluster_merges
--    ID stability (Stage 10): stable_resolved_customers, id_lineage_{run_date},
--      previous_record_id_map, previous_record_id_map_backup,
--      previous_record_id_map_{run_date}, cluster_stability_metrics
SELECT table_name, table_type FROM `{p}.{d}.INFORMATION_SCHEMA.TABLES`
WHERE table_name IN (
  'customer_nodes_cleaned', 'candidate_pairs', 'scored_pairs',
  'final_matched_edges', 'review_queue_edges', 'resolved_customers'
  -- + every optional / operational table or view included in this plan
);

-- 2. UDFs: check routines that the chosen plan will CREATE OR REPLACE
SELECT routine_name FROM `{p}.{d}.INFORMATION_SCHEMA.ROUTINES`
WHERE routine_name IN (
  'fn_str_similarity', 'fn_person_name_similarity',
  'fn_token_jaccard', 'fn_date_similarity', 'validate_address_udf'
  -- filter to the UDFs needed by the confirmed role map / plan
);

-- 3. Property graphs (customer_identity_graph, incr_new_graph)
SELECT property_graph_name FROM `{p}.{d}.INFORMATION_SCHEMA.PROPERTY_GRAPHS`;
```

-   **Protect the rollback snapshot on re-runs**: if Stage 10 is in scope and
    `previous_record_id_map_backup` already exists, flag in the plan that
    re-running will overwrite the previous rollback snapshot, or snapshot to a
    run-dated table (`previous_record_id_map_{run_date}`) before overwriting
    `previous_record_id_map`.
-   Dry-run the cleaning query (`bq query --dry_run` or the MCP dry-run option)
    to quote bytes scanned.
-   Embedding call count = row count of `customer_nodes_cleaned` (or the daily
    delta in incremental mode).

## 2. Questions to settle in the plan

Decision              | Options                                                                                                       | Default
--------------------- | ------------------------------------------------------------------------------------------------------------- | -------
Matching preset       | Broad Discovery / Balanced C360 / Strict Compliance                                                           | Balanced (0.55)
Strict-mode anchor(s) | Which identifier(s) in *their* data are personal and stable? (none is fine; then multi-attribute strict rule) | Ask; never assume
Review band           | `[threshold - review_delta, threshold)` below the merge cutoff                                                | `review_delta = 0.10` (0.45 – 0.55 at 0.55)
Blocking              | Rules only / Rules + Vector (`AI.EMBED`)                                                                      | Rules + Vector if names are noisy or nicknames are common
Address validation    | Maps API / regex only / skip                                                                                  | regex only
Hop limit             | k for k-hop clustering                                                                                        | 2 (raise if long chains expected)
Optional modules      | Households / Golden Record / Evaluation                                                                       | Ask
Accuracy targets      | Primary metric (precision / recall / F1) + floor on the other; only if Evaluation is on                       | Preset default (`evaluation.md` §3)
Operational mode      | One-off / scheduled full refresh / daily incremental / ID stability (ε)                                       | One-off

## 3. Plan template

```markdown
> **Execution plan -- nothing has run yet.**
>
> **Source:** `{p}.{d}.{t}` -- {row_count} rows, {size}
> **Field roles (confirmed):** {role_summary}  e.g. 2 identifiers (email, phone), person name, address; no date role
> **Starting stage:** {stage} ({reason})
>
> **Objects to create in `{p}.{d}`:**
> | Object | Type | Status |
> |---|---|---|
> | customer_nodes_cleaned | table | new |
> | node_embeddings, vector_candidate_edges, candidate_pairs | tables | new |
> | scored_pairs, final_matched_edges, review_queue_edges | tables | ⚠️ final_matched_edges EXISTS -- will be REPLACED |
> | customer_identity_graph | property graph | new |
> | resolved_customers | table | new |
> | household_clusters, source_priority, golden_customer_profiles | tables | new |
> | fn_str_similarity, fn_person_name_similarity, fn_token_jaccard, fn_date_similarity (only those needed by the role map) | UDFs | new |
>
> **Paid calls:**
> - Bytes scanned (dry run): ~{bytes}
> - Vertex AI embeddings: ~{row_count} `AI.EMBED` calls (vector blocking ON)
> - Maps Address Validation: ~{distinct_addresses} calls (OFF)
>
> **Matching:** Balanced Customer 360 -- threshold 0.55; review band 0.45-0.55
> **Clustering:** BigQuery Graph, 2-hop
> **Optional modules:** Households ✅ (max size 8) · Golden Record ✅ · Evaluation ❌
>
> Reply **"proceed"** to run, or tell me what to change.
```

**The plan turn ends the turn.** After approval, run stages in order and report
counts after each one (rows cleaned, pairs, % reduction, edges kept, review
queue size, clusters). If any count is surprising (e.g. one cluster holding >1%
of all records), stop and show it before continuing.
