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

"""Inspects a project folder to pick the managed-mlflow-notebook workflow mode.

Scans .ipynb files (skipping .venv and hidden dirs) and prints JSON with, per
notebook: whether it uses MLflow, its kernelspec, Python version, validated PEP
508 %pip packages (plus any skipped non-standard %pip specs), and inferred pip
packages from imports. The top-level "mode" is:

  - "existing": at least one notebook uses MLflow. Set up the .venv for it;
    don't generate a new notebook unless the user asks.
  - "fresh": no MLflow notebook found. Generate a new Spark Connect notebook.

Uses only the standard library so it runs with any python3 >= 3.9.

Example:
  python3 inspect_folder.py ~/my_project
"""

# Keeps `str | None` annotations working on Python 3.9 (macOS /usr/bin/python3).
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from typing import Any

# Import root -> pip requirement specifier, for imports whose names differ or
# that commonly appear in Managed MLflow notebooks.
_IMPORT_TO_PACKAGE = {
    "mlflow": "mlflow",
    "google_cloud_managed_mlflow": "google-cloud-managed-mlflow",
    "xgboost": "xgboost",
    "sklearn": "scikit-learn",
    "pandas": "pandas",
    "numpy": "numpy",
    "pyspark": "pyspark",
    "lightgbm": "lightgbm",
    "torch": "torch",
    "tensorflow": "tensorflow",
    "keras": "keras",
    "matplotlib": "matplotlib",
    "seaborn": "seaborn",
    "scipy": "scipy",
    "transformers": "transformers",
    "google.cloud.managed_spark_connect": (
        "google-cloud-spark-connect[interactive,client]~=2.2"
    ),
    "google.cloud.dataproc_spark_connect": "dataproc-spark-connect",
    "google.cloud.bigquery": "google-cloud-bigquery",
    "google.cloud.storage": "google-cloud-storage",
    "bigframes": "bigframes",
}

# Normalized package name -> normalized pip distributions that already provide
# it, so it isn't reported missing or installed at a conflicting version (e.g.
# full pyspark clobbering google-cloud-spark-connect's pyspark-client).
_PROVIDED_BY = {
    "mlflow": {"google-cloud-managed-mlflow"},
    "pyspark": {
        "google-cloud-spark-connect",
        "dataproc-spark-connect",
        "pyspark-client",
    },
    "pandas": {
        "google-cloud-spark-connect",
        "dataproc-spark-connect",
        "mlflow",
        "google-cloud-managed-mlflow",
    },
    "numpy": {
        "xgboost",
        "pandas",
        "scikit-learn",
        "mlflow",
        "google-cloud-managed-mlflow",
    },
    "scipy": {"xgboost", "scikit-learn"},
}

_PIP_LINE_RE = re.compile(r"^\s*[%!]\s*pip3?\s+install\s+(?P<args>.+)$")
_IMPORT_RE = re.compile(
    r"^\s*(?:from\s+(?P<from>[\w.]+)\s+import|import\s+(?P<imp>[\w.]+))"
)
_TRACKING_RE = re.compile(r"set_tracking_uri|TRACKING_URI\s*=")
_REGISTRY_RE = re.compile(r"set_registry_uri|REGISTRY_URI\s*=")
# Strict PEP 508 distribution requirement (no URLs, VCS refs, paths, or shell
# metacharacters) so pip_packages can be passed to setup_venv.sh safely.
_PEP508_SPEC_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?"
    r"(?:\[[A-Za-z0-9._,-]+\])?"
    r"(?:(?:===|==|~=|!=|<=|>=|<|>)[A-Za-z0-9.*+!_,-]+"
    r"(?:,(?:===|==|~=|!=|<=|>=|<|>)[A-Za-z0-9.*+!_,-]+)*)?$"
)
_KERNEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_GENERIC_KERNEL_NAMES = frozenset({"python", "python2", "python3"})
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
# Safe characters for kernel_display_name (no quotes or shell metacharacters) so
# single-quoting `--display-name '<KERNEL_DISPLAY_NAME>'` cannot break out.
_DISPLAY_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._:/+\-\[\]()]*$")


def _normalize_pkg_name(spec: str) -> str:
  """Returns the PEP 503 normalized distribution name for a requirement spec."""
  raw = re.split(r"[<>=!~\[ ;@]", spec, maxsplit=1)[0]
  return re.sub(r"[-_.]+", "-", raw).lower()


