# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# /// script
# requires-python = ">=3.9"
# dependencies = ["pyspark", "sqlparse"]
# ///

"""Validates Spark SQL scripts against a target Spark Catalyst parser.

Splits each input SQL file into individual statements using `sqlparse`
(stripping
`--` and `/* ... */` comments while preserving `/*+ ... */` optimizer hints),
parses every statement with Spark's native `sqlParser().parsePlan(...)`, and
applies `SET` statements to `spark.conf` so subsequent statements are parsed
under the script's own settings.

Exit codes:
  0: All statements parsed and `SET` properties applied cleanly.
  1: One or more SQL statements or `SET` properties failed validation.
  2: Invalid CLI arguments, unreadable input files, or missing runtime deps.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Any, Sequence, TextIO

import sqlparse

_SET_RE = re.compile(
    r"^SET\s+`?([A-Za-z0-9_.-]+)`?\s*=\s*(.+)$",
    flags=re.IGNORECASE | re.DOTALL,
)


def split_sql(sql_text: str) -> list[str]:
  """Splits SQL text into statements with comments stripped (preserving hints)."""
  statements: list[str] = []
  for stmt in sqlparse.parse(sql_text):
    parts: list[str] = []
    for tok in stmt.flatten():
      if tok.ttype in sqlparse.tokens.Comment and not tok.value.startswith(
          "/*+"
      ):
        parts.append("\n" if "\n" in tok.value else " ")
      else:
        parts.append(tok.value)
    cleaned = "".join(parts).strip().rstrip(";").strip()
    if cleaned:
      statements.append(cleaned)
  return statements


def parse_set_statement(stmt: str) -> tuple[str, str] | None:
  """Extracts `(key, value)` from a Spark SQL `SET` statement, if matched."""
  match = _SET_RE.match(stmt)
  if not match:
    return None
  key = match.group(1)
  val = match.group(2).strip()
  if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
    val = val[1:-1]
  return key, val


def parse_conf_entries(entries: Sequence[str]) -> list[tuple[str, str]]:
  """Parses repeatable `KEY=VALUE` `--conf` CLI entries."""
  parsed: list[tuple[str, str]] = []
  for entry in entries:
    if "=" not in entry:
      raise ValueError(f"Invalid --conf entry {entry!r}: expected KEY=VALUE.")
    key, value = entry.split("=", 1)
    key = key.strip()
    if not key:
      raise ValueError(
          f"Invalid --conf entry {entry!r}: key must not be empty."
      )
    parsed.append((key, value))
  return parsed


def _create_spark_session(
    app_name: str,
    conf: Sequence[tuple[str, str]],
    work_dir: str = "",
) -> Any:
  """Creates a local SparkSession for Catalyst syntax and config validation."""
  from pyspark.sql import SparkSession  # pylint: disable=g-import-not-at-top

  builder = (
      SparkSession.builder.master("local[1]")
      .appName(app_name)
      .config("spark.ui.enabled", "false")
  )
  if work_dir:
    abs_work_dir = os.path.abspath(work_dir)
    builder = builder.config(
        "spark.sql.warehouse.dir",
        os.path.join(abs_work_dir, "spark-warehouse"),
    ).config("spark.local.dir", os.path.join(abs_work_dir, "spark-tmp"))
  for key, value in conf:
    builder = builder.config(key, value)
  return builder.getOrCreate()


def validate_sql_files(
    sql_files: Sequence[str],
    *,
    spark_session: Any = None,
    conf: Sequence[tuple[str, str]] = (),
    work_dir: str = "",
    app_name: str = "sql_validator",
    err_stream: TextIO = sys.stderr,
) -> int:
  """Validates SQL files with Catalyst `parsePlan` and `spark.conf.set`."""
  loaded_files: list[tuple[str, str]] = []
  for path in sql_files:
    with open(path, "r", encoding="utf-8") as fh:
      loaded_files.append((path, fh.read()))

  owns_spark = spark_session is None
  spark = (
      _create_spark_session(app_name=app_name, conf=conf, work_dir=work_dir)
      if owns_spark
      else spark_session
  )
  errors = 0
  try:
    parser = spark._jsparkSession.sessionState().sqlParser()  # pylint: disable=protected-access
    for path, sql_text in loaded_files:
      for idx, stmt in enumerate(split_sql(sql_text), start=1):
        try:
          parser.parsePlan(stmt)
          set_pair = parse_set_statement(stmt)
          if set_pair is not None:
            spark.conf.set(set_pair[0], set_pair[1])
        except Exception as exc:  # pylint: disable=broad-exception-caught
          print(
              f"ERROR in {path} (statement {idx}): {stmt[:120]}\n{exc}\n",
              file=err_stream,
          )
          errors += 1
  finally:
    if owns_spark:
      spark.stop()

  return 1 if errors else 0


def _build_arg_parser() -> argparse.ArgumentParser:
  """Builds the CLI argument parser."""
  parser = argparse.ArgumentParser(
      description=(
          "Validate Spark SQL scripts using the target Spark Catalyst parser "
          "and configuration validator."
      )
  )
  parser.add_argument(
      "sql_files",
      nargs="+",
      help="Path(s) to .sql file(s) to validate.",
  )
  parser.add_argument(
      "--conf",
      action="append",
      default=[],
      metavar="KEY=VALUE",
      help=(
          "Static Spark property passed to SparkSession.builder.config() "
          "before session creation (repeatable)."
      ),
  )
  parser.add_argument(
      "--work-dir",
      default="",
      help=(
          "Optional working directory for isolated spark-warehouse and "
          "spark-tmp paths."
      ),
  )
  parser.add_argument(
      "--app-name",
      default="sql_validator",
      help="Spark application name (default: sql_validator).",
  )
  return parser


def main(argv: Sequence[str] | None = None) -> int:
  parser = _build_arg_parser()
  try:
    args = parser.parse_args(argv)
  except SystemExit as exc:
    return int(exc.code) if isinstance(exc.code, int) else 2

  try:
    conf = parse_conf_entries(args.conf)
  except ValueError as exc:
    print(f"ERROR: {exc}", file=sys.stderr)
    return 2

  try:
    return validate_sql_files(
        args.sql_files,
        conf=conf,
        work_dir=args.work_dir,
        app_name=args.app_name,
    )
  except OSError as exc:
    print(f"ERROR reading SQL input: {exc}", file=sys.stderr)
    return 2
  except ImportError as exc:
    print(
        f"ERROR: Missing required dependency ({exc}). Run via "
        "`uv run --with=pyspark==<TARGET_SPARK> --with=sqlparse` or install "
        "`pyspark==<TARGET_SPARK>` and `sqlparse` in a temporary venv.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
  sys.exit(main())
