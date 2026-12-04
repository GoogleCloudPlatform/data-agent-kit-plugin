# Spark SQL Compatibility Analysis Guide

Spark SQL-specific checks: SQL scripts and inline queries, variable substitution
and `SET` properties, SQL grammar and evaluation behavior, table DDL/DML and
catalogs, custom UDF/SerDe jars, and local Catalyst parser and function build
checks. Use it with `spark_migration_reference.md`, which covers what every job
type shares (version mapping, component versions, the Java runtime, connectors,
GPU/RAPIDS, and the Spark migration notes; for Spark SQL jobs, the SQL and Core
notes apply, and the PySpark notes don't). Also apply this guide's SQL and
Catalyst parser checks whenever a PySpark or Scala/Java job executes inline SQL
strings (`spark.sql(...)`, `sqlContext.sql(...)`, `selectExpr(...)`,
`expr(...)`) or loads `.sql` files. When a Spark SQL job attaches custom UDF,
UDAF, or SerDe jars, also use `jvm_build_reference.md` (and `scala_analysis.md`
or `java_analysis.md` if rebuilding their source).

This guide doesn't keep a fixed list of Spark SQL breaking changes by version,
which would go stale: `fetch_migration_notes.py` downloads the exact Spark SQL
and Core migration sections between the source and target Spark versions ("Spark
Migration Notes" in `spark_migration_reference.md`), and the target Spark's
Catalyst parser and configuration validator (section 4) check the queries
against the target grammar and property definitions.

## Procedure

1.  Take the source's and the target's Spark, Java, Scala, and Hive versions
    from "Version to Spark Mapping" and the component pages
    (`spark_migration_reference.md`).
2.  Fetch the Spark migration notes with `fetch_migration_notes.py` ("Spark
    Migration Notes" in `spark_migration_reference.md`) and read `sql.md` and
    `core.md` in full.
3.  Scan every `.sql` file (or inline `queryList.queries`, or inline SQL strings
    in host code), its variable bindings (`scriptVariables` on clusters,
    `queryVariables` on Serverless), its `SET` statements, `spark.conf.set`
    calls, and `--properties`, and any attached jars (`jarFileUris`, `ADD JAR`)
    as sections 1–3 below describe and against every note in `sql.md` and
    `core.md`.
4.  Run the build checks (section 4) on the original SQL in Step 1.5, and re-run
    them on the upgraded SQL in Step 1.6.
5.  Record each finding with its `file:line`, why it breaks on the target, and
    the fix. The report format is in SKILL.md Step 3. The fixes are applied in
    Step 1.6, not during the analysis.

--------------------------------------------------------------------------------

## 1. SQL Scripts, Inline Queries, Variables, and Configuration

-   **SQL script vs. inline queries:**
    -   Cluster jobs (`sparkSqlJob`) specify either `queryFileUri` (`--file`) or
        inline `queryList.queries` (`-e` / `--execute`). When a cluster job uses
        inline `queryList.queries`, save the queries (joined with `;\n`) to
        `src_<app_id>_temp/<app_id>.sql` so they can be checked, upgraded, and
        delivered like a script file, and note in the report whether production
        should switch to `--file` or update its inline `-e` string.
    -   Serverless batches (`sparkSqlBatch`) always take a script file URI
        (`queryFileUri`, passed as the positional `SQL_SCRIPT` argument to
        `gcloud dataproc batches submit spark-sql`).
    -   When PySpark, Scala, or Java code executes inline SQL (`spark.sql(...)`,
        `sqlContext.sql(...)`, `selectExpr(...)`, `expr(...)`) or reads `.sql`
        resource files, host language compilers do not validate the embedded SQL
        text. Extract every SQL statement and `SET` / `spark.conf.set` property
        into `build_<app_id>_temp/`—wrapping standalone `expr(...)` /
        `selectExpr(...)` column expressions in `SELECT <expr>` and substituting
        any host string interpolations with representative literal values in the
        temporary copy—so they are checked against `sql.md` and validated by the
        Catalyst parser check in section 4, then apply the compatibility fixes
        back to the SQL strings in the host source file.
-   **Variable substitution:**
    -   Cluster jobs pass script variables via `scriptVariables`
        (`--params=KEY=VALUE,...`); Serverless batches pass them via
        `queryVariables` (`--vars=KEY=VALUE,...`). Inside the `.sql` script,
        variables are referenced as `${var}`, `${hivevar:var}`, or
        `${hiveconf:var}`.
    -   Carry all source variables forward to Step 2 and Step 3, and check
        whether output paths or table names are parameterized through variables
        (which lets Step 2 redirect outputs via `--params` or `--vars` without
        editing a temporary copy of the `.sql` file).
-   **`SET` statements and `spark.sql.*` properties:**
    -   Check every `SET key = value` statement, `spark.conf.set(...)` call, and
        `--properties` entry (`sparkSqlJob.properties` or
        `runtimeConfig.properties`) against `sql.md` and `core.md`.
    -   Replace removed or renamed Spark SQL configuration keys with the
        supported target configuration keys documented in `sql.md`.
-   **Prefer SQL code fixes over legacy flags (SKILL.md rule 2):**
    -   Check every query's syntax, identifiers and aliases, operators, built-in
        function signatures, type coercions, and runtime evaluation rules
        against every section in `sql.md`.
    -   When `sql.md` documents a parser, keyword, function, type-coercion, or
        evaluation behavior change between the source and target Spark versions,
        update the affected SQL statements and expressions directly so they
        preserve the source behavior under the target Spark version's default
        settings, rather than setting `spark.sql.legacy.*` or compatibility
        flags that restore older Spark behavior.
    -   Use a legacy or compatibility flag only when the query cannot preserve
        the source behavior through SQL edits alone, and list every such flag in
        the report.

## 2. Table DDL/DML, Hive Metastore, and Catalogs

-   **Table provider and DDL/DML defaults:**
    -   Check `CREATE [EXTERNAL] TABLE`, `CREATE TABLE ... AS SELECT`, `INSERT`,
        and `MERGE` statements against `sql.md` for any change in default table
        provider, storage format, or schema/partition semantics between the
        source and target Spark versions, and declare changed defaults
        explicitly in the DDL when needed to preserve the source behavior.
-   **Metastore and catalogs:**
    -   On clusters, check whether the source cluster configured an external
        Hive Metastore (`hive.metastore.uris`) or Dataproc Metastore service
        (`config.metastoreConfig.dataprocMetastoreService`), confirm
        compatibility with the target image's Hive version from "Component
        Versions" (`spark_migration_reference.md`), and carry
        `--dataproc-metastore=<METASTORE_SERVICE>` forward to Step 2 when set.
        On image `4.0`, note the Hive 4.2 metastore and Delta Lake 4.x
        limitations (`cluster_input_validations.md`, "Image 4.0 platform
        changes").
    -   On Serverless, check
        `environmentConfig.peripheralsConfig.metastoreService`
        (`--metastore-service`) and carry it forward to Step 2. On runtime
        `4.0`, note that the Lakehouse runtime catalog is the default Spark
        catalog (`serverless_input_validations.md`, "Runtime 4.0 platform
        changes").
    -   If the workload uses catalog extensions (`spark.sql.extensions`,
        `spark.sql.catalog.<name>`), check that any catalog jars or packages
        match the target's Spark and Scala versions (`jvm_build_reference.md`,
        section 4).
-   **Output isolation for Step 2 verification (SKILL.md rule 4):**
    -   Inspect every `INSERT OVERWRITE [LOCAL] DIRECTORY`,
        `CREATE [EXTERNAL] TABLE ... LOCATION`, `INSERT INTO`,
        `INSERT OVERWRITE TABLE`, `MERGE INTO`,
        `CREATE [OR REPLACE] TABLE ... AS SELECT`, `UPDATE`, `DELETE FROM`,
        `TRUNCATE TABLE`, `DROP TABLE`, and `ALTER TABLE` statement for output
        paths and target tables.
    -   During Step 2 verification, redirect all storage output paths to
        `<target_path>/test-output_<app_id>_temp/`—either by overriding output
        path variables in `--params` (clusters) or `--vars` (Serverless), via
        job arguments for host jobs, or by creating a temporary copy
        (`<script>_<app_id>_temp.sql` or a temporary host script/jar) with
        redirected `DIRECTORY` / `LOCATION` paths so production GCS paths are
        never modified. For non-storage table targets and catalog-mutating
        statements (`INSERT INTO`, `INSERT OVERWRITE TABLE`, `MERGE INTO`,
        managed `CREATE [OR REPLACE] TABLE` or
        `CREATE [OR REPLACE] TABLE ... AS SELECT` without `LOCATION`, `UPDATE`,
        `DELETE FROM`, `TRUNCATE TABLE`, `DROP TABLE`, or `ALTER TABLE`), ask
        the user for a test destination (SKILL.md rule 4) rather than inventing
        `_temp` table names in a production database or catalog. Keep the
        original production paths and table names in the working copy delivered
        in Step 3.

## 3. UDF, UDAF, and SerDe Jars

If the job attaches jars through `jarFileUris` (`--jars`), `spark.jars`,
`spark.jars.packages`, cluster initialization actions, or `ADD JAR` statements
in the `.sql` script (for example, to register custom functions with
`CREATE [TEMPORARY] FUNCTION ... AS '<class>'` or custom Hive SerDes with
`ROW FORMAT SERDE`):

-   **Connectors:** follow "Connectors" in `spark_migration_reference.md` and
    remove any pinned `gcs-connector` or `spark-bigquery-connector` jars or
    packages.
-   **Custom JVM jars:** inspect every custom UDF, UDAF, or SerDe jar as
    described in `jvm_build_reference.md` (section 1). Jars that link against
    Scala (`scala/`) or Spark (`org/apache/spark/`) classes must match the
    target's Scala binary version (`_2.12` vs. `_2.13`) and Spark version, and
    their bytecode major version must be supported by the target's Java runtime.
    If a jar is incompatible, ask for its source repository (if not already
    supplied) and upgrade and rebuild it following `jvm_build_reference.md`,
    `scala_analysis.md`, and `java_analysis.md`.

## 4. Build Checks Against the Target Version

Build checks validate that every SQL statement and property in a `.sql` script,
in `.sql` resource files loaded by a host job, or extracted from inline
`spark.sql(...)` / `sqlContext.sql(...)` / `selectExpr(...)` / `expr(...)` calls
in a PySpark, Scala, or Java job parses and resolves against the target Spark
version. Run them twice in Step 1: on the original SQL during the analysis (each
failure is a finding), and on the upgraded SQL in Step 1.6 (all checks must
pass). Take `<TARGET_PYTHON>` (e.g. `3.12` or `3.13`) and `<TARGET_SPARK>` (e.g.
`4.1.2`, `4.0.0`, or `4.2.0`) from the target's component page.

-   Copy the `.sql` files (or write extracted inline SQL statements separated by
    `;\n`, wrapping standalone `expr(...)` / `selectExpr(...)` expressions as
    `SELECT <expr>`) to `build_<app_id>_temp/` and run the checks there. Delete
    `build_<app_id>_temp/` after recording the results.
-   If the SQL contains variable placeholders (`${var}`, `${hivevar:var}`,
    `${hiveconf:var}`) or host-language format tokens, substitute them in the
    `build_<app_id>_temp/` copy using the job's `scriptVariables` /
    `queryVariables` (or representative sample values when variables are not
    supplied) before running the parser check, so unexpanded placeholders do not
    cause false syntax errors.
-   If a check can't run (tool missing, no network access), don't install
    toolchains to force it: record it as "not run" with the reason.

### 4.1. L1: Catalyst Parser & Property Check (always, when `uv` is available)

Parse every SQL statement and validate `SET` properties using the target Spark's
native Catalyst parser (`sqlParser().parsePlan`, with standalone `expr(...)` /
`selectExpr(...)` expressions wrapped in `SELECT <expr>`—or
`sqlParser().parseExpression` called directly for unaliased `expr(...)` strings)
in a local PySpark session without executing queries against external tables:

```bash
uv run --no-project --python=<TARGET_PYTHON> --with=pyspark==<TARGET_SPARK> -- python - <<'EOF'
import re, sys
from pyspark.sql import SparkSession

def split_sql(sql_text):
    """Strip SQL comments and split on ';', preserving literals and hints."""
    dollar_re = re.compile(r'\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$')
    stmts, buf = [], []
    i, n = 0, len(sql_text)
    quote, raw = None, False
    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ''
        if quote:
            buf.append(ch)
            if not raw and quote in ("'", '"') and ch == '\\' and i + 1 < n:
                buf.append(nxt)
                i += 2
                continue
            if ch == quote:
                if not raw and nxt == quote:
                    buf.append(nxt)
                    i += 2
                    continue
                quote, raw = None, False
            i += 1
        elif (
            ch in ('r', 'R')
            and nxt in ("'", '"')
            and (i == 0 or not (sql_text[i - 1].isalnum() or sql_text[i - 1] == '_'))
        ):
            quote, raw = nxt, True
            buf.append(sql_text[i:i + 2])
            i += 2
        elif ch in ("'", '"', '`'):
            quote, raw = ch, False
            buf.append(ch)
            i += 1
        elif (
            ch == '$'
            and (i == 0 or not (sql_text[i - 1].isalnum() or sql_text[i - 1] == '_'))
        ):
            m_dollar = dollar_re.match(sql_text, i)
            if m_dollar:
                tag = m_dollar.group(0)
                end = sql_text.find(tag, m_dollar.end())
                if end == -1:
                    buf.append(sql_text[i:])
                    break
                buf.append(sql_text[i:end + len(tag)])
                i = end + len(tag)
            else:
                buf.append(ch)
                i += 1
        elif ch == '-' and nxt == '-':
            i += 2
            while i < n and sql_text[i] != '\n':
                i += 1
        elif ch == '/' and nxt == '*' and sql_text[i:i + 3] != '/*+':
            start, depth, i = i, 1, i + 2
            while i < n and depth > 0:
                if sql_text[i:i + 2] == '/*':
                    depth += 1
                    i += 2
                elif sql_text[i:i + 2] == '*/':
                    depth -= 1
                    i += 2
                else:
                    i += 1
            buf.append(' ' if depth == 0 else sql_text[start:])
        elif ch == '/' and nxt == '*' and sql_text[i:i + 3] == '/*+':
            end = sql_text.find('*/', i + 3)
            if end == -1:
                buf.append(sql_text[i:])
                break
            buf.append(sql_text[i:end + 2])
            i = end + 2
        elif ch == ';':
            stmt = ''.join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf = []
            i += 1
        else:
            buf.append(ch)
            i += 1
    tail = ''.join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts

spark = SparkSession.builder.master('local[1]').appName('sql_validator').getOrCreate()
parser = spark._jsparkSession.sessionState().sqlParser()

with open('build_<app_id>_temp/<SQL_FILE>', 'r', encoding='utf-8') as f:
    sql_text = f.read()

errors = 0
for stmt in split_sql(sql_text):
    try:
        parser.parsePlan(stmt)
        m = re.match(r'^SET\s+`?([A-Za-z0-9_.-]+)`?\s*=\s*(.+)$', stmt, flags=re.IGNORECASE | re.DOTALL)
        if m:
            val = m.group(2).strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            spark.conf.set(m.group(1), val)
    except Exception as e:
        print(f'ERROR in statement: {stmt[:120]}\n{e}\n', file=sys.stderr)
        errors += 1

spark.stop()
sys.exit(1 if errors else 0)
EOF
```

-   The script uses a quote-aware splitter to strip `--` and `/* ... */`
    comments (preserving `/*+ ... */` hints and keeping `;`, `--`, and `/*`
    inside string, raw-string (`r'...'` / `R'...'`), dollar-quoted (`$$...$$` /
    `$tag$...$tag$`), or backtick literals intact) before splitting on `;`, so
    statements preceded by comment headers or containing literal semicolons
    (e.g. `split(col, ';')`) are parsed accurately.
-   Applying `SET` statements to `spark.conf` during the loop (stripping
    matching outer single/double quotes from values to match Catalyst's
    `SetCommand`, and allowing hyphens in config keys) both flags removed or
    invalid `spark.sql.*` properties that `spark.conf.set` rejects and ensures
    subsequent statements in the file are parsed under the script's own parser
    settings. Note that `spark.conf.set` does not reject every removed arbitrary
    key name, so always check `SET` and `spark.conf.set` keys against `sql.md`
    as well. If the job also passes `spark.sql.*` properties via `--properties`,
    pass them via `SparkSession.builder.config(k, v)` before `.getOrCreate()` so
    static configs (e.g. `spark.sql.warehouse.dir`) do not fail
    `spark.conf.set`.
-   Note that `parsePlan` validates syntax and grammar only: runtime evaluation
    changes on data (documented in `sql.md`) require the migration-notes scan in
    section 1.
-   If `uv` fails during package resolution (for example, if `<TARGET_SPARK>` is
    not available on PyPI), retry with the target's `<major>.<minor>.0` release
    on PyPI or record the check as "not run (package resolution failure)".
    Without `uv` or a compatible local JDK (Spark 4.x requires Java 17+ via
    `JAVA_HOME`), record L1 as "not run" with the reason and rely on the manual
    migration-notes scan.

### 4.2. L2: Function Registry & UDF Jar Check

-   **Built-in function check:** When `uv` is available, check that every SQL
    function invoked in the queries is registered in the target Spark's
    `spark.catalog.listFunctions()` (excluding custom UDFs registered by the
    script or host job), or check function names and argument types against
    `sql.md`.
-   **UDF/SerDe jar check (when the job attaches jars):** Run the jar inspection
    and build checks in `jvm_build_reference.md` (sections 1 and 5) on every
    custom jar in `jarFileUris`, `spark.jars`, `spark.jars.packages`, or
    `ADD JAR`.
