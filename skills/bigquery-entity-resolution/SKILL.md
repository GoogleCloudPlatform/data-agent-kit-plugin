---
name: bigquery-entity-resolution
license: Apache-2.0
description: 'Guides users end-to-end through in-database Entity Resolution (ER) in
  BigQuery: deduplicating customer records, building an identity graph / Customer
  360, grouping households, and producing Golden Records with stable Canonical
  Customer IDs. Covers safe profiling and standardization, multi-pass blocking with
  AI.EMBED + VECTOR_SEARCH, transparent 0-1 match scoring, BigQuery Graph k-hop
  clustering, survivorship rules, accuracy evaluation, daily
  incremental matching, (1-epsilon) cluster ID stability, and pointers for
  scheduling and low-latency serving. Use when the user wants to deduplicate or link records, resolve
  identities across tables, build unified customer profiles or households, or
  schedule an ER pipeline. Don''t use for generic graph authoring or querying unrelated
  to identity resolution, or for non-BigQuery engines.'
metadata:
  version: v2
  publisher: google
---

# BigQuery Entity Resolution

Your job is to turn fragmented records (`"William Smith, 123 Main St"` and
`"Bill Smith, 123 Main Street Apt 4"`) into one trusted **Golden Record** with a
stable **Canonical Customer ID**, entirely inside BigQuery. The recipe follows
the
[Customer Identity Resolution with BigQuery Graph codelab](https://codelabs.developers.google.com/codelabs/identity-resolution-bigquery-graph).

**Build with BigQuery primitives.** Every step — cleaning, blocking, fuzzy
matching, semantic matching, clustering — runs natively in BigQuery SQL. Reach
for the built-ins below before writing custom logic, and don't move data out to
do ER elsewhere.

The core is **four stages (3–6) — Clean → Block → Score → Graph Cluster** —
wrapped by an entry router, an approval gate, optional downstream modules, and
operational modes for daily updates and ID stability.

**Work with whatever data the user supplies.** No column is required except a
record key. Stage 1 maps the user's columns to **field roles** (identifiers,
person / org names, dates, address, geo, categorical, free text, source
metadata); every later stage builds its SQL from that map and simply omits logic
for roles that aren't there. Never ask the user to add an SSN, date of birth or
any other specific field. Templates in `references/` use canonical column names
(`id_email`, `name_last`, `dt_birth`, `addr_line`, …) purely as examples.

**Every wrong answer in ER runs without error.** An `OR` join runs (slowly and
expensively), a loose threshold silently merges two different patients, and an
unstable ID silently breaks downstream dashboards. Measure, report, and ask.

## BigQuery primitives — use these first

Task                                                      | Primitive
--------------------------------------------------------- | ---------
Standardize text                                          | `NORMALIZE`, `LOWER` / `TRIM`, `REGEXP_REPLACE`, `REGEXP_EXTRACT`, `SPLIT`
Parse dates / numbers                                     | `SAFE.PARSE_DATE`, `SAFE_CAST`, `COALESCE` over formats
Profile values and find over-shared identifiers           | `APPROX_COUNT_DISTINCT`, `APPROX_TOP_COUNT`, `COUNT(*) OVER (PARTITION BY …)`, `TABLESAMPLE`
Phonetic blocking keys                                    | `SOUNDEX`
Fuzzy string similarity                                   | `EDIT_DISTANCE` (normalize by length)
Semantic matching (nicknames, variants, transliterations) | `AI.EMBED` → `CREATE VECTOR INDEX` → `VECTOR_SEARCH`
Location                                                  | `ST_GEOGPOINT`, `ST_DISTANCE`, `S2_CELLIDFROMPOINT`
Clustering into entities                                  | BigQuery Graph: `CREATE PROPERTY GRAPH` + `GRAPH_TABLE` k-hop GQL (supported on on-demand pricing and Enterprise / Enterprise Plus reservations; not Standard edition)
Incremental updates                                       | `MERGE`, `GENERATE_UUID`
Fingerprints / stable keys                                | `FARM_FINGERPRINT`, `SHA256`, `TO_HEX`

A SQL UDF is fine when it only **bundles built-ins** for reuse (e.g. a
length-normalized `EDIT_DISTANCE`). Avoid JavaScript UDFs, remote functions
(except the optional Maps validation) and exporting data to Python for matching.

## Stage 0 — Route: meet the user where their data is

Ask (or detect) what the user starts with, then **jump to that stage**. Do not
force raw-data stages on users who already have cleaned or scored data.

