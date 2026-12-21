---
name: dak-connectors
description: |
  Checks which Data Agent Kit Google Cloud connectors are connected in claude.ai and tells the user exactly how to connect a missing one.
  Use when a Data Agent Kit task needs a Google Cloud tool (BigQuery, Spanner, AlloyDB, Cloud SQL, Managed Service for Apache Spark, Knowledge Catalog, Cloud Storage, Bigtable, Firestore, Dataform, Managed Airflow, or Dataflow) that is not available, when a connector call fails with an authentication or permission error (401 or 403), or when the user asks how to set up the Data Agent Kit connectors.
license: Apache-2.0
metadata:
  version: v1
  publisher: google
---

# Data Agent Kit connectors on claude.ai

The `dak-cloud` plugin talks to Google Cloud through remote MCP connectors. On
claude.ai, the plugin cannot run local tools, `gcloud`, or Application Default
Credentials, so each Google Cloud service the user wants to use must be
connected once as a connector.

## When a needed tool is missing

1.  Identify which connector the task needs from the table below.
2.  Tell the user, in one short message, which connector to connect and how (see
    "How to connect a connector"). Do not guess results or fall back to made-up
    data.
3.  After the user connects it, retry the original task.

## Connectors

Connector           | Service                          | Remote MCP server URL
:------------------ | :------------------------------- | :--------------------
`dak-bigquery`      | BigQuery                         | `https://bigquery.googleapis.com/mcp`
`dak-spanner`       | Spanner                          | `https://spanner.googleapis.com/mcp`
`dak-alloydb`       | AlloyDB for PostgreSQL           | `https://alloydb.googleapis.com/mcp`
`dak-cloudsql`      | Cloud SQL                        | `https://sqladmin.googleapis.com/mcp`
`dak-spark`         | Managed Service for Apache Spark | `https://dataproc.googleapis.com/mcp`
`dak-kc`            | Knowledge Catalog                | `https://dataplex.googleapis.com/mcp`
`dak-gcs`           | Cloud Storage                    | `https://storage.googleapis.com/storage/mcp`
`dak-bigtable`      | Bigtable (admin)                 | `https://bigtableadmin.googleapis.com/mcp`
`dak-bigtable-data` | Bigtable (data)                  | `https://bigtable.googleapis.com/mcp`
`dak-firestore`     | Firestore                        | `https://firestore.googleapis.com/mcp`
`dak-dataform`      | Dataform (us-central1)           | `https://dataform.us-central1.rep.googleapis.com/mcp`
`dak-composer`      | Managed Airflow (us-central1)    | `https://composer.us-central1.rep.googleapis.com/mcp`
`dak-dataflow`      | Dataflow (us-central1)           | `https://dataflow.us-central1.rep.googleapis.com/mcp`

## How to connect a connector

Open **Customize > Plugins > Data Agent Kit (Cloud) > Connectors** and connect
the connector. Then sign in with the Google account that has access to the
project.

*   **BigQuery**: Claude.ai provides a ready-made Google Cloud BigQuery
    connector, so sign-in works with one click.
*   **All other services**: Google sign-in needs an OAuth client. If claude.ai
    asks for an **OAuth client ID** and **OAuth client secret**:
    1.  In the Google Cloud console, go to **Google Auth Platform > Clients >
        Create client**.
    2.  Select **Web application**, and add
        `https://claude.ai/api/mcp/auth_callback` under **Authorized redirect
        URIs**.
    3.  Create the client, copy the client ID and secret, and paste them into
        the connector's **Advanced settings**. On Team and Enterprise plans, an
        admin adds these once under **Admin settings > Connectors**.

## When a connector call fails

*   **401 Unauthorized**: the connector is not signed in or the sign-in expired.
    Ask the user to reconnect it.
*   **403 Permission denied**: the signed-in account is missing IAM permissions
    on the project, or the service API is not enabled. Ask the user to check
    both in the Google Cloud console.
*   **Regional services** (Dataform, Managed Airflow, Dataflow): this plugin
    uses `us-central1`. For another region, the user adds a custom connector
    with the same URL pattern and their region.
