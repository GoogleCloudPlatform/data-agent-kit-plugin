# Cloud SQL Connection Prerequisites

-   `service_api`: `sqladmin.googleapis.com` (plus
    `secretmanager.googleapis.com` for built-in authentication; Cloud SQL MCP
    does not prove `secretmanager.googleapis.com` is enabled).
-   `mcp_read_only_tools`: `get_instance`, `list_users`, `execute_sql_readonly`
    (PostgreSQL and MySQL only, not SQL Server), `get_operation` (for polling
    post-confirmation operations), and `list_instances` (only when the instance
    ID is unknown). Cloud SQL MCP has no `list_databases` tool, so use read-only
    `gcloud sql databases list` only when an error points to a missing database.
-   `instance_state`: `state` MUST be `RUNNABLE` **and**
    `settings.activationPolicy` MUST be `ALWAYS`. Cloud SQL keeps `state` as
    `RUNNABLE` even when the owner stops the instance; a stopped instance shows
    `settings.activationPolicy: NEVER`.
-   `supported_engines`: Do NOT block read-only MCP calls (`get_instance`,
    `list_users`) on SQL Server; handle `databaseVersion` starting with
    `SQLSERVER` based on the connection surface:
    -   **Data Agent Kit IDE (SQL Editor / Query Settings):** PostgreSQL and
        MySQL only. **Cloud SQL for SQL Server is NOT supported** in Data Agent
        Kit IDE. Stop here for the IDE connection: report SQL Server being
        unsupported in Data Agent Kit IDE as the **sole blocker**, and list
        **no** fixes for `dataApiAccess`, IAM auth flags, or other settings to
        connect in the IDE. You may briefly mention that direct Cloud SQL MCP
        access supports SQL Server with the limits below.
    -   **Direct Cloud SQL MCP (`sqladmin.googleapis.com/mcp`):** SQL Server is
        supported only with built-in authentication and `execute_sql`. If the
        user is connecting directly through MCP (or asks to connect via MCP
        instead), continue checking `state: RUNNABLE` +
        `settings.activationPolicy: ALWAYS`, `settings.dataApiAccess` set to
        `ALLOW_DATA_API`, built-in user existence (IAM database auth is NOT
        supported for SQL Server), the regional Secret Manager secret version,
        and `cloudsql.instances.executeSql`. Note that `execute_sql_readonly`
        and `create_user` are NOT supported for SQL Server (`execute_sql` is
        used instead, and built-in users must be created via `gcloud` or Cloud
        Console). Do NOT call `execute_sql` during read-only diagnosis.
-   `data_api_access`: `settings.dataApiAccess` MUST be explicitly set to
    `ALLOW_DATA_API`. Treat a missing, unspecified, or `DISALLOW_DATA_API` value
    as a **confirmed unmet blocker**, never as an optional or uncertain check.

## IAM Authentication (PostgreSQL and MySQL Only)

-   `postgresql_flag`: `cloudsql.iam_authentication=on` (uses a dot).
-   `mysql_flag`: `cloudsql_iam_authentication=on` (uses underscores, NOT a
    dot).
-   `database_user`: Active principal MUST be present in `list_users` as an IAM
    user (`CLOUD_IAM_USER` for user accounts, or `CLOUD_IAM_SERVICE_ACCOUNT` for
    service accounts). Match using Cloud SQL's stored username rules so existing
    users are not reported missing:
    -   PostgreSQL `CLOUD_IAM_USER`: lowercase full email address (for example
        `user@example.com`).
    -   PostgreSQL `CLOUD_IAM_SERVICE_ACCOUNT`: email **without** the
        `.gserviceaccount.com` suffix (for example `sa@project-id.iam`).
    -   MySQL `CLOUD_IAM_USER` and `CLOUD_IAM_SERVICE_ACCOUNT`: Cloud SQL stores
        only the prefix before `@` in `name` and keeps the full address in
        `iamEmail`. Match against `iamEmail` (not full email against `name`).