User's starting point                        | Detection hint                                   | Start at
-------------------------------------------- | ------------------------------------------------ | --------
Raw, messy source table(s)                   | Mixed case, untrimmed text, inconsistent formats | Stage 1
Cleaned / standardized table                 | Normalized columns, phonetic codes present       | Stage 1 (role map only), then Stage 4
Pre-scored match pairs `(id_a, id_b, score)` | Pair table exists                                | Stage 6
Resolved base + new daily records            | `historical_resolved_base` exists                | Stage 9
Periodic full refresh with existing IDs      | Previous resolved run exists                     | Stage 6, then 10
"Is my pipeline accurate?"                   | `ground_truth_links` exists                      | Stage 7c (evaluation)

## The stages

-   **Stage 1 — Discover, profile & map field roles (read-only)**
    -   Metadata first (schema, row count, size); profile a **sample** only.
        Build the **field role map** from names *and* values; check there is
        enough signal (≥ 2 comparable roles); measure how many records share
        each identifier value and flag shared or placeholder values (family
        emails, call-centre phones, ZIP-only addresses).
    -   **User sees**: proposed role map + data-quality notes, to confirm.
    -   **Open when you arrive**: `references/data-discovery-and-cleaning.md`
        §1–2.
-   **Stage 2 — Plan & approval gate** 🛑
    -   Present the execution plan: tables to create (flag any that already
        exist), paid calls (Vertex AI embeddings, bytes from dry run), matching
        preset, hop limit, optional modules (households, golden record,
        evaluation).
    -   **User sees**: one plan to approve. **End the turn** and wait.
    -   **Open when you arrive**: `references/execution-plan.md`.
-   **Stage 3 — Clean & standardize**
    -   Normalize each present role into canonical columns (identifiers, names +
        phonetic codes + suffixes, dates, addresses, org names, …); null out
        placeholder values found at Stage 1; optional Google Maps Address
        Validation if an address role exists.
    -   **Open when you arrive**: `references/data-discovery-and-cleaning.md`
        §3–4.
-   **Stage 4 — Block (narrow candidate pairs)**
    -   One equi-join pass per suitable role combination from the role map,
        combined with `UNION DISTINCT` (never `OR`); hot-key guard; optional
        `AI.EMBED` + `VECTOR_SEARCH` pass for nicknames and variants.
    -   **User sees**: candidate pair count and **% pair reduction**
        (target >99%).
    -   **Open when you arrive**: `references/blocking.md`.
-   **Stage 5 — Score**
    -   Transparent 0.0–1.0 score from one comparator per present role (weights
        renormalize over what exists); industry preset threshold; strict-mode
        anchor gate; conflict checks that send pairs to review (stable field
        such as birth date fully disagrees; Jr. vs Sr.); review queue. Each edge
        keeps its evidence (which pass, which fields).
    -   **User sees**: score distribution, edges kept, review-queue size, and
        example pairs with per-field evidence.
    -   **Open when you arrive**: `references/scoring.md`.
-   **Stage 6 — Graph cluster into Canonical Customers**
    -   `CREATE PROPERTY GRAPH` + undirected k-hop `GRAPH_TABLE` traversal
        (default 2 hops, user can raise it). Graph algorithms (WCC, label
        propagation) aren't available yet; don't emulate them. Optionally add
        identifier nodes so users can ask *which identifier linked these
        records*.
    -   **User sees**: cluster count, size distribution, largest clusters.
    -   **Open when you arrive**: `references/graph-clustering.md`.
-   **Stage 7 — Optional downstream modules** (only those approved at Stage 2)
    -   **7a — Households** (needs an address role; Adamic-Adar, size cap):
        `references/households.md`.
    -   **7b — Golden Record** (survivorship rules, ask the user):
        `references/golden-record.md`.
    -   **7c — Evaluation** (Precision / Recall / F1):
        `references/evaluation.md`.
-   **Stage 8 — Operationalize & serve** (optional; only if the user asks)
    -   Hand over the approved SQL in order with its confirmed settings;
        delegate scheduling to the tool the user already uses (Dataform, dbt,
        Composer, scheduled query). Serve from BigQuery Graph; point to
        **Spanner Graph** only when the user needs low-latency lookups or
        traversals.
    -   **Open when you arrive**: `references/operationalize-and-serve.md`,
        `references/clean-room-activation.md` (if activating in a Data Clean
        Room), and `examples/sample_resolution_pipeline.sql`.
