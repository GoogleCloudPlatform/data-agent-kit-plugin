# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Audits materialized dbt BigQuery models and their upstream dependencies.

Reads target/manifest.json (with optional --dataset fallback) and inspects live
BigQuery tables using Application Default Credentials (google-cloud-bigquery).
Reports:
  1. Table existence and 0-row gate (FAIL: ZERO_ROWS).
  2. Target PK uniqueness and upstream duplicate-grain fan-out
     (WARN: UPSTREAM_DUPLICATE_GRAIN).
  3. Row-retention ratios and numeric SUM/MIN/MAX/NULL/NaN/Inf summaries.
  4. TIMESTAMP/DATETIME -> DATE type narrowing (WARN: TYPE_NARROWING).
  5. Compact sample rows (LIMIT 3) for formula spot-checking.
"""

import argparse
import datetime
import decimal
import json
import os
import re
import sys
from typing import Any

NUMERIC_TYPES = frozenset(
    {"INT64", "INTEGER", "FLOAT64", "FLOAT", "NUMERIC", "BIGNUMERIC"}
)
FLOAT_TYPES = frozenset({"FLOAT64", "FLOAT"})
TIMESTAMP_TYPES = frozenset({"TIMESTAMP", "DATETIME"})
# Scalar types that BigQuery accepts in COUNT(DISTINCT ...).
GROUPABLE_TYPES = frozenset({
    "STRING",
    "BYTES",
    "INT64",
    "INTEGER",
    "NUMERIC",
    "BIGNUMERIC",
    "DATE",
    "DATETIME",
    "TIME",
    "TIMESTAMP",
    "BOOL",
    "BOOLEAN",
})
_UNSAFE_IDENT_CHARS = re.compile(r"[`\\\n\r]")
DEFAULT_MAX_BYTES_BILLED = 100 * 1024**3
MAX_SAMPLE_STR_LEN = 200
ID_SUFFIXES = ("_id", "_key", "_code", "_number", "_uuid")
ID_EXACT = frozenset({"id", "sku", "key", "uuid"})


def _quote_ident(ident: str) -> str:
  """Backtick-quotes a BigQuery identifier, rejecting unsafe characters."""
  if not ident or _UNSAFE_IDENT_CHARS.search(ident):
    raise ValueError(f"Unsupported BigQuery identifier: {ident!r}")
  return f"`{ident}`"


def _json_default(obj: Any) -> Any:
  """Serializes BigQuery Python client types cleanly for JSON output."""
  if isinstance(obj, decimal.Decimal):
    return float(obj)
  if isinstance(obj, (datetime.datetime, datetime.date, datetime.time)):
    return obj.isoformat()
  return str(obj)


def _strip_quotes(val: str) -> str:
  return val.strip().strip("`").strip('"').strip("'")


def _normalize_dataset(dataset: str) -> tuple[str, str]:
  """Parses 'project.dataset' or 'project:dataset' into (project, dataset)."""
  cleaned = _strip_quotes(dataset)
  # Split from the right: domain-scoped project IDs contain ':' or '.'
  # (for example 'google.com:my-proj').
  proj, sep, ds = cleaned.rpartition(".")
  if not sep or ":" in ds:
    proj, sep, ds = cleaned.rpartition(":")
  if sep and proj.strip() and ds.strip():
    return proj.strip(), ds.strip()
  raise ValueError(
      "Expected --dataset as '<project>.<dataset>' or '<project>:<dataset>',"
      f" got: {dataset}"
  )


def _relation_from_node(node: dict[str, Any]) -> str | None:
  """Extracts 'project.dataset.table' from a dbt manifest node or source."""
  db = node.get("database")
  schema = node.get("schema")
  ident = node.get("identifier") or node.get("alias") or node.get("name")
  if db and schema and ident:
    return f"{_strip_quotes(str(db))}.{_strip_quotes(str(schema))}.{_strip_quotes(str(ident))}"
  rel = node.get("relation_name")
  if rel:
    parts = [_strip_quotes(p) for p in str(rel).rsplit(".", 2)]
    if len(parts) == 3:
      return ".".join(parts)
  return None


def _is_ephemeral(node: dict[str, Any]) -> bool:
  """Returns whether a manifest node is an ephemeral (never materialized) model."""
  return (node.get("config") or {}).get("materialized") == "ephemeral"


def resolve_models_from_manifest(
    manifest_path: str,
    model_names: list[str],
    fallback_dataset: str | None = None,
    max_upstreams: int = 8,
) -> list[dict[str, Any]]:
  """Resolves target models and their direct upstream relations from manifest.json."""
  manifest: dict[str, Any] = {}
  if os.path.isfile(manifest_path):
    with open(manifest_path, "r", encoding="utf-8") as f:
      manifest = json.load(f)

  nodes = manifest.get("nodes", {})
  sources = manifest.get("sources", {})

  by_name: dict[str, tuple[str, dict[str, Any]]] = {}
  for uid, node in nodes.items():
    if node.get("resource_type") not in ("model", "snapshot", "seed"):
      continue
    name = node.get("name", "")
    alias = node.get("alias", "")
    if name:
      by_name[name] = (uid, node)
    if alias and alias not in by_name:
      by_name[alias] = (uid, node)

  resolved: list[dict[str, Any]] = []
  for mname in model_names:
    entry = by_name.get(mname)
    if entry is not None:
      uid, node = entry
      target_rel = None if _is_ephemeral(node) else _relation_from_node(node)
      upstreams: list[dict[str, str]] = []
      seen_rels: set[str] = set()
      # Ephemeral models compile to CTEs, so walk through them to the
      # materialized relations they read from.
      pending = list(node.get("depends_on", {}).get("nodes", []))
      visited: set[str] = set()
      while pending and len(upstreams) < max_upstreams:
        dep_uid = pending.pop(0)
        if dep_uid in visited:
          continue
        visited.add(dep_uid)
        dep_node = nodes.get(dep_uid) or sources.get(dep_uid)
        if not dep_node:
          continue
        if _is_ephemeral(dep_node):
          pending.extend(dep_node.get("depends_on", {}).get("nodes", []))
          continue
        dep_rel = _relation_from_node(dep_node)
        if dep_rel and dep_rel not in seen_rels:
          seen_rels.add(dep_rel)
          upstreams.append({
              "name": dep_node.get("name", dep_uid),
              "resource_type": dep_node.get("resource_type", "unknown"),
              "relation": dep_rel,
          })
      resolved.append({
          "name": mname,
          "unique_id": uid,
          "relation": target_rel,
          "upstreams": upstreams,
      })
    elif fallback_dataset:
      proj, ds = _normalize_dataset(fallback_dataset)
      resolved.append({
          "name": mname,
          "unique_id": None,
          "relation": f"{proj}.{ds}.{mname}",
          "upstreams": [],
      })
    else:
      resolved.append({
          "name": mname,
          "unique_id": None,
          "relation": None,
          "upstreams": [],
      })
  return resolved


def select_candidate_id_cols(
    schema_fields: list[tuple[str, str]], explicit_pk: list[str] | None = None
) -> list[str]:
  """Selects up to 3 candidate ID columns for grain uniqueness checks."""
  field_map = {name.lower(): name for name, _ in schema_fields}
  if explicit_pk:
    return [field_map[c.lower()] for c in explicit_pk if c.lower() in field_map]

  candidates: list[str] = []
  for name, ftype in schema_fields:
    lname = name.lower()
    if (
        ftype not in GROUPABLE_TYPES
        or ftype in TIMESTAMP_TYPES
        or ftype in ("BOOL", "BOOLEAN")
    ):
      continue
    if lname in ID_EXACT or lname.endswith(ID_SUFFIXES):
      candidates.append(name)
      if len(candidates) >= 3:
        break
  if not candidates:
    candidates = [
        name for name, ftype in schema_fields if ftype in GROUPABLE_TYPES
    ][:1]
  return candidates


def _col_alias(schema_fields: list[tuple[str, str]], name: str) -> str:
  """Returns a collision-free alias suffix ('c<index>') for a schema column.

  Indexes avoid collisions between flexible column names that differ only in
  punctuation (for example 'order-id' and 'order_id') and keep aliases short.

  Args:
    schema_fields: (name, type) pairs of the profiled table, in schema order.
    name: Column name to look up.

  Returns:
    The alias suffix, such as 'c3'.

  Raises:
    ValueError: If the column is not in the schema.
  """
  for idx, (field_name, _) in enumerate(schema_fields):
    if field_name == name:
      return f"c{idx}"
  raise ValueError(f"Column {name!r} is not in the table schema.")


def build_profile_sql(
    relation: str,
    schema_fields: list[tuple[str, str]],
    id_cols: list[str],
    composite_pk: list[str] | None = None,
    max_numeric_cols: int = 8,
    max_null_cols: int = 12,
) -> str:
  """Builds a single aggregated BigQuery SQL query to profile a table."""
  exprs = ["COUNT(*) AS _row_count"]
  if composite_pk and len(composite_pk) > 1:
    quoted_cols = [_quote_ident(c) for c in composite_pk]
    struct_cols = ", ".join(quoted_cols)
    # TO_JSON_STRING(STRUCT(NULL, ...)) is non-NULL, so drop rows with any NULL
    # key component explicitly; COUNT(DISTINCT ...) then ignores them.
    any_null = " OR ".join(f"{c} IS NULL" for c in quoted_cols)
    exprs.append(
        f"COUNT(DISTINCT IF({any_null}, NULL,"
        f" TO_JSON_STRING(STRUCT({struct_cols})))) AS _uniq_pk"
    )
  field_types = dict(schema_fields)
  for col in id_cols:
    safe_alias = _col_alias(schema_fields, col)
    distinct_expr = _quote_ident(col)
    if field_types.get(col) not in GROUPABLE_TYPES:
      # BigQuery rejects COUNT(DISTINCT ...) on FLOAT64, JSON, GEOGRAPHY, and
      # STRUCT columns, so compare their JSON encodings instead.
      # Keep SQL NULLs NULL so COUNT(DISTINCT ...) still ignores them.
      distinct_expr = (
          f"IF({distinct_expr} IS NULL, NULL, TO_JSON_STRING({distinct_expr}))"
      )
    exprs.append(f"COUNT(DISTINCT {distinct_expr}) AS _uniq_{safe_alias}")

  num_count = 0
  null_count = 0
  for name, ftype in schema_fields:
    safe_alias = _col_alias(schema_fields, name)
    col = _quote_ident(name)
    profile_numeric = ftype in NUMERIC_TYPES and num_count < max_numeric_cols
    if null_count < max_null_cols or profile_numeric:
      exprs.append(f"COUNTIF({col} IS NULL) AS _null_{safe_alias}")
      null_count += 1
    if profile_numeric:
      exprs.append(f"SUM(CAST({col} AS FLOAT64)) AS _sum_{safe_alias}")
      exprs.append(f"MIN(CAST({col} AS FLOAT64)) AS _min_{safe_alias}")
      exprs.append(f"MAX(CAST({col} AS FLOAT64)) AS _max_{safe_alias}")
      if ftype in FLOAT_TYPES:
        exprs.append(
            f"COUNTIF(IS_NAN({col}) OR IS_INF({col})) AS _badflt_{safe_alias}"
        )
      num_count += 1

  return "SELECT\n  " + ",\n  ".join(exprs) + f"\nFROM {_quote_ident(relation)}"


def detect_type_narrowing(
    target_schema: list[tuple[str, str]],
    upstream_schemas: dict[str, list[tuple[str, str]]],
) -> list[dict[str, str]]:
  """Flags target DATE columns when upstream tables have TIMESTAMP/DATETIME."""
  target_dates = [name for name, ftype in target_schema if ftype == "DATE"]
  if not target_dates:
    return []

  upstream_ts: list[tuple[str, str, str]] = []
  for up_name, fields in upstream_schemas.items():
    for col, ftype in fields:
      if ftype in TIMESTAMP_TYPES:
        upstream_ts.append((up_name, col, ftype))

  if not upstream_ts:
    return []

  warnings: list[dict[str, str]] = []
  for t_col in target_dates:
    t_tokens = {tok for tok in re.split(r"_+", t_col.lower()) if tok} - {
        "date",
        "dt",
        "at",
        "ts",
        "timestamp",
        "first",
        "last",
        "min",
        "max",
    }
    matched = []
    for up_name, u_col, u_type in upstream_ts:
      u_tokens = {tok for tok in re.split(r"_+", u_col.lower()) if tok} - {
          "date",
          "dt",
          "at",
          "ts",
          "timestamp",
      }
      if u_col.lower() == t_col.lower() or (t_tokens and (t_tokens & u_tokens)):
        matched.append(f"{up_name}.{u_col} ({u_type})")
    if matched:
      warnings.append({
          "target_column": t_col,
          "target_type": "DATE",
          "upstream_timestamps": ", ".join(matched[:4]),
      })
  return warnings


def _truncate_value(value: Any) -> Any:
  """Truncates long string values so sample rows stay compact."""
  if isinstance(value, str) and len(value) > MAX_SAMPLE_STR_LEN:
    return value[:MAX_SAMPLE_STR_LEN] + "..."
  return value


def _fetch_samples(
    client: Any, table: Any, relation: str, n: int, job_config: Any
) -> list[dict[str, Any]]:
  """Fetches n sample rows, using unbilled list_rows for physical tables."""
  if getattr(table, "table_type", None) == "TABLE" and hasattr(
      client, "list_rows"
  ):
    rows = client.list_rows(table, max_results=n)
  else:
    sql = f"SELECT * FROM {_quote_ident(relation)} LIMIT {n}"
    rows = client.query(sql, job_config=job_config).result()
  return [{k: _truncate_value(v) for k, v in dict(r).items()} for r in rows]


def profile_table(
    client: Any,
    relation: str,
    explicit_pk: list[str] | None = None,
    sample_rows: int = 0,
    job_config: Any = None,
) -> dict[str, Any]:
  """Inspects schema, row count, uniqueness, numeric stats, and sample rows."""
  table = client.get_table(relation)
  schema_fields = [
      (f.name, f.field_type.upper())
      for f in table.schema
      if getattr(f, "mode", "NULLABLE") != "REPEATED"
  ]
  id_cols = select_candidate_id_cols(schema_fields, explicit_pk=explicit_pk)
  composite_pk = (
      id_cols
      if (explicit_pk and len(explicit_pk) > 1 and len(id_cols) > 1)
      else None
  )

  sql = build_profile_sql(
      relation,
      schema_fields,
      id_cols=id_cols,
      composite_pk=composite_pk,
  )
  rows = list(client.query(sql, job_config=job_config).result())
  stats_row = dict(rows[0]) if rows else {}
  row_count = int(stats_row.get("_row_count", 0) or 0)

  uniqueness: dict[str, dict[str, Any]] = {}
  if composite_pk:
    pk_key = "+".join(composite_pk)
    uniq = int(stats_row.get("_uniq_pk", 0) or 0)
    uniqueness[pk_key] = {
        "distinct": uniq,
        "ratio": round(row_count / uniq, 2) if uniq > 0 else None,
        "is_unique": row_count == uniq,
    }
  for col in id_cols:
    safe_alias = _col_alias(schema_fields, col)
    uniq = int(stats_row.get(f"_uniq_{safe_alias}", 0) or 0)
    uniqueness[col] = {
        "distinct": uniq,
        "ratio": round(row_count / uniq, 2) if uniq > 0 else None,
        "is_unique": row_count == uniq,
    }

  numeric_stats: dict[str, dict[str, Any]] = {}
  all_null_cols: list[str] = []
  nan_inf_cols: list[str] = []
  for name, ftype in schema_fields:
    safe_alias = _col_alias(schema_fields, name)
    nulls = stats_row.get(f"_null_{safe_alias}")
    if nulls is not None and row_count > 0 and int(nulls) == row_count:
      all_null_cols.append(name)
    if ftype in NUMERIC_TYPES and f"_sum_{safe_alias}" in stats_row:
      bad_flt = int(stats_row.get(f"_badflt_{safe_alias}", 0) or 0)
      if bad_flt > 0:
        nan_inf_cols.append(name)
      numeric_stats[name] = {
          "type": ftype,
          "sum": stats_row.get(f"_sum_{safe_alias}"),
          "min": stats_row.get(f"_min_{safe_alias}"),
          "max": stats_row.get(f"_max_{safe_alias}"),
          "nulls": int(nulls) if nulls is not None else None,
          "nan_or_inf": bad_flt,
      }

  samples: list[dict[str, Any]] = []
  sample_error = None
  if sample_rows > 0 and row_count > 0:
    try:
      samples = _fetch_samples(
          client, table, relation, min(sample_rows, 10), job_config
      )
    except Exception as exc:  # pylint: disable=broad-exception-caught
      sample_error = str(exc)

  return {
      "relation": relation,
      "table_type": table.table_type,
      "row_count": row_count,
      "schema": schema_fields,
      "uniqueness": uniqueness,
      "numeric_stats": numeric_stats,
      "all_null_cols": all_null_cols,
      "nan_inf_cols": nan_inf_cols,
      "samples": samples,
      "sample_error": sample_error,
  }


def audit_model(
    client: Any,
    model_info: dict[str, Any],
    explicit_pk: list[str] | None = None,
    sample_rows: int = 3,
    job_config: Any = None,
) -> dict[str, Any]:
  """Runs all 5 audit checks on a single dbt model and its direct upstreams."""
  report: dict[str, Any] = {
      "model": model_info["name"],
      "relation": model_info["relation"],
      "findings": [],
      "target": None,
      "upstreams": [],
  }
  if not model_info["relation"]:
    report["findings"].append({
        "severity": "FAIL",
        "code": "MODEL_NOT_FOUND",
        "message": (
            f"Model '{model_info['name']}' not found in target/manifest.json "
            "and no --dataset fallback was provided."
        ),
    })
    return report

  try:
    target_prof = profile_table(
        client,
        model_info["relation"],
        explicit_pk=explicit_pk,
        sample_rows=sample_rows,
        job_config=job_config,
    )
  except Exception as exc:  # pylint: disable=broad-exception-caught
    report["findings"].append({
        "severity": "FAIL",
        "code": "TARGET_QUERY_ERROR",
        "message": (
            f"Could not inspect target `{model_info['relation']}`: {exc}"
        ),
    })
    return report

  report["target"] = target_prof
  t_rows = target_prof["row_count"]
  if t_rows == 0:
    report["findings"].append({
        "severity": "FAIL",
        "code": "ZERO_ROWS",
        "message": (
            f"Target `{model_info['relation']}` materialized 0 rows. "
            "Investigate join keys, WHERE, and HAVING filters."
        ),
    })

  for col in target_prof["nan_inf_cols"]:
    report["findings"].append({
        "severity": "FAIL",
        "code": "NAN_OR_INF",
        "message": f"Target column `{col}` contains NaN or Inf values.",
    })

  for col in target_prof["all_null_cols"]:
    report["findings"].append({
        "severity": "WARN",
        "code": "ALL_NULL_COLUMN",
        "message": f"Target column `{col}` is 100% NULL across {t_rows} rows.",
    })

  if explicit_pk:
    schema_names = {name.lower() for name, _ in target_prof["schema"]}
    for c in explicit_pk:
      if c.lower() not in schema_names:
        report["findings"].append({
            "severity": "FAIL",
            "code": "PK_COLUMN_NOT_FOUND",
            "message": f"--pk column `{c}` is not in the target schema.",
        })
    pk_key = "+".join(explicit_pk) if len(explicit_pk) > 1 else explicit_pk[0]
    for k, uinfo in target_prof["uniqueness"].items():
      if k.lower() == pk_key.lower() and not uinfo["is_unique"]:
        report["findings"].append({
            "severity": "FAIL",
            "code": "DUPLICATE_GRAIN",
            "message": (
                f"Target PK `{k}` is not unique: {t_rows} rows vs "
                f"{uinfo['distinct']} distinct ({_format_ratio(uinfo)})."
            ),
        })

  upstream_schemas: dict[str, list[tuple[str, str]]] = {}
  for up in model_info["upstreams"]:
    try:
      up_prof = profile_table(
          client, up["relation"], sample_rows=0, job_config=job_config
      )
    except Exception as exc:  # pylint: disable=broad-exception-caught
      report["upstreams"].append({
          "name": up["name"],
          "relation": up["relation"],
          "error": str(exc),
      })
      continue

    upstream_schemas[up["name"]] = up_prof["schema"]
    up_rows = up_prof["row_count"]
    retention_pct = round(100.0 * t_rows / up_rows, 2) if up_rows > 0 else None
    report["upstreams"].append({
        "name": up["name"],
        "relation": up["relation"],
        "row_count": up_rows,
        "retention_pct": retention_pct,
        "uniqueness": up_prof["uniqueness"],
        "numeric_stats": up_prof["numeric_stats"],
    })
    for col, uinfo in up_prof["uniqueness"].items():
      lcol = col.lower()
      if (
          up_rows > 0
          and not uinfo["is_unique"]
          and (lcol in ID_EXACT or lcol.endswith(ID_SUFFIXES))
      ):
        report["findings"].append({
            "severity": "WARN",
            "code": "UPSTREAM_DUPLICATE_GRAIN",
            "message": (
                f"Upstream `{up['name']}` is NOT unique on `{col}`: {up_rows}"
                f" rows vs {uinfo['distinct']} distinct"
                f" ({_format_ratio(uinfo)})."
                " Deduplicate or pre-aggregate before summing."
            ),
        })

  for nw in detect_type_narrowing(target_prof["schema"], upstream_schemas):
    report["findings"].append({
        "severity": "WARN",
        "code": "TYPE_NARROWING",
        "message": (
            f"Target column `{nw['target_column']}` is DATE while upstream has"
            f" {nw['upstream_timestamps']}. Verify DATE truncation is intended."
        ),
    })

  return report


def _format_ratio(uinfo: dict[str, Any]) -> str:
  """Formats a row-to-distinct ratio, handling all-NULL keys."""
  if uinfo["ratio"] is None:
    return "no non-NULL keys"
  return f"{uinfo['ratio']}x"


def format_report_text(reports: list[dict[str, Any]]) -> str:
  """Formats audit reports as concise, scannable plain text."""
  lines: list[str] = []
  for r in reports:
    lines.append(f"=== MODEL: {r['model']} ({r['relation']}) ===")
    target = r.get("target")
    if target:
      lines.append(
          f"  Type: {target['table_type']} | Rows: {target['row_count']}"
      )
      schema_str = ", ".join(f"{n}:{t}" for n, t in target["schema"])
      lines.append(f"  Schema: {schema_str}")
      if target["uniqueness"]:
        uniq_str = ", ".join(
            f"{k}={v['distinct']}"
            f" ({'UNIQUE' if v['is_unique'] else _format_ratio(v)})"
            for k, v in target["uniqueness"].items()
        )
        lines.append(f"  Grain: {uniq_str}")
      if target["numeric_stats"]:
        lines.append("  Numeric Stats:")
        for col, st in target["numeric_stats"].items():
          lines.append(
              f"    - {col} ({st['type']}): sum={st['sum']}, min={st['min']}, "
              f"max={st['max']}, nulls={st['nulls']}"
          )
    if r["upstreams"]:
      lines.append("  Upstreams:")
      for up in r["upstreams"]:
        if "error" in up:
          lines.append(
              f"    - {up['name']} ({up['relation']}): ERROR {up['error']}"
          )
        else:
          retention = (
              f"{up['retention_pct']}%"
              if up["retention_pct"] is not None
              else "N/A"
          )
          lines.append(
              f"    - {up['name']} ({up['relation']}): rows={up['row_count']} "
              f"(target retention={retention})"
          )
    if r["findings"]:
      lines.append("  Findings:")
      for f in r["findings"]:
        lines.append(f"    [{f['severity']}] {f['code']}: {f['message']}")
    else:
      lines.append("  Findings: NONE (all automated checks passed)")
    if target and target.get("sample_error"):
      lines.append(f"  Sample Rows: ERROR {target['sample_error']}")
    if target and target["samples"]:
      lines.append("  Sample Rows:")
      lines.append(
          json.dumps(target["samples"], default=_json_default, indent=2)
      )
  return "\n".join(lines)


def _has_fail_finding(report: dict[str, Any]) -> bool:
  """Returns whether a model report contains any FAIL-severity finding."""
  return any(f["severity"] == "FAIL" for f in report["findings"])


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
  """Parses command-line arguments for the audit script."""
  parser = argparse.ArgumentParser(
      description=(
          "Audit materialized dbt BigQuery models for 0-row outputs, upstream "
          "duplicate-grain fan-out, row retention, numeric stats, "
          "TIMESTAMP->DATE type narrowing, and sample rows."
      )
  )
  parser.add_argument(
      "--project-dir",
      default=".",
      help="Path to the dbt project directory containing target/manifest.json.",
  )
  parser.add_argument(
      "--models",
      required=True,
      help="Comma-separated list of dbt model names to audit.",
  )
  parser.add_argument(
      "--dataset",
      default=None,
      help=(
          "Fallback BigQuery '<project>.<dataset>' if a model is absent from"
          " manifest.json."
      ),
  )
  parser.add_argument(
      "--project",
      default=None,
      help=(
          "GCP project for BigQuery jobs (default: the --dataset project, then"
          " the first target relation's project, then the ADC default)."
      ),
  )
  parser.add_argument(
      "--pk",
      default=None,
      help=(
          "Optional comma-separated primary key column(s) to check for"
          " uniqueness."
      ),
  )
  parser.add_argument(
      "--sample-rows",
      type=int,
      default=3,
      help=(
          "Number of sample rows to print per target model (default: 3, max:"
          " 10)."
      ),
  )
  parser.add_argument(
      "--max-upstreams",
      type=int,
      default=8,
      help="Maximum direct upstream tables to profile per model (default: 8).",
  )
  parser.add_argument(
      "--max-bytes-billed",
      type=int,
      default=DEFAULT_MAX_BYTES_BILLED,
      help=(
          "Per-query BigQuery bytes-billed cap; queries over the cap fail "
          "instead of running (default: 100 GiB, 0 disables the cap)."
      ),
  )
  parser.add_argument(
      "--json",
      action="store_true",
      help="Emit machine-readable JSON output.",
  )
  return parser.parse_args(argv)


def _import_bigquery() -> Any:
  """Imports google.cloud.bigquery lazily so --help works without it."""
  from google.cloud import bigquery  # pylint: disable=g-import-not-at-top

  return bigquery


def _client_project(
    args: argparse.Namespace, resolved: list[dict[str, Any]]
) -> str | None:
  """Picks the project for BigQuery jobs, falling back to the ADC default."""
  if args.project:
    return args.project
  if args.dataset:
    return _normalize_dataset(args.dataset)[0]
  for m in resolved:
    if m["relation"]:
      return m["relation"].rsplit(".", 2)[0]
  return None


def main(argv: list[str] | None = None) -> int:
  """Runs the audit and returns 0 (pass), 1 (FAIL), 2 (no library) or 3."""
  try:
    args = parse_args(argv)
  except SystemExit as exc:
    # argparse exits 0 for --help and 2 for usage errors; map usage errors to
    # 3 so that 2 always means google-cloud-bigquery is missing.
    return 0 if exc.code in (0, None) else 3
  model_names = [m.strip() for m in args.models.split(",") if m.strip()]
  if not model_names:
    print("ERROR: --models must list at least one model.", file=sys.stderr)
    return 3
  explicit_pk = (
      [c.strip() for c in args.pk.split(",") if c.strip()] if args.pk else None
  )
  manifest_path = os.path.join(args.project_dir, "target", "manifest.json")
  if not os.path.isfile(manifest_path) and not args.dataset:
    print(
        f"ERROR: {manifest_path} not found. Run dbt compile/run first, fix "
        "--project-dir, or pass --dataset.",
        file=sys.stderr,
    )
    return 3
  try:
    resolved = resolve_models_from_manifest(
        manifest_path=manifest_path,
        model_names=model_names,
        fallback_dataset=args.dataset,
        max_upstreams=args.max_upstreams,
    )
  except (OSError, ValueError) as exc:
    print(f"ERROR: could not resolve models: {exc}", file=sys.stderr)
    return 3

  try:
    bigquery = _import_bigquery()
  except ImportError:
    print(
        "ERROR: google-cloud-bigquery is not installed in this Python "
        "environment. Run with the dbt Python environment or use BigQuery MCP "
        "tools directly.",
        file=sys.stderr,
    )
    return 2

  try:
    client = bigquery.Client(project=_client_project(args, resolved))
  except Exception as exc:  # pylint: disable=broad-exception-caught
    print(f"ERROR: could not create BigQuery client: {exc}", file=sys.stderr)
    return 3
  job_config = bigquery.QueryJobConfig(
      maximum_bytes_billed=args.max_bytes_billed or None,
      labels={"tool": "dbt_bigquery_audit"},
  )
  reports = [
      audit_model(
          client,
          m,
          explicit_pk=explicit_pk,
          sample_rows=args.sample_rows,
          job_config=job_config,
      )
      for m in resolved
  ]

  if args.json:
    print(json.dumps(reports, default=_json_default, indent=2))
  else:
    print(format_report_text(reports))

  if reports and all(
      any(f["code"] == "TARGET_QUERY_ERROR" for f in r["findings"])
      for r in reports
  ):
    # No target could be queried: most likely an auth or permission problem.
    return 3
  has_fail = any(_has_fail_finding(r) for r in reports)
  return 1 if has_fail else 0


if __name__ == "__main__":
  sys.exit(main())
