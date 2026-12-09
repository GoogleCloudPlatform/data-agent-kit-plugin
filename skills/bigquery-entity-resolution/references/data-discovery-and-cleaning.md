# Data Discovery, Field Roles & Cleaning (Stages 1 and 3)

**The skill works with whatever columns the user has.** Nothing is assumed to
exist: no SSN, no DOB, no address. Stage 1 builds a **field role map** from the
actual schema; every later stage generates its SQL from that map and drops any
logic whose roles are absent.

## 1. Metadata first — never scan blindly

Get schema, row count and size from metadata. Prefer the BigQuery MCP tool
`get_table_info` (schema + `numRows` + `numBytes`). SQL fallback:

```sql
SELECT column_name, data_type
FROM `{p}.{d}.INFORMATION_SCHEMA.COLUMNS`
WHERE table_name = '{t}'
ORDER BY ordinal_position;

SELECT row_count, size_bytes
FROM `{p}.{d}.__TABLES__`
WHERE table_id = '{t}';
```

Profile on a **sample**, never the full table:

```sql
SELECT * FROM `{p}.{d}.{t}` TABLESAMPLE SYSTEM (1 PERCENT) LIMIT 200;
```

For each column record: null rate, approximate distinctness, observed formats,
and junk sentinel values (`'000000000'`, `'N/A'`, `'unknown'`,
`'test@test.com'`, `'1900-01-01'`). Infer roles from **values as well as names**
— a column called `ref_no` holding emails is an email.

> If `row_count` > ~50M, quote the cleaning cost (dry run) at Stage 2 and offer
> to run on a partition or sample first.

## 2. Build the field role map

Assign each column to at most one role. Any role may be missing; several columns
may share a role (e.g. two identifiers).

Role                        | Canonical cleaned column(s)                                                           | Examples in the wild                                                      | Used for
--------------------------- | ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- | --------
`record_key` (**required**) | `rec_id`                                                                              | `id`, `customer_id`, `row_id`                                             | Node key
`identifier` (0..n)         | `id_<name>` e.g. `id_email`, `id_phone`, `id_ssn`, `id_member`, `id_tax`, `id_device` | email, phone, SSN/NI/SIN, patient/member/loyalty no., VAT/DUNS, device ID | Exact blocking passes; strong evidence; strict-mode anchors
`person_name`               | `name_first`, `name_last` **or** `name_full`                                          | first/given, last/family/surname, full name                               | Fuzzy + phonetic comparison; embeddings
`org_name`                  | `org_name`                                                                            | company, account, merchant name                                           | Token / fuzzy comparison; embeddings
`date`                      | `dt_<name>` e.g. `dt_birth`                                                           | DOB, incorporation date                                                   | Exact / near-date comparison; blocking combo
`address`                   | `addr_line`, `addr_city`, `addr_region`, `addr_postcode`, `addr_country`              | street, city, state/county, ZIP/postcode                                  | Token comparison; households; geo blocking
`geo_point`                 | `geo` (GEOGRAPHY)                                                                     | lat/lng                                                                   | Distance comparison; geo blocking
`categorical`               | `cat_<name>`                                                                          | gender, title, nationality                                                | Weak agreement / disagreement signal
`free_text`                 | `txt_<name>`                                                                          | notes, job title, description                                             | Embeddings only
`source_meta`               | `src_system`, `src_updated_at`                                                        | source system, last-modified timestamp                                    | Golden Record survivorship; not scored
`payload`                   | (passed through)                                                                      | status, balances, flags                                                   | Kept; ignored for matching

Canonical column names let every downstream template be written once, regardless
of what the source called things.

### Is there enough signal?

Before going further, check the map can support matching:

-   **Need** `record_key` **plus at least two independent comparable roles**
    (e.g. name + email, org name + address, name + date).
-   If only one comparable role exists (e.g. names only), say plainly that
    matching will be weak and false merges likely; propose vector-only
    candidates with a high threshold and mandatory review queue, or ask whether
    other tables could contribute attributes.
-   Flag identifiers that look **shared rather than personal** (same email /
    phone on records with clearly different names or dates — family accounts,
    `info@company.com`, call-centre numbers). Measure on the sample:

```sql
SELECT id_email, COUNT(DISTINCT LOWER(name_first)) AS distinct_first_names, COUNT(*) AS n
FROM sample_cleaned
WHERE id_email IS NOT NULL
GROUP BY id_email HAVING distinct_first_names > 1
ORDER BY n DESC LIMIT 20;
```

