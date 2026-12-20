<!-- disableFinding(LINE_OVER_80) -->

# Knowledge Catalog Search Predicate Reference & Examples

Use this reference when constructing or debugging Knowledge Catalog
`search_entries` predicate filters under `discover-assets`.

## Predicate Reference

Strictly adhere to official Knowledge Catalog operator syntax when appending
predicates to `query`. **Exact-match predicates require `=`; substring and
hierarchy predicates require `:`** (never add `system`, `type`, or `column`
filters by default in Step 2 or in Context Set queries; see Step 1.5 in
`SKILL.md`).

*   **`parent_entrygroup_type`** — **Operator**: `=` | **Syntax**:
    `parent_entrygroup_type=context-set` | **Rule**: Matches Context Set child
    entries; append ONLY this predicate to Queries 1 & 2 in Step 2.
*   **`system`** — **Operator**: `=` | **Syntax**: `system=BIGQUERY`,
    `system=CLOUD_SQL`, `system=CLOUD_SPANNER`, `system=(BIGQUERY|BIGLAKE)` |
    **Rule**: Matches source system (`BIGQUERY`, `BIGLAKE`, `CLOUD_SQL`,
    `CLOUD_SPANNER`, `ALLOYDB`, `DATAPROC_METASTORE`, `STORAGE`,
    `CLOUD_BIGTABLE`, `CLOUD_PUBSUB`, `VERTEX_AI`; case-insensitive); use ONLY
    when user names a system.
*   **`type`** — **Operator**: `=` | **Syntax**: `type=TABLE`,
    `type=(TABLE|VIEW)`, `type=DATA_PRODUCT` | **Rule**: Matches asset type
    (`TABLE`, `VIEW`, `DATASET`, `DATA_PRODUCT`, `storage-bucket`,
    `storage-folder`); use `type=DATA_PRODUCT` when asked for a Data Product.
*   **`location`** — **Operator**: `=` | **Syntax**: `location=us-central1` |
    **Rule**: Exact match on resource location inside `query`.
*   **`labels`** — **Operator**: `=` | **Syntax**: `labels.env=prod` | **Rule**:
    Exact match on resource labels (`label.<key>=<value>` in CLI keyword mode).
*   **`aspect`** — **Operator**: `:` and `=` | **Syntax**:
    `aspect:governance.tier=RESTRICTED` | **Rule**: Exact match on aspect field
    (`aspect:<type>.<field>=<value>`).
*   **`has`** — **Operator**: `:` | **Syntax**:
    `has:dataplex-types.global.overview` | **Rule**: Checks existence of an
    attached aspect type (`has:<aspect_type>`).
*   **`parent`** — **Operator**: `:` | **Syntax**: `parent:thelook_ecommerce` |
    **Rule**: Scopes search to a BigQuery dataset (`parent=` is invalid).
*   **`projectid`** — **Operator**: `:` | **Syntax**: `projectid:finance-prod`,
    `projectid:(p1|p2)` | **Rule**: Filters to GCP project IDs inside `query`
    (also pass `"project_id"` in tool args).
*   **`column`** — **Operator**: `:` | **Syntax**: `column:customer_id`,
    `column:(id1|id2)` | **Rule**: Substring match on column names; use ONLY
    when user asks for a column name or in Step 3B join-key fallback.
*   **`name`** — **Operator**: `:` | **Syntax**: `name:orders_daily` | **Rule**:
    Substring match on entry resource name.
*   **`description`** — **Operator**: `:` | **Syntax**: `description:orders` |
    **Rule**: Substring/free-text match in description (never use `=`).
*   **`displayname`** — **Operator**: `:`, `=` | **Syntax**:
    `displayname:orders`, `displayname="Daily Orders"` | **Rule**: Matches
    display name (`:` for substring, `="value"` for exact).
*   **Negation (`-`)** — **Operator**: `-` | **Syntax**: `-type=MODEL`,
    `-name:test` | **Rule**: Excludes matching entries from results.

## Worked Search Examples

*   **Query**: *Customer orders and revenue*
    *   **Mapped Context Set Search**: `search_entries {"project_id":
        "<project_id>", "query": "customer orders revenue transactions
        parent_entrygroup_type=context-set"}`
    *   **Mapped Broad Search**: `search_entries {"project_id": "<project_id>",
        "query": "customer orders revenue transactions"}`
*   **End-to-End Context Set Discovery & Prioritized Lookup (Step 2 -> Step
    3)**:

    *   **Query**: *Search for sales data in project finance-prod*
    *   **Turn 1 (Step 2 — 4 Parallel Searches: 2 Context Set Variations without
        other filters + 2 Broad Variations)**:
        *   **Mapped Search 1 (Context Set)**: `search_entries {"project_id":
            "finance-prod", "query": "sales revenue transactions
            parent_entrygroup_type=context-set"}`
        *   **Mapped Search 2 (Context Set)**: `search_entries {"project_id":
            "finance-prod", "query": "sales_amount order_total gross_sales
            parent_entrygroup_type=context-set"}`
        *   **Mapped Search 3 (Broad)**: `search_entries {"project_id":
            "finance-prod", "query": "sales revenue transactions
            projectid:finance-prod"}`
        *   **Mapped Search 4 (Broad)**: `search_entries {"project_id":
            "finance-prod", "query": "sales_amount order_total gross_sales
            projectid:finance-prod"}`
    *   **Turn 2 (Step 3A — Prioritize Context Set Entry in `lookup_context`
        using its own `"location"`, before looking up candidate tables in Step
        3B)**:

        ```json
        lookup_context {
          "project_id": "finance-prod",
          "location": "<context_location>",
          "resources": ["projects/finance-prod/locations/<context_location>/entryGroups/sales-commerce-context-set/entries/<context_entry>"]
        }
        ```
*   **Query**: *Find customer analytics data in region europe-west1*

    *   **Mapped Search**: `search_entries {"project_id": "<project_id>",
        "query": "customer analytics metrics location=europe-west1"}`
