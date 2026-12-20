# Data Clean Room & MarTech Activation (Stage 8, optional)

Activate resolved customer profiles in a **BigQuery Data Clean Room** (Analytics
Hub) without exposing raw PII. Use `persistent_canonical_customer_id` (Stage 10)
as the privacy unit and unnest multi-valued identifiers (`COLLECT_ALL` from
`golden-record.md`) into salted `SHA256` match keys.

## Prerequisites

-   **Stage 10 (`id-stability.md`) enabled**:
    `golden_customer_profiles.customer_id` is `persistent_canonical_customer_id`
    only when Stage 10 ran (otherwise it is the run-local
    `canonical_customer_id`, which shifts across full refreshes).
-   **Stage 7b (`golden-record.md`) with `COLLECT_ALL`**: Configure
    `COLLECT_ALL` on the identifier column(s) to activate (for example
    `id_email_all`, `id_phone_all`).
-   **`src_system` role (optional)**: Include `contributing_sources` only if the
    source has a `src_system` role.

## 1. Why entity resolution first

-   **Accurate overlap & reach**: A customer with 3 email addresses counts as
    **1** `privacy_unit_id` instead of 3 separate users, and matches across any
    of their known identifiers (`id_email_all`, `id_phone_all`).
-   **Stable privacy unit**: Using `persistent_canonical_customer_id` keeps
    `privacy_unit_id` consistent across daily incremental runs and periodic full
    refreshes.

## 2. Publisher table + view with `aggregation_threshold_policy`

BigQuery disallows query parameters inside SQL view bodies, and hardcoding a
salt literal in view DDL exposes the secret via `INFORMATION_SCHEMA.VIEWS`.
First materialize the salted hashes into a private staging table using a
parameterized query, then expose a privacy-policy view over that table:

```sql
-- 2a. Materialize salted join keys in a private table (parameterized job)
CREATE OR REPLACE TABLE `{p}.{d}.clean_room_activation_keys` AS
SELECT
  g.customer_id AS privacy_unit_id,   -- persistent_canonical_customer_id (Stage 10)
  TO_HEX(SHA256(CONCAT(@clean_room_salt, LOWER(TRIM(email))))) AS email_salted_hash,
  g.contributing_sources,             -- omit if src_system role is absent
  g.record_count
FROM `{p}.{d}.golden_customer_profiles` AS g,
  UNNEST(g.id_email_all) AS email
WHERE email IS NOT NULL AND email != '';

-- 2b. Expose the privacy-policy view (no @clean_room_salt reference in DDL)
CREATE OR REPLACE VIEW `{p}.{d}.clean_room_customer_activation`
OPTIONS (
  privacy_policy = '{"aggregation_threshold_policy": {"threshold": 50, "privacy_unit_column": "privacy_unit_id"}}'
) AS
SELECT
  privacy_unit_id,
  email_salted_hash,
  contributing_sources,
  record_count
FROM `{p}.{d}.clean_room_activation_keys`;
```

-   **Never use unsalted `SHA256`** on small-domain identifiers (phone numbers,
    SSNs) or shared clean room keys — always prepend a secret salt
    (`@clean_room_salt`) or use `DETERMINISTIC_ENCRYPT` with a shared KMS
    keyset.
-   Publish `clean_room_customer_activation` through an **Analytics Hub Data
    Clean Room** listing; keep `clean_room_activation_keys` private. Subscribers
    cannot `SELECT *` or export row-level records.

## 3. Subscriber overlap query (`WITH AGGREGATION_THRESHOLD`)

Subscribers must include `SELECT WITH AGGREGATION_THRESHOLD` when querying a
view governed by an `aggregation_threshold_policy`. Groups with fewer than
`threshold` distinct `privacy_unit_id` values are automatically suppressed:

```sql
SELECT WITH AGGREGATION_THRESHOLD
  partner.campaign_id,
  COUNT(DISTINCT p.privacy_unit_id) AS matched_customers,
  COUNT(*)                          AS matched_events
FROM `{clean_room_dataset}.clean_room_customer_activation` AS p
JOIN `{partner_dataset}.partner_campaign_events` AS partner
  ON p.email_salted_hash = partner.email_salted_hash
GROUP BY partner.campaign_id;
```
