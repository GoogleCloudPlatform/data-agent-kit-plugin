# Spanner Connection Prerequisites

-   `service_api`: `spanner.googleapis.com` (inferred as enabled when
    `get_instance` or `list_databases` succeeds; do NOT run a redundant
    `gcloud services list`).
-   `mcp_read_only_tools`: `get_instance`, `list_databases`, `get_database_ddl`,
    `create_session`, `execute_sql_readonly`, and `list_instances` (only when
    the instance ID is unknown). Treat `create_session` as read-only when used
    for read-only querying.
-   `resource_states`: Instance and target database MUST be `READY`.
-   `iam_roles`: Failing principal (active user or impersonated service account)
    needs required IAM roles, such as `roles/spanner.viewer` plus
    `roles/spanner.databaseReader` or `roles/spanner.databaseUser`, including
    `spanner.sessions.create`. Check `gcloud spanner databases get-iam-policy`,
    `gcloud spanner instances get-iam-policy`, or
    `gcloud projects get-iam-policy` (read-only) when MCP returns
    `PERMISSION_DENIED` or when the failing principal differs from the MCP
    caller (if IAM policy cannot be read, mark the principal's IAM roles **Not
    yet verifiable**).
-   `fgac`: If `get_database_ddl` contains `CREATE ROLE` statements or
    Fine-Grained Access Control (FGAC) is enabled, check
    `spanner.databases.useRoleBasedAccess` and the required database role
    `GRANT`s (mark role-level access as **Not yet verifiable** if you cannot
    inspect IAM role conditions or query the database).
-   `oauth_scopes`: Valid OAuth Spanner scopes MUST be present on the caller's
    credentials (for example `spanner.admin`, `spanner.data`, or
    `cloud-platform`). Distinguish scope errors from IAM denials:
    -   If the error reports insufficient scopes (for example
        `ACCESS_TOKEN_SCOPE_INSUFFICIENT` or "Request had insufficient
        authentication scopes"), mark OAuth scopes as **Not met**.
    -   If the error is an explicit IAM permission denial (for example
        `Caller does not have permission 'spanner.sessions.create'`), the
        token already passed the OAuth scope check for that RPC (such as
        `spanner.data` or `cloud-platform` for `CreateSession`).
    -   Because MCP responses do not expose the full scope list, do NOT claim
        unexercised scopes (such as `spanner.admin`) are verified solely from
        MCP responses; mark unexercised or ambiguous scopes as **Not yet
        verifiable**.

## Post-Confirmation Remediation

-   Propose exact least-privilege IAM binding updates (and FGAC `GRANT` or role
    binding steps if applicable) on the project, instance, or database for the
    active principal or impersonated service account.
-   Do NOT apply IAM or database changes until the user explicitly confirms in a
    later message.
