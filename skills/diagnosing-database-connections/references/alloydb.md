# AlloyDB Connection Prerequisites

-   `service_api`: `alloydb.googleapis.com` for API calls, the Auth Proxy and
    language connectors. A direct database login need not use it.
-   `mcp_read_only_tools`: `get_cluster`, `get_instance`, `list_users`,
    `get_user`, `list_databases`, `execute_sql_read_only`, `get_operation` (for
    polling post-confirmation operations), and `list_clusters` /
    `list_instances` (only when the ID is unknown).
-   `resource_states`: Cluster and instance MUST be `READY`, and the target
    database MUST be present in `list_databases` (the AlloyDB `Database`
    resource has no `state` field).
-   `built_in_login`: For a PostgreSQL password login, check for the user in
    `list_users` as `ALLOYDB_BUILT_IN`, not an IAM database user.

## Auth Proxy and Connectors

-   `identity`: The Auth Proxy and language connectors use Application Default
    Credentials, not the account from `gcloud auth login`. These are the
    `GOOGLE_APPLICATION_CREDENTIALS` file, else the account from
    `gcloud auth application-default login`, else the service account attached
    to the VM, pod or service. Proxy flags such as `--credentials-file` override
    them. That identity needs `roles/alloydb.client` and
    `roles/serviceusage.serviceUsageConsumer`, separately from the database
    user's access. A `reauth related error` means that the user has to run
    `gcloud auth application-default login` again.
-   `ip_type`: The AlloyDB Auth Proxy uses the instance's private IP by default,
    the opposite of the Cloud SQL Auth Proxy. From outside the VPC, that usually
    times out on port 5433. Start the proxy with `--public-ip` if the instance
    has a public IP, use `--psc` for Private Service Connect, or give the
    machine a network path into the VPC. The proxy does not need the client's
    address in the authorized external networks.
-   `egress`: The proxy needs outbound TCP 5433 to the instance, and 443 to all
    addresses for `alloydb.googleapis.com`.
-   `iam_login`: Automatic IAM login needs `--auto-iam-authn` on the proxy or
    the connector's own option, such as `enable_iam_auth=True` in Python. The
    database user MUST be the proxy's own identity.
    `gcloud beta alloydb connect --auto-iam-authn` logs in as the
    `gcloud auth login` account, so Application Default Credentials MUST be for
    the same account. If context-aware access applies to the account, IAM login
    fails through the proxy and connectors, and has to connect directly.

## Direct Logins

-   `connector_enforcement`: If `clientConnectionConfig.requireConnectors` is
    `true`, the instance rejects direct connections. Connect through the Auth
    Proxy or a language connector. Turning enforcement off weakens the
    instance's security, so leave that decision to its owner.
-   `authorized_networks`: On public IP,
    `networkConfig.authorizedExternalNetworks` MUST include the client's
    address.

## IAM Database Login Only

-   `iam_auth_flag`: `alloydb.iam_authentication=on` in `databaseFlags`.
-   `iam_group`: Group login also needs `alloydb.iam_group_authentication=on`
    and `POSTGRES_15` or later, and does not work through managed connection
    pooling. A member of a group in `list_users` needs no entry of its own:
    AlloyDB creates the member's user at first login, so a missing entry is not
    a blocker. Suggest that the member log in, and do NOT propose an individual
    IAM user for them. An existing `ALLOYDB_IAM_USER` entry prevents group login
    until it is removed, because that account does not inherit the group's roles
    and privileges. Check the login roles on the group, and mark membership
    **Not yet verifiable** if you cannot read it.
-   `database_user`: Without a group, the active principal MUST exist in
    `list_users` as `ALLOYDB_IAM_USER`. Match user accounts by full email
    address, and match IAM service accounts **without** the
    `.gserviceaccount.com` suffix (for example `sa@project-id.iam`).
-   `iam_and_sql`: Check IAM login (`roles/alloydb.databaseUser` and
    `roles/serviceusage.serviceUsageConsumer`) and relevant PostgreSQL `GRANT`s.
    Mark `GRANT`s as **Not yet verifiable** if you cannot inspect them for the
    failing principal on the user's path.

## Data API Only

-   `data_api_access`: `dataApiAccess` on the instance MUST be explicitly set to
    `ENABLED`.
-   Check metadata read access (for example `roles/alloydb.viewer`) and
    `executeSql` permission (`roles/alloydb.databaseUser`). For Data Agent Kit
    SQL Editor, apply the IAM database login checks above.

> [!IMPORTANT] **AlloyDB Data API connections.** Inspect the `get_instance`
> response for `dataApiAccess`. Data Agent Kit treats a missing, unspecified, or
> disabled `dataApiAccess` field as a **required blocker even if
> `execute_sql_read_only` currently succeeds**. As of December 2026 (`gcloud`
> 596.0.1), neither the AlloyDB MCP `update_instance` tool nor `gcloud` can set
> `dataApiAccess`; do NOT claim that they can without verifying first.

## Post-Confirmation Remediation

-   Do NOT apply fixes until the user explicitly confirms in a later message.
-   **`create_user` least privilege:** Prefer official AlloyDB MCP `create_user`
    for IAM users, with explicit least-privilege `databaseRoles` named before
    confirmation (or omit `databaseRoles` when granting table-level access via
    SQL `GRANT`s afterward). Do NOT add `postgres` or `alloydbsuperuser` unless
    the user explicitly requests it.
-   **`update_instance` flag merge and impact:** AlloyDB MCP `update_instance`
    passes `database_flags` in the update mask and replaces the entire flag map.
    Merge the new or updated flag into the full `databaseFlags` map from
    `get_instance`, and show both preserved and changed flags before
    confirmation. After the user confirms, call `get_instance` again right
    before the update. If the flags no longer match the ones you showed, show
    the new map and ask again. When you propose changing
    `alloydb.iam_authentication`, warn that it restarts the instance and can
    cause brief downtime. Changing `alloydb.iam_group_authentication` does not
    restart it. Poll `get_operation` until complete and re-run `get_instance`
    before marking **Met**.
-   **`dataApiAccess` enablement (Data API connections only):** When you propose
    this, warn that `ENABLED` lets authorized users reach the instance from the
    public internet through the `executeSql` API, even if it has only a private
    IP. Present both enablement paths, which the user has to carry out:

    -   `query_settings`: Click the **Enable** button in Data Agent Kit Query
        Settings.
    -   `cloud_console`: Enable Data API on the instance in Google Cloud
        Console.

    Then re-run `get_instance` to confirm `dataApiAccess=ENABLED` before you
    report the item as **Met**.
