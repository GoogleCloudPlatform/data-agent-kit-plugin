---
name: dak-studio
description: Shows Google Cloud data to the user as interactive views instead of plain text, using the Data Agent Kit Studio MCP server (`dak-studio`) - an interactive BigQuery results grid with charts and CSV export, table schema cards, a recent-jobs monitor, a connection card, and a side-pane Data Explorer for browsing datasets and tables. Use whenever the user wants to see, explore, compare, chart, or browse BigQuery data, inspect what a table looks like, check which queries ran or failed, or confirm which project and account they are using. Prefer `run_sql` over a text-only `execute_sql` when results are for a human to look at. Don't use for data the agent only needs for its own reasoning, or for non-BigQuery services.
license: Apache-2.0
metadata:
  version: v1
  publisher: google
---

# Data Agent Kit Studio

The `dak-studio` MCP server renders its tool results as interactive UI (MCP
Apps) in agents that support it, such as Antigravity. Each tool also returns a
plain-text summary, so it works in text-only agents too.

## When to use which tool

User intent                                                         | Tool
------------------------------------------------------------------- | ----
"Show me…", "chart…", "compare…", any result a human will look at   | `run_sql`
"What does table X look like?", "what columns…", "how big is…"      | `describe_table`
"What ran recently?", "why did my query fail?", "find slow queries" | `list_jobs`
"Which project/account am I using?", auth or permission errors      | `show_connection`
"Let me browse…", "what data do I have?", open-ended exploration    | `open_data_explorer`

Rules of thumb:

1.  Use `run_sql` when the user asked to see data. Use the BigQuery MCP server's
    `execute_sql` when only you need the data (for example to compute an
    intermediate value or validate an assumption).
2.  `run_sql` returns the first rows as text. Use them to write your summary,
    but don't paste the whole table back into the chat: the user already sees an
    interactive grid with sorting, filtering, charts and CSV export.
3.  Give `run_sql` a short `title` ("Revenue by region, last 30 days") so the
    result card is self-explanatory.
4.  Keep result sets human-sized. Aggregate or `LIMIT` in SQL; the view holds at
    most 1000 rows (default 200).
5.  `open_data_explorer` opens in the side pane and stays open; call it once,
    then answer follow-up questions with the other tools. Pass `dataset` and
    `table` to focus it on something specific.
6.  Buttons in the views can send you messages ("Explain", "Ask agent to fix",
    "Debug with agent", "Profile") or attach context (schemas, rows, jobs) to
    the user's next message. Treat those like any other user request.

## Project and credentials

All tools default to the project configured by `dak-setup`
(`~/.config/data-agent-kit/config.json`) and authenticate with gcloud
Application Default Credentials. Pass `project` to query another project without
changing the configuration. If a tool reports an authentication error, call
`show_connection` and, if needed, run the `dak-setup` skill.
