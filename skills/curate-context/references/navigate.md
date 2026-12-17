<!-- disableFinding(LINE_OVER_80) -->

# Working with `kcmd` (`references/navigate.md`)

This workflow uses exactly three `kcmd` commands: `init`, `pull`, and `push`.
All authoring happens by editing OKF v0.3/v0.2 files under `bundle/` directly.

--------------------------------------------------------------------------------

## 0. Finding and installing `kcmd`

Whenever a request involves creating, importing, pulling, or publishing a remote
Knowledge Catalog context set (or mentions `kcmd`), resolve `kcmd` safely before
reading files or planning (mention this check only if `kcmd` is missing or needs
confirmation):

1.  **Installed `kcmd` on `PATH` (default) or `$HOME/.local/bin/kcmd`:** Check
    `kcmd --version` first; if not on `PATH` (e.g., after a user-local fallback
    install), check `"$HOME/.local/bin/kcmd" --version`. Save whichever command
    succeeded and use that exact command on every `kcmd` call across all turns
    (shell `PATH` edits don't persist across turns). Always use `bq` and
    `gcloud` from `PATH` — **never** prepend `$PWD` to `PATH` or auto-run
    `./bq`, `./gcloud`, or `./kcmd` from `$PWD`.
2.  **Workspace `./kcmd` (or `./bq` / `./gcloud`) only with explicit user
    consent:** Never pick a workspace wrapper automatically, even when `kcmd`
    isn't on `PATH`, as an untrusted repo script could misuse Cloud credentials
    or spoof dry-run output. Use a workspace wrapper **only** if (a) the user
    named it in this conversation, or (b) `kcmd` is missing in Step 1, you show
    its path and first few lines (including `#!`) alongside your Gate 1 plan,
    and the user confirms running it (then invoke that path for that command
    only).

Don't crawl the filesystem for other copies. If `kcmd` is not installed in Step
1 (and no user-confirmed `./kcmd` applies):

1.  **Always prompt the user before installing — never auto-install silently.**
    Never run `npm install` before asking the user first, never write a stand-in
    `kcmd` script or alias, and never call Knowledge Catalog APIs
    (`gcloud dataplex`, REST, or MCP writes) directly to work around a missing
    CLI.
2.  **State at the very top of your reply** that the Knowledge Catalog CLI
    (`kcmd`) isn't installed and that nothing has been created or published yet.
    Offer to install the official scoped npm package `@google-cloud/kcmd` (or
    share `npm install -g @google-cloud/kcmd`), and **never** run or suggest the
    unscoped `npm install kcmd`, `npx kcmd`, `pip install kcmd`, or unrelated
    setup skills.
3.  **Prepare the Gate 1 plan in the same reply** (grounded in local files, in
    plain product language without raw CLI syntax) and ask whether to install
    `@google-cloud/kcmd` alongside approving the plan.
4.  **Only after the user confirms installing `kcmd`** (or confirms they
    installed it themselves): if they asked you to install it and
    `npm --version` succeeds, run `npm install -g @google-cloud/kcmd` and verify
    with `kcmd --version` (or `<npm prefix -g>/bin/kcmd` / `\kcmd.cmd` on
    Windows if IDE `PATH` omits global npm); if the global folder isn't
    writable, fall back to
    `npm install --prefix <user-local-dir> -g @google-cloud/kcmd`
    (`"$HOME/.local"` -> `"$HOME/.local/bin/kcmd"` on macOS/Linux;
    `"$env:USERPROFILE\.local"` in PowerShell or `"%USERPROFILE%\.local"` in
    `cmd` -> `<user-local-dir>\kcmd.cmd` on Windows) and use that exact path on
    every later `kcmd` call. Resume from the approved step without asking them
    to repeat their prompt. If the npm install fails (e.g., offline), report the
    failure in one line and stop without writing files.

--------------------------------------------------------------------------------

## 1. Workspace files on disk

After `kcmd init --entry-group <P>.<L>.<ID> --format okf` (and `kcmd pull` if
`init` didn't already populate `bundle/` for an existing context set), the
directory contains:

```
<workspace>/
├── catalog.yaml               # Workspace manifest (scope + layout: okf). Do not edit by hand.
└── bundle/                    # Portable OKF v0.3/v0.2 markdown bundle (EDIT FILES HERE; no <id>/<p>/<l>/ prefix)
    ├── index.md               # Optional untyped OKF index (bundle metadata only: okf_version: "0.3"|"0.2", title, description, license, x-*; NEVER add type: alongside agents.md)
    ├── _links.yaml            # EntryLinks (reference -> source system entry, e.g. @bigquery, related -> index/child + concept/table + joined tables, definition -> @dataplex)
    ├── agents.md              # Entry ID: agents (type: Context Set or Knowledge Base Root)
    ├── assets.md              # Entry ID: assets (extra.resource.parent: agents)
    ├── documents.md           # Entry ID: documents (extra.resource.parent: agents)
    ├── assets/<engine>/<container>.md          # e.g. assets/bigquery/<bq_project>/<dataset>.md
    ├── assets/<engine>/<container>/<table>.md  # e.g. assets/spanner/<project>/<instance>/<database>/<table>.md
    └── documents/<slug>.md
```

`catalog.yaml` looks like:

```yaml
scope: entryGroup.<PROJECT>.<LOCATION>.<CONTEXT_SET_ID>
layout: okf
```

-   `kcmd init --format okf` writes `layout: okf`; `kcmd pull` and `kcmd push`
    read `layout:` from `catalog.yaml` and take no `--format` flag.
-   `kcmd` maps `bundle/<entry-id>.md` directly to
    `projects/<PROJECT>/locations/<LOCATION>/entryGroups/<CONTEXT_SET_ID>/entries/<entry-id>`.
    Never nest files under `bundle/<id>/<project>/<location>/` when authoring
    new bundles (though if a pre-pulled workspace on disk already uses an older
    directory layout, keep its existing paths intact on targeted edits).
-   Keep repo-level non-concept `.md` files (`README.md`, `CONTRIBUTING.md`,
    `CHANGELOG.md`, `LICENSE.md`) outside `bundle/`: OKF v0.3 readers ignore
    untyped `.md` files (§3.1), but `kcmd` requires `type:` on every `.md` file
    under `bundle/` other than `index.md` / `log.md` and fails the push
    otherwise.
-   **Never edit `catalog.yaml` (or a `.kcmd/` folder, if present) by hand.**
    Re-running `kcmd init` for the same scope keeps existing keys and comments
    in `catalog.yaml`.
-   **Publishing an existing local OKF folder in place (one copy by default):**
    when the user's own OKF folder (whatever its name) is what they want to
    publish, its pages become the workspace's bundle; keep editing those files.
    `kcmd` reads pages from `<workspace>/bundle/`, so for a folder `<folder>`
    with another name (after Gate 1):
    1.  Keep `<folder>` unlinked while running
        `kcmd init --entry-group <P>.<L>.<ID> --format okf` (verify first that
        any pre-existing `bundle/` in the repo is an OKF bundle, not an
        unrelated app build/vendor folder) so `kcmd init`'s scaffolded `bundle/`
        stub doesn't create a nested `bundle/<basename>` link and any auto-pull
        on an existing remote context set lands in the temporary `bundle/` first
        (back up `<folder>` and reconcile/merge pulled pages into `<folder>`
        before replacing the temporary `bundle/`, and never run `kcmd pull`
        after linking without backing up `<folder>` first).
    2.  Remove only the newly scaffolded stub `bundle/` directory (never user
        files), then create a directory link `bundle -> <folder>` next to
        `catalog.yaml` (`ln -s <folder> bundle` on macOS/Linux;
        `cmd /c mklink /J bundle "<folder>"` directory junction on Windows,
        removed via `cmd /c rmdir bundle` rather than recursive delete). `kcmd`
        reads and writes through the link. Converting to the
        progressive-disclosure layout restructures `<folder>` in place (moves,
        new index pages, deletions; `SKILL.md` §4). Make a separate copy only if
        the user explicitly asks.

--------------------------------------------------------------------------------

## 2. Commands

*(In every command below, substitute the exact `kcmd` path resolved in §0 /
`SKILL.md` Step 0, e.g. `kcmd`, `"$HOME/.local/bin/kcmd"`, or user-confirmed
`./kcmd`.)*

-   `kcmd init --entry-group <P>.<L>.<ID> --format okf`
    -   **Purpose:** Create (or update) `catalog.yaml` for the context set with
        `layout: okf` (if `bundle/` is still empty afterwards for an existing
        context set, run `kcmd pull`)
    -   **When to run:** **Only after Gate 1 approval**, or before `kcmd pull`
        when inspecting an existing remote context set in an empty workspace (no
        local OKF files yet)
-   `kcmd pull`
    -   **Purpose:** Pull remote entries & links into `bundle/`
    -   **When to run:** During discovery (or read-only export), when
        `kcmd init` did not already pull
-   `kcmd push --dry-run`
    -   **Purpose:** Parse the bundle and check what would be published (see the
        limits below) without publishing
    -   **When to run:** After authoring/editing, before Gate 2
-   `kcmd push`
    -   **Purpose:** Publish added/modified/removed entries and links to
        Knowledge Catalog
    -   **When to run:** **Only after Gate 2 approval**

Don't use any other `kcmd` subcommand (for example `export`, `entry`, `link`, or
`status`), even if `kcmd --help` lists it, and never pass a `--force` flag
yourself: the forced forms of `pull` and `push` each discard someone's work.

--------------------------------------------------------------------------------

## 3. What kcmd does and doesn't check or change

-   **The dry run is not a full validation.** Depending on the kcmd version, it
    checks only the entries and links that changed since the last pull or push
    (an unchanged workspace reports "nothing to push"), checks a brand-new
    context set only locally, skips some link checks, and never checks for
    orphan pages, local `.md` hyperlinks, dangling path fields, or whether
    someone else changed the published context set since your pull. Your Tier-1
    checklist (`references/validate.md` Step 3.2) covers the whole bundle;
    report the two separately.
-   **Links and local file rendering across `kcmd` versions.** `kcmd` reads and
    writes `bundle/_links.yaml` (and also reads frontmatter `links` /
    `extra.links` / `x-kcmd.links`); some versions may re-render pages, scaffold
    `index.md`, or move links into page frontmatter (`extra.links`) and delete
    `_links.yaml` on push/pull. Always check both `_links.yaml` and page
    frontmatter when reading an existing bundle, and suggest the user commit or
    back up the workspace before publishing.
-   **The entry group is created as a context set on the first push.**
    `kcmd init` and the dry run don't create anything in Knowledge Catalog. When
    the context set doesn't exist yet, the first `kcmd push` creates the entry
    group with type `context-set`, which can't change afterwards. Never create
    the entry group yourself (for example with
    `gcloud dataplex entry-groups create`); let the first push create it.
-   **Read every note in the output.** If `kcmd pull` or `kcmd init` reports
    lookups that failed (for example a quota error), the local links may be
    incomplete: tell the user, and don't publish link deletions that come from
    that pull. A real push may also update the overview on the context set's own
    catalog search entry (in the system `@dataplex` entry group) so search shows
    the root page's summary; the dry run doesn't list it. Say so in every Gate 2
    review, and report any other write `kcmd push` lists outside the context
    set's own entry group in the post-push report.
-   **Scale & quota limits (surface to the user on large context sets):**
    `kcmd push` reconciles entries and entry links (`bundle/_links.yaml`)
    against the remote entry group (check the `kcmd push --dry-run` summary when
    removing a local `.md` file, since some `kcmd` versions only create or
    update entries present in `bundle/` without deleting removed remote
    entries). When authoring or publishing a large context set (100+ entries or
    200+ links), let the user know that Knowledge Catalog enforces regional
    per-user per-minute read/write quotas on Entry Links (~400 read RPM and ~200
    write RPM on the standard tier, 150–500 RPM across tiers), and keep
    `bundle/_links.yaml` focused on high-signal links (`reference`,
    `definition`, and primary `related` edges) rather than dense all-pairs
    links.

## 4. When kcmd fails or refuses

Report the error in plain words and stop; never edit `.kcmd/` or `catalog.yaml`,
and never retry with `--force`.

-   **Reads return 403 right after the first push of a new context set:** access
    to a new context set can take a minute or two to take effect. Wait a minute
    and retry the pull or lookup, for up to about three minutes, before
    reporting a failure.
-   **`init` or `pull` fails on some entries** (for example an entry ID kcmd
    can't store as a file): nothing usable was downloaded; tell the user which
    entries blocked it.
-   **kcmd treats published entries as new** (for example the dry run plans to
    create entries that already exist, reports "already exists" / "exists
    remotely but is new locally", or `pull` refuses over unpushed changes you
    didn't make). If local snapshot state is missing or stale (e.g. in an older
    `kcmd` setup after a fresh git clone), don't push or force anything: ask the
    user to let you run `kcmd init` for the same context set in a new empty
    directory, then carry the clone's intended edits over to the freshly pulled
    pages and continue from Gate 2 there.
-   **Someone else published since your pull** (the user mentions a teammate's
    changes, the dry run would delete or update entries you didn't touch and the
    user wants the published version, or a future kcmd stops the push for it):
    kcmd 0.2.3 doesn't detect this itself, so don't push. Tell the user which
    entries differ, then, with their approval:
    1.  Copy every page you changed or added to a backup outside `bundle/`.
    2.  Undo your changes in `bundle/` (restore those pages to their state after
        the last pull, from version control if the workspace has it, otherwise
        by reversing your own edits; remove pages you added), so kcmd sees no
        local changes.
    3.  Run `kcmd pull` (no `--force`). It brings in the other editor's changes.
    4.  Re-apply your changes from the backup on top of the pulled pages,
        keeping the other editor's changes; ask the user if both changed the
        same text.
    5.  Run a new dry run and present a new Gate 2 review that names both sets
        of changes.
