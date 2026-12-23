# BigQuery Complex Types & Unit Normalization Reference

Use these rules during Step 2 whenever cleaning BigQuery `JSON`, `ARRAY`, or
`STRUCT` / `RECORD` columns, multi-format temporal strings, or measurable unit
fields.

## Unit Normalization & Multi-Format Parsing

-   **Unit Normalization**: Standardize measurable units (for example, `'C'` to
    `'F'`) to the most common unit when conversion is deterministic. If units
    are incompatible or too varied (for example, `mg` vs. `liter`), leave values
    unchanged.
-   **Multi-Format Temporal Parsing**: Use `COALESCE` with `SAFE.PARSE_*`
    functions (`SAFE.PARSE_DATE`, `SAFE.PARSE_DATETIME`, `SAFE.PARSE_TIMESTAMP`,
    `SAFE.PARSE_TIME`) when a column contains multiple date/time formats. Fetch
    diverse samples when source strings show high variance.
-   **Malformed Scalars**: As the initial parsing step, convert unparseable
    scalar strings (such as malformed dates or empty strings in string columns
    being cast to integers) to `NULL` via `SAFE_CAST` or `SAFE.PARSE_*`. Follow
    Step 2's 4-tier repair ladder for any resulting `NULL`s in required Class B
    columns unless an explicit task rule requires keeping `NULL` or dropping the
    row.

## JSON Data Handling

-   **Parsing**: Use `SAFE.PARSE_JSON` to cast JSON strings to the native `JSON`
    type. **PROHIBITED**: deprecated `JSON_EXTRACT` and `JSON_EXTRACT_SCALAR`.
-   **Extraction**: Flatten or extract fields **only** if a destination schema
    requires it.
-   **Accessors**: Use `JSON_VALUE`, `JSON_QUERY`, `JSON_QUERY_ARRAY`, and
    `JSON_VALUE_ARRAY` **without** the `SAFE.` prefix (they are safe by
    default).
-   **Schema Mapping**: When a destination schema is provided, extract JSON
    fields to match target column names and types.
-   **Invalid JSON Handling**: If `SAFE.PARSE_JSON` returns `NULL` for a
    non-null input string, keep the original string where the target type allows
    it; if the target column is native `JSON`, leave it `NULL` (optionally
    preserving the raw string in a companion or quarantine column). Note invalid
    JSON counts in the Automatic Cleaning Summary without echoing raw PII or
    payloads.

## ARRAY Data Handling

-   **Unnesting**: Unnest array fields **only** if a destination schema
    explicitly requires row expansion.
-   **Type Casting**: Cast elements to the most appropriate common type using
    `SAFE_CAST`.
-   **NULL Element Filtering (CRITICAL)**: BigQuery `ARRAY` values cannot
    contain `NULL` elements. Always remove `NULL` elements after `SAFE_CAST`
    using standard `ARRAY(SELECT SAFE_CAST(x AS <TYPE>) FROM
    UNNEST(array_column) AS x WHERE SAFE_CAST(x AS <TYPE>) IS NOT NULL)`.
-   **String Normalization**: Trim leading/trailing whitespace only. **PRESERVE
    CASE**; do **not** apply `LOWER()` or `UPPER()` unless normalizing confirmed
    ID/casing variants or explicitly required.
-   **Deduplication**: Use `ARRAY(SELECT DISTINCT x FROM UNNEST(array_column) AS
    x WHERE x IS NOT NULL)` for case-sensitive deduplication.
-   **Element-Wise Transformations & Restructuring**: Use standard
    `ARRAY(SELECT ... FROM UNNEST(array_column) AS x WHERE ... IS NOT NULL)` for
    element-wise transforms (such as `SAFE.PARSE_DATE`), filtering out `NULL`s
    so nullable transforms do not fail at runtime. Use `UNNEST` to expand to
    rows or `ARRAY_AGG(x IGNORE NULLS)` to group rows into an array when
    required by the destination schema (wrap with
    `IFNULL(ARRAY_AGG(x IGNORE NULLS), [])` when intermediate queries such as
    `ARRAY_LENGTH(...)` expect an empty array `[]` instead of `NULL` for
    all-null groups).

## STRUCT / RECORD Data Handling

-   **Extraction**: Extract struct fields to top-level columns **only** if the
    destination schema requires it.
-   **NULL Struct Preservation**: Preserve `NULL` parent structs using
    `IF(s IS NULL, NULL, STRUCT(...))` instead of converting a `NULL` struct
    into a non-null struct whose fields are `NULL`.
-   **Type Casting**: Cast each field with `SAFE_CAST` based on the destination
    schema or Step 1 profile.
-   **String Normalization**: Trim leading/trailing whitespace only. **PRESERVE
    CASE**; do **not** apply `LOWER()` or `UPPER()` unless normalizing confirmed
    ID/casing variants or explicitly required.
-   **Field Mapping & Schema Alignment**: Map directly when structures align;
    use dot notation (`struct_col.field`) to extract fields or `STRUCT(...)` to
    group columns. Populate missing target fields with `NULL` and drop fields
    not present in the destination schema.
