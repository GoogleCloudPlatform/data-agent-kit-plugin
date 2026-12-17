# Cloud SQL Connection Prerequisites

-   `service_api`: `sqladmin.googleapis.com` for Admin API calls, the Auth Proxy
    and language connectors. A direct database login need not use it.
-   `mcp_read_only_tools`: `get_instance`, `list_users`, `execute_sql_readonly`
    (PostgreSQL and MySQL only, not SQL Server), `get_operation` (for polling
    post-confirmation operations), and `list_instances` (only when the instance
    ID is unknown). Cloud SQL MCP has no `list_databases` tool, so use read-only
    `gcloud sql databases list` only when an error points to a missing database.
-   `instance_state`: `state` MUST be `RUNNABLE` **and**
    `settings.activationPolicy` MUST be `ALWAYS`. Cloud SQL keeps `state` as
    `RUNNABLE` even when the owner stops the instance; a stopped instance shows
    `settings.activationPolicy: NEVER`.

## Auth Proxy and Connectors

-   `identity`: The Auth Proxy and language connectors use Application Default
    Credentials, not the account from `gcloud auth login`. These are the
    `GOOGLE_APPLICATION_CREDENTIALS` file, else the account from
    `gcloud auth application-default login`, else the service account attached
    to the VM, pod or service. Proxy flags such as `--credentials-file` or
    `--impersonate-service-account` override them. That identity needs
    `roles/cloudsql.client`, separately from the database user's access. An
    impersonated service account also needs
    `roles/serviceusage.serviceUsageConsumer`.
-   `ip_type`: The Auth Proxy uses the instance's public IP by default. If there
    is none, it fails with `instance does not have IP of type "PUBLIC"`. Start
    it with `--private-ip`, or `--psc` for Private Service Connect, instead of
    enabling public IP. Private IP also needs a network path from the proxy's
    machine to the VPC; the proxy does not provide one. The proxy does not need
    the client's address in `authorizedNetworks`.
-   `egress`: The proxy needs outbound TCP 3307 to the instance, and 443 to all
    addresses because `sqladmin.googleapis.com` has no fixed IP address.
-   `iam_login`: Automatic IAM login needs `--auto-iam-authn` on the proxy
    (`-enable_iam_login` in version 1) or the connector's own option, such as
    `enable_iam_auth=True` in Python. The database user MUST be the proxy's own
    identity. `gcloud sql connect --auto-iam-authn` logs in as the
    `gcloud auth login` account, so Application Default Credentials MUST be for
    the same account. If context-aware access applies to the account, IAM login
    fails through the proxy and connectors, and has to connect directly.
-   `mysql_8_4`: Through the proxy, clients of MySQL 8.4 and later MUST use TCP,
    not a Unix socket, and need `--get-server-public-key`
    (`allowPublicKeyRetrieval=true` in JDBC).
-   `connection_test`: To check the network path and Application Default
    Credentials without a database login, run
    `gcloud sql connect '<INSTANCE>' --project='<PROJECT_ID>'
    --run-connection-test` in the client's runtime, with `--private-ip` or
    `--psc` if the user's proxy has it. It needs `gcloud` 554.0.0 or later,
    `cloud-sql-proxy` and the database client. It does not test a proxy that
    runs with other credentials.

## Direct Logins

-   `connector_enforcement`: If `settings.connectorEnforcement` is `REQUIRED`,
    the instance rejects every direct connection, even from
    `authorizedNetworks`. Connect through the Auth Proxy or a language
    connector. Turning enforcement off weakens the instance's security, so leave
    that decision to its owner.
-   `authorized_networks`: On public IP,
    `settings.ipConfiguration.authorizedNetworks` MUST include the client's
    address. On private IP, only addresses outside RFC 1918 need this.