Shared identifiers must **not** be strict-mode anchors and get lower weight in
scoring.

### How widely is each value shared? (degree profile)

Before any blocking, measure how many records share each value of every
identifier and address key. This tells you where false merges and compute
blow-ups will come from. Healthy identifiers link very small groups (2–5);
addresses have a heavier tail (families, apartment buildings); the worst
"super-blocks" usually come from **placeholders** (ZIP-only addresses,
`0000000000`, `noemail@…`, a store's own phone number).

```sql
-- One block per identifier / address key in the role map
SELECT 'id_phone' AS key_role,
       APPROX_QUANTILES(n, 100)[OFFSET(50)] AS p50_group,
       APPROX_QUANTILES(n, 100)[OFFSET(99)] AS p99_group,
       MAX(n) AS max_group,
       APPROX_TOP_COUNT(id_phone, 10) AS top_values      -- mask before showing
FROM (SELECT id_phone, COUNT(*) AS n
      FROM sample_cleaned WHERE id_phone IS NOT NULL GROUP BY id_phone);
```

Values with abnormally large groups go on a **placeholder list** the user
confirms. Stage 3 nulls them out (they are not evidence), and the address role
is used for blocking only when it is well-formed (street line present, not just
a postcode).

### Present the map to the user

```markdown
> I inspected `{p}.{d}.{t}` ({row_count} rows, {size}). Proposed field roles:
> | Column | Role | Null % | Notes |
> |---|---|---|---|
> | cust_ref | record_key | 0% | unique |
> | email_addr | identifier → id_email | 12% | 3% look shared (household emails) |
> | mobile | identifier → id_phone | 30% | mixed formats (+44, 07…) |
> | fname / lname | person_name | 1% | |
> | birth_dt | date → dt_birth | 18% | 2 formats |
> | addr1, town, pcode | address | 5% | |
> | sys / modified | source_meta | 0% | 3 sources |
> No SSN or national ID found -- strict mode would anchor on id_email/id_phone (see caveat).
> Correct anything I got wrong?
```

## 3. Standardize (Stage 3)

Output: `customer_nodes_cleaned`, one row per source record, canonical column
names. **Emit a line only for roles in the map.** Date formats come from what
the sample showed — never guess.

### Normalizer catalogue (pick per role)

Role                                       | Normalization
------------------------------------------ | -------------
any role                                   | values on the confirmed **placeholder list** (degree profile, §2) → `NULL`
`identifier` (numeric national/member IDs) | `REGEXP_REPLACE(col, r'[^0-9A-Za-z]', '')`, upper-case; junk sentinels → `NULL`
`identifier` (email)                       | `LOWER(TRIM(col))`; optional: strip `+tag`, remove dots for gmail; obvious fakes → `NULL`
`identifier` (phone)                       | digits only; strip country prefix to a consistent form (e.g. last 10 digits); too short → `NULL`
`person_name`                              | lower, trim, strip non-letters except space/hyphen/apostrophe (`[^\p{L}\p{M} \-']`, optionally paired with `NORMALIZE(..., NFD)` to fold accents), collapse spaces; **extract generational suffix** (`jr`, `sr`, `ii`, `iii`, `iv`) into `name_suffix` and remove it from the name; add `NULLIF(SOUNDEX(...), '')` over the cleaned, suffix-stripped name; split `name_full` into first/last only if the format is consistent
`org_name`                                 | lower, strip punctuation and legal suffixes (`ltd`, `inc`, `llc`, `gmbh`, `plc`)
`date`                                     | `COALESCE(SAFE.PARSE_DATE(fmt1, col), SAFE.PARSE_DATE(fmt2, col), …)`; placeholder dates → `NULL`
`address`                                  | lower, collapse whitespace, abbreviate (`street→st`, `avenue→ave`, `apartment→apt`); postcode upper, no spaces
`geo_point`                                | `ST_GEOGPOINT(lng, lat)`
`categorical`                              | lower, map synonyms (`m/male/1`)

### Template (illustrative — include only lines for present roles)

```sql
CREATE OR REPLACE TABLE `{p}.{d}.customer_nodes_cleaned` AS
SELECT
  CAST({record_key_col} AS STRING) AS rec_id,

  -- identifier roles (one line per identifier found)
  NULLIF(LOWER(TRIM({email_col})), '')                                   AS id_email,
  NULLIF(RIGHT(REGEXP_REPLACE({phone_col}, r'[^0-9]', ''), 10), '')      AS id_phone,
  IF(REGEXP_CONTAINS(REGEXP_REPLACE({natid_col}, r'[^0-9A-Za-z]', ''), r'^(0+|9+)?$'),
     NULL, UPPER(REGEXP_REPLACE({natid_col}, r'[^0-9A-Za-z]', '')))      AS id_natid,

  -- person_name role (optionally wrap input in NORMALIZE(..., NFD) to fold accents)
  NULLIF(LOWER(TRIM(REGEXP_REPLACE({first_col}, r"[^\p{L}\p{M} \-']", ''))), '') AS name_first,
  NULLIF(
    TRIM(
      REGEXP_REPLACE(  -- suffix removed
        LOWER(TRIM(REGEXP_REPLACE({last_col}, r"[^\p{L}\p{M} \-']", ''))),
        r'\s+(jr|sr|ii|iii|iv)$',
        '')),
    '') AS name_last,
  NULLIF(
    SOUNDEX(LOWER(TRIM(REGEXP_REPLACE({first_col}, r"[^\p{L}\p{M} \-']", '')))),
    '') AS name_first_sdx,
  NULLIF(
    SOUNDEX(
      TRIM(
        REGEXP_REPLACE(
          LOWER(TRIM(REGEXP_REPLACE({last_col}, r"[^\p{L}\p{M} \-']", ''))),
          r'\s+(jr|sr|ii|iii|iv)$',
          ''))),
    '') AS name_last_sdx,
  REGEXP_EXTRACT(LOWER({last_col}), r'\b(jr|sr|ii|iii|iv)\.?$') AS name_suffix,

  -- date role
  COALESCE(SAFE.PARSE_DATE('{fmt1}', TRIM({date_col})),
           SAFE.PARSE_DATE('{fmt2}', TRIM({date_col}))) AS dt_birth,

  -- address role
  NULLIF(LOWER(TRIM(REGEXP_REPLACE({street_col}, r'\s+', ' '))), '') AS addr_line,
  NULLIF(UPPER(REPLACE({zip_col}, ' ', '')), '')                AS addr_postcode,

  -- source_meta role
  {source_col}  AS src_system,
  {updated_col} AS src_updated_at,

  -- text profile for embeddings: concatenate whatever descriptive roles exist
  ARRAY_TO_STRING(ARRAY(SELECT x FROM UNNEST([
      CONCAT('name: ', {first_col}, ' ', {last_col}),
      CONCAT('dob: ', CAST({date_col} AS STRING)),
      CONCAT('address: ', {street_col}, ' ', {zip_col})
    ]) AS x WHERE x IS NOT NULL), '; ') AS profile_text
FROM `{p}.{d}.{source_table}`;
```

**Multiple source tables:** map each table's columns to the same roles, then
`UNION ALL` them into the canonical shape with a literal `src_system` per
branch, and prefix `rec_id` with the source to keep keys unique. A role present
in only some tables is `NULL` in the others.

## 4. Optional: Google Maps Address Validation

Only if the map has an `address` role and the user wants verified addresses
(e.g. for households). It is the **only external call** in the skill — approve
at Stage 2; it is billed per request.

```sql
CREATE OR REPLACE FUNCTION `{p}.{d}.validate_address_udf`(
  address_line STRING, locality STRING, region STRING, postal_code STRING, country STRING
) RETURNS JSON
REMOTE WITH CONNECTION `{p}.{region}.{connection_id}`
OPTIONS (
  endpoint = 'https://{region}-{p}.cloudfunctions.net/validate_address_udf',
  max_batching_rows = 100
);

-- Validate DISTINCT addresses only (far cheaper than per record)
CREATE OR REPLACE TABLE `{p}.{d}.validated_addresses` AS
SELECT addr_line, addr_city, addr_region, addr_postcode,
       `{p}.{d}.validate_address_udf`(addr_line, addr_city, addr_region, addr_postcode, '{country}') AS validation
FROM (SELECT DISTINCT addr_line, addr_city, addr_region, addr_postcode
      FROM `{p}.{d}.customer_nodes_cleaned`
      WHERE addr_line IS NOT NULL);
```

Join back and replace `addr_line` with the validated `formattedAddress`; keep
the verdict as a quality flag (also useful for `VALIDATED_FIRST` survivorship).
Pass `NULL` for address parts the map doesn't have.
