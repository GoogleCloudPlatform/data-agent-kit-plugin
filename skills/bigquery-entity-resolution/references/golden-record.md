# Golden Record — Survivorship & Merge Rules (Stage 7b, optional)

A cluster tells you *which* records are the same customer. The Golden Record
decides *which values* represent that customer: one row per customer, best value
per attribute, with provenance. **Attributes come from the user's role map** —
build one output column per role/column they want, nothing assumed.

## 1. Ask the user (do not guess survivorship policy)

Survivorship is a business decision. Before writing SQL, collect:

1.  **Which attributes** belong in the golden record (default: every mapped role
    except `payload`; let the user add payload columns such as status).
2.  **Source trust ranking** — if a `src_system` role exists, list its distinct
    values and ask the user to order them. If not, skip this rule.
3.  **Recency column** — if a `src_updated_at` role exists, confirm it means
    "most recently updated". If not, recency rules are unavailable.
4.  **Per-attribute rule** — propose defaults from §2; let the user override.
5.  **Multi-valued attributes** — keep *all* values (e.g. every email / phone)
    as arrays, or one primary?
6.  **Sensitive identifiers** — for each identifier role: raw, masked, keyed
    protection (`DETERMINISTIC_ENCRYPT` with a KMS keyset, or a secret-salted
    hash `SHA256(CONCAT(@secret_salt, {col}))`), pseudonymized (plain `SHA256` —
    warn the user this is pseudonymization, not protection, as unsalted hashes
    of small-domain values like SSNs or phone numbers can be reversed by brute
    force), or excluded?
7.  **Key** — `persistent_canonical_customer_id` (if Stage 10 is on) or
    `canonical_customer_id`.

Only offer rules whose inputs exist: no `src_system` → no `SOURCE_PRIORITY`; no
`src_updated_at` → no `MOST_RECENT`.

## 2. Rule catalogue & suggested defaults (by role)

Rule              | Picks                                            | Suggested default for
----------------- | ------------------------------------------------ | ---------------------
`SOURCE_PRIORITY` | Value from most-trusted source                   | Names, stable identifiers
`MOST_RECENT`     | Value from latest-updated record                 | Address, volatile identifiers (people move / change email)
`MOST_FREQUENT`   | Value appearing in most records                  | Dates (e.g. birth date), categoricals (outvotes typos)
`MOST_COMPLETE`   | Longest / most-populated value                   | Full names, org names, address lines
`VALIDATED_FIRST` | Value that passed validation (e.g. Maps verdict) | Address (if validated)
`COLLECT_ALL`     | `ARRAY` of distinct values                       | Volatile identifiers, source record IDs

Tie-breakers make results deterministic:
`<rule> → MOST_RECENT (if available) → SOURCE_PRIORITY (if available) → rec_id`.
Nulls never win.

Present the proposal as an editable table built from **their** columns, e.g.:

```markdown
| Attribute (role) | Rule | Tie-break | Output |
|---|---|---|---|
| name_first / name_last (person_name) | SOURCE_PRIORITY | MOST_RECENT | value |
| id_email (identifier, volatile) | COLLECT_ALL + primary = MOST_RECENT | -- | array + value |
| addr_line (address) | MOST_RECENT | SOURCE_PRIORITY | value |
| id_member (identifier, stable) | SOURCE_PRIORITY | -- | masked |
```

## 3. SQL pattern

Optional trust table (only if `src_system` exists):

```sql
CREATE OR REPLACE TABLE `{p}.{d}.source_priority` AS
SELECT * FROM UNNEST([
  STRUCT('{source_1}' AS src_system, 1 AS priority),
  ('{source_2}', 2),
  ('{source_3}', 3)
]);
```

Each attribute uses `ARRAY_AGG(... IGNORE NULLS ORDER BY <rule> LIMIT 1)`;
wrapping the value in a `STRUCT` keeps provenance (which record won). One line
per chosen attribute, using one of these **rule snippets**:

```sql
-- SOURCE_PRIORITY (tie-break MOST_RECENT)
ARRAY_AGG(IF({col} IS NULL, NULL, STRUCT({col} AS v, rec_id AS src))
          IGNORE NULLS ORDER BY src_priority, src_updated_at DESC, rec_id LIMIT 1)[SAFE_OFFSET(0)] AS {col}

-- MOST_RECENT (tie-break SOURCE_PRIORITY)
ARRAY_AGG(IF({col} IS NULL, NULL, STRUCT({col} AS v, rec_id AS src))
          IGNORE NULLS ORDER BY src_updated_at DESC, src_priority, rec_id LIMIT 1)[SAFE_OFFSET(0)] AS {col}

-- MOST_FREQUENT (needs a {col}_freq window column, see below)
ARRAY_AGG(IF({col} IS NULL, NULL, STRUCT({col} AS v, rec_id AS src))
          IGNORE NULLS ORDER BY {col}_freq DESC, rec_id LIMIT 1)[SAFE_OFFSET(0)] AS {col}

-- MOST_COMPLETE
ARRAY_AGG(IF({col} IS NULL, NULL, STRUCT({col} AS v, rec_id AS src))
          IGNORE NULLS ORDER BY LENGTH(CAST({col} AS STRING)) DESC, rec_id LIMIT 1)[SAFE_OFFSET(0)] AS {col}

-- COLLECT_ALL
ARRAY_AGG(DISTINCT {col} IGNORE NULLS) AS {col}_all

-- Masked identifier output
CONCAT('****', RIGHT(ARRAY_AGG({col} IGNORE NULLS ORDER BY rec_id LIMIT 1)[SAFE_OFFSET(0)], 4)) AS {col}_masked
```

Assembled query (drop `src_priority` / `src_updated_at` terms if those roles
don't exist):

```sql
CREATE OR REPLACE TABLE `{p}.{d}.golden_customer_profiles` AS
WITH members AS (
  SELECT r.{customer_key} AS customer_id, c.*
         , IFNULL(sp.priority, 999) AS src_priority            -- only if src_system exists
  FROM `{p}.{d}.{resolved_table}` r, UNNEST(r.customer_records) AS rid
  JOIN `{p}.{d}.customer_nodes_cleaned` c ON c.rec_id = rid
  LEFT JOIN `{p}.{d}.source_priority` sp USING (src_system)     -- only if src_system exists
),
freq AS (
  SELECT *
         -- one per MOST_FREQUENT attribute:
         , COUNT({col}) OVER (PARTITION BY customer_id, {col}) AS {col}_freq
  FROM members
)
SELECT
  customer_id,
  -- one rule snippet per chosen attribute
  ...,
  -- lineage & quality
  ARRAY_AGG(DISTINCT src_system IGNORE NULLS) AS contributing_sources,   -- if src_system exists
  COUNT(*)                                    AS record_count,
  -- one conflict flag per attribute that should never vary for one person
  COUNT(DISTINCT {stable_col}) > 1            AS has_conflicting_{stable_col},
  CURRENT_TIMESTAMP()                         AS golden_built_at
FROM freq
GROUP BY customer_id;
```

Access a value as `{col}.v` and the winning record as `{col}.src`.

## 4. Conflict report (show the user)

Customers whose records disagree on an attribute that shouldn't vary for one
person (stable identifiers, birth date, incorporation date — whichever exist)
are either data errors or **false merges**:

```sql
SELECT customer_id, record_count
FROM `{p}.{d}.golden_customer_profiles`
WHERE has_conflicting_{stable_col}
ORDER BY record_count DESC
LIMIT 20;
```

A high conflict rate suggests the threshold is too loose — offer to revisit
Stage 5.