## Data API Only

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
-   `iam_group`: `list_users` shows a group as `CLOUD_IAM_GROUP`. A member of a
    group whose `iamStatus` is `ACTIVE` needs no entry of its own: Cloud SQL
    creates the member's user (`CLOUD_IAM_GROUP_USER` or
    `CLOUD_IAM_GROUP_SERVICE_ACCOUNT`) at first login, so a missing entry is not
    a blocker. Suggest that the member log in, and do NOT propose an individual
    IAM user for them. An existing `CLOUD_IAM_USER` or
    `CLOUD_IAM_SERVICE_ACCOUNT` entry prevents group login until it is removed,
    because that account does not inherit the group's roles and privileges.
    Check the login role on the group, and mark membership **Not yet
    verifiable** if you cannot read it. For a PostgreSQL read replica, the first
    login MUST be on the primary.
-   `database_user`: Without a group, the active principal MUST be present in
    `list_users` as an IAM user (`CLOUD_IAM_USER` for user accounts, or
    `CLOUD_IAM_SERVICE_ACCOUNT` for service accounts). Match using Cloud SQL's
    stored username rules so existing users are not reported missing:
    -   PostgreSQL `CLOUD_IAM_USER`: lowercase full email address (for example
        `user@example.com`).
    -   PostgreSQL `CLOUD_IAM_SERVICE_ACCOUNT`: email **without** the
        `.gserviceaccount.com` suffix (for example `sa@project-id.iam`).
    -   MySQL `CLOUD_IAM_USER` and `CLOUD_IAM_SERVICE_ACCOUNT`: Cloud SQL stores
        only the prefix before `@` in `name` and keeps the full address in
        `iamEmail`. Match against `iamEmail` (not full email against `name`).
-   `iam_and_sql`: Check IAM database login (`roles/cloudsql.instanceUser`),
    Data API execution **only for Data API connections** (for example
    `roles/cloudsql.studioUser`), and relevant in-database SQL `GRANT`s. Mark
    `GRANT`s as **Not yet verifiable** if you cannot inspect them for the
    failing principal on the user's path.

## Built-In Authentication

-   `database_user`: Built-in user (`BUILT_IN`, or omitted `type`, which
    defaults to built-in in Cloud SQL responses) MUST exist in `list_users`.

### Built-In Authentication via Data API Only

-   On MySQL, `'root'@'%'` is **NOT supported** for Data API authentication;
    recommend switching to a non-root built-in user or IAM authentication.
-   `service_api`: `secretmanager.googleapis.com` (not proven by Cloud SQL MCP).
-   `secret_version`: Regional Secret Manager secret version in the same region
    as the Cloud SQL instance
    (`projects/<PROJECT_ID>/locations/<REGION>/secrets/<SECRET>/versions/<VERSION>`)
    MUST be `ENABLED` and accessible via `secretmanager.versions.access` (for
    example `roles/secretmanager.secretAccessor`).
-   `metadata_checks`: Cloud SQL MCP does not inspect Secret Manager. Use these
    read-only checks as needed. For a regional secret, `gcloud` needs both
    `--location` and the regional endpoint. Without the endpoint it fails with
    `INVALID_ARGUMENT`, which says nothing about the secret. Set the endpoint in
    each command as shown. Do NOT use `gcloud config set`, which would also
    redirect the user's other commands.

    Before substituting any values, verify the exact resource path structure
    shown above and require a full match for each component:

    -   `PROJECT_ID`: `[a-z][a-z0-9-]{4,28}[a-z0-9]` or a project number
        `[0-9]+`.
    -   `REGION`: `[a-z][a-z0-9-]*[a-z0-9]` matching the instance region.
    -   `SECRET`: `[A-Za-z0-9_][A-Za-z0-9_-]{0,254}`.
    -   `VERSION`: `[0-9]+` or `[A-Za-z][A-Za-z0-9_-]{0,62}` for an alias
        (including `latest`).

    If any check fails, stop and ask the user for the correct reference. Do not
    trim or rewrite values. Keep the single quotes and the `--` separator.

    ```bash
    CLOUDSDK_API_ENDPOINT_OVERRIDES_SECRETMANAGER='https://secretmanager.<REGION>.rep.googleapis.com/' \
      gcloud secrets versions describe --quiet --secret='<SECRET>' \
      --project='<PROJECT_ID>' --location='<REGION>' -- '<VERSION>'
    CLOUDSDK_API_ENDPOINT_OVERRIDES_SECRETMANAGER='https://secretmanager.<REGION>.rep.googleapis.com/' \
      gcloud secrets get-iam-policy --quiet --project='<PROJECT_ID>' \
      --location='<REGION>' -- '<SECRET>'
    ```

