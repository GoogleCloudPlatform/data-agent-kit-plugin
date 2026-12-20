<!-- disableFinding(LINE_OVER_80) -->

# Phase 3 — Validate & Repair (`references/validate.md`)

Every context set must pass **Tier-1 structural & SQL validation** and be
checked for **Tier-2 semantic coherence** before you present the Gate 2 review
or run `kcmd push`.

--------------------------------------------------------------------------------

## Step 3.1 — Run `kcmd push --dry-run` and each engine's compile check

In a `kcmd` workspace (`catalog.yaml` present), `kcmd push --dry-run` parses the
OKF v0.3/v0.2 `.md` files and `bundle/_links.yaml` and shows what a push would
do, **without publishing any changes**. It is not a full validation: it may
check only entries and links that changed since the last pull or push (an
unchanged workspace reports "nothing to push"), it checks a new context set only
locally, and it doesn't check orphans, inline links, or whether the published
set changed since your pull (`references/navigate.md` §3). The Tier-1 checklist
in Step 3.2 is what covers the whole bundle.

```bash
# 1. Check what a push would do, without publishing (`kcmd` = exact Step 0 command)
kcmd push --dry-run

# 2. Compile-check each sample SQL query in a table page's `queries` aspect (Step 3.3)
bq query --dry_run --use_legacy_sql=false <<'SQL'   # BigQuery; other engines: references/source_engines.md
<SQL>
SQL
```

*(If authoring a standalone local OKF bundle without `catalog.yaml`, verify the
Tier-1 structural checklist in Step 3.2 directly across `bundle/` and
`bundle/_links.yaml`. In either case, links may also live in page frontmatter
under `links` / `extra.links` / `x-kcmd.links`; check both places.)*

--------------------------------------------------------------------------------

## Step 3.2 — Tier-1 structural issues (auto-repair before Gate 2, except on read-only export)

Tier-1 issues are mechanical/structural defects. When authoring, importing, or
editing a bundle, **fix all Tier-1 issues automatically** on the pages you
author or change before presenting your review to the user. On pulled pages you
aren't changing, report Tier-1 issues in the review instead of fixing them:
those pages stay byte-for-byte unless the user approves the fix.

-   **Read-only export / pull-only exception:** When the user asked only to
    export or download a remote context set locally without edits, **do not
    auto-rewrite** the pulled files — only **report** any Tier-1/Tier-2 defects
    in your closing summary so the local export stays faithful to Knowledge
    Catalog.
-   **Respect non-concept & custom pages:** Each row below applies only to the
    page type it names:
    -   **Reserved & untyped files (OKF v0.3 §3.1, §§8–9):** An untyped
        `bundle/index.md` (frontmatter at most optional bundle metadata:
        `okf_version: "0.3"` or `"0.2"`, `title`, `description`, `license`,
        `x-*` extension keys; and **no** `type:` or `extra:`), subdirectory
        `index.md`, and `log.md` are reserved non-concept files — **never** flag
        them as orphans or missing `type:`, and **never** add `type:` to
        `bundle/index.md` alongside `bundle/agents.md` (if `bundle/index.md` is
        an unused empty stub, you may remove it).
    -   **Pulled / custom pages:** A pulled `Context Overlay` page is not a
        defect for missing `resource:` or Table Context sections, and an
        imported OKF `Attested Computation` page kept in a user's as-is layout
        is valid (`references/kc_constructs/SUBSKILL.md` §2). Note also that
        when a nested page's immediate parent directory has a matching
        `<parent-dir>.md` entry (e.g. `documents/<slug>.md` under
        `documents.md`, or `assets/<engine>/<container>/<table>.md` under
        `<container>.md`), `kcmd` defaults the parent entry from that path
        segment if `extra.resource.parent` is omitted — whereas top-level
        `assets.md` / `documents.md` (`extra.resource.parent: agents`) and
        compact-spine container pages like
        `assets/bigquery/<project>/<dataset>.md`
        (`extra.resource.parent: assets`) require an explicit
        `extra.resource.parent`.

