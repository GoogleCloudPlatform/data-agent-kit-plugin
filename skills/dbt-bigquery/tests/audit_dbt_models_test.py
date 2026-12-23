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
"""Unit tests for dbt_bigquery/scripts/audit_dbt_models.py."""

import datetime
import decimal
import json
import os
import shutil
import sys
import tempfile
from typing import Any
import unittest
from unittest import mock

sys.path.insert(
    0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../scripts"))
)
# pylint: disable=g-import-not-at-top
import audit_dbt_models


class _FakeField:

  def __init__(self, name: str, field_type: str):
    self.name = name
    self.field_type = field_type


class _FakeTable:

  def __init__(self, fields: list[tuple[str, str]], table_type: str = "TABLE"):
    self.schema = [_FakeField(n, t) for n, t in fields]
    self.table_type = table_type


class _FakeQueryJob:

  def __init__(self, rows: list[dict[str, Any]]):
    self._rows = rows

  def result(self):
    return self._rows


_STAT_PREFIXES = ("_uniq_", "_null_", "_sum_", "_min_", "_max_", "_badflt_")


def _index_aliases(table: _FakeTable, row: dict[str, Any]) -> dict[str, Any]:
  """Rewrites readable fixture keys (`_null_<col>`) to `_null_c<index>`."""
  names = [f.name for f in table.schema]
  out = {}
  for key, value in row.items():
    for prefix in _STAT_PREFIXES:
      col = key[len(prefix) :]
      if key.startswith(prefix) and col in names:
        key = f"{prefix}c{names.index(col)}"
        break
    out[key] = value
  return out


class _FakeBQClient:

  def __init__(
      self,
      tables: dict[str, _FakeTable],
      profile_rows: dict[str, list[dict[str, Any]]],
      sample_rows: dict[str, list[dict[str, Any]]] | None = None,
  ):
    self._tables = tables
    self._profile_rows = profile_rows
    self._sample_rows = sample_rows or {}
    self.queries: list[str] = []
    self.list_rows_calls: list[str] = []

  def get_table(self, relation: str) -> _FakeTable:
    if relation not in self._tables:
      raise RuntimeError(f"Not found: {relation}")
    return self._tables[relation]

  def list_rows(self, table: _FakeTable, max_results: int):
    rel = next(r for r, t in self._tables.items() if t is table)
    self.list_rows_calls.append(rel)
    return self._sample_rows.get(rel, [])[:max_results]

  def query(self, sql: str, job_config: Any = None) -> _FakeQueryJob:
    del job_config  # Unused by the fake.
    self.queries.append(sql)
    for rel, rows in self._sample_rows.items():
      if f"FROM `{rel}` LIMIT" in sql:
        return _FakeQueryJob(rows)
    for rel, rows in self._profile_rows.items():
      if f"FROM `{rel}`" in sql:
        rows = [_index_aliases(self._tables[rel], row) for row in rows]
        # Every canned stat must be a real projection alias of the query.
        for row in rows:
          for alias in row:
            if f" AS {alias}" not in sql:
              raise AssertionError(f"{alias} not projected in:\n{sql}")
        return _FakeQueryJob(rows)
    return _FakeQueryJob([])