-   **Stage 9 — Daily incremental mode**
    -   Match only new records against the resolved base with the same passes
        and comparators; attach or mint UUIDs.
    -   **Open when you arrive**: `references/incremental-matching.md`.
-   **Stage 10 — (1 − ε) cluster ID stability on full refresh**
    -   New cluster C keeps old ID of D when ≥ (1 − ε) of C's nodes came from D.
        **ε is confirmed by the user** (suggest 0.30, i.e. 70%).
    -   **Open when you arrive**: `references/id-stability.md`.

## Matching presets (confirm at Stage 2)

Preset                | Industry             | Threshold                  | Extra rule
--------------------- | -------------------- | -------------------------- | ----------
Broad Discovery       | Marketing & Ads      | 0.40 – 0.50 (default 0.45) | —
Balanced Customer 360 | Retail & CRM         | **0.55** (default)         | —
Strict Compliance     | Healthcare & Finance | 0.85 – 0.95 (default 0.90) | Exact match on a user-confirmed **anchor identifier** (whatever personal, stable ID exists); if none exists, strict multi-attribute agreement instead

Borderline pairs in `[threshold - review_delta, threshold)` (default
`review_delta = 0.10`, i.e. 0.45 – 0.55 at Balanced 0.55 or 0.80 – 0.90 at
Strict Compliance 0.90, where `review_delta` can also be widened to review down
to 0.45) go to a human **review queue**, never auto-merged.

## Success targets

-   **Accuracy targets are confirmed with the user at Stage 2**, with a
    suggested default per matching preset (`references/evaluation.md` §3).
    Report against them only when ground truth exists.
-   **Cluster stability on recurring runs**: ~90%–95%+ cluster preservation
    rate, ~2%–5% churn / new cluster rate, ~95%+ record continuity
    (`references/evaluation.md` §4, `references/id-stability.md` §4).
-   >99% pair reduction vs all-pairs; zero runaway cross joins.

## Non-negotiable rules

-   **Never require a specific field.** Work from the role map. If the data is
    too thin to match reliably (fewer than 2 comparable roles), say so and
    propose options; don't invent columns or ask for data the user doesn't have.
-   **Never use `OR` in a self-join condition** for blocking, because `OR`
    prevents an equi-join and compares every row against every other row. Split
    into separate passes and combine with `UNION DISTINCT`.
-   **Metadata before data.** Never `SELECT *` or `COUNT(*)` a large table to
    profile it; use table metadata and `TABLESAMPLE` / `LIMIT`. Dry-run any
    query whose scan size is unknown and quote large estimates before running.
-   **No DDL, Vertex AI call, or graph creation before Stage 2 approval.** The
    plan turn ends the turn. On decline, return to the plan; never re-word
    around a "no".
-   **Never silently overwrite.** Check whether target tables, views, UDFs, or
    graphs exist (`INFORMATION_SCHEMA.TABLES`, `INFORMATION_SCHEMA.ROUTINES`,
    `INFORMATION_SCHEMA.PROPERTY_GRAPHS`); if they do, the plan must state that
    they will be **replaced** (and warn before overwriting a rollback snapshot
    such as `previous_record_id_map_backup`).
-   **Never rely on embeddings alone** for numbers (house numbers, IDs, dates).
    Vector candidates are always re-scored by the deterministic scorer.
-   **Never auto-merge across a stable-anchor conflict.** In Strict Compliance
    mode, two records with different non-null **stable** anchor identifiers are
    not merged, regardless of other similarity (volatile anchors such as email
    or phone require agreement when used as anchors, but disagreement is ignored
    because people change them). Shared identifiers (family emails, generic
    phones) are never anchors.
-   **Never report a number you did not measure.** Precision/recall come from
    `evaluation_metrics` against ground truth, not from intuition.
-   **Zero data egress.** All intermediate tables stay in the user's dataset or
    session temp tables. The only external call is the optional, user-approved
    Maps Address Validation remote function.
-   **Protect PII in outputs.** Do not echo raw identifiers in chat; show counts
    or masked values (`****1234`, `j***@example.com`).
-   **Out of scope:** dropping tables, deleting rows, altering source schemas.
    Say plainly that this skill does not do it.

## Related skills

-   `@skill:bigquery-graph-author`: Best practices, `PROPERTIES (...)` scoping,
    and DDL reference for `CREATE PROPERTY GRAPH`.
-   `@skill:bigquery-graph-query`: GQL pattern matching, `GRAPH_TABLE` queries,
    and hybrid vector-graph search over an existing property graph.