Tier-1 defects, how to detect each, and how to fix it:

-   **Missing progressive-disclosure index (default layout only)**
    -   **How to detect it:** When using the default progressive-disclosure
        layout (not a custom user directory structure kept as-is), missing
        `bundle/agents.md`, `bundle/documents.md`, or (when the context set
        includes one or more tables) `bundle/assets.md` and each container index
        `bundle/assets/<engine>/<container>.md`
    -   **How to fix it in `bundle/`:** Create `bundle/agents.md`
        (`type: Context Set` or `type: Knowledge Base Root`),
        `bundle/documents.md` (`extra.resource.parent: agents`), and, when the
        context set includes tables, `bundle/assets.md`
        (`extra.resource.parent: agents`) and each container index
        `bundle/assets/<engine>/<container>.md` (e.g.
        `bundle/assets/bigquery/<project>/<dataset>.md`;
        `type: Knowledge Base Index`, `extra.resource.parent` set to its nearest
        existing ancestor index — `assets` by default on small new sets, or an
        intermediate engine/project/database index when present per
        `SUBSKILL.md` §1; never delete existing intermediate index pages on
        pulled bundles, and omit `bundle/assets.md` and `bundle/assets/`
        entirely on a documents-only context set with zero tables). Skip this
        rule when the user chose to keep their own OKF directory structure
        as-is.
-   **Generic or missing root `description:`**
    -   **How to detect it:** When creating a new bundle, importing with the
        progressive-disclosure layout, or editing `agents.md` itself,
        `bundle/agents.md` has no `description:`, one under 50 or over 1,024
        characters, or a generic one that names no core table, metric or concept
        (e.g. "Entry point for data agents…" or only the title)
    -   **How to fix it in `bundle/`:** Rewrite it from the plan's sources to
        name the main tables and key metrics/concepts and the questions the set
        answers (on a targeted edit to another page in a pulled set, report a
        generic `agents.md` description in Gate 2 rather than rewriting
        `agents.md` unasked).
-   **Orphan entry or disconnected KC Graph index**
    -   **How to detect it:** A concept `.md` file (`type:` present; never
        untyped `index.md` or `log.md`) is not listed in any index Contents
        table or `bundle/_links.yaml`, or an index page in the default layout
        lacks `related` `EntryLinks` to its child entries
    -   **How to fix it in `bundle/`:** Add a row for `<id>` in its parent
        index's Markdown Contents table using plain title and backticked entry
        ID (for example, Orders Table (`<id>`); no `.md` hyperlink), set
        `extra.resource.parent` in its frontmatter (except on `agents`; leave
        pulled query-template pages as they are), and add `related` `EntryLinks`
        in `bundle/_links.yaml` connecting each index (`agents`, `assets`,
        `<container>`, `documents`) to its child entries plus concept docs to
        governing tables.
