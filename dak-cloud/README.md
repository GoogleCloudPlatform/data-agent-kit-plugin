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

## Connect the Google Cloud connectors

After installing, open the plugin's **Connectors** tab and connect each
service you use. BigQuery signs in with one click. Other services might ask for
an OAuth client ID and secret; see `skills/dak-connectors/SKILL.md` for the
connector list and setup steps.
