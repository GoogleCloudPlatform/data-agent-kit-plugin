#!/usr/bin/env python3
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

"""Unit tests for workloads.py. No test calls the API or gcloud."""

import contextlib
import datetime
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error
import urllib.request

sys.path.insert(
    0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../scripts"))
)
# pylint: disable=g-import-not-at-top
import workloads

_REAL_CALL = workloads.call
_PARENT = "projects/p1/locations/us-central1"
_TARGET = "projects/p1/locations/us-central1/attachments/a1/virtualClusters/v1"


class WorkloadsTest(unittest.TestCase):

  def setUp(self):
    super().setUp()
    workloads._token_cache.clear()
    # No DAK config and no gcloud config: every test gives the location.
    self.enterContext(
        mock.patch.object(workloads, "_dak_config", return_value={})
    )
    self.enterContext(
        mock.patch.object(workloads, "_gcloud_value", return_value="")
    )
    self.call = self.enterContext(mock.patch.object(workloads, "call"))
    self.tmp = self.enterContext(tempfile.TemporaryDirectory())

  def _main(self, *argv):
    """Runs main() and returns (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
      code = workloads.main(list(argv))
    return code, out.getvalue(), err.getvalue()

  def _file(self, name):
    path = os.path.join(self.tmp, name)
    with open(path, "w", encoding="utf-8") as f:
      f.write("")
    return path

  def _dry_run_body(self, stdout):
    """Returns the JSON body that a dry run prints after its first line."""
    return json.loads(stdout.split("\n", 1)[1])

  def test_check_prints_visible(self):
    self.call.return_value = {}
    code, out, _ = self._main(
        "check", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, 0)
    self.assertIn("VISIBLE", out)

  def test_check_exits_4_when_not_allowlisted(self):
    self.call.side_effect = workloads.NotAllowlistedError("p1")
    code, out, _ = self._main(
        "check", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, workloads.EXIT_NOT_ALLOWLISTED)
    self.assertIn("NOT_ALLOWLISTED", out)

  def test_method_not_found_404_means_not_allowlisted(self):
    self.assertTrue(workloads._is_not_allowlisted(404, "Method not found."))
    self.assertFalse(workloads._is_not_allowlisted(404, "Workload not found."))

  def test_missing_location_fails(self):
    with self.assertRaises(SystemExit):
      self._main("list")

  def test_create_dry_run_builds_body_and_calls_nothing(self):
    path = self._file("daily.py")
    code, out, err = self._main(
        "create", "--project", "p1", "--region", "us-central1",
        "--workload-id", "daily", "--file", path,
        "--staging", "gs://bucket/prefix/",
        "--param", "run_date", "--param", "region=us",
        "--param-description", "run_date=Day to load",
        "--execution-target", _TARGET, "--dry-run",
    )  # pyformat: disable
    self.assertEqual(code, 0)
    self.call.assert_not_called()
    self.assertIn("gcloud storage cp", err, "A dry run only prints the upload.")
    self.assertIn(f"{_PARENT}/workloads?workloadId=daily", out)
    config = self._dry_run_body(out)["config"]
    self.assertEqual(
        config["pyspark"]["mainPythonFileUri"],
        "gs://bucket/prefix/workloads/daily/daily.py",
    )
    self.assertEqual(config["kubernetes"], {"executionTarget": _TARGET})
    self.assertNotIn("serverless", config)
    self.assertEqual(
        config["parameterDeclarations"],
        [
            {"name": "run_date", "description": "Day to load"},
            {"name": "region", "defaultValue": "us"},
        ],
    )

  def test_local_file_without_staging_asks_for_a_location(self):
    path = self._file("daily.py")
    err = io.StringIO()
    with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as e:
      workloads.main([
          "create", "--project", "p1", "--region", "us-central1",
          "--workload-id", "daily", "--file", path, "--dry-run",
      ])  # pyformat: disable
    self.assertEqual(e.exception.code, workloads.EXIT_NEEDS_STAGING)
    self.assertIn("NEEDS_STAGING", err.getvalue())
    self.call.assert_not_called()

  def test_staging_buckets_lists_the_region_prefix(self):
    self.call.return_value = {
        "items": [{"name": "dataproc-staging-us-central1-123-abc"}]
    }
    code, out, _ = self._main(
        "staging-buckets", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, 0)
    self.assertEqual(out.strip(), "gs://dataproc-staging-us-central1-123-abc")
    query = self.call.call_args.kwargs["query"]
    self.assertEqual(query["prefix"], "dataproc-staging-us-central1-")
    self.assertEqual(query["project"], "p1")

  def test_staging_buckets_says_none(self):
    self.call.return_value = {}
    code, out, _ = self._main(
        "staging-buckets", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, 0)
    self.assertIn("NONE", out)

  def test_gcs_file_needs_no_staging(self):
    code, out, _ = self._main(
        "adhoc", "--project", "p1", "--region", "us-central1",
        "--file", "gs://bucket/daily.py", "--execution-target", _TARGET,
        "--dry-run",
    )  # pyformat: disable
    self.assertEqual(code, 0)
    self.assertEqual(
        self._dry_run_body(out)["config"]["pyspark"]["mainPythonFileUri"],
        "gs://bucket/daily.py",
    )

  def test_run_sends_named_parameters(self):
    run_name = f"{_PARENT}/workloads/daily/runs/r1"
    self.call.return_value = {
        "done": True,
        "response": {"run": {"name": run_name}},
    }
    code, out, _ = self._main(
        "run", "daily", "--project", "p1", "--region", "us-central1",
        "--set", "run_date=2026-11-01",
    )  # pyformat: disable
    self.assertEqual(code, 0)
    method, path, project = self.call.call_args.args
    self.assertEqual(
        (method, path, project),
        ("POST", f"{_PARENT}/workloads/daily:run", "p1"),
    )
    body = self.call.call_args.kwargs["body"]
    self.assertEqual(body["namedParameters"], {"run_date": "2026-11-01"})
    self.assertIn(run_name, out)

  def test_adhoc_pyspark_values_become_arguments(self):
    code, out, _ = self._main(
        "adhoc", "--project", "p1", "--region", "us-central1",
        "--file", "gs://bucket/job.py", "--set", "run_date=2026-11-01",
        "--runtime-profile", "profile-1", "--dry-run",
    )  # pyformat: disable
    self.assertEqual(code, 0)
    config = self._dry_run_body(out)["config"]
    self.assertEqual(config["pyspark"]["args"], ["--run_date", "2026-11-01"])
    self.assertEqual(
        config["serverless"], {"serverlessRuntimeProfile": "profile-1"}
    )

  def test_adhoc_sql_values_become_query_variables(self):
    code, out, _ = self._main(
        "adhoc", "--project", "p1", "--region", "us-central1",
        "--file", "gs://bucket/report.sql", "--set", "year=2026", "--dry-run",
    )  # pyformat: disable
    self.assertEqual(code, 0)
    sql = self._dry_run_body(out)["config"]["sparkSql"]
    self.assertEqual(sql["queryVariables"], {"year": "2026"})
    self.assertEqual(sql["queryFileUri"], "gs://bucket/report.sql")

  def test_adhoc_notebook_keeps_params_and_properties(self):
    code, out, _ = self._main(
        "adhoc", "--project", "p1", "--region", "us-central1",
        "--file", "gs://bucket/etl.ipynb",
        "--set", "run_date=2026-11-01",
        "--property", "spark.executor.cores=4",
        "--dry-run",
    )  # pyformat: disable
    self.assertEqual(code, 0)
    nb = self._dry_run_body(out)["config"]["pysparkNotebook"]
    self.assertEqual(nb["notebookFileUri"], "gs://bucket/etl.ipynb")
    self.assertEqual(nb["params"], {"run_date": "2026-11-01"})
    self.assertEqual(nb["properties"], {"spark.executor.cores": "4"})

  def test_network_url_error_exits_1_without_traceback(self):
    with (
        mock.patch.object(workloads, "call", _REAL_CALL),
        mock.patch.object(workloads, "_tokens", return_value=iter(["tok"])),
        mock.patch.object(
            urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError("connection refused"),
        ),
    ):
      code, _, err = self._main(
          "list", "--project", "p1", "--region", "us-central1"
      )
    self.assertEqual(code, 1)
    self.assertIn("ERROR: Network error: connection refused", err)

  def test_full_run_name_gives_the_location(self):
    name = "projects/p2/locations/europe-west1/runs/r1"
    self.call.return_value = {"name": name, "state": "SUCCEEDED"}
    code, out, _ = self._main("status", name)
    self.assertEqual(code, 0)
    self.call.assert_called_once_with("GET", name, "p2")
    self.assertIn("SUCCEEDED", out)

  def test_wait_exits_2_for_a_failed_run(self):
    self.call.return_value = {"name": "r", "state": "FAILED"}
    code, _, _ = self._main(
        "wait", "r1", "--workload", "daily",
        "--project", "p1", "--region", "us-central1",
    )  # pyformat: disable
    self.assertEqual(code, workloads.EXIT_FAILED_RUN)
    self.call.assert_called_once_with(
        "GET", f"{_PARENT}/workloads/daily/runs/r1", "p1"
    )

  def test_serverless_rejection_gets_a_hint(self):
    self.call.side_effect = workloads.ApiError(
        400, "serverless placement is not supported; specify kubernetes"
    )
    code, _, err = self._main(
        "run", "daily", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, 1)
    self.assertIn("--execution-target", err)

  def test_call_strips_trailing_slash_sets_headers_and_retries_401(self):
    seen_requests = []

    class _Response:

      def __enter__(self):
        return self

      def __exit__(self, *_):
        return False

      def read(self):
        return b'{"ok": true}'

    def fake_urlopen(request, timeout=0):
      del timeout
      seen_requests.append(request)
      if len(seen_requests) == 1:
        raise urllib.error.HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            {},
            io.BytesIO(b'{"error": {"message": "expired"}}'),
        )
      return _Response()

    with (
        mock.patch.object(
            workloads, "API_ROOT", "https://dataproc.googleapis.com/v2/"
        ),
        mock.patch.object(
            workloads, "_tokens", return_value=iter(["expired-tok", "good-tok"])
        ),
        mock.patch.object(urllib.request, "urlopen", side_effect=fake_urlopen),
    ):
      result = _REAL_CALL(
          "GET", f"{_PARENT}/workloads", "p1", query={"pageSize": 1}
      )

    self.assertEqual(result, {"ok": True})
    self.assertEqual(len(seen_requests), 2)
    self.assertEqual(
        seen_requests[0].full_url,
        f"https://dataproc.googleapis.com/v2/{_PARENT}/workloads?pageSize=1",
    )
    self.assertEqual(seen_requests[0].get_header("X-goog-user-project"), "p1")
    self.assertEqual(
        seen_requests[0].get_header("Authorization"), "Bearer expired-tok"
    )
    self.assertEqual(
        seen_requests[1].get_header("Authorization"), "Bearer good-tok"
    )
    self.assertEqual(workloads._token_cache, ["good-tok"])

  def test_call_allows_storage_api_and_rejects_other_hosts_or_traversal(self):
    class _Response:

      def __enter__(self):
        return self

      def __exit__(self, *_):
        return False

      def read(self):
        return b'{"items": []}'

    with (
        mock.patch.object(workloads, "_tokens", return_value=iter(["tok"])),
        mock.patch.object(
            urllib.request, "urlopen", return_value=_Response()
        ) as mock_open,
    ):
      self.assertEqual(
          _REAL_CALL("GET", f"{workloads.STORAGE_API}/b", "p1"), {"items": []}
      )
      mock_open.assert_called_once()
      mock_open.reset_mock()

      for bad_path in (
          "https://evil.example/steal",
          "http://evil.example/steal",
          "https://storage.googleapis.com/storage/v1.evil/b",
          f"{_PARENT}/../../v1/clusters",
          f"{workloads.STORAGE_API}/b/../../secret",
      ):
        with self.assertRaises(workloads.ApiError):
          _REAL_CALL("GET", bad_path, "p1")
      mock_open.assert_not_called()

  def test_invalid_resource_segments_fail_before_calling_api(self):
    for argv in (
        ("get", "../v1/clusters", "--project", "p1", "--region", "us-central1"),
        (
            "status",
            "projects/p1/locations/us-central1/../../v1/runs/r1",
            "--project",
            "p1",
            "--region",
            "us-central1",
        ),
    ):
      err = io.StringIO()
      with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as e:
        workloads.main(list(argv))
      self.assertEqual(e.exception.code, 1)
    self.call.assert_not_called()

  def test_wait_operation_polls_and_raises_on_operation_error(self):
    self.call.side_effect = [
        {"name": f"{_PARENT}/operations/op1", "done": False},
        {
            "name": f"{_PARENT}/operations/op1",
            "done": True,
            "response": {"k": 1},
        },
    ]
    with mock.patch.object(workloads.time, "sleep"):
      result = workloads.wait_operation(
          {"name": f"{_PARENT}/operations/op1", "done": False}, "p1"
      )
    self.assertEqual(result, {"k": 1})
    self.assertEqual(self.call.call_count, 2)

    with self.assertRaises(workloads.ApiError):
      workloads.wait_operation(
          {"done": True, "error": {"code": 7, "message": "denied"}}, "p1"
      )

  def test_stage_file_validates_gcs_uri_and_runs_gcloud_upload(self):
    path = self._file("daily.py")
    err = io.StringIO()
    with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as e:
      workloads.stage_file(path, "my-bucket/prefix", "workloads/daily", False)
    self.assertEqual(e.exception.code, 1)
    self.assertIn("gs://", err.getvalue())

    completed = subprocess.CompletedProcess(
        args=[], returncode=0, stdout="", stderr=""
    )
    with mock.patch.object(
        workloads.subprocess, "run", return_value=completed
    ) as mock_run:
      uri = workloads.stage_file(
          path, "gs://bucket/prefix/", "workloads/daily", False
      )
    self.assertEqual(uri, "gs://bucket/prefix/workloads/daily/daily.py")
    mock_run.assert_called_once_with(
        [
            "gcloud",
            "storage",
            "cp",
            path,
            "gs://bucket/prefix/workloads/daily/daily.py",
            "--quiet",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

  def test_list_caps_pages_and_surfaces_run_load_errors(self):
    self.call.side_effect = [
        {
            "workloads": [
                {"name": f"{_PARENT}/workloads/w{i}", "state": "ACTIVE"}
            ],
            "nextPageToken": f"tok-{i}",
        }
        for i in range(workloads.MAX_WORKLOAD_PAGES + 2)
    ]
    code, _, err = self._main(
        "list", "--no-runs", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, 0)
    self.assertEqual(self.call.call_count, workloads.MAX_WORKLOAD_PAGES)
    self.assertIn("WARNING:", err)

    self.call.reset_mock()
    self.call.side_effect = [
        {
            "workloads": [
                {"name": f"{_PARENT}/workloads/w1", "state": "ACTIVE"}
            ]
        },
        workloads.ApiError(503, "backend unavailable"),
    ]
    code, out, _ = self._main(
        "list", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, 0)
    self.assertIn("error loading runs", out)
    self.assertNotIn("never ran", out)

    self.call.reset_mock()
    self.call.side_effect = [
        {
            "workloads": [
                {"name": f"{_PARENT}/workloads/w1", "state": "ACTIVE"}
            ]
        },
        workloads.ApiError(503, "backend unavailable"),
    ]
    code, out, _ = self._main(
        "list", "--json", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, 0)
    rows = json.loads(out)
    self.assertIsNone(rows[0]["lastRun"])
    self.assertIn("backend unavailable", rows[0]["lastRunError"])

  def test_json_flag_emits_valid_json_for_all_commands(self):
    self.call.return_value = {}
    code, out, _ = self._main(
        "check", "--json", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, 0)
    self.assertEqual(json.loads(out)["status"], "VISIBLE")

    self.call.side_effect = workloads.NotAllowlistedError("p1")
    code, out, _ = self._main(
        "check", "--json", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, workloads.EXIT_NOT_ALLOWLISTED)
    self.assertEqual(json.loads(out)["status"], "NOT_ALLOWLISTED")
    self.call.side_effect = None

    self.call.return_value = {
        "done": True,
        "response": {"name": f"{_PARENT}/workloads/daily"},
    }
    code, out, _ = self._main(
        "create", "--json", "--project", "p1", "--region", "us-central1",
        "--workload-id", "daily", "--file", "gs://bucket/daily.py",
    )  # pyformat: disable
    self.assertEqual(code, 0)
    self.assertEqual(json.loads(out), {"name": f"{_PARENT}/workloads/daily"})

    run_name = f"{_PARENT}/workloads/daily/runs/r1"
    self.call.return_value = {
        "done": True,
        "response": {"run": {"name": run_name, "state": "PENDING"}},
    }
    code, out, _ = self._main(
        "run", "daily", "--json", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, 0)
    self.assertEqual(json.loads(out)["name"], run_name)

    self.call.return_value = {"name": run_name, "state": "SUCCEEDED"}
    code, out, _ = self._main(
        "wait", run_name, "--json", "--project", "p1", "--region", "us-central1"
    )
    self.assertEqual(code, 0)
    self.assertEqual(json.loads(out)["state"], "SUCCEEDED")

    for cmd in ("cancel", "disable", "enable", "delete"):
      self.call.reset_mock()
      self.call.return_value = {
          "name": f"{_PARENT}/operations/op1",
          "done": True,
          "response": {"action": cmd},
      }
      target = run_name if cmd == "cancel" else "daily"
      with mock.patch.object(
          workloads,
          "_dak_config",
          return_value={"projectId": "p1", "region": "us-central1"},
      ):
        code, out, _ = self._main(cmd, target, "--json")
      self.assertEqual(code, 0)
      self.assertEqual(json.loads(out), {"action": cmd})
      self.assertEqual(self.call.call_args.args[2], "p1")

  def test_wait_timeout_exits_6(self):
    self.call.return_value = {"name": f"{_PARENT}/runs/r1", "state": "RUNNING"}
    code, out, _ = self._main(
        "wait", "r1", "--timeout", "-1", "--json",
        "--project", "p1", "--region", "us-central1",
    )  # pyformat: disable
    self.assertEqual(code, workloads.EXIT_TIMEOUT)
    self.assertEqual(json.loads(out)["state"], "RUNNING")

  def test_parse_time_and_duration_handle_offsets_skew_and_hours(self):
    self.assertEqual(
        workloads._parse_time("2026-11-01T12:00:00.123456789+02:00"),
        datetime.datetime(
            2026, 11, 1, 10, 0, 0, 123456, tzinfo=datetime.timezone.utc
        ),
    )
    self.assertEqual(
        workloads._parse_time("2026-11-01T05:00:00-05:00"),
        datetime.datetime(2026, 11, 1, 10, 0, 0, tzinfo=datetime.timezone.utc),
    )
    self.assertEqual(
        workloads._duration({
            "startTime": "2026-11-01T10:00:05Z",
            "endTime": "2026-11-01T10:00:00Z",
        }),
        "0s",
    )
    self.assertEqual(
        workloads._duration({
            "startTime": "2026-11-01T10:00:00Z",
            "endTime": "2026-11-01T11:30:05Z",
        }),
        "1h 30m 5s",
    )


if __name__ == "__main__":
  unittest.main()
