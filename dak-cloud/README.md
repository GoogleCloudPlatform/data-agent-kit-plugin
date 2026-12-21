# Data Agent Kit (Cloud) for claude.ai

`dak-cloud` is the claude.ai build of Data Agent Kit. It contains:

*   Data Agent Kit skills.
*   Remote Google Cloud MCP connectors (no local processes, hooks, or
    Application Default Credentials).

For Claude Code and the CLI, install the full `dak` plugin instead.

## Install on claude.ai

Pick one:

*   **From the marketplace**: in claude.ai, open **Customize > Plugins**, add
    this repository as a marketplace, and install **dak-cloud**.
*   **From a local folder**: upload this `dak-cloud` folder (or a zip of it) as
    a plugin.

To include all Data Agent Kit skills in a local upload, copy them in first:

```sh
cp -r skills/* dak-cloud/skills/
```

## How connectors authenticate

Each connector is a remote Google Cloud MCP server with a `headersHelper`:

*   **Claude Code**: runs
    `node mcp/bin/mcp_proxy_bundle.cjs --print-headers <url>` on your machine,
    which prints an access token from your local credentials (gcloud
    Application Default Credentials, including service account impersonation).
    Copy the helper into the plugin folder for a local install:

    ```sh
    mkdir -p dak-cloud/mcp/bin && cp mcp/bin/mcp_proxy_bundle.cjs dak-cloud/mcp/bin/
    ```

*   **claude.ai**: cannot run local commands, so it connects each server as a
    connector that you sign in to.

## Connect the Google Cloud connectors

After installing, open the plugin's **Connectors** tab and connect each service
you use. BigQuery signs in with one click. Other services might ask for an OAuth
client ID and secret; see `skills/dak-connectors/SKILL.md` for the connector
list and setup steps.