class AuditDbtModelsTest(unittest.TestCase):

  def test_resolve_models_from_manifest_and_fallback(self):
    manifest = {
        "nodes": {
            "model.proj.fct_orders": {
                "resource_type": "model",
                "name": "fct_orders",
                "alias": "fct_orders",
                "database": "my-proj",
                "schema": "my_ds",
                "depends_on": {
                    "nodes": [
                        "model.proj.int_orders",
                        "source.proj.raw.customers",
                    ]
                },
            },
            "model.proj.int_orders": {
                "resource_type": "model",
                "name": "int_orders",
                "alias": "int_orders",
                "database": "my-proj",
                "schema": "base_ds",
            },
        },
        "sources": {
            "source.proj.raw.customers": {
                "resource_type": "source",
                "name": "customers",
                "identifier": "CUSTOMERS",
                "database": "my-proj",
                "schema": "raw_ds",
            }
        },
    }
    with tempfile.TemporaryDirectory() as tmpdir:
      mpath = os.path.join(tmpdir, "manifest.json")
      with open(mpath, "w", encoding="utf-8") as f:
        json.dump(manifest, f)

      resolved = audit_dbt_models.resolve_models_from_manifest(
          mpath, ["fct_orders", "adhoc_model"], fallback_dataset="my-proj:fb_ds"
      )
      self.assertEqual(len(resolved), 2)
      self.assertEqual(resolved[0]["relation"], "my-proj.my_ds.fct_orders")
      self.assertEqual(len(resolved[0]["upstreams"]), 2)
      self.assertEqual(
          resolved[0]["upstreams"][0]["relation"], "my-proj.base_ds.int_orders"
      )
      self.assertEqual(
          resolved[0]["upstreams"][1]["relation"], "my-proj.raw_ds.CUSTOMERS"
      )
      self.assertEqual(resolved[1]["relation"], "my-proj.fb_ds.adhoc_model")

  def test_detect_type_narrowing(self):
    target_schema = [
        ("customer_id", "STRING"),
        ("first_event_date", "DATE"),
        ("birth_date", "DATE"),
    ]
    upstream_schemas = {
        "stg_events": [
            ("event_id", "STRING"),
            ("event_at", "TIMESTAMP"),
            ("created_at", "DATETIME"),
        ]
    }
    warnings = audit_dbt_models.detect_type_narrowing(
        target_schema, upstream_schemas
    )
    self.assertEqual(len(warnings), 1)
    self.assertEqual(warnings[0]["target_column"], "first_event_date")
    self.assertIn(
        "stg_events.event_at (TIMESTAMP)", warnings[0]["upstream_timestamps"]
    )

  def test_detect_type_narrowing_ignores_empty_underscore_tokens(self):
    warnings = audit_dbt_models.detect_type_narrowing(
        [("_foo_date", "DATE"), ("_order_date", "DATE")],
        {"up": [("_bar_ts", "TIMESTAMP"), ("_order_ts", "TIMESTAMP")]},
    )
    self.assertEqual([w["target_column"] for w in warnings], ["_order_date"])
    self.assertEqual(
        warnings[0]["upstream_timestamps"], "up._order_ts (TIMESTAMP)"
    )

  def test_audit_model_catches_fanout_narrowing_and_samples(self):
    tables = {
        "p.ds.fct_summary": _FakeTable([
            ("customer_id", "STRING"),
            ("first_order_date", "DATE"),
            ("total_rev", "NUMERIC"),
            ("score", "FLOAT64"),
        ]),
        "p.base.int_orders": _FakeTable([
            ("order_id", "STRING"),
            ("order_at", "TIMESTAMP"),
            ("amount", "NUMERIC"),
        ]),
    }
    profile_rows = {
        "p.ds.fct_summary": [{
            "_row_count": 100,
            "_uniq_customer_id": 100,
            "_null_customer_id": 0,
            "_null_first_order_date": 0,
            "_null_total_rev": 0,
            "_null_score": 0,
            "_sum_total_rev": 50000.0,
            "_min_total_rev": 10.0,
            "_max_total_rev": 2000.0,
            "_sum_score": 50.0,
            "_min_score": 0.1,
            "_max_score": 0.9,
            "_badflt_score": 0,
        }],
        "p.base.int_orders": [{
            "_row_count": 1300,
            "_uniq_order_id": 100,
            "_null_order_id": 0,
            "_null_order_at": 0,
            "_null_amount": 0,
            "_sum_amount": 650000.0,
            "_min_amount": 10.0,
            "_max_amount": 2000.0,
        }],
    }
    sample_rows = {
        "p.ds.fct_summary": [{
            "customer_id": "c1",
            "first_order_date": datetime.date(2025, 1, 1),
            "total_rev": decimal.Decimal("123.45"),
            "score": 0.75,
        }]
    }
    client = _FakeBQClient(tables, profile_rows, sample_rows)
    model_info = {
        "name": "fct_summary",
        "unique_id": "model.p.fct_summary",
        "relation": "p.ds.fct_summary",
        "upstreams": [{
            "name": "int_orders",
            "resource_type": "model",
            "relation": "p.base.int_orders",
        }],
    }
    report = audit_dbt_models.audit_model(
        client, model_info, explicit_pk=["customer_id"], sample_rows=1
    )
    codes = {f["code"] for f in report["findings"]}
    self.assertIn("UPSTREAM_DUPLICATE_GRAIN", codes)
    self.assertIn("TYPE_NARROWING", codes)
    self.assertNotIn("ZERO_ROWS", codes)

    rendered = audit_dbt_models.format_report_text([report])
    self.assertIn("UPSTREAM_DUPLICATE_GRAIN", rendered)
    self.assertIn("13.0x", rendered)
    self.assertIn("123.45", rendered)

  def test_audit_model_catches_zero_rows(self):
    tables = {
        "p.ds.empty_mart": _FakeTable([("id", "STRING"), ("val", "FLOAT64")]),
    }
    profile_rows = {
        "p.ds.empty_mart": [{
            "_row_count": 0,
            "_uniq_id": 0,
            "_null_id": 0,
            "_null_val": 0,
            "_sum_val": None,
            "_min_val": None,
            "_max_val": None,
            "_badflt_val": 0,
        }]
    }
    client = _FakeBQClient(tables, profile_rows)
    model_info = {
        "name": "empty_mart",
        "unique_id": None,
        "relation": "p.ds.empty_mart",
        "upstreams": [],
    }
    report = audit_dbt_models.audit_model(client, model_info, sample_rows=3)
    codes = {f["code"] for f in report["findings"]}
    self.assertIn("ZERO_ROWS", codes)
    # Sampling an empty table is skipped even when sample rows are requested.
    self.assertEqual(client.list_rows_calls, [])
    self.assertFalse(any("LIMIT" in q for q in client.queries))

  def test_relation_from_node_requires_database_for_parts(self):
    node = {"database": None, "schema": "ds", "alias": "t"}
    self.assertIsNone(audit_dbt_models._relation_from_node(node))
    node["relation_name"] = "`p`.`ds`.`t`"
    self.assertEqual(audit_dbt_models._relation_from_node(node), "p.ds.t")

  def test_audit_model_catches_nan_and_composite_pk_duplicates(self):
    tables = {
        "p.ds.scores": _FakeTable(
            [("a_id", "STRING"), ("b_id", "STRING"), ("val", "FLOAT64")]
        ),
    }
    profile_rows = {
        "p.ds.scores": [{
            "_row_count": 10,
            "_uniq_pk": 8,
            "_uniq_a_id": 5,
            "_uniq_b_id": 2,
            "_null_a_id": 0,
            "_null_b_id": 0,
            "_null_val": 0,
            "_sum_val": 1.0,
            "_min_val": 0.0,
            "_max_val": 1.0,
            "_badflt_val": 2,
        }]
    }
    client = _FakeBQClient(tables, profile_rows)
    model_info = {
        "name": "scores",
        "unique_id": None,
        "relation": "p.ds.scores",
        "upstreams": [],
    }
    report = audit_dbt_models.audit_model(
        client, model_info, explicit_pk=["a_id", "b_id"], sample_rows=0
    )
    self.assertIn("NAN_OR_INF", {f["code"] for f in report["findings"]})
    self.assertFalse(report["target"]["uniqueness"]["a_id+b_id"]["is_unique"])
    self.assertIn("DUPLICATE_GRAIN", {f["code"] for f in report["findings"]})
    self.assertTrue(audit_dbt_models._has_fail_finding(report))

  def test_candidate_id_cols_skip_ungroupable_fallback(self):
    cols = audit_dbt_models.select_candidate_id_cols(
        [("payload", "RECORD"), ("geo", "GEOGRAPHY"), ("name", "STRING")]
    )
    self.assertEqual(cols, ["name"])
    self.assertEqual(
        audit_dbt_models.select_candidate_id_cols([("payload", "JSON")]), []
    )

  def test_candidate_id_cols_scan_past_non_id_and_cap_at_three(self):
    cols = audit_dbt_models.select_candidate_id_cols([
        ("status", "STRING"),
        ("created_id", "TIMESTAMP"),
        ("is_active_id", "BOOL"),
        ("id", "INT64"),
        ("order_id", "STRING"),
        ("customer_id", "STRING"),
        ("product_id", "STRING"),
    ])
    self.assertEqual(cols, ["id", "order_id", "customer_id"])

  def test_json_default_serializes_decimal_and_datetime(self):
    encoded = json.dumps(
        {
            "rev": decimal.Decimal("123.45"),
            "ts": datetime.datetime(2025, 1, 1, 12, 30),
        },
        default=audit_dbt_models._json_default,
    )
    self.assertEqual(
        json.loads(encoded), {"rev": 123.45, "ts": "2025-01-01T12:30:00"}
    )

  def test_build_profile_sql_composite_pk_excludes_null_components(self):
    sql = audit_dbt_models.build_profile_sql(
        "p.ds.t",
        [("a_id", "STRING"), ("b_id", "STRING")],
        id_cols=[],
        composite_pk=["a_id", "b_id"],
    )
    self.assertIn(
        "COUNT(DISTINCT IF(`a_id` IS NULL OR `b_id` IS NULL, NULL,"
        " TO_JSON_STRING(STRUCT(`a_id`, `b_id`)))) AS _uniq_pk",
        sql,
    )

  def test_build_profile_sql_single_column_composite_pk_skips_struct(self):
    sql = audit_dbt_models.build_profile_sql(
        "p.ds.t",
        [("a_id", "STRING")],
        id_cols=["a_id"],
        composite_pk=["a_id"],
    )
    self.assertNotIn("_uniq_pk", sql)
    self.assertIn("COUNT(DISTINCT `a_id`) AS _uniq_c0", sql)

  def test_format_report_text_empty_upstream_retention_is_na(self):
    text = audit_dbt_models.format_report_text([{
        "model": "m",
        "relation": "p.ds.m",
        "target": None,
        "upstreams": [{
            "name": "src",
            "relation": "p.ds.src",
            "row_count": 0,
            "retention_pct": None,
        }],
        "findings": [],
    }])
    self.assertIn("rows=0 (target retention=N/A)", text)
    self.assertNotIn("None%", text)

  def test_build_profile_sql_rejects_backticks_in_identifiers(self):
    with self.assertRaises(ValueError):
      audit_dbt_models.build_profile_sql(
          "p.ds.t`; DROP TABLE x; --", [("id", "STRING")], id_cols=["id"]
      )

  def test_build_profile_sql_projections(self):
    sql = audit_dbt_models.build_profile_sql(
        "p.ds.t",
        [("order_id", "STRING"), ("amount", "NUMERIC"), ("score", "FLOAT64")],
        id_cols=["order_id"],
    )
    self.assertIn("COUNT(*) AS _row_count", sql)
    self.assertIn("COUNT(DISTINCT `order_id`) AS _uniq_c0", sql)
    self.assertIn("COUNTIF(`amount` IS NULL) AS _null_c1", sql)
    self.assertIn("SUM(CAST(`amount` AS FLOAT64)) AS _sum_c1", sql)
    self.assertIn("IS_NAN(`score`)", sql)
    self.assertTrue(sql.endswith("FROM `p.ds.t`"))

  def test_build_profile_sql_null_counts_for_numeric_past_null_limit(self):
    fields = [(f"c{i}", "STRING") for i in range(12)] + [("amt", "INT64")]
    sql = audit_dbt_models.build_profile_sql("p.ds.t", fields, id_cols=[])
    self.assertIn("COUNTIF(`amt` IS NULL) AS _null_c12", sql)

  def test_build_profile_sql_wraps_ungroupable_pk(self):
    sql = audit_dbt_models.build_profile_sql(
        "p.ds.t", [("payload", "JSON")], id_cols=["payload"]
    )
    self.assertIn(
        "COUNT(DISTINCT IF(`payload` IS NULL, NULL,"
        " TO_JSON_STRING(`payload`))) AS _uniq_c0",
        sql,
    )

  def test_punctuation_only_column_names_do_not_collide(self):
    tables = {
        "p.ds.t": _FakeTable([("order-id", "STRING"), ("order_id", "STRING")])
    }
    profile_rows = {
        "p.ds.t": [{
            "_row_count": 4,
            "_uniq_c0": 4,
            "_uniq_c1": 2,
            "_null_c0": 0,
            "_null_c1": 0,
        }]
    }
    client = _FakeBQClient(tables, profile_rows)
    prof = audit_dbt_models.profile_table(
        client, "p.ds.t", explicit_pk=["order-id", "order_id"]
    )
    self.assertTrue(prof["uniqueness"]["order-id"]["is_unique"])
    self.assertFalse(prof["uniqueness"]["order_id"]["is_unique"])

  def test_domain_scoped_project_ids(self):
    self.assertEqual(
        audit_dbt_models._normalize_dataset("google.com:my-proj.ds"),
        ("google.com:my-proj", "ds"),
    )
    self.assertEqual(
        audit_dbt_models._normalize_dataset("google.com:my-proj:ds"),
        ("google.com:my-proj", "ds"),
    )
    self.assertEqual(
        audit_dbt_models._relation_from_node(
            {"relation_name": "`google.com:my-proj`.`ds`.`t`"}
        ),
        "google.com:my-proj.ds.t",
    )
    args = audit_dbt_models.parse_args(["--models", "t"])
    self.assertEqual(
        audit_dbt_models._client_project(
            args, [{"relation": "google.com:my-proj.ds.t"}]
        ),
        "google.com:my-proj",
    )

  def test_max_upstreams_zero_skips_upstreams(self):
    manifest = {
        "nodes": {
            "model.p.mart": {
                "resource_type": "model",
                "name": "mart",
                "database": "p",
                "schema": "ds",
                "depends_on": {"nodes": ["model.p.base"]},
            },
            "model.p.base": {
                "resource_type": "model",
                "name": "base",
                "database": "p",
                "schema": "ds",
            },
        }
    }
    with tempfile.TemporaryDirectory() as tmpdir:
      mpath = os.path.join(tmpdir, "manifest.json")
      with open(mpath, "w", encoding="utf-8") as f:
        json.dump(manifest, f)
      resolved = audit_dbt_models.resolve_models_from_manifest(
          mpath, ["mart"], max_upstreams=0
      )
    self.assertEqual(resolved[0]["upstreams"], [])

  def test_all_null_pk_formats_without_none_ratio(self):
    tables = {"p.ds.t": _FakeTable([("k", "FLOAT64")])}
    profile_rows = {
        "p.ds.t": [{
            "_row_count": 5,
            "_uniq_k": 0,
            "_null_k": 5,
            "_sum_k": None,
            "_min_k": None,
            "_max_k": None,
            "_badflt_k": 0,
        }]
    }
    client = _FakeBQClient(tables, profile_rows)
    model_info = {
        "name": "t",
        "unique_id": None,
        "relation": "p.ds.t",
        "upstreams": [],
    }
    report = audit_dbt_models.audit_model(
        client, model_info, explicit_pk=["k"], sample_rows=0
    )
    rendered = audit_dbt_models.format_report_text([report])
    self.assertIn("DUPLICATE_GRAIN", rendered)
    self.assertNotIn("None", rendered.split("Findings:")[1])
    self.assertIn("no non-NULL keys", rendered)

  def test_upstream_duplicate_grain_exact_id_and_small_dupe_rate(self):
    tables = {
        "p.ds.mart": _FakeTable([("id", "STRING")]),
        "p.ds.up": _FakeTable([("id", "STRING")]),
    }
    profile_rows = {
        "p.ds.mart": [{"_row_count": 10, "_uniq_id": 10, "_null_id": 0}],
        # 1 duplicate in 1001 rows rounds to a 1.0 ratio.
        "p.ds.up": [{"_row_count": 1001, "_uniq_id": 1000, "_null_id": 0}],
    }
    client = _FakeBQClient(tables, profile_rows)
    model_info = {
        "name": "mart",
        "unique_id": None,
        "relation": "p.ds.mart",
        "upstreams": [{"name": "up", "relation": "p.ds.up"}],
    }
    report = audit_dbt_models.audit_model(client, model_info, sample_rows=0)
    self.assertIn(
        "UPSTREAM_DUPLICATE_GRAIN", {f["code"] for f in report["findings"]}
    )

  def test_resolve_walks_through_ephemeral_upstreams(self):
    manifest = {
        "nodes": {
            "model.p.mart": {
                "resource_type": "model",
                "name": "mart",
                "database": "p",
                "schema": "ds",
                "depends_on": {"nodes": ["model.p.eph"]},
            },
            "model.p.eph": {
                "resource_type": "model",
                "name": "eph",
                "database": "p",
                "schema": "ds",
                "config": {"materialized": "ephemeral"},
                "depends_on": {"nodes": ["model.p.base"]},
            },
            "model.p.base": {
                "resource_type": "model",
                "name": "base",
                "database": "p",
                "schema": "ds",
            },
        }
    }
    with tempfile.TemporaryDirectory() as tmpdir:
      mpath = os.path.join(tmpdir, "manifest.json")
      with open(mpath, "w", encoding="utf-8") as f:
        json.dump(manifest, f)
      resolved = audit_dbt_models.resolve_models_from_manifest(
          mpath, ["mart", "eph"]
      )
    self.assertEqual(
        [u["relation"] for u in resolved[0]["upstreams"]], ["p.ds.base"]
    )
    self.assertIsNone(resolved[1]["relation"])

  def test_samples_use_list_rows_for_tables_and_report_errors(self):
    tables = {
        "p.ds.t": _FakeTable([("id", "STRING")]),
        "p.ds.v": _FakeTable([("id", "STRING")], table_type="VIEW"),
    }
    profile_rows = {
        "p.ds.t": [{"_row_count": 2, "_uniq_id": 2, "_null_id": 0}],
        "p.ds.v": [{"_row_count": 2, "_uniq_id": 2, "_null_id": 0}],
    }
    sample_rows = {"p.ds.t": [{"id": "x" * 500}], "p.ds.v": [{"id": "v1"}]}
    client = _FakeBQClient(tables, profile_rows, sample_rows)
    t_prof = audit_dbt_models.profile_table(client, "p.ds.t", sample_rows=3)
    v_prof = audit_dbt_models.profile_table(client, "p.ds.v", sample_rows=3)
    self.assertEqual(client.list_rows_calls, ["p.ds.t"])
    self.assertTrue(t_prof["samples"][0]["id"].endswith("..."))
    self.assertEqual(v_prof["samples"], [{"id": "v1"}])

    report = {
        "model": "t",
        "relation": "p.ds.t",
        "findings": [],
        "upstreams": [],
        "target": dict(t_prof, samples=[], sample_error="Access Denied"),
    }
    rendered = audit_dbt_models.format_report_text([report])
    self.assertIn("Sample Rows: ERROR Access Denied", rendered)