def _pip_packages(line: str) -> tuple[list[str], list[str]]:
  """Returns (safe_pep508_specs, skipped_specs) from a %pip/!pip install line."""
  match = _PIP_LINE_RE.match(line)
  if not match:
    return [], []
  raw_args = match.group("args")
  try:
    lexer = shlex.shlex(raw_args, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    tokens = list(lexer)
  except ValueError:
    return [], [raw_args.strip()]

  safe: list[str] = []
  skipped: list[str] = []
  skip_next = False
  for token in tokens:
    if skip_next:
      skipped.append(token)
      skip_next = False
      continue
    # Stop at shell command separators (including attached `mlflow; echo ...`
    # or `mlflow&&echo ...`).
    if token and set(token) <= {";", "&", "|"}:
      break
    if token in (
        "-r",
        "-c",
        "-e",
        "--requirement",
        "--constraint",
        "--editable",
    ):
      skipped.append(token)
      skip_next = True
      continue
    if token in (
        "--index-url",
        "-i",
        "--extra-index-url",
        "--find-links",
        "-f",
    ):
      skip_next = True
      continue
    if token.startswith("-"):
      continue
    if _PEP508_SPEC_RE.fullmatch(token):
      safe.append(token)
    else:
      skipped.append(token)
  return safe, skipped


def _import_package(module: str) -> str | None:
  for root, package in _IMPORT_TO_PACKAGE.items():
    if module == root or module.startswith(root + "."):
      return package
  return None


def _sanitize_kernel(
    kernelspec: dict[str, Any],
) -> tuple[str | None, str | None]:
  """Validates kernelspec name/display_name, treating generic python3 as None."""
  raw_name = kernelspec.get("name")
  if not isinstance(raw_name, str):
    return None, None
  clean_name = _CONTROL_CHARS_RE.sub("", raw_name).strip()
  if (
      not _KERNEL_NAME_RE.fullmatch(clean_name)
      or clean_name.lower() in _GENERIC_KERNEL_NAMES
  ):
    return None, None

  raw_display = kernelspec.get("display_name")
  if not isinstance(raw_display, str):
    return clean_name, None
  clean_display = _CONTROL_CHARS_RE.sub("", raw_display).strip()
  if not clean_display or not _DISPLAY_NAME_RE.fullmatch(clean_display):
    return clean_name, None
  return clean_name, clean_display


def inspect_notebook(path: str) -> dict[str, Any]:
  """Returns a summary of one notebook."""
  with open(path, encoding="utf-8") as f:
    notebook = json.load(f)
  if not isinstance(notebook, dict):
    raise ValueError("Notebook root JSON value must be an object.")

  pip_packages: list[str] = []
  skipped_pip_specs: list[str] = []
  imported: set[str] = set()
  has_tracking = has_registry = False
  for cell in notebook.get("cells") or []:
    if not isinstance(cell, dict) or cell.get("cell_type") != "code":
      continue
    source = cell.get("source") or ""
    text = "".join(source) if isinstance(source, list) else str(source)
    has_tracking |= bool(_TRACKING_RE.search(text))
    has_registry |= bool(_REGISTRY_RE.search(text))
    for line in text.splitlines():
      safe_specs, skipped_specs = _pip_packages(line)
      for package in safe_specs:
        if package not in pip_packages:
          pip_packages.append(package)
      for spec in skipped_specs:
        if spec and spec not in skipped_pip_specs:
          skipped_pip_specs.append(spec)
      match = _IMPORT_RE.match(line)
      if match:
        package = _import_package(match.group("from") or match.group("imp"))
        if package:
          imported.add(package)

  pip_names = {_normalize_pkg_name(p) for p in pip_packages}
  imported_by_base = {_normalize_pkg_name(p): p for p in imported}
  imported_names = set(imported_by_base)
  uses_mlflow = (
      "mlflow" in imported_names
      or "google-cloud-managed-mlflow" in imported_names
      or any("mlflow" in name for name in pip_names)
  )

  metadata = notebook.get("metadata") or {}
  if not isinstance(metadata, dict):
    metadata = {}
  kernelspec = metadata.get("kernelspec") or {}
  if not isinstance(kernelspec, dict):
    kernelspec = {}
  language_info = metadata.get("language_info") or {}
  if not isinstance(language_info, dict):
    language_info = {}

  kernel_name, kernel_display_name = _sanitize_kernel(kernelspec)
  version = str(language_info.get("version") or "")
  version_match = re.search(r"^(\d+\.\d+)", version)

  missing = sorted(
      spec
      for base, spec in imported_by_base.items()
      if base not in pip_names
      and not (
          _PROVIDED_BY.get(base, set())
          & (pip_names | (imported_names - {base}))
      )
  )
  result: dict[str, Any] = {
      "path": path,
      "uses_mlflow": uses_mlflow,
      "installs_managed_mlflow_plugin": (
          "google-cloud-managed-mlflow" in pip_names
      ),
      "sets_tracking_uri": has_tracking,
      "sets_registry_uri": has_registry,
      "kernel_name": kernel_name,
      "kernel_display_name": kernel_display_name,
      "python_version": version_match.group(1) if version_match else None,
      "pip_packages": pip_packages,
      "imported_packages_not_in_pip_cells": missing,
  }
  if skipped_pip_specs:
    result["skipped_pip_specs"] = skipped_pip_specs
  return result


def main() -> None:
  parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
  parser.add_argument("project_dir")
  args = parser.parse_args()

  root = os.path.abspath(os.path.expanduser(args.project_dir))
  if not os.path.isdir(root):
    sys.exit(f"ERROR: {root} is not a directory.")

  notebooks = []
  for dirpath, dirnames, filenames in os.walk(root):
    dirnames[:] = [
        d
        for d in dirnames
        if not d.startswith(".") and d not in ("node_modules", "__pycache__")
    ]
    for name in sorted(filenames):
      if name.endswith(".ipynb") and ".ipynb_checkpoints" not in dirpath:
        path = os.path.join(dirpath, name)
        try:
          notebooks.append(inspect_notebook(path))
        except (OSError, ValueError, TypeError, AttributeError) as e:
          notebooks.append({"path": path, "error": str(e)})

  mlflow_notebooks = [n for n in notebooks if n.get("uses_mlflow")]
  print(
      json.dumps(
          {
              "project_dir": root,
              "mode": "existing" if mlflow_notebooks else "fresh",
              "has_venv": os.path.isdir(os.path.join(root, ".venv")),
              "mlflow_notebooks": [n["path"] for n in mlflow_notebooks],
              "notebooks": notebooks,
          },
          indent=2,
      )
  )


if __name__ == "__main__":
  main()
