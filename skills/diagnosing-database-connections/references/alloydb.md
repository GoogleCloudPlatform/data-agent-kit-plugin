# AlloyDB Connection Prerequisites

-   `service_api`: `alloydb.googleapis.com`.
-   `mcp_read_only_tools`: `get_cluster`, `get_instance`, `list_users`,
    `get_user`, `list_databases`, `execute_sql_read_only`, `get_operation` (for
    polling post-confirmation operations), and `list_clusters` /
    `list_instances` (only when the ID is unknown).
-   `resource_states`: Cluster and instance MUST be `READY`, and the target
    database MUST be present in `list_databases` (the AlloyDB `Database`
    resource has no `state` field).
-   `data_api_access`: `dataApiAccess` on the instance MUST be explicitly set to
    `ENABLED`.
-   `iam_auth_flag`: `alloydb.iam_authentication=on` in `databaseFlags`.
-   `database_user`: Active principal MUST exist in `list_users` as
    `ALLOYDB_IAM_USER`. Match user accounts by full email address, and match IAM
    service accounts **without** the `.gserviceaccount.com` suffix (for example
    `sa@project-id.iam`).
-   `iam_and_sql`: Required Cloud IAM roles (for example `roles/alloydb.viewer`
    for metadata reads and `roles/alloydb.databaseUser` for login and
    `executeSql`) and in-database PostgreSQL `GRANT`s. Mark in-database `GRANT`s
    as **Not yet verifiable** if Data API or IAM auth blocks querying.

> [!IMPORTANT] **AlloyDB `dataApiAccess` caveat.** Always inspect the
> `get_instance` response for `dataApiAccess`. Data Agent Kit treats a missing,
> unspecified, or disabled `dataApiAccess` field as a **required blocker even if
> `execute_sql_read_only` currently succeeds**. As of December 2026 (`gcloud`
> 596.0.1), neither the AlloyDB MCP `update_instance` tool nor `gcloud` exposes
> `dataApiAccess`; do NOT claim `update_instance` or `gcloud` can toggle it
> without verifying first.

## Post-Confirmation Remediation

-   Do NOT apply fixes until the user explicitly confirms in a later message.
-   **`create_user` least privilege:** Prefer official AlloyDB MCP `create_user`
    for IAM users, with explicit least-privilege `databaseRoles` named before
    confirmation (or omit `databaseRoles` when granting table-level access via
    SQL `GRANT`s afterward). Do NOT add `postgres` or `alloydbsuperuser` unless
    the user explicitly requests it.
-   **`update_instance` flag merge:** AlloyDB MCP `update_instance` passes
    `database_flags` in the update mask and replaces the entire flag map. Always
    read existing `databaseFlags` from `get_instance`, merge the new or updated
    flag into the full map, and pass the merged map (showing both preserved and
    changed flags before confirmation). Poll `get_operation` until complete and
    re-run `get_instance` before marking **Met**.
-   **`dataApiAccess` enablement:** Present all three valid enablement paths:
    -   `query_settings`: Click the **Enable** button in Data Agent Kit Query
        Settings.
    -   `cloud_console`: Enable Data API on the instance in Google Cloud
        Console.
    -   `rest_patch_after_confirm`: **Only after explicit user confirmation**
        (never during read-only diagnosis), run the entire pipeline below or
        give it to the user to run. Pipe the authorization header to `curl`
        through stdin (`-H @-`) to keep the token out of command arguments and
        the transcript. Never run `gcloud auth print-access-token` on its own
        or enable verbose output or tracing.

        Before constructing the URL or running the pipeline, verify that the
        target matches the instance the user confirmed. Require a full match
        for each path component:

        -   `PROJECT_ID`: `[a-z][a-z0-9-]{4,28}[a-z0-9]` or a project number
            `[0-9]+`.
        -   `LOCATION`: `[a-z][a-z0-9-]*[a-z0-9]`.
        -   `CLUSTER_ID` and `INSTANCE_ID`: `[a-z]([a-z0-9-]{0,61}[a-z0-9])?`.

        On any mismatch, stop and ask the user to confirm the correct target.
        Do not trim or rewrite values. Substitute only the validated components
        into the single-quoted URL. Keep the host and update mask fixed.

        ```bash
        gcloud auth print-access-token |
          sed 's/^/Authorization: Bearer /' |
          curl -q -sS --fail-with-body -X PATCH -H @- \
            -H "Content-Type: application/json" \
            -d '{"dataApiAccess":"ENABLED"}' \
            'https://alloydb.googleapis.com/v1/projects/<PROJECT_ID>/locations/<LOCATION>/clusters/<CLUSTER_ID>/instances/<INSTANCE_ID>?updateMask=dataApiAccess'
        ```

        The PATCH returns a long-running operation. Wait for it to finish using
        `get_operation`, re-run `get_instance` to confirm
        `dataApiAccess=ENABLED`, and only then report the item as **Met**.