class MainTest(unittest.TestCase):

  def setUp(self):
    super().setUp()
    self.tmpdir = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmpdir)
    os.makedirs(os.path.join(self.tmpdir, "target"))
    manifest = {
        "nodes": {
            "model.p.t": {
                "resource_type": "model",
                "name": "t",
                "database": "proj-a",
                "schema": "ds",
            }
        }
    }
    with open(
        os.path.join(self.tmpdir, "target", "manifest.json"),
        "w",
        encoding="utf-8",
    ) as f:
      json.dump(manifest, f)

  def _fake_bigquery(self, client: Any) -> mock.MagicMock:
    bigquery = mock.MagicMock()
    bigquery.Client.return_value = client
    return bigquery

  def _run(self, argv: list[str], bigquery: Any = None) -> int:
    with mock.patch.object(
        audit_dbt_models, "_import_bigquery", return_value=bigquery
    ), mock.patch("sys.stdout"), mock.patch("sys.stderr"):
      return audit_dbt_models.main(argv)

  def test_exit_0_on_clean_model_and_uses_manifest_project(self):
    client = _FakeBQClient(
        {"proj-a.ds.t": _FakeTable([("id", "STRING")])},
        {"proj-a.ds.t": [{"_row_count": 3, "_uniq_id": 3, "_null_id": 0}]},
    )
    bigquery = self._fake_bigquery(client)
    code = self._run(
        ["--project-dir", self.tmpdir, "--models", "t", "--sample-rows", "0"],
        bigquery,
    )
    self.assertEqual(code, 0)
    bigquery.Client.assert_called_once_with(project="proj-a")

  def test_exit_1_on_fail_finding_and_project_flag_wins(self):
    client = _FakeBQClient(
        {"proj-a.ds.t": _FakeTable([("id", "STRING")])},
        {"proj-a.ds.t": [{"_row_count": 0, "_uniq_id": 0, "_null_id": 0}]},
    )
    bigquery = self._fake_bigquery(client)
    code = self._run(
        [
            "--project-dir",
            self.tmpdir,
            "--models",
            "t",
            "--project",
            "billing-proj",
        ],
        bigquery,
    )
    self.assertEqual(code, 1)
    bigquery.Client.assert_called_once_with(project="billing-proj")

  def test_exit_2_when_bigquery_library_missing(self):
    with mock.patch.object(
        audit_dbt_models, "_import_bigquery", side_effect=ImportError
    ), mock.patch("sys.stderr"):
      code = audit_dbt_models.main(
          ["--project-dir", self.tmpdir, "--models", "t"]
      )
    self.assertEqual(code, 2)

  def test_exit_3_on_usage_and_environment_errors(self):
    self.assertEqual(self._run(["--project-dir", self.tmpdir]), 3)
    self.assertEqual(
        self._run(["--project-dir", self.tmpdir, "--models", " , "]), 3
    )
    self.assertEqual(
        self._run(["--project-dir", "/nonexistent", "--models", "t"]), 3
    )
    unreachable = _FakeBQClient({}, {})
    self.assertEqual(
        self._run(
            ["--project-dir", self.tmpdir, "--models", "t"],
            self._fake_bigquery(unreachable),
        ),
        3,
    )


if __name__ == "__main__":
  unittest.main()
