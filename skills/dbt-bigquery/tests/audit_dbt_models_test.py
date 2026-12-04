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
import sys
import tempfile
from typing import Any
import unittest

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

  def get_table(self, relation: str) -> _FakeTable:
    if relation not in self._tables:
      raise RuntimeError(f"Not found: {relation}")
    return self._tables[relation]

  def query(self, sql: str, job_config: Any = None) -> _FakeQueryJob:
    del job_config  # Unused by the fake.
    for rel, rows in self._sample_rows.items():
      if f"FROM `{rel}` LIMIT" in sql:
        return _FakeQueryJob(rows)
    for rel, rows in self._profile_rows.items():
      if f"FROM `{rel}`" in sql:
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

  def test_build_profile_sql_rejects_backticks_in_identifiers(self):
    with self.assertRaises(ValueError):
      audit_dbt_models.build_profile_sql(
          "p.ds.t`; DROP TABLE x; --", [("id", "STRING")], id_cols=["id"]
      )


if __name__ == "__main__":
  unittest.main()
