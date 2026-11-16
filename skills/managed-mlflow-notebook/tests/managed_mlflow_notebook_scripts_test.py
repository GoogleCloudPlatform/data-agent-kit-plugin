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

"""Unit tests for managed_mlflow_notebook helper scripts."""

import ast
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(
    0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../scripts"))
)
# pylint: disable=g-import-not-at-top
import inspect_folder
import new_notebook

_TRACKING_URI = (
    "https://mlflow.googleapis.com/v1alpha/projects/my-proj"
    "/locations/us-central1/namespaces/ns-1"
)
_REGISTRY_URI = (
    "https://mlflow.googleapis.com/v1alpha/projects/my-proj"
    "/locations/us-central1/registries/reg-1"
)


def _assert_all_code_cells_parse(
    tc: unittest.TestCase, nb: dict[str, object]
) -> None:
  cells = nb["cells"]
  assert isinstance(cells, list)
  for cell in cells:
    assert isinstance(cell, dict)
    if cell.get("cell_type") != "code":
      continue
    src = "".join(
        line for line in cell["source"] if not line.lstrip().startswith("%")
    )
    ast.parse(src)


class ManagedMlflowNotebookScriptsTest(unittest.TestCase):

  def setUp(self) -> None:
    super().setUp()
    self._tmp = tempfile.TemporaryDirectory()
    self.addCleanup(self._tmp.cleanup)
    self.tmp_dir = self._tmp.name

  def _invoke_main(self, argv: list[str]) -> None:
    with (
        mock.patch.object(sys, "argv", ["new_notebook.py", *argv]),
        contextlib.redirect_stdout(io.StringIO()),
    ):
      new_notebook.main()

  def _run_new_notebook(self, *extra_args: str) -> str:
    out_path = os.path.join(self.tmp_dir, "generated.ipynb")
    self._invoke_main([
        "--output",
        out_path,
        "--project",
        "my-proj",
        "--location",
        "us-central1",
        "--namespace",
        "ns-1",
        "--registry",
        "reg-1",
        "--experiment-name",
        "exp-demo",
        *extra_args,
    ])
    return out_path

  def test_round_trip_spark_connect_runtime_4_0(self) -> None:
    out_path = self._run_new_notebook(
        "--spark-region",
        "us-central1",
        "--kernel-name",
        "mlflow-demo",
    )
    with open(out_path, encoding="utf-8") as f:
      nb = json.load(f)
    _assert_all_code_cells_parse(self, nb)
    self.assertEqual(len(nb["cells"]), 6)

    install_src = "".join(nb["cells"][1]["source"])
    self.assertIn("google-cloud-spark-connect", install_src)
    self.assertNotIn("xgboost", install_src)

    config_src = "".join(nb["cells"][2]["source"])
    self.assertIn(f'TRACKING_URI = "{_TRACKING_URI}"', config_src)
    self.assertIn(f'REGISTRY_URI = "{_REGISTRY_URI}"', config_src)
    self.assertNotIn("NUM_ROWS", config_src)

    setup_src = "".join(nb["cells"][3]["source"])
    self.assertIn("import google_cloud_managed_mlflow", setup_src)

    session_src = "".join(nb["cells"][4]["source"])
    self.assertIn('session_config.runtime_config.version = "4.0"', session_src)
    self.assertIn(
        "session_config.environment_config.execution_config.subnetwork_uri ="
        ' "default"',
        session_src,
    )
    self.assertNotIn("spark.dynamicAllocation.enabled", session_src)

    terminate_src = "".join(nb["cells"][5]["source"])
    self.assertIn("spark.stop(terminate=True)", terminate_src)

    summary = inspect_folder.inspect_notebook(out_path)
    self.assertTrue(summary["uses_mlflow"])
    self.assertTrue(summary["installs_managed_mlflow_plugin"])
    self.assertTrue(summary["sets_tracking_uri"])
    self.assertTrue(summary["sets_registry_uri"])
    self.assertEqual(summary["kernel_name"], "mlflow-demo")
    self.assertEqual(
        summary["kernel_display_name"], "Python 3.13 (mlflow-demo)"
    )
    self.assertEqual(summary["python_version"], "3.13")
    self.assertEqual(summary["imported_packages_not_in_pip_cells"], [])
    self.assertNotIn("skipped_pip_specs", summary)

  def test_round_trip_spark_xgboost_demo_runtime_4_0(self) -> None:
    out_path = self._run_new_notebook(
        "--template",
        "spark-xgboost-demo",
        "--spark-region",
        "us-central1",
        "--kernel-name",
        "mlflow-xgb",
    )
    with open(out_path, encoding="utf-8") as f:
      nb = json.load(f)
    _assert_all_code_cells_parse(self, nb)
    self.assertEqual(len(nb["cells"]), 10)

    install_src = "".join(nb["cells"][1]["source"])
    self.assertIn("xgboost>=3.4.0", install_src)

    config_src = "".join(nb["cells"][2]["source"])
    self.assertIn("NUM_ROWS = 200_000", config_src)

    session_src = "".join(nb["cells"][4]["source"])
    self.assertIn('session_config.runtime_config.version = "4.0"', session_src)
    self.assertIn(
        'props["spark.dynamicAllocation.enabled"] = "false"', session_src
    )

    summary = inspect_folder.inspect_notebook(out_path)
    self.assertTrue(summary["uses_mlflow"])
    self.assertTrue(summary["installs_managed_mlflow_plugin"])
    self.assertEqual(summary["python_version"], "3.13")
    self.assertEqual(summary["imported_packages_not_in_pip_cells"], [])
    self.assertNotIn("skipped_pip_specs", summary)

  def test_round_trip_spark_connect_runtime_3_0(self) -> None:
    out_path = self._run_new_notebook(
        "--spark-region",
        "us-central1",
        "--runtime-version",
        "3.0",
        "--python-version",
        "3.12",
    )
    with open(out_path, encoding="utf-8") as f:
      nb = json.load(f)
    _assert_all_code_cells_parse(self, nb)
    session_src = "".join(nb["cells"][4]["source"])
    self.assertIn('session_config.runtime_config.version = "3.0"', session_src)
    self.assertNotIn("subnetwork_uri", session_src)

    summary = inspect_folder.inspect_notebook(out_path)
    self.assertEqual(summary["python_version"], "3.12")
    self.assertEqual(summary["imported_packages_not_in_pip_cells"], [])

  def test_constructs_uris_with_registry_and_endpoint_overrides(self) -> None:
    out_path = os.path.join(self.tmp_dir, "overrides.ipynb")
    self._invoke_main([
        "--output",
        out_path,
        "--project",
        "proj-track",
        "--location",
        "us-central1",
        "--namespace",
        "ns-a",
        "--registry",
        "reg-b",
        "--registry-project",
        "proj-reg",
        "--registry-location",
        "europe-west4",
        "--endpoint",
        "custom-mlflow.googleapis.com",
        "--api-version",
        "v1beta1",
        "--experiment-name",
        "exp-override",
        "--template",
        "basic",
    ])
    with open(out_path, encoding="utf-8") as f:
      nb = json.load(f)
    _assert_all_code_cells_parse(self, nb)
    config_src = "".join(nb["cells"][2]["source"])
    self.assertIn(
        'TRACKING_URI = "https://custom-mlflow.googleapis.com/v1beta1'
        '/projects/proj-track/locations/us-central1/namespaces/ns-a"',
        config_src,
    )
    self.assertIn(
        'REGISTRY_URI = "https://custom-mlflow.googleapis.com/v1beta1'
        '/projects/proj-reg/locations/europe-west4/registries/reg-b"',
        config_src,
    )

  def test_accepts_explicit_tracking_and_registry_uri_overrides(self) -> None:
    out_path = os.path.join(self.tmp_dir, "explicit_uris.ipynb")
    self._invoke_main([
        "--output",
        out_path,
        "--tracking-uri",
        _TRACKING_URI,
        "--registry-uri",
        _REGISTRY_URI,
        "--experiment-name",
        "exp-explicit",
        "--template",
        "basic",
    ])
    with open(out_path, encoding="utf-8") as f:
      nb = json.load(f)
    _assert_all_code_cells_parse(self, nb)
    config_src = "".join(nb["cells"][2]["source"])
    self.assertIn(f'TRACKING_URI = "{_TRACKING_URI}"', config_src)
    self.assertIn(f'REGISTRY_URI = "{_REGISTRY_URI}"', config_src)

  def test_rejects_missing_or_invalid_mlflow_components(self) -> None:
    out_path = os.path.join(self.tmp_dir, "missing_components.ipynb")
    with self.assertRaisesRegex(SystemExit, r"--namespace"):
      self._invoke_main([
          "--output",
          out_path,
          "--project",
          "my-proj",
          "--location",
          "us-central1",
          "--registry",
          "reg-1",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--namespace"):
      self._invoke_main([
          "--output",
          out_path,
          "--project",
          "my-proj",
          "--location",
          "us-central1",
          "--namespace",
          "../registries/bad",
          "--registry",
          "reg-1",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--location"):
      self._invoke_main([
          "--output",
          out_path,
          "--project",
          "my-proj",
          "--location",
          "..",
          "--namespace",
          "ns-1",
          "--registry",
          "reg-1",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

  def test_rejects_empty_and_invalid_override_flags(self) -> None:
    out_path = os.path.join(self.tmp_dir, "bad_overrides.ipynb")
    with self.assertRaisesRegex(SystemExit, r"--registry-project"):
      self._invoke_main([
          "--output",
          out_path,
          "--project",
          "my-proj",
          "--location",
          "us-central1",
          "--namespace",
          "ns-1",
          "--registry",
          "reg-1",
          "--registry-project",
          "",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--registry-location"):
      self._invoke_main([
          "--output",
          out_path,
          "--project",
          "my-proj",
          "--location",
          "us-central1",
          "--namespace",
          "ns-1",
          "--registry",
          "reg-1",
          "--registry-location",
          "",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--tracking-uri"):
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          "",
          "--registry-uri",
          _REGISTRY_URI,
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--registry-uri"):
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          _TRACKING_URI,
          "--registry-uri",
          "",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--endpoint"):
      self._invoke_main([
          "--output",
          out_path,
          "--project",
          "my-proj",
          "--location",
          "us-central1",
          "--namespace",
          "ns-1",
          "--registry",
          "reg-1",
          "--endpoint",
          "evil.example",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--endpoint"):
      self._invoke_main([
          "--output",
          out_path,
          "--project",
          "my-proj",
          "--location",
          "us-central1",
          "--namespace",
          "ns-1",
          "--registry",
          "reg-1",
          "--endpoint",
          "...",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--tracking-uri"):
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          (
              "https://evil.example/v1alpha/projects/my-proj/locations/us-central1"
              "/namespaces/ns-1"
          ),
          "--registry-uri",
          _REGISTRY_URI,
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--registry-uri"):
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          _TRACKING_URI,
          "--registry-uri",
          _TRACKING_URI,  # Wrong collection (/namespaces/)
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--tracking-uri"):
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          (
              "https://mlflow.googleapis.com/v1alpha/projects/my-proj"
              "/locations/../namespaces/ns-1"
          ),
          "--registry-uri",
          _REGISTRY_URI,
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--tracking-uri"):
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          _TRACKING_URI + "\n",
          "--registry-uri",
          _REGISTRY_URI,
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

  def test_rejects_conflicting_uri_and_component_flags_and_allows_mixed_mode(
      self,
  ) -> None:
    out_path = os.path.join(self.tmp_dir, "conflict.ipynb")
    with self.assertRaisesRegex(SystemExit, r"--tracking-uri.*--namespace"):
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          _TRACKING_URI,
          "--namespace",
          "ns-1",
          "--registry-uri",
          _REGISTRY_URI,
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--registry-uri.*--registry"):
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          _TRACKING_URI,
          "--registry-uri",
          _REGISTRY_URI,
          "--registry",
          "reg-1",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(
        SystemExit, r"--registry-uri.*--registry-project"
    ):
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          _TRACKING_URI,
          "--registry-uri",
          _REGISTRY_URI,
          "--registry-project",
          "proj-reg",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    with self.assertRaisesRegex(SystemExit, r"--project"):
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          _TRACKING_URI,
          "--registry-uri",
          _REGISTRY_URI,
          "--project",
          "my-proj",
          "--experiment-name",
          "exp",
          "--template",
          "basic",
      ])

    # Valid mixed mode: explicit --tracking-uri with component-built registry.
    mixed_path = os.path.join(self.tmp_dir, "mixed.ipynb")
    self._invoke_main([
        "--output",
        mixed_path,
        "--tracking-uri",
        _TRACKING_URI,
        "--project",
        "my-proj",
        "--location",
        "us-central1",
        "--registry",
        "reg-1",
        "--experiment-name",
        "exp",
        "--template",
        "basic",
    ])
    with open(mixed_path, encoding="utf-8") as f:
      nb = json.load(f)
    config_src = "".join(nb["cells"][2]["source"])
    self.assertIn(f'TRACKING_URI = "{_TRACKING_URI}"', config_src)
    self.assertIn(f'REGISTRY_URI = "{_REGISTRY_URI}"', config_src)

  def test_infers_default_python_version_by_template_and_runtime(self) -> None:
    spark_3_0 = self._run_new_notebook(
        "--spark-region", "us-west1", "--runtime-version", "3.0"
    )
    self.assertEqual(
        inspect_folder.inspect_notebook(spark_3_0)["python_version"], "3.12"
    )
    basic_3_0 = self._run_new_notebook(
        "--template", "basic", "--runtime-version", "3.0", "--force"
    )
    self.assertEqual(
        inspect_folder.inspect_notebook(basic_3_0)["python_version"], "3.13"
    )

  def test_round_trip_basic_template_defaults_to_python_3_13(self) -> None:
    out_path = self._run_new_notebook("--template", "basic")
    with open(out_path, encoding="utf-8") as f:
      nb = json.load(f)
    _assert_all_code_cells_parse(self, nb)
    summary = inspect_folder.inspect_notebook(out_path)
    self.assertEqual(summary["python_version"], "3.13")
    self.assertEqual(summary["imported_packages_not_in_pip_cells"], [])

  def test_escapes_quotes_and_backslashes_in_cli_args(self) -> None:
    out_path = os.path.join(self.tmp_dir, "escaped.ipynb")
    self._invoke_main([
        "--output",
        out_path,
        "--tracking-uri",
        _TRACKING_URI,
        "--registry-uri",
        _REGISTRY_URI,
        "--experiment-name",
        'exp "quoted" \\slash\nline2',
        "--registered-model-name",
        'model "q"',
        "--spark-region",
        "us-central1",
        "--subnetwork",
        'projects/p/regions/r/subnetworks/s"1',
        "--session-id",
        "safe-session",
    ])
    with open(out_path, encoding="utf-8") as f:
      nb = json.load(f)
    _assert_all_code_cells_parse(self, nb)

  def test_rejects_newline_in_package_specifier_and_generic_kernel(
      self,
  ) -> None:
    out_path = os.path.join(self.tmp_dir, "bad.ipynb")
    with self.assertRaises(SystemExit) as bad_pkg:
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          _TRACKING_URI,
          "--registry-uri",
          _REGISTRY_URI,
          "--experiment-name",
          "exp",
          "--template",
          "basic",
          "--packages",
          "requests\nimport os",
      ])
    self.assertNotEqual(bad_pkg.exception.code, 0)

    with self.assertRaises(SystemExit) as bad_kernel:
      self._invoke_main([
          "--output",
          out_path,
          "--tracking-uri",
          _TRACKING_URI,
          "--registry-uri",
          _REGISTRY_URI,
          "--experiment-name",
          "exp",
          "--template",
          "basic",
          "--kernel-name",
          "python3",
      ])
    self.assertNotEqual(bad_kernel.exception.code, 0)

  def test_default_session_id_boundaries(self) -> None:
    for raw in ("x", "ab", "abcd", "1abc", "Exp---", "a" * 80, "a" * 62 + "-x"):
      sid = new_notebook._default_session_id(raw)
      self.assertRegex(sid, new_notebook._SESSION_ID_RE, msg=f"raw={raw!r}")

  def test_pep503_normalization_and_spark_connect_inference(self) -> None:
    self.assertEqual(
        new_notebook._dedupe_packages([
            "google_cloud_managed_mlflow",
            "scikit_learn>=1.0",
            "scikit-learn",
        ]),
        ["scikit_learn>=1.0"],
    )

    nb_path = os.path.join(self.tmp_dir, "byo.ipynb")
    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {
                "name": "python3",
                "display_name": "Python 3\n$(evil)",
            },
            "language_info": None,
        },
        "cells": [{
            "cell_type": "code",
            "metadata": {},
            "outputs": [],
            "source": [
                (
                    "!pip install google_cloud_managed_mlflow"
                    " git+https://example.com/pkg.git"
                    " scikit_learn; echo pwned\n"
                ),
                "!pip install lightgbm&& echo pwned2\n",
                "!pip install scipy||echo pwned3\n",
                "import mlflow\n",
                "import sklearn\n",
                (
                    "from google.cloud.managed_spark_connect import"
                    " ManagedSparkSession\n"
                ),
                "from pyspark.sql import functions as F\n",
            ],
        }],
    }
    with open(nb_path, "w", encoding="utf-8") as f:
      json.dump(nb, f)

    summary = inspect_folder.inspect_notebook(nb_path)
    self.assertTrue(summary["uses_mlflow"])
    self.assertTrue(summary["installs_managed_mlflow_plugin"])
    self.assertIsNone(summary["kernel_name"])
    self.assertIsNone(summary["kernel_display_name"])
    self.assertIsNone(summary["python_version"])
    self.assertEqual(
        summary["pip_packages"],
        [
            "google_cloud_managed_mlflow",
            "scikit_learn",
            "lightgbm",
            "scipy",
        ],
    )
    self.assertEqual(
        summary["skipped_pip_specs"],
        ["git+https://example.com/pkg.git"],
    )
    self.assertEqual(
        summary["imported_packages_not_in_pip_cells"],
        ["google-cloud-spark-connect[interactive,client]~=2.2"],
    )

  def test_handles_null_metadata_and_path_traversal_kernel(self) -> None:
    nb_path = os.path.join(self.tmp_dir, "nulls.ipynb")
    with open(nb_path, "w", encoding="utf-8") as f:
      json.dump({"metadata": None, "cells": None}, f)
    summary = inspect_folder.inspect_notebook(nb_path)
    self.assertFalse(summary["uses_mlflow"])
    self.assertIsNone(summary["kernel_name"])

    traversal_path = os.path.join(self.tmp_dir, "traversal.ipynb")
    with open(traversal_path, "w", encoding="utf-8") as f:
      json.dump(
          {
              "metadata": {
                  "kernelspec": {"name": "..", "display_name": "x\x00y"}
              },
              "cells": [],
          },
          f,
      )
    traversal_summary = inspect_folder.inspect_notebook(traversal_path)
    self.assertIsNone(traversal_summary["kernel_name"])
    self.assertIsNone(traversal_summary["kernel_display_name"])

    quoted_display_path = os.path.join(self.tmp_dir, "quoted_display.ipynb")
    with open(quoted_display_path, "w", encoding="utf-8") as f:
      json.dump(
          {
              "metadata": {
                  "kernelspec": {
                      "name": "custom-mlflow",
                      "display_name": (
                          "Python 3'; touch /tmp/pwned; echo $(id) '"
                      ),
                  }
              },
              "cells": [],
          },
          f,
      )
    quoted_summary = inspect_folder.inspect_notebook(quoted_display_path)
    self.assertEqual(quoted_summary["kernel_name"], "custom-mlflow")
    self.assertIsNone(quoted_summary["kernel_display_name"])


if __name__ == "__main__":
  unittest.main()
