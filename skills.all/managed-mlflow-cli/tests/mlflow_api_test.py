# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Unit tests for managed_mlflow_cli helper script (mlflow_api.py)."""

from http import client as http_client
import io
import json
import os
import sys
import unittest
from unittest import mock
from urllib import error as urllib_error
from urllib import request as urllib_request
from urllib import response as urllib_response

sys.path.insert(
    0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../scripts"))
)
# pylint: disable=g-import-not-at-top
import mlflow_api


class _FakeResponse:

  def __init__(self, payload: dict[str, object]) -> None:
    self._body = json.dumps(payload).encode("utf-8")

  def read(self) -> bytes:
    return self._body

  def __enter__(self) -> "_FakeResponse":
    return self

  def __exit__(self, *args: object) -> None:
    return None


class MlflowApiTest(unittest.TestCase):

  def _run(
      self, argv: list[str], responses: list[dict[str, object]]
  ) -> tuple[dict[str, object], list[object]]:
    captured: list[object] = []
    it = iter(responses)

    def fake_urlopen(req: object, timeout: int) -> _FakeResponse:
      del timeout
      captured.append(req)
      return _FakeResponse(next(it))

    parser = mlflow_api.build_parser()
    args = parser.parse_args(argv)
    with mock.patch.object(mlflow_api, "_urlopen", side_effect=fake_urlopen):
      result = mlflow_api.dispatch(args, "test-token")
    return result, captured

  def test_list_locations_and_auth_headers(self) -> None:
    result, reqs = self._run(
        ["list-locations", "--project", "my-proj"],
        [{"locations": [{"locationId": "us-east5"}]}],
    )
    self.assertEqual(result["locations"][0]["locationId"], "us-east5")
    self.assertEqual(len(reqs), 1)
    req = reqs[0]
    self.assertEqual(req.get_method(), "GET")
    self.assertEqual(
        req.full_url,
        "https://mlflow.googleapis.com/v1alpha/projects/my-proj/locations",
    )
    self.assertEqual(req.get_header("Authorization"), "Bearer test-token")
    # The bearer token must never be copied onto a redirected request.
    self.assertIn("Authorization", req.unredirected_hdrs)
    self.assertNotIn("Authorization", req.headers)
    self.assertEqual(req.get_header("X-goog-user-project"), "my-proj")

  def test_create_namespace_with_bucket_and_wait(self) -> None:
    op_name = "projects/my-proj/locations/us-east5/operations/op-123"
    result, reqs = self._run(
        [
            "create-namespace",
            "--project",
            "my-proj",
            "--location",
            "us-east5",
            "--namespace",
            "team_a",
            "--bucket",
            "my-bucket",
            "--display-name",
            "Team A",
            "--wait",
            "--poll-interval",
            "0",
        ],
        [
            {"name": op_name, "done": False},
            {"name": op_name, "done": False},
            {"name": op_name, "done": True, "response": {"name": "ns"}},
        ],
    )
    self.assertTrue(result["done"])
    self.assertEqual(len(reqs), 3)
    self.assertEqual(reqs[0].get_method(), "POST")
    self.assertEqual(
        reqs[0].full_url,
        "https://mlflow.googleapis.com/v1alpha/projects/my-proj"
        "/locations/us-east5/namespaces?namespaceId=team_a",
    )
    body = json.loads(reqs[0].data.decode("utf-8"))
    self.assertEqual(
        body,
        {
            "storageUri": "gs://my-bucket/mlflow-artifacts/team_a",
            "displayName": "Team A",
        },
    )
    self.assertEqual(
        reqs[1].full_url,
        f"https://mlflow.googleapis.com/v1alpha/{op_name}",
    )

  def test_create_registry_and_update_registry(self) -> None:
    _, reqs = self._run(
        [
            "create-registry",
            "--project",
            "my-proj",
            "--location",
            "us-east5",
            "--registry",
            "prod-reg",
            "--bucket",
            "gs://my-bucket/",
        ],
        [{"name": "projects/my-proj/locations/us-east5/operations/op-1"}],
    )
    body = json.loads(reqs[0].data.decode("utf-8"))
    self.assertEqual(
        body["storageUri"], "gs://my-bucket/mlflow-models/prod-reg"
    )

    _, patch_reqs = self._run(
        [
            "update-registry",
            "--project",
            "my-proj",
            "--location",
            "us-east5",
            "--registry",
            "prod-reg",
            "--description",
            "Updated",
        ],
        [{"name": "projects/my-proj/locations/us-east5/operations/op-2"}],
    )
    self.assertEqual(patch_reqs[0].get_method(), "PATCH")
    self.assertIn("updateMask=description", patch_reqs[0].full_url)
    self.assertEqual(
        json.loads(patch_reqs[0].data.decode("utf-8")),
        {"description": "Updated"},
    )

  def test_tier2_experiments_runs_and_models(self) -> None:
    _, reqs = self._run(
        [
            "search-runs",
            "--project",
            "my-proj",
            "--location",
            "us-east5",
            "--namespace",
            "ns1",
            "--experiment-id",
            "1",
            "--experiment-id",
            "2",
            "--filter",
            "metrics.auc > 0.9",
            "--max-results",
            "10",
        ],
        [{"runs": []}],
    )
    self.assertEqual(reqs[0].get_method(), "POST")
    self.assertEqual(
        reqs[0].full_url,
        "https://mlflow.googleapis.com/v1alpha/projects/my-proj"
        "/locations/us-east5/namespaces/ns1/api/2.0/mlflow/runs/search",
    )
    self.assertEqual(
        json.loads(reqs[0].data.decode("utf-8")),
        {
            "experiment_ids": ["1", "2"],
            "filter": "metrics.auc > 0.9",
            "max_results": 10,
        },
    )

    _, alias_reqs = self._run(
        [
            "get-model-version-by-alias",
            "--project",
            "my-proj",
            "--location",
            "us-east5",
            "--registry",
            "reg1",
            "--name",
            "fraud-model",
            "--alias",
            "champion",
        ],
        [{"model_version": {"version": "3"}}],
    )
    self.assertEqual(alias_reqs[0].get_method(), "GET")
    self.assertEqual(
        alias_reqs[0].full_url,
        "https://mlflow.googleapis.com/v1alpha/projects/my-proj"
        "/locations/us-east5/registries/reg1/api/2.0/mlflow"
        "/registered-models/alias?name=fraud-model&alias=champion",
    )

    _, del_alias_reqs = self._run(
        [
            "delete-model-alias",
            "--project",
            "my-proj",
            "--location",
            "us-east5",
            "--registry",
            "reg1",
            "--name",
            "fraud-model",
            "--alias",
            "champion",
            "--yes",
        ],
        [{}],
    )
    self.assertEqual(del_alias_reqs[0].get_method(), "DELETE")
    self.assertIn("name=fraud-model&alias=champion", del_alias_reqs[0].full_url)
    self.assertIsNone(del_alias_reqs[0].data)

  def test_get_model_resolves_server_resource_name(self) -> None:
    reg = "projects/my-proj/locations/us-east5/registries/reg1"
    base_url = f"https://mlflow.googleapis.com/v1alpha/{reg}"
    base_argv = [
        "--project",
        "my-proj",
        "--location",
        "us-east5",
        "--registry",
        "reg1",
    ]
    _, reqs = self._run(
        ["get-model", *base_argv, "--name", "fraud model"],
        [
            {
                "registered_models": [
                    {
                        "name": f"{reg}/registeredModels/other",
                        "display_name": "x",
                    },
                    {
                        "name": f"{reg}/registeredModels/rm-123",
                        "display_name": "fraud model",
                    },
                ]
            },
            {"name": f"{reg}/registeredModels/rm-123"},
        ],
    )
    self.assertEqual(len(reqs), 2)
    self.assertIn("/api/2.0/mlflow/registered-models/search", reqs[0].full_url)
    self.assertIn("filter=name%3D%27fraud+model%27", reqs[0].full_url)
    self.assertEqual(reqs[1].full_url, f"{base_url}/registeredModels/rm-123")

    # Server-returned IDs default to the creation-time model name and may
    # contain spaces; the follow-up GET and DELETE must percent-encode them.
    search_resp = {
        "registeredModels": [{
            "name": f"{reg}/registeredModels/fraud model",
            "displayName": "fraud model",
        }]
    }
    _, reqs = self._run(
        ["get-model", *base_argv, "--name", "fraud model"],
        [search_resp, {}],
    )
    self.assertEqual(reqs[1].get_method(), "GET")
    self.assertEqual(
        reqs[1].full_url, f"{base_url}/registeredModels/fraud%20model"
    )
    _, reqs = self._run(
        ["delete-model", *base_argv, "--name", "fraud model", "--yes"],
        [search_resp, {}],
    )
    self.assertEqual(reqs[1].get_method(), "DELETE")
    self.assertEqual(
        reqs[1].full_url, f"{base_url}/registeredModels/fraud%20model"
    )

    # camelCase paging across multiple search pages.
    _, reqs = self._run(
        ["get-model", *base_argv, "--name", "fraud"],
        [
            {"registeredModels": [], "nextPageToken": "p2"},
            {
                "registeredModels": [{
                    "name": f"{reg}/registeredModels/rm-9",
                    "displayName": "fraud",
                }]
            },
            {},
        ],
    )
    self.assertIn("page_token=p2", reqs[1].full_url)
    self.assertEqual(reqs[2].full_url, f"{base_url}/registeredModels/rm-9")

    # --resource-name delimiters are encoded rather than injected.
    _, reqs = self._run(
        [
            "get-model",
            *base_argv,
            "--resource-name",
            f"{reg}/registeredModels/rm?x=1#f",
        ],
        [{}],
    )
    self.assertEqual(
        reqs[0].full_url, f"{base_url}/registeredModels/rm%3Fx%3D1%23f"
    )

    for bad in (
        "projects/other/locations/us-east5/registries/reg1/registeredModels/a",
        f"{reg}/registeredModels/",
        f"{reg}/registeredModels/..",
        f"{reg}/registeredModels/a/b",
        f"{reg}/registeredModels/a\x00b",
    ):
      with self.assertRaisesRegex(SystemExit, r"--resource-name"):
        self._run(["get-model", *base_argv, "--resource-name", bad], [])

    with self.assertRaisesRegex(SystemExit, r"unexpected model name"):
      self._run(
          ["get-model", *base_argv, "--name", "m"],
          [{
              "registered_models": [{
                  "name": (
                      "projects/x/locations/y/registries/z/registeredModels/m"
                  ),
                  "display_name": "m",
              }]
          }],
      )

    with self.assertRaisesRegex(SystemExit, r"not found"):
      self._run(
          ["get-model", *base_argv, "--name", "missing"],
          [{"registered_models": []}],
      )

    with self.assertRaisesRegex(SystemExit, r"repeated page token"):
      self._run(
          ["get-model", *base_argv, "--name", "missing"],
          [
              {"registered_models": [], "next_page_token": "t1"},
              {"registered_models": [], "next_page_token": "t1"},
          ],
      )

    with mock.patch.object(mlflow_api, "_MAX_PAGES", 2):
      with self.assertRaisesRegex(
          SystemExit, r"Stopped after scanning 2 pages.*--resource-name"
      ):
        self._run(
            ["get-model", *base_argv, "--name", "missing"],
            [
                {"registered_models": [], "next_page_token": "t1"},
                {"registered_models": [], "next_page_token": "t2"},
            ],
        )

  def test_bucket_and_storage_uri_validation(self) -> None:
    base_argv = [
        "create-namespace",
        "--project",
        "p",
        "--location",
        "us-east5",
        "--namespace",
        "ns1",
    ]
    for bad_bucket in (
        "my-bucket/other/prefix",
        "My-Bucket",
        "gs:///",
        "ab",
        "bucket-",
    ):
      with self.assertRaisesRegex(SystemExit, r"--bucket"):
        self._run([*base_argv, "--bucket", bad_bucket], [])
    for bad_uri in (
        "GS://my-bucket/x",
        "gs://My-Bucket/x",
        "gs://my-bucket//x",
        "gs://my-bucket/./x",
        "gs://my-bucket/../x",
        "gs://my-bucket/a?b",
        "gs://my-bucket/a#b",
        "gs://my-bucket/a'b",
        'gs://my-bucket/a"b',
        "gs://my-bucket/a\\b",
        "gs://my-bucket/a\x01b",
        "gs://my-bucket/a\u2028b",
    ):
      with self.assertRaisesRegex(SystemExit, r"--storage-uri"):
        self._run([*base_argv, "--storage-uri", bad_uri], [])
    _, reqs = self._run(
        [*base_argv, "--storage-uri", "gs://my.bucket_1/team-a/mlflow"],
        [{"name": "op"}],
    )
    self.assertEqual(
        json.loads(reqs[0].data)["storageUri"], "gs://my.bucket_1/team-a/mlflow"
    )

  def test_strict_validation_and_removed_commands(self) -> None:
    for bad_op in (
        "projects/p/locations/../operations/op",
        "projects/../locations/l/operations/op",
    ):
      with self.assertRaisesRegex(SystemExit, r"--operation"):
        self._run(
            ["get-operation", "--project", "p", "--operation", bad_op], []
        )

    subparsers = mlflow_api.build_parser()._subparsers._group_actions[0]  # pylint: disable=protected-access
    self.assertNotIn("list-model-aliases", subparsers.choices)
    self.assertNotIn(
        "--artifact-location",
        subparsers.choices["create-experiment"].format_help(),
    )

  def test_delete_commands_require_yes(self) -> None:
    for argv in (
        [
            "delete-namespace",
            "--project",
            "p",
            "--location",
            "us-east5",
            "--namespace",
            "ns1",
        ],
        [
            "delete-registry",
            "--project",
            "p",
            "--location",
            "us-east5",
            "--registry",
            "reg1",
        ],
        [
            "delete-experiment",
            "--project",
            "p",
            "--location",
            "us-east5",
            "--namespace",
            "ns1",
            "--experiment-id",
            "1",
        ],
        [
            "delete-run",
            "--project",
            "p",
            "--location",
            "us-east5",
            "--namespace",
            "ns1",
            "--run-id",
            "r1",
        ],
        [
            "delete-model",
            "--project",
            "p",
            "--location",
            "us-east5",
            "--registry",
            "reg1",
            "--name",
            "m1",
        ],
        [
            "delete-model-version",
            "--project",
            "p",
            "--location",
            "us-east5",
            "--registry",
            "reg1",
            "--name",
            "m1",
            "--version",
            "1",
        ],
        [
            "delete-model-alias",
            "--project",
            "p",
            "--location",
            "us-east5",
            "--registry",
            "reg1",
            "--name",
            "m1",
            "--alias",
            "champion",
        ],
    ):
      with self.assertRaisesRegex(SystemExit, r"--yes"):
        self._run(argv, [])

  def test_validation_rejects_bad_endpoint_id_and_storage_uri(self) -> None:
    for endpoint in (
        "evil.example",
        "mlflow.googleapis.com.evil.com",
        "user@mlflow.googleapis.com",
        "mlflow.googleapis.com:8443",
        "mlflow.googleapis.com/evil",
    ):
      with self.assertRaisesRegex(SystemExit, r"--endpoint"):
        self._run(
            ["list-locations", "--project", "p", "--endpoint", endpoint], []
        )
    with self.assertRaisesRegex(SystemExit, r"--namespace"):
      self._run(
          [
              "get-namespace",
              "--project",
              "p",
              "--location",
              "us-east5",
              "--namespace",
              "bad.dot",
          ],
          [],
      )
    with self.assertRaisesRegex(SystemExit, r"--storage-uri"):
      self._run(
          [
              "create-namespace",
              "--project",
              "p",
              "--location",
              "us-east5",
              "--namespace",
              "ns1",
              "--storage-uri",
              "gs://my-bucket/prefix/",
          ],
          [],
      )

  def test_storage_bucket_permission_hint_precedes_admin_hint(self) -> None:
    msg = mlflow_api._format_http_error(  # pylint: disable=protected-access
        403,
        json.dumps({
            "error": {
                "code": 403,
                "message": "Permission denied on bucket",
                "details": [{"reason": "STORAGE_BUCKET_PERMISSION_DENIED"}],
            }
        }),
        "p",
        "create-namespace",
    )
    self.assertIn("roles/storage.objectUser", msg)
    self.assertNotIn("roles/mlflow.admin", msg)

    msg = mlflow_api._format_http_error(  # pylint: disable=protected-access
        403,
        json.dumps({"error": {"code": 403, "message": "Permission denied"}}),
        "p",
        "create-registry",
    )
    self.assertIn("roles/mlflow.admin", msg)

  def test_http_error_hints_and_lro_error(self) -> None:
    err_payload = json.dumps({
        "error": {
            "code": 403,
            "message": "Permission denied",
            "details": [{"reason": "USER_PROJECT_DENIED"}],
        }
    }).encode("utf-8")
    http_err = urllib_error.HTTPError(
        "https://mlflow.googleapis.com/v1alpha/projects/p/locations",
        403,
        "Forbidden",
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(err_payload),
    )
    parser = mlflow_api.build_parser()
    args = parser.parse_args(["list-locations", "--project", "p"])
    with mock.patch.object(mlflow_api, "_urlopen", side_effect=http_err):
      with self.assertRaisesRegex(
          SystemExit, r"roles/serviceusage\.serviceUsageConsumer"
      ):
        mlflow_api.dispatch(args, "tok")

    with self.assertRaisesRegex(SystemExit, r"Operation .* failed"):
      self._run(
          [
              "wait-operation",
              "--project",
              "p",
              "--operation",
              "projects/p/locations/us-east5/operations/op-err",
              "--poll-interval",
              "0",
          ],
          [{
              "name": "projects/p/locations/us-east5/operations/op-err",
              "done": True,
              "error": {"code": 7, "message": "denied"},
          }],
      )

  def _dispatch_with_urlopen_error(self, err: BaseException) -> None:
    args = mlflow_api.build_parser().parse_args(
        ["list-locations", "--project", "p"]
    )
    with mock.patch.object(mlflow_api, "_urlopen", side_effect=err):
      mlflow_api.dispatch(args, "tok")

  def test_redirect_is_refused(self) -> None:
    redirect = urllib_error.HTTPError(
        "https://mlflow.googleapis.com/v1alpha/projects/p/locations",
        302,
        "Found",
        hdrs={"Location": "https://redirect.example/login"},  # type: ignore[arg-type]
        fp=io.BytesIO(b""),
    )
    with self.assertRaisesRegex(
        SystemExit,
        r"HTTP 302 .*refusing to follow a redirect.*redirect\.example",
    ):
      self._dispatch_with_urlopen_error(redirect)

  def test_real_opener_does_not_follow_redirects(self) -> None:
    """Exercises the real _urlopen/_OPENER path with a stubbed HTTPS layer."""

    def fake_https_open(
        handler: object, req: urllib_request.Request
    ) -> urllib_response.addinfourl:
      del handler
      headers = http_client.HTTPMessage()
      headers["Location"] = "https://redirect.example/login"
      resp = urllib_response.addinfourl(
          io.BytesIO(b""), headers, req.full_url, code=302
      )
      resp.msg = "Found"
      return resp

    args = mlflow_api.build_parser().parse_args(
        ["list-locations", "--project", "p"]
    )
    with mock.patch.object(
        urllib_request.HTTPSHandler,
        "https_open",
        autospec=True,
        side_effect=fake_https_open,
    ) as mock_https_open:
      with self.assertRaisesRegex(
          SystemExit, r"HTTP 302 .*refusing to follow.*redirect\.example"
      ):
        mlflow_api.dispatch(args, "tok")
    self.assertEqual(mock_https_open.call_count, 1)

  def test_no_redirect_handler_returns_none(self) -> None:
    handler = mlflow_api._NoRedirectHandler()  # pylint: disable=protected-access
    self.assertIsNone(
        handler.redirect_request(
            mock.Mock(), None, 302, "Found", {}, "https://evil.example/"
        )
    )

  def test_timeout_and_protocol_errors_exit_cleanly(self) -> None:
    with self.assertRaisesRegex(SystemExit, r"Timed out after 60s"):
      self._dispatch_with_urlopen_error(TimeoutError("read timed out"))
    with self.assertRaisesRegex(SystemExit, r"HTTP protocol error"):
      self._dispatch_with_urlopen_error(
          mlflow_api.http_client.RemoteDisconnected("closed")
      )
    with self.assertRaisesRegex(SystemExit, r"Network error"):
      self._dispatch_with_urlopen_error(urllib_error.URLError("no route"))

  def test_non_json_response_exits_cleanly(self) -> None:
    args = mlflow_api.build_parser().parse_args(
        ["list-locations", "--project", "p"]
    )
    for body, pattern in (
        (b"<html>login</html>", r"Non-JSON response"),
        (b"[]", r"Unexpected JSON response"),
    ):
      fake = mock.MagicMock()
      fake.__enter__.return_value.read.return_value = body
      with mock.patch.object(mlflow_api, "_urlopen", return_value=fake):
        with self.assertRaisesRegex(SystemExit, pattern):
          mlflow_api.dispatch(args, "tok")

  def test_get_access_token_falls_back_to_user_credentials(self) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> mock.Mock:
      del kwargs
      calls.append(cmd)
      if len(calls) == 1:
        return mock.Mock(returncode=1, stdout="", stderr="no ADC")
      return mock.Mock(returncode=0, stdout="user-tok\n", stderr="")

    with mock.patch.object(mlflow_api.subprocess, "run", side_effect=fake_run):
      self.assertEqual(mlflow_api.get_access_token(), "user-tok")
    self.assertEqual(
        calls[0],
        ["gcloud", "auth", "application-default", "print-access-token"],
    )
    self.assertEqual(calls[1], ["gcloud", "auth", "print-access-token"])

  def test_wait_operation_times_out(self) -> None:
    op_name = "projects/p/locations/us-east5/operations/op-slow"
    with mock.patch.object(
        mlflow_api.time, "monotonic", side_effect=[0.0, 5.0]
    ):
      with self.assertRaisesRegex(SystemExit, r"Timed out waiting"):
        self._run(
            [
                "wait-operation",
                "--project",
                "p",
                "--operation",
                op_name,
                "--timeout",
                "1",
                "--poll-interval",
                "0",
            ],
            [{"name": op_name, "done": False}],
        )


if __name__ == "__main__":
  unittest.main()