-   **Local `.md` hyperlink or `[[wikilink]]`, or dangling
    `extra.resource.parent` / path field**
    -   **How to detect it:** A newly authored or edited `overview` body
        contains a Markdown hyperlink to a local `.md` file in any form
        (`/documents/x.md`, `./x.md`, `../x.md`, or bare `x.md` /
        `documents/x.md`; all break with 404 in Knowledge Catalog Studio) or a
        `[[wikilink]]` (not an OKF link, §6.1); or `extra.resource.parent` (or
        `x-kcmd.parentEntry`) or an in-bundle frontmatter path field (OKF v0.3
        §6.2: `sources[].resource`, `superseded_by`, `computation`,
        `executor.resource`, `attester.resource`) misses its target in `bundle/`
        (remembering that in OKF v0.3, leading `/` resolves from `bundle/` root
        while bare relative paths resolve from the containing file's directory)
    -   **How to fix it in `bundle/`:** Replace local `.md` hyperlinks and
        wikilinks in `overview` prose and Contents tables with plain title +
        backticked entry ID and ensure the matching `related` `EntryLink` exists
        in `bundle/_links.yaml` (preserve existing links on untouched pulled
        pages unless the user asks to clean them up). Fix any typo in
        `extra.resource.parent` or frontmatter path fields so it resolves to an
        existing file in `bundle/`, or remove the reference if the target entry
        was intentionally deleted.
-   **Dangling or cross-location `bundle/_links.yaml` endpoint**
    -   **How to detect it:** `kcmd push --dry-run` errors, `source` / `target`
        / `entries` references a missing local entry ID, or an external
        system-entry (any engine) / regional `@dataplex` target has a different
        location from a regional context set
    -   **How to fix it in `bundle/`:** Update `source` / `target` / `entries`
        in `bundle/_links.yaml` (or frontmatter `extra.links`) to the valid
        entry ID; if a table or regional glossary term is in a different
        location from a regional context set, keep `resource:` on the
        `Table Context` page, omit the cross-location `EntryLink` from
        `bundle/_links.yaml`, and note it in Gate 2.
-   **Invalid representative query, or a new query template**
    -   **How to detect it:** A query in `dataplex-types.global.queries` is
        missing `description`, `sql`, `source`, or `userManaged: true`, has a
        `sqlDialect` outside its enum (or none on a GoogleSQL query;
        `references/source_engines.md`), or contains `@param` / `?` / `$1`
        placeholders; or the bundle has a new `type: Query Template` page or
        `query-context/templates/` file that you wrote
    -   **How to fix it in `bundle/`:** Fix the query per `output_contract.md`
        §3 (literal values only). Move the SQL of any new query-template page
        into the main table page's `queries` aspect with literal values and
        delete the template page; leave query-template entries that were already
        in a pulled context set (and `Attested Computation` pages in an as-is
        OKF bundle) untouched (`output_contract.md` §5).
-   **Ungrounded column meaning, schema-repeat bloat, or invented `stale_after`
    / certification**
    -   **How to detect it:** A Key Columns cell describes a column that has no
        description in the source schema, no user doc defining what it is, and
        no definition on the pulled context set's existing page; a newly
        authored `Table Context` page pads the table with undocumented
        pass-through columns (`No description in source.`) when the user did not
        request a full column inventory, or restates bare declared foreign keys
        with no business semantics; or a page invents an ungrounded
        `stale_after` date or `dataplex-types.global.certification` aspect
    -   **How to fix it in `bundle/`:** Remove ungrounded column rows (or, if
        the user explicitly requested a full column inventory, replace the cell
        with `No description in source.`) and trim bare FK restatements that add
        nothing beyond the physical schema/graph; remove any ungrounded
        `stale_after` or fabricated `certification` aspect while preserving
        genuine upstream OKF v0.3/v0.2 metadata
        (`references/kc_constructs/SUBSKILL.md` §2).
-   **Stale trust or unpaired lifecycle metadata (OKF v0.3 §§5.2–5.4)**
    -   **How to detect it:** A page whose wording or lifecycle you changed
        carries a `verified` `{ by, at }` entry but its `generated.at` is
        absent, date-only, or not later than every `verified[].at`; any page's
        `verified` entries differ from before your edit; or a `superseded_by`
        you set lacks `status: deprecated` or a `related` `EntryLink` to the
        replacement page in `bundle/_links.yaml`
    -   **How to fix it in `bundle/`:** Apply the Trust and Lifecycle rules in
        `SUBSKILL.md` §2, restoring the original `verified` entries.
-   **Table-context missing `resource:`**
    -   **How to detect it:** `type: Table Context` (or `type: Table`) file has
        no `resource:` frontmatter field
    -   **How to fix it in `bundle/`:** Add `resource:` with the table's system
        entry name per `references/source_engines.md` (BigQuery:
        `projects/<BQ_PROJECT>/locations/<bq_location>/entryGroups/@bigquery/entries/bigquery.googleapis.com/projects/<BQ_PROJECT>/datasets/<D>/tables/<T>`;
        table's project, lowercase location) to frontmatter.

Treat every `kcmd push --dry-run` warning about links (for example "definition
TARGET should be a glossary-term entry") as an error to fix before Gate 2: on a
first push the entry group doesn't exist yet, and links to entries the push
would create are often skipped, so Knowledge Catalog can't validate them
remotely and the dry-run may still print `RESULT: OK`.

After fixing any Tier-1 issue, re-run `kcmd push --dry-run` (and the engine
compile checks) until both report zero errors, and re-check the Tier-1 defect
list yourself.

--------------------------------------------------------------------------------

## Step 3.3 — SQL query verification

1.  **Static & engine compile check (always run):**
    -   For each **representative query** in a table page's `queries` aspect,
        run its engine's cost-free compile check on the literal `sql`
        (`references/source_engines.md`; BigQuery:
        `bq query --dry_run --use_legacy_sql=false <<'SQL'` or the host
        environment's BigQuery dry-run tool; if repairing an existing pulled
        `query-template`'s `@param` SQL in place, pass
        `--parameter=<name>:<BQ_TYPE>:<sampleValue>` for each parameter) and
        verify that every referenced table and column exists in the source
        schemas. A query reads only tables its engine can reach (e.g. BigQuery
        can read BigLake tables); don't add cross-engine joins no source gives.
    -   If a query fails the check because of a column typo, bad table name, or
        invalid SQL syntax, fix its SQL and re-run the check.
    -   If the check can't run at all (CLI error, no credentials, offline, no
        connection to the database, or no check for that engine), don't work
        around authentication. Report "<engine> compile check: not run" with the
        one-line reason in the Gate 2 review, and never present a manual schema
        comparison as a compile check.
2.  **Live execution & profiling check (ask the user for query live tests):**
    The compile check proves the SQL compiles against the schema, **not** that
    the business logic returns sensible rows. In your Gate 2 review summary,
    report the compile-check pass and **ask the user** if they would like you to
    run a bounded live execution check of each query (aggregate or bounded
    `LIMIT` queries per `references/source_engines.md`, after the compile check,
    never copying sensitive PII into the context set or chat). Skip live
    execution if the user declined it.

--------------------------------------------------------------------------------

## Step 3.4 — Tier-2 semantic & ripple-effect checks (surface to user)

Tier-2 issues involve **business meaning** and must **never** be silently
guessed:

1.  **Ripple effects on targeted edits:** When the user changes a metric
    definition, filter, status code, or join key in one concept doc (e.g.,
    changing a time window in `documents/<metric>.md`, or what a metric
    includes):

    -   Search `bundle/` (or the active in-place `<okf_folder>/` using your host
        search tool or
        `grep -rnF -- "<changed-entry-id-or-concept>" <okf_folder>/`) and
        inspect the links (`bundle/_links.yaml` or `<okf_folder>/_links.yaml`,
        and page frontmatter `links` / `extra.links` / `x-kcmd.links`) to find
        every other concept doc, table-context doc, and sample query that links
        to or mentions that concept/column/threshold.
    -   In your response, **explicitly list every downstream entry and sample
        query** that may now be out of sync (with its entry ID and the specific
        line/SQL filter affected), and ask whether the user wants those updated
        too (or if only the target file should be changed).

2.  **Conflicting business definitions across files:** If an existing bundle or
    multi-file workspace has two entries or source documents that define the
    same metric, threshold, or join rule differently:

    -   Do **not** silently overwrite one with the other.
    -   Keep/add a visible `> **Open question:**` note citing both sources, and
        surface the conflict prominently in your review summary so the user can
        decide which definition wins.
