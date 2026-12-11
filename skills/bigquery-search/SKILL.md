---
name: bigquery-search
license: Apache-2.0
metadata:
  version: v1
  publisher: google
description: >-
  Manages and queries BigQuery AI indexes (CREATE AI INDEX, DROP AI INDEX) for
  semantic search across one or more text columns. Use when finding BigQuery
  rows by meaning rather than exact words, checking AI index status, coverage,
  or metadata (INFORMATION_SCHEMA.AI_INDEXES, AI_INDEX_COLUMNS), or writing
  AI.SEARCH queries on AI-indexed tables. Don't use for AI.SEARCH on tables
  with an AI.EMBED generated column (use bigquery-ai-ml, which owns AI.SEARCH
  on AI.EMBED columns and VECTOR_SEARCH; this skill is only for CREATE AI
  INDEX); for SEARCH() keyword lookups (use bigquery-optimization); or for
  finding datasets and tables.
---

# BigQuery Search

This skill helps you manage BigQuery AI indexes and query AI-indexed tables. An
AI index lets you use the `AI.SEARCH` function to search one or more text
columns of a standard table by meaning without managing models, embedding
columns, or vector indexes. BigQuery builds the index in the background after
you create it and keeps it up to date as the table data changes.

## Workflow

1.  **Check the index before you search.** Query the dataset-qualified
    `INFORMATION_SCHEMA.AI_INDEXES` view for the table. Follow
    [Reading the results](references/ai_index_status.md#reading-the-results) to
    handle missing indexes (including routing to the `@skill:bigquery-ai-ml`
    skill if an `AI.EMBED` column or vector index already exists), disabled
    indexes (`disable_time`), `ERROR` state, partial coverage, and `NULL`
    coverage.
2.  **Propose `CREATE AI INDEX`; don't run it without approval.** Background
    indexing processes the table data and adds compute, embedding, and storage
    costs. Show the data definition language (DDL) statement and run it only if
    the user explicitly asks. After creation, recheck the
    `INFORMATION_SCHEMA.AI_INDEXES` view until `coverage_percentage` reaches 100
    before relying on search results. If the user needs a specific embedding
    model or custom vector index options, use an `AI.EMBED` generated column and
    a vector index instead with the `@skill:bigquery-ai-ml` skill. If the user
    hasn't chosen columns or the `AUTO COLUMNS` option, inspect the table schema
    to recommend columns to index for the user's task. For column options and
    limits, see the [AI index DDL and limits guide](references/ai_index.md).
3.  **Search with two-argument `AI.SEARCH`.** Pass the table (or a pre-filter
    subquery) first and the query string second, and then order by the
    `distance` column (smaller is closer):

    ```sql
    SELECT base.article_id, base.headline, distance
    FROM AI.SEARCH(
      TABLE `{project_id}.{dataset_id}.{table_name}`,
      'renewable energy storage breakthroughs',
      top_k => 15)
    ORDER BY distance;
    ```

    For arguments and pre-filter rules, see the
    [AI.SEARCH guide](references/ai_search.md).

## Rules

-   Use two-argument `AI.SEARCH` (table or pre-filter subquery, then query
    string) on an AI-indexed table so BigQuery searches across all indexed
    columns. Passing the `column_to_search` argument is mainly for tables with
    an `AI.EMBED` generated column (see the `@skill:bigquery-ai-ml` skill).
    Although BigQuery accepts a single AI-indexed column, omit the
    `column_to_search` argument on AI-indexed tables.
-   Put structured or numeric filters (such as dates, prices, or categories) in
    a pre-filter subquery's `WHERE` clause and select every indexed column
    (`SELECT *` is simplest). If selective filters return fewer rows than
    expected, increase the `top_k` argument. For allowed clauses, `SELECT`-list
    restrictions, and unsupported joins, aggregation, and views, see
    [Subquery rules](references/ai_search.md#subquery-rules).
-   Omit the `distance_type` argument so that `AI.SEARCH` uses the distance
    metric that matches the AI index.
-   Use the `distance` column only to rank rows within one result. Don't treat
    it as an absolute relevance score or compare it across queries or tables.
-   Show `CREATE AI INDEX` and `DROP AI INDEX` statements and run them only if
    the user explicitly asks. Warn that creating or rebuilding an AI index
    reindexes the table from scratch and adds compute, embedding, and storage
    costs. `ALTER AI INDEX` and `CREATE OR REPLACE AI INDEX` aren't supported,
    so to change the indexed columns, drop the index and create a new one.

## Clean up

Confirm with the user before running any delete statement. Deleting the table
also deletes its AI index. To delete an unused AI index without deleting the
table, run a `DROP AI INDEX` statement:

```sql
DROP AI INDEX IF EXISTS {index_name}
ON `{project_id}.{dataset_id}.{table_name}`;
```

Replace the following:

-   `{index_name}`: the unqualified name of the AI index.
-   `{project_id}`, `{dataset_id}`, and `{table_name}`: the project ID, dataset
    ID, and table name of the indexed table.

For details, see
[Delete an AI index](references/ai_index.md#delete-an-ai-index).

## References

-   **[AI index DDL and limits](references/ai_index.md)**: `CREATE AI INDEX` and
    `DROP AI INDEX` syntax, column selection, limits, and permissions.
-   **[AI.SEARCH on AI-indexed tables](references/ai_search.md)**: Two-argument
    `AI.SEARCH` rules, options, subquery pre-filtering, and examples.
-   **[AI index status and coverage](references/ai_index_status.md)**: Status
    and column queries, background job cost queries, and result interpretation.

## Related skills

-   `@skill:bigquery-ai-ml`: `AI.SEARCH` on `AI.EMBED` generated columns,
    `VECTOR_SEARCH` with precomputed embeddings, and other `AI.*` and `ML.*`
    functions.
-   `@skill:bigquery-optimization`: Keyword search indexes
    (`CREATE SEARCH INDEX`, `SEARCH()`) and query optimization.
