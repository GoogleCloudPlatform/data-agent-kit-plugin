# Household Clustering (Stage 7a, optional)

Groups resolved customers who live together into a **Household**, without
merging their identities. The hard part: a 200-unit apartment block, dorm, PO
box or office tower is a shared address but **not** a family.

**Requires an `address` (or `geo_point`) role.** If the role map has neither,
tell the user households can't be built from this data and skip the module.

## Address key — built from whatever address parts exist

Available                       | `addr_key`
------------------------------- | ----------
Validated address (Maps)        | validated `formattedAddress`
Street line (+ postcode / city) | `CONCAT(addr_line, '\|', IFNULL(addr_postcode, ''))`
Geo point only                  | `CAST(S2_CELLIDFROMPOINT(geo, 20) AS STRING)` (~10 m cell)

Keep unit tokens (`apt 4`) if the user wants per-unit households in apartment
blocks; strip them for building-level grouping.

## Method: soft clustering with Adamic-Adar weighting + size cap

-   **Adamic-Adar**: an address shared by `k` customers contributes weight
    `1 / ln(k)` — exclusive addresses (2–3 residents) are strong household
    evidence; crowded ones are weak.
-   **Size cap** `{max_household_size}` (default 8, confirm with the user):
    addresses with more distinct residents are classified `HIGH_DENSITY` and
    excluded from household assignment.
-   **Primary household**: a customer with several addresses (moved, second
    home) gets one primary `canonical_household_id` plus a confidence weight.

```sql
CREATE OR REPLACE TABLE `{p}.{d}.household_clusters` AS
WITH customer_addresses AS (
  SELECT DISTINCT r.{customer_key} AS customer_id, {addr_key_expr} AS addr_key
  FROM `{p}.{d}.{resolved_table}` r, UNNEST(r.customer_records) AS rid
  JOIN `{p}.{d}.customer_nodes_cleaned` c ON c.rec_id = rid
  WHERE {addr_key_expr} IS NOT NULL
),
address_stats AS (
  SELECT addr_key,
         COUNT(DISTINCT customer_id) AS residents,
         1.0 / LN(GREATEST(COUNT(DISTINCT customer_id), 2)) AS aa_weight
  FROM customer_addresses
  GROUP BY addr_key
),
ranked AS (
  SELECT ca.customer_id, ca.addr_key, s.residents,
    SAFE_DIVIDE(s.aa_weight, SUM(s.aa_weight) OVER (PARTITION BY ca.customer_id)) AS household_confidence,
    ROW_NUMBER() OVER (PARTITION BY ca.customer_id ORDER BY s.aa_weight DESC, ca.addr_key) AS rk
  FROM customer_addresses ca
  JOIN address_stats s USING (addr_key)
  WHERE s.residents <= {max_household_size}
)
SELECT
  CONCAT('hh-', TO_HEX(SHA256(addr_key))) AS canonical_household_id,
  customer_id,
  addr_key        AS household_address,
  residents       AS household_size,
  ROUND(household_confidence, 4) AS household_confidence
FROM ranked
WHERE rk = 1;                                       -- primary household only
```

`{customer_key}` / `{resolved_table}`: `persistent_canonical_customer_id` /
`stable_resolved_customers` if Stage 10 ran, otherwise `canonical_customer_id` /
`resolved_customers`.

> **Privacy note**: Plain `SHA256(addr_key)` is pseudonymization, not protection
> — anyone with an address list can hash and match against
> `canonical_household_id`. When `canonical_household_id` is shared downstream
> without `household_address`, use a keyed alternative such as a secret salt
> (`SHA256(CONCAT(@secret_salt, addr_key))`) or BigQuery AEAD encryption
> (`DETERMINISTIC_ENCRYPT` with a KMS keyset).

High-density addresses to show the user:

```sql
SELECT {addr_key_expr} AS addr_key, COUNT(DISTINCT r.{customer_key}) AS residents
FROM `{p}.{d}.{resolved_table}` r, UNNEST(r.customer_records) AS rid
JOIN `{p}.{d}.customer_nodes_cleaned` c ON c.rec_id = rid
WHERE {addr_key_expr} IS NOT NULL
GROUP BY 1 HAVING residents > {max_household_size}
ORDER BY residents DESC LIMIT 20;
```

Optional signals, when the roles exist: shared last name, shared volatile
identifier (family email / landline flagged as *shared* in Stage 1) → stronger
household evidence.

## Report

Households created, size distribution, customers excluded as high-density, top
high-density addresses.
