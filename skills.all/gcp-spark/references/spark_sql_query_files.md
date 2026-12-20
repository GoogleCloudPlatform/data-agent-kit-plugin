# Spark SQL Query Files (`@datacloud.settings`)

> [!IMPORTANT] You MUST ALWAYS follow the Task Execution Workflow in `SKILL.md`
> when writing Spark code.

A **Spark SQL query file** is a `.sql` file opened from the editor (for example
with "New Query" on a Runtime Profile). It starts with a settings header:

```sql
/* @datacloud.settings
{
  "version": 1,
  "service": "SPARK",
  "connectionInfo": {
    "sessionTemplate": "<RUNTIME_PROFILE_ID>"
  },
  "dialect": "ANSI_SQL"
}
*/
```

When the user runs the file, the editor executes the statements below the header
on a Managed Spark session created from the Runtime Profile (formerly Session
Template) named in `connectionInfo.sessionTemplate`. The header does not carry
the project or region: use the ones named in the prompt, otherwise retrieve them
as described under *Spark Connect on Dataproc* ("Project and region settings")
in `references/gcloud_dataproc.md`.

## Rules for Writing the File

-   **Edit the existing file.** Write the SQL into the query file the user is
    working in. Do NOT generate a notebook or a second file instead.
-   **Keep exactly one header, unchanged, at the top.** Write all statements
    below it. NEVER copy the header, or any part of it, inside or after a SQL
    statement, and NEVER change `sessionTemplate`.
-   **Write Spark SQL**, not BigQuery GoogleSQL. End every statement with `;`.
    The editor runs the statements in order and stops at the first error, so
    every statement MUST be complete and runnable on its own.
-   **No session or catalog configuration in the file.** Do NOT add
    `SET spark.sql.catalog.*` or `spark.sql.extensions` statements. The Runtime
    Profile already configures the session.

## Resolving the Iceberg Catalog

The session only has the catalogs that the Runtime Profile configures. You MUST
resolve the catalog from the Runtime Profile in the header before writing any
table name: follow **Case 1: Known Session Template** in
`references/biglake_iceberg.md` with `<TEMPLATE_NAME>` set to the header's
`sessionTemplate`.

-   `sessionTemplate` is either the short Runtime Profile ID or its full
    resource name
    (`projects/<PROJECT_ID>/locations/<REGION>/sessionTemplates/<ID>`); use the
    last path segment as the ID.
-   If the header has no `connectionInfo.sessionTemplate`, the file runs on a
    session without a Runtime Profile, so there is no Runtime Profile catalog to
    resolve. For work that needs an Iceberg catalog, STOP and ask the user which
    Runtime Profile the file should use.
-   If the Runtime Profile configures one Iceberg catalog, use it.
-   If it configures several and the user did not say which, list them and ask.
-   If it configures none, STOP and ask the user (Case 3 in
    `references/biglake_iceberg.md`).
-   NEVER write placeholder or guessed identifiers (e.g.
    `target_catalog.target_database.target_table`), a catalog the Runtime
    Profile does not configure, or a table name without its catalog unless
    `spark.sql.defaultCatalog` is set.
-   NEVER create, edit, re-import, or delete a Runtime Profile without explicit
    user confirmation.

**Namespace**: use the namespace the user names. If the user names none, use
`spark.sql.catalog.<CATALOG_NAME>.default-namespace` when the Runtime Profile
sets it; otherwise choose a namespace, add `CREATE NAMESPACE IF NOT EXISTS`
before the write, and tell the user which catalog, namespace, and table you
used.

## Reading BigQuery and Writing Iceberg in Spark SQL

Read a BigQuery table through a temporary view on the BigQuery connector. Do NOT
reference a BigQuery table as if it were a table in a Spark catalog.

```sql
CREATE OR REPLACE TEMPORARY VIEW <SOURCE_VIEW>
USING bigquery
OPTIONS (table '<PROJECT_ID>.<DATASET_NAME>.<TABLE_NAME>');

-- Only when you chose the namespace yourself (see Namespace above).
CREATE NAMESPACE IF NOT EXISTS `<CATALOG_NAME>`.<NAMESPACE_NAME>;

CREATE OR REPLACE TABLE `<CATALOG_NAME>`.<NAMESPACE_NAME>.<TABLE_NAME>
USING iceberg
AS SELECT * FROM <SOURCE_VIEW>;

SELECT <COLUMN_NAME>, COUNT(*) AS row_count
FROM `<CATALOG_NAME>`.<NAMESPACE_NAME>.<TABLE_NAME>
GROUP BY <COLUMN_NAME>
ORDER BY row_count DESC
LIMIT 20;
```

Surround the catalog name with backticks. Queries that follow a `CREATE TABLE`
MUST read the same fully qualified table.

## Running the File

Normally the user runs the file from the editor. Tell them that the first run
takes 2-3 minutes while the Spark session starts.

Only when the user asks you to run the file, execute the statements below the
header, in order, on a `ManagedSparkSession` created from the header's Runtime
Profile (set up the client as described in *Spark Connect on Dataproc* in
`references/gcloud_dataproc.md`):

```python
import json
import re

from google.cloud.managed_spark_connect import ManagedSparkSession

text = open("<QUERY_FILE.sql>", encoding="utf-8").read()
header = re.search(r"/\*\s*@datacloud\.settings\s*(\{[\s\S]*?\})\s*\*/", text)
settings = json.loads(header.group(1))
# `sessionTemplate` is optional and may be a full resource name
# (projects/<P>/locations/<R>/sessionTemplates/<ID>); runtimeProfile() takes
# the short ID.
runtime_profile = (
    (settings.get("connectionInfo") or {}).get("sessionTemplate") or ""
).rsplit("/", 1)[-1]


def has_sql(chunk: str) -> bool:
    """Returns whether the chunk has anything besides comments."""
    return bool(re.sub(r"/\*[\s\S]*?\*/|--[^\n]*", "", chunk).strip())


# Simple split: assumes no ';' inside string literals or comments.
statements = [
    s.strip()
    for s in text.replace(header.group(0), "").split(";")
    if has_sql(s)
]

builder = (
    ManagedSparkSession.builder
    .projectId("<PROJECT_ID>")
    .location("<REGION>")
)
if runtime_profile:
    builder = builder.runtimeProfile(runtime_profile)
spark = builder.getOrCreate()
try:
    for statement in statements:
        print(f"--- {statement}")
        spark.sql(statement).show(20, truncate=False)
finally:
    spark.stop()
```

-   Do NOT add `.config()` calls for catalogs or extensions, and do NOT use a
    different Runtime Profile, a local Spark session, or a batch job. The
    session MUST have exactly what the Runtime Profile configures, so that the
    file behaves the same when the user runs it from the editor.
-   If a statement fails, fix the SQL in the query file and run it again. Do NOT
    change the session to make the statement pass.
-   Report the outcome of every statement and the rows the queries returned.