> [!CAUTION] **Secret handling for the Data API.** Pass any Secret Manager
> password secret version **by reference only** (via `passwordSecretVersion`).
> You MUST NOT run `gcloud secrets versions access` or read or print secret
> payload values. A `psql` or `mysql` login takes a different path, so it does
> not test a Data API connection.

## Post-Confirmation Remediation

-   Do NOT apply fixes until the user explicitly confirms in a later message.
-   **`create_user` roles (PostgreSQL and MySQL only):** Logging in never needs
    `cloudsqlsuperuser`. Do NOT suggest it, and do NOT report it as a problem on
    an existing user. Grant it only if the user asks for an admin user. It is
    often the default, so always name the roles that the new user will have
    before confirmation:
    -   MCP `create_user` assigns it whenever `databaseRoles` is omitted or
        empty (`[]`). Pass explicit, least-privilege roles that already exist.
    -   For an IAM user with no extra roles, use `gcloud sql users create`.
    -   A built-in user created without roles starts with `cloudsqlsuperuser`.
        To create one with no extra roles:
        -   **Data API, or the password is already in a regional secret:** call
            `create_user` with `passwordSecretVersion`, then `update_user` with
            `revokeExistingRoles=true` and `databaseRoles: []`.
        -   **Any other connection:** `create_user` fails without that secret,
            and the connection does not need one. Have the user create the
            account with a password, in Cloud Console or by running
            `gcloud sql users create` themselves. Then remove its roles with the
            command below.
        -   Never omit the password. Without a password policy, MySQL accepts
            that, and anyone who can reach the instance can then log in as the
            new user.
    -   **MySQL built-in users:** grant and revoke roles with
        `gcloud sql users assign-roles`, not with `update_user`. That tool
        ignores `host`, so use it only if the host is blank in `list_users`, as
        it is after MCP `create_user`.
    -   To remove a built-in user's roles with `gcloud`, run the command below.
        On MySQL, take `--host` from `list_users`. On PostgreSQL, leave it out.
        Without `--project`, `gcloud` can change an instance in another project.
        Keep the single quotes and the `--` separator, because usernames can
        contain shell characters. If a value contains a single quote, stop and
        ask the user.

        ```bash
        gcloud sql users assign-roles --project='<PROJECT_ID>' \
          --instance='<INSTANCE>' --type=BUILT_IN --host='<HOST>' \
          --revoke-existing-roles -- '<USER>'
        ```

    -   MySQL 5.6 and 5.7 have no database roles, and new built-in users get the
        same privileges as `root`. Limit them with SQL `GRANT` and `REVOKE`.
    -   For SQL Server, use `gcloud` or Cloud Console because MCP `create_user`
        is not supported.
-   **`update_instance` flag merge and impact:** Cloud SQL MCP `update_instance`
    replaces the entire `databaseFlags` list instead of merging server-side.
    Merge the new or updated flag into the full `settings.databaseFlags` list
    from `get_instance`, and show both preserved and changed flags before
    confirmation. After the user confirms, call `get_instance` again right
    before the update. If the flags no longer match the ones you showed, show
    the new list and ask again. Change flags and `dataApiAccess` in one call.
    Note that flag updates may restart the instance and cause downtime, and that
    setting `dataApiAccess=ALLOW_DATA_API` on a private IP instance lets
    authorized users reach it via the public `executeSql` API.
-   **Verify completion:** `update_instance`, `create_user` and `update_user`
    return a long-running operation. Poll `get_operation` until it finishes and
    re-run the read-only check before marking the prerequisite **Met**.