-   `iam_and_sql`: Required Cloud IAM roles (for example
    `roles/cloudsql.studioUser` and `roles/cloudsql.instanceUser`) and
    in-database SQL `GRANT`s. Mark in-database `GRANT`s as **Not yet
    verifiable** if Data API, instance state, or IAM auth blocks querying.

## Built-In Authentication

-   `database_user`: Built-in user (`BUILT_IN`, or omitted `type`, which
    defaults to built-in in Cloud SQL responses) MUST exist in `list_users`. On
    MySQL, `'root'@'%'` is **NOT supported** for Data API authentication;
    recommend switching to a non-root built-in user or IAM authentication.
-   `secret_version`: Regional Secret Manager secret version in the same region
    as the Cloud SQL instance
    (`projects/<PROJECT_ID>/locations/<REGION>/secrets/<SECRET>/versions/<VERSION>`)
    MUST be `ENABLED` and accessible via `secretmanager.versions.access` (for
    example `roles/secretmanager.secretAccessor`).
-   `metadata_checks`: Cloud SQL MCP does not inspect Secret Manager. Use these
    read-only checks as needed. Pass the secret's project and `--location` to
    both commands. Without `--location`, `gcloud` targets global secrets.

    Before substituting any values, verify the exact resource path structure
    shown above and require a full match for each component:

    -   `PROJECT_ID`: `[a-z][a-z0-9-]{4,28}[a-z0-9]` or a project number
        `[0-9]+`.
    -   `REGION`: `[a-z][a-z0-9-]*[a-z0-9]` matching the instance region.
    -   `SECRET`: `[A-Za-z0-9_][A-Za-z0-9_-]{0,254}`.
    -   `VERSION`: `[0-9]+` or `[A-Za-z][A-Za-z0-9_-]{0,62}` for an alias
        (including `latest`).

    If any check fails, stop and ask the user for the correct reference. Do
    not trim or rewrite values. Keep the single quotes and the `--` separator.

    ```bash
    gcloud secrets versions describe --quiet --secret='<SECRET>' \
      --project='<PROJECT_ID>' --location='<REGION>' -- '<VERSION>'
    gcloud secrets get-iam-policy --quiet --project='<PROJECT_ID>' \
      --location='<REGION>' -- '<SECRET>'
    ```

> [!CAUTION] **Secret handling for built-in auth.** Pass any Secret Manager
> password secret version **by reference only** (via `passwordSecretVersion`).
> You MUST NOT run `gcloud secrets versions access`, read or print secret
> payload values, or invoke direct database clients such as `psql` or `mysql`.

## Post-Confirmation Remediation

-   Do NOT apply fixes until the user explicitly confirms in a later message.
-   **`create_user` least privilege (PostgreSQL and MySQL only):** Cloud SQL MCP
    `create_user` silently assigns `cloudsqlsuperuser` whenever `databaseRoles`
    is omitted **or empty (`[]`)**. When proposing `create_user`, require an
    explicit, non-empty, least-privilege `databaseRoles` list and name the exact
    roles before confirmation. If the user wants zero extra database roles, use
    `gcloud sql users create` instead (or follow with `update_user` using
    `revokeExistingRoles=true` and `databaseRoles: []` to remove non-system
    roles while preserving system roles such as `cloudsqliamuser`). For SQL
    Server, use `gcloud` or Cloud Console because MCP `create_user` is not
    supported.
-   **`update_instance` flag merge and impact:** Cloud SQL MCP `update_instance`
    replaces the entire `databaseFlags` list instead of merging server-side.
    Always read existing `settings.databaseFlags` from `get_instance`, merge the
    new or updated flag into the full list, and pass the merged list (showing
    both preserved and changed flags before confirmation). Note that flag
    updates may restart the instance and cause downtime, and that setting
    `dataApiAccess=ALLOW_DATA_API` on a private IP instance lets authorized
    users reach it via the public `executeSql` API.
-   **Verify completion:** Both `update_instance` and `create_user` return a
    long-running operation. Poll `get_operation` until it finishes and re-run
    the read-only check before marking the prerequisite **Met**.
