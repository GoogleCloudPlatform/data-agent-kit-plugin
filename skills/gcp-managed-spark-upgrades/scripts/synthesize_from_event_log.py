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
# dependencies = []
# ///

"""Extracts Spark event-log telemetry and emits calibrated synthetic data tools.

Reads a Spark event log (.jsonl, .txt, .gz, .zstd, or a directory/gs:// prefix
containing event logs) from a historical run of the workload, extracts physical
scan schemas, storage formats, filter selectivities, equi-join key alignments,
aggregation reduction ratios, downstream CAST target types, and output sink
contracts, and emits:

1. dataspec_<app_id>[_<run_id>]_temp.json: Calibrated dataset and sink
   specification.
2. datagen_<app_id>[_<run_id>]_temp.py: Standalone PySpark script that
   synthesizes relational + upgrade-hazard input datasets and writes
   manifest.json.
3. <script>_io_shim_<app_id>[_<run_id>]_temp.py (optional, when --source-script
   is given): Non-invasive PySpark wrapper that redirects production
   input/output paths to isolated _temp locations without modifying the user's
   production code.

Exit codes:
  0: Successfully parsed event log and emitted requested artifacts.
  1: Runtime or I/O error while reading logs or writing outputs.
  2: Missing, unreadable, or invalid Spark event log (mandatory gate).
"""

from __future__ import annotations

import argparse
import ast
import collections
import datetime
import gzip
import importlib
import io
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Dict, Iterator, List, Optional, Sequence, Set, Tuple, Union
import zlib

DATAGEN_VERSION = 2

TARGET_SIZE_PRESETS: Tuple[str, ...] = (
    "1mb",
    "10mb",
    "100mb",
    "1gb",
    "10gb",
    "100gb",
    "1tb",
)

_SIZE_UNIT_MULTIPLIERS: Dict[str, int] = {
    "b": 1,
    "kb": 1024,
    "kib": 1024,
    "mb": 1024**2,
    "mib": 1024**2,
    "gb": 1024**3,
    "gib": 1024**3,
    "tb": 1024**4,
    "tib": 1024**4,
}
_SIZE_LITERAL_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*(tib|gib|mib|kib|tb|gb|mb|kb|b)\s*$",
    re.IGNORECASE,
)
_TARGET_FILE_BYTES_LARGE = 128 * 1024 * 1024  # 128 MiB per part at >= 128 MiB
_TARGET_FILE_BYTES_MEDIUM = 16 * 1024 * 1024  # 16 MiB per part below 128 MiB

_GZIP_MAGIC = b"\x1f\x8b"
_ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"

_SPARK_EVENT_MARKERS = frozenset({
    "SparkListenerLogStart",
    "SparkListenerApplicationStart",
    "SparkListenerEnvironmentUpdate",
    "SparkListenerJobStart",
    "SparkListenerStageSubmitted",
    "SparkListenerTaskEnd",
    "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart",
})

_ABNORMAL_EXECUTOR_EXIT_KEYWORDS = (
    "oom",
    "outofmemory",
    "killed",
    "container",
    "exit code",
    "heartbeat",
    "lost",
    "fetchfailed",
)

_VOLATILE_EXPR_PATTERNS = (
    re.compile(r"\bcurrent_timestamp\s*\(", re.IGNORECASE),
    re.compile(r"\bcurrent_date\s*\(", re.IGNORECASE),
    re.compile(r"\bnow\s*\(", re.IGNORECASE),
    re.compile(r"\buuid\s*\(", re.IGNORECASE),
    re.compile(r"\brand(?:n)?\s*\(", re.IGNORECASE),
    re.compile(r"\bmonotonically_increasing_id\s*\(", re.IGNORECASE),
    re.compile(r"\binput_file_name\s*\(", re.IGNORECASE),
)

_SCAN_NODE_PREFIXES = (
    "FileScan ",
    "Scan ",
    "BatchScan ",
    "GpuFileGpuScan ",
    "CometScan ",
)

_JOIN_OPS = frozenset({
    "BroadcastHashJoin",
    "SortMergeJoin",
    "ShuffledHashJoin",
    "BroadcastNestedLoopJoin",
    "CartesianProduct",
})

_AGG_OPS = frozenset({
    "HashAggregate",
    "SortAggregate",
    "ObjectHashAggregate",
})

_RELATION_BOUNDARY_OPS = frozenset({
    "Join",
    "Union",
    "Aggregate",
    "Generate",
    "Expand",
    *_JOIN_OPS,
    *_AGG_OPS,
})

_FORMATTED_BLOCK_RE = re.compile(r"^\((\d+)\)\s+(.*?)\s*$")
_CODEGEN_SUFFIX_RE = re.compile(r"\s*\[codegen id\s*:\s*\d+\]\s*$")
_ATTR_REF_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)#(\d+)L?\b")
_CAST_HINT_RE = re.compile(
    r"\b(?:try_)?cast\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)(?:#(\d+)L?)?\s+as\s+"
    r"([a-zA-Z0-9_]+(?:\s*\(\s*\d+(?:\s*,\s*\d+)?\s*\))?)\s*\)",
    re.IGNORECASE,
)
_TRY_CAST_COL_RE = re.compile(
    r"\btry_cast\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)(?:#(\d+)L?)?\s+as\b",
    re.IGNORECASE,
)
_EQUAL_TO_FILTER_RE = re.compile(
    r"EqualTo\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)(?:#(\d+)L?)?\s*,\s*([^)]+?)\s*\)"
)
_IN_FILTER_RE = re.compile(
    r"\bIn\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)(?:#(\d+)L?)?\s*,\s*\[([^\]]+)\]\s*\)"
)
_COND_EQ_FILTER_RE = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)#(\d+)L?\s*=\s*([^\s,()]+)"
)
_COND_IN_FILTER_RE = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)#(\d+)L?\s+IN\s*\(([^)]+)\)",
    re.IGNORECASE,
)
_SIMPLE_COL_ALIAS_RE = re.compile(
    r"^\s*\(?\s*(?:`?[A-Za-z_][A-Za-z0-9_]*`?\.)?"
    r"`?([A-Za-z_][A-Za-z0-9_]*)`?#(\d+)L?\s+AS\s+"
    r"`?([A-Za-z_][A-Za-z0-9_]*)`?#(\d+)L?\s*\)?\s*$"
)
_CREATE_TEMP_VIEW_USING_RE = re.compile(
    r"CreateTempViewUsing(?:\s*\n(?:\s*Input[^\n]*\n)?\s*Arguments:\s*|\s+)"
    r"[^\n]*?\btableIdent\s*:\s*`?([A-Za-z_][A-Za-z0-9_.]*)`?"
    r"(?:[^\n]*?\bprovider\s*:\s*([A-Za-z0-9_.-]+))?"
    r"[^\n]*?\bMap\([^)\n]*?\bpath\s*->\s*([^,\)\s]+)",
    re.IGNORECASE,
)
_EPOCH_US_ALIAS_RE = re.compile(
    r"^\s*(\d{15,17})\s+AS\s+`?([A-Za-z_][A-Za-z0-9_]*)`?(?:#\d+L?)?\s*$"
)
_ISO_TS_ALIAS_RE = re.compile(
    r"^\s*(?:timestamp\s*)?['\"]?(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?)['\"]?\s+AS\s+`?([A-Za-z_][A-Za-z0-9_]*)`?(?:#\d+L?)?\s*$",
    re.IGNORECASE,
)
_EVENT_LOG_SUBPROCESS_TIMEOUT_SECS = 300
_CLI_RUN_ID_RE = re.compile(r"^[a-z0-9]{1,24}$")


class EventLogGateError(Exception):
  """Raised when the mandatory Spark event log is missing or invalid."""


def _sanitize_app_id(raw: str) -> str:
  """Sanitizes an `<app_id>` token to lowercase `[a-z0-9_-]`."""
  return re.sub(r"[^a-z0-9_-]", "_", (raw or "").strip().lower()) or "spark_app"


def sanitize_run_id(raw: str) -> str:
  """Sanitizes an optional `<run_id>` token to lowercase alphanumeric `[a-z0-9]`."""
  return re.sub(r"[^a-z0-9]", "", (raw or "").strip().lower())[:24]


def _temp_suffix(app_id: str, run_id: str = "") -> str:
  """Builds `<app_id>[_<run_id>]_temp` suffix for isolated temporary files."""
  clean_app = _sanitize_app_id(app_id)
  clean_run = sanitize_run_id(run_id)
  return f"{clean_app}_{clean_run}_temp" if clean_run else f"{clean_app}_temp"


def atomic_write_text(path: str, content: str) -> None:
  """Atomically writes UTF-8 text via a unique temp file in the target dir."""
  abs_path = os.path.abspath(path)
  parent = os.path.dirname(abs_path)
  os.makedirs(parent, exist_ok=True)
  tmp_path = os.path.join(
      parent,
      f".{os.path.basename(abs_path)}.{os.getpid()}.{secrets.token_hex(4)}.tmp",
  )
  created = False
  try:
    with open(tmp_path, "x", encoding="utf-8") as fh:
      created = True
      fh.write(content)
    os.replace(tmp_path, abs_path)
  except BaseException:
    if created:
      try:
        os.remove(tmp_path)
      except OSError:
        pass
    raise


def parse_target_size_bytes(raw: str) -> int:
  """Parses a size literal such as `1mb`, `10gb`, or `1tb` into bytes."""
  m = _SIZE_LITERAL_RE.match(raw)
  if not m:
    presets = ", ".join(TARGET_SIZE_PRESETS)
    raise ValueError(
        f"Invalid target size {raw!r}. Use a size literal such as {presets}."
    )
  amount = float(m.group(1))
  unit = m.group(2).lower()
  if amount <= 0:
    raise ValueError(f"Target size must be positive, got {raw!r}.")
  return max(1, int(round(amount * _SIZE_UNIT_MULTIPLIERS[unit])))


def format_size_bytes(num_bytes: int) -> str:
  """Formats byte counts compactly (e.g., `10mb`, `1gb`, `1tb`)."""
  for unit, div in (
      ("tb", 1024**4),
      ("gb", 1024**3),
      ("mb", 1024**2),
      ("kb", 1024),
  ):
    if num_bytes >= div:
      val = num_bytes / float(div)
      if abs(val - round(val)) < 1e-6:
        return f"{int(round(val))}{unit}"
      return f"{val:.2f}{unit}"
  return f"{int(num_bytes)}b"


def parse_scale_argument(
    raw_scale: str,
) -> Tuple[float, Optional[int], Optional[str]]:
  """Resolves `--scale` (target size preset/literal or float row multiplier)."""
  scale_str = str(raw_scale or "1.0").strip()
  if _SIZE_LITERAL_RE.match(scale_str):
    size_bytes = parse_target_size_bytes(scale_str)
    return 1.0, size_bytes, scale_str.lower()

  try:
    scale_val = float(scale_str)
  except ValueError as exc:
    presets = ", ".join(TARGET_SIZE_PRESETS)
    raise ValueError(
        f"Invalid --scale {raw_scale!r}. Provide a target size preset "
        f"({presets}) or a positive float multiplier (e.g. 0.5, 1.0)."
    ) from exc
  if not math.isfinite(scale_val) or scale_val <= 0:
    raise ValueError(
        f"--scale must be a finite positive number, got {scale_val}"
    )
  return scale_val, None, None


def compute_target_partitions(
    target_bytes: int, rows: int, orig_num_files: int = 1
) -> int:
  """Computes a balanced partition count scaling smoothly from 1MB to 1TB."""
  if target_bytes <= 0:
    return max(1, min(rows, orig_num_files))
  if target_bytes >= _TARGET_FILE_BYTES_LARGE:
    parts = int(math.ceil(target_bytes / float(_TARGET_FILE_BYTES_LARGE)))
  elif target_bytes >= _TARGET_FILE_BYTES_MEDIUM:
    parts = int(math.ceil(target_bytes / float(_TARGET_FILE_BYTES_MEDIUM)))
  else:
    parts = int(math.ceil(target_bytes / float(4 * 1024 * 1024)))
  return max(1, min(rows, parts))


def estimate_schema_bytes_per_row(
    schema: Sequence[Dict[str, Any]], fmt: str = "parquet"
) -> float:
  """Estimates raw/compressed on-disk bytes per row when event-log size is 0."""
  raw_bpr = 0.0
  for f in schema:
    dt = f.get("type", "string").strip().lower()
    if dt in ("boolean", "bool", "byte", "tinyint"):
      raw_bpr += 2.0
    elif dt in ("short", "smallint", "int", "integer", "date", "float"):
      raw_bpr += 6.0
    elif dt in ("bigint", "long", "double", "timestamp", "timestamp_ntz"):
      raw_bpr += 10.0
    elif dt.startswith("decimal"):
      raw_bpr += 12.0
    elif dt.startswith(("array<", "map<", "struct<")):
      raw_bpr += 48.0
    else:
      raw_bpr += 28.0
  raw_bpr = max(16.0, raw_bpr)
  compression_factor = (
      0.65 if fmt in ("parquet", "orc", "delta", "iceberg") else 1.25
  )
  return round(raw_bpr * compression_factor, 2)


def split_top_level_commas(text: str) -> List[str]:
  """Splits `text` on commas outside nested `<>`, `()`, `[]`, and quotes."""
  items: List[str] = []
  buf: List[str] = []
  angle = paren = bracket = 0
  in_quote: Optional[str] = None
  for ch in text:
    if in_quote:
      buf.append(ch)
      if ch == in_quote:
        in_quote = None
      continue
    if ch in ("'", '"'):
      in_quote = ch
      buf.append(ch)
    elif ch == "<":
      angle += 1
      buf.append(ch)
    elif ch == ">":
      angle = max(0, angle - 1)
      buf.append(ch)
    elif ch == "(":
      paren += 1
      buf.append(ch)
    elif ch == ")":
      paren = max(0, paren - 1)
      buf.append(ch)
    elif ch == "[":
      bracket += 1
      buf.append(ch)
    elif ch == "]":
      bracket = max(0, bracket - 1)
      buf.append(ch)
    elif ch == "," and angle == 0 and paren == 0 and bracket == 0:
      token = "".join(buf).strip()
      if token:
        items.append(token)
      buf = []
    else:
      buf.append(ch)
  tail = "".join(buf).strip()
  if tail:
    items.append(tail)
  return items


def clean_spark_dtype(raw_dtype: str) -> str:
  """Sanitizes Catalyst type strings while keeping nested structs/arrays/maps."""
  dt = raw_dtype.strip()
  out: List[str] = []
  angle = paren = 0
  for ch in dt:
    if ch == "<":
      angle += 1
      out.append(ch)
    elif ch == ">":
      if angle > 0:
        angle -= 1
        out.append(ch)
        if angle == 0:
          break
      else:
        break
    elif ch == "(":
      paren += 1
      out.append(ch)
    elif ch == ")":
      if paren > 0:
        paren -= 1
        out.append(ch)
        if angle == 0 and paren == 0:
          break
      else:
        break
    elif angle == 0 and paren == 0 and ch in ("[", ":", " "):
      break
    else:
      out.append(ch)
  if angle > 0:
    out.append(">" * angle)
  if paren > 0:
    out.append(")" * paren)
  cleaned = re.sub(r"\.\.\.+$", "", "".join(out).strip()).rstrip(".")
  return cleaned.lower() if cleaned else "string"


def clean_column_name(raw_name: str, fallback_idx: int) -> str:
  """Strips null bytes, BOMs, quotes, and Catalyst `#id` suffixes."""
  cleaned = (
      raw_name.replace("\x00", "")
      .replace("\xff", "")
      .replace("\xfe", "")
      .replace('"', "")
      .replace("`", "")
      .strip()
  )
  cleaned = re.sub(r"#\d+L?$", "", cleaned).strip()
  if not cleaned or cleaned == "...":
    return f"col_{fallback_idx}"
  return cleaned


def parse_catalyst_struct_fields(schema_str: str) -> List[Dict[str, Any]]:
  """Parses `struct<col1:int,col2:struct<a:string>>` into field dicts."""
  s = schema_str.strip()
  if s.lower().startswith("struct<") and s.endswith(">"):
    inner = s[len("struct<") : -1]
  elif s.lower().startswith("struct<"):
    inner = s[len("struct<") :]
  else:
    inner = s
  fields: List[Dict[str, Any]] = []
  for idx, item in enumerate(split_top_level_commas(inner)):
    if ":" not in item:
      continue
    raw_name, raw_type = item.split(":", 1)
    col_name = clean_column_name(raw_name, idx)
    dtype = clean_spark_dtype(raw_type)
    if col_name:
      fields.append({"name": col_name, "type": dtype, "nullable": True})
  return fields


def _is_ignored_event_log_member(name: str) -> bool:
  base = os.path.basename(name.strip())
  return (
      not base
      or base.startswith((".", "_", "appstatus_"))
      or base.endswith(".crc")
  )


def _resolve_event_log_sources(path_or_uri: str) -> List[str]:
  """Resolves a file/directory path or gs:// URI to ordered event log files."""
  target = path_or_uri.strip()
  if not target:
    raise EventLogGateError(
        "Missing mandatory --event-log argument. Synthetic data validation "
        "requires a Spark event log path or gs:// URI from the workload."
    )
  if target.startswith("gs://"):
    try:
      proc = subprocess.run(
          ["gcloud", "storage", "ls", "-r", target],
          capture_output=True,
          text=True,
          check=True,
          timeout=60,
      )
    except (OSError, subprocess.SubprocessError) as exc:
      raise EventLogGateError(
          f"Unable to access GCS Spark event log '{target}': {exc}"
      ) from exc
    files = [
        line.strip()
        for line in proc.stdout.splitlines()
        if line.strip().startswith("gs://")
        and not line.strip().endswith((":", "/"))
        and not _is_ignored_event_log_member(line.strip())
    ]
    if not files:
      raise EventLogGateError(
          f"No Spark event log files found at GCS URI '{target}'."
      )
    return sorted(files)

  if not os.path.exists(target):
    raise EventLogGateError(f"Spark event log path '{target}' does not exist.")
  if os.path.isdir(target):
    candidates: List[str] = []
    for root, dirs, fnames in os.walk(target):
      dirs[:] = sorted(d for d in dirs if not d.startswith("."))
      for fn in sorted(fnames):
        if not _is_ignored_event_log_member(fn):
          candidates.append(os.path.join(root, fn))
    if not candidates:
      raise EventLogGateError(
          f"Directory '{target}' contains no Spark event log files."
      )
    return candidates
  return [target]


class _PrefixedBinaryStream(io.RawIOBase):
  """Prepends already-peeked bytes ahead of a streaming binary pipe."""

  def __init__(self, prefix: bytes, stream: Any) -> None:
    super().__init__()
    self._prefix = bytearray(prefix)
    self._stream = stream

  def readable(self) -> bool:
    return True

  def readinto(self, b: Any) -> int:
    if self._prefix:
      n = min(len(b), len(self._prefix))
      b[:n] = self._prefix[:n]
      del self._prefix[:n]
      return n
    chunk = self._stream.read(len(b))
    if not chunk:
      return 0
    n = len(chunk)
    b[:n] = chunk
    return n


def _zstd_missing_message(source_name: str) -> str:
  return (
      f"Event log '{source_name}' is zstd-compressed, and neither Python "
      "'compression.zstd', 'zstandard', nor the 'zstd' CLI is available. "
      "Install the 'zstd' CLI (for example, 'apt-get install zstd' or "
      "'brew install zstd') or the 'zstandard' Python package, or decompress "
      "the event log before running."
  )


def _start_process_watchdog(
    proc: subprocess.Popen[bytes], deadline: float
) -> Tuple[threading.Event, threading.Timer]:
  """Starts a daemon timer that kills `proc` when `deadline` expires."""
  timed_out = threading.Event()

  def _on_timeout() -> None:
    timed_out.set()
    if proc.poll() is None:
      try:
        proc.kill()
      except OSError:
        pass

  delay = max(0.0, deadline - time.monotonic())
  timer = threading.Timer(delay, _on_timeout)
  timer.daemon = True
  timer.start()
  return timed_out, timer


def _iter_zstd_stream_lines(
    binary_stream: Any,
    source_name: str,
    local_path: Optional[str] = None,
    deadline: Optional[float] = None,
    parent_timed_out: Optional[threading.Event] = None,
) -> Iterator[str]:
  """Streams UTF-8 lines from a zstd-compressed binary stream or local path."""
  try:
    std_zstd = importlib.import_module("compression.zstd")
    if hasattr(std_zstd, "open"):
      with std_zstd.open(
          binary_stream, mode="rt", encoding="utf-8", errors="replace"
      ) as zf:
        for line in zf:
          if (parent_timed_out is not None and parent_timed_out.is_set()) or (
              deadline is not None and time.monotonic() > deadline
          ):
            raise EventLogGateError(
                f"Timed out decompressing zstd event log '{source_name}'."
            )
          yield line
      if parent_timed_out is not None and parent_timed_out.is_set():
        raise EventLogGateError(
            f"Timed out decompressing zstd event log '{source_name}'."
        )
      return
    data = std_zstd.decompress(binary_stream.read())
    if (parent_timed_out is not None and parent_timed_out.is_set()) or (
        deadline is not None and time.monotonic() > deadline
    ):
      raise EventLogGateError(
          f"Timed out decompressing zstd event log '{source_name}'."
      )
    for line in data.decode("utf-8", errors="replace").splitlines():
      yield line
    return
  except ImportError:
    pass
  except EventLogGateError:
    raise
  except Exception as exc:  # pylint: disable=broad-exception-caught
    if parent_timed_out is not None and parent_timed_out.is_set():
      raise EventLogGateError(
          f"Timed out decompressing zstd event log '{source_name}'."
      ) from exc
    raise EventLogGateError(
        f"Failed to decompress zstd event log '{source_name}': {exc}"
    ) from exc

  try:
    zstandard = importlib.import_module("zstandard")
    dctx = zstandard.ZstdDecompressor()
    with dctx.stream_reader(binary_stream) as reader:
      with io.TextIOWrapper(
          reader, encoding="utf-8", errors="replace"
      ) as text_fh:
        for line in text_fh:
          if (parent_timed_out is not None and parent_timed_out.is_set()) or (
              deadline is not None and time.monotonic() > deadline
          ):
            raise EventLogGateError(
                f"Timed out decompressing zstd event log '{source_name}'."
            )
          yield line
    if parent_timed_out is not None and parent_timed_out.is_set():
      raise EventLogGateError(
          f"Timed out decompressing zstd event log '{source_name}'."
      )
    return
  except ImportError:
    pass
  except EventLogGateError:
    raise
  except Exception as exc:  # pylint: disable=broad-exception-caught
    if parent_timed_out is not None and parent_timed_out.is_set():
      raise EventLogGateError(
          f"Timed out decompressing zstd event log '{source_name}'."
      ) from exc
    raise EventLogGateError(
        f"Failed to decompress zstd event log '{source_name}': {exc}"
    ) from exc

  zstd_bin = shutil.which("zstd")
  if not zstd_bin:
    raise EventLogGateError(_zstd_missing_message(source_name))

  eff_deadline = (
      deadline
      if deadline is not None
      else time.monotonic() + _EVENT_LOG_SUBPROCESS_TIMEOUT_SECS
  )
  cmd = [zstd_bin, "-dc", "--", local_path] if local_path else [zstd_bin, "-dc"]
  proc = subprocess.Popen(
      cmd,
      stdin=None if local_path else subprocess.PIPE,
      stdout=subprocess.PIPE,
      stderr=subprocess.PIPE,
  )
  zstd_timed_out, zstd_watchdog = _start_process_watchdog(proc, eff_deadline)
  stderr_chunks: List[bytes] = []

  def _drain_stderr() -> None:
    if proc.stderr is not None:
      stderr_chunks.append(proc.stderr.read())

  def _feed_stdin() -> None:
    assert proc.stdin is not None
    try:
      while True:
        chunk = binary_stream.read(65536)
        if not chunk:
          break
        proc.stdin.write(chunk)
    except OSError:
      pass
    finally:
      try:
        proc.stdin.close()
      except OSError:
        pass

  err_thread = threading.Thread(target=_drain_stderr, daemon=True)
  err_thread.start()
  feed_thread: Optional[threading.Thread] = None
  if not local_path:
    feed_thread = threading.Thread(target=_feed_stdin, daemon=True)
    feed_thread.start()

  completed = False
  try:
    assert proc.stdout is not None
    text_out = io.TextIOWrapper(proc.stdout, encoding="utf-8", errors="replace")
    try:
      for line in text_out:
        if (
            zstd_timed_out.is_set()
            or (parent_timed_out is not None and parent_timed_out.is_set())
            or time.monotonic() > eff_deadline
        ):
          raise subprocess.TimeoutExpired(
              cmd, _EVENT_LOG_SUBPROCESS_TIMEOUT_SECS
          )
        yield line
    finally:
      text_out.close()
    if zstd_timed_out.is_set() or (
        parent_timed_out is not None and parent_timed_out.is_set()
    ):
      raise subprocess.TimeoutExpired(cmd, _EVENT_LOG_SUBPROCESS_TIMEOUT_SECS)
    remaining = max(0.1, eff_deadline - time.monotonic())
    proc.wait(timeout=remaining)
    completed = True
  except subprocess.TimeoutExpired as exc:
    proc.kill()
    proc.wait()
    raise EventLogGateError(
        f"Timed out decompressing zstd event log '{source_name}'."
    ) from exc
  except OSError as exc:
    proc.kill()
    proc.wait()
    if zstd_timed_out.is_set() or (
        parent_timed_out is not None and parent_timed_out.is_set()
    ):
      raise EventLogGateError(
          f"Timed out decompressing zstd event log '{source_name}'."
      ) from exc
    raise EventLogGateError(
        f"Failed to decompress zstd event log '{source_name}': {exc}"
    ) from exc
  finally:
    zstd_watchdog.cancel()
    if not completed and proc.poll() is None:
      proc.kill()
      proc.wait()
    if feed_thread is not None:
      feed_thread.join(timeout=5.0)
    err_thread.join(timeout=5.0)

  if proc.returncode != 0:
    err_msg = b"".join(stderr_chunks).decode("utf-8", errors="replace").strip()
    raise EventLogGateError(
        f"Failed to decompress zstd event log '{source_name}': {err_msg}"
    )


def iter_event_log_lines(source: str) -> Iterator[str]:
  """Streams lines from a local or gs:// Spark event log."""
  if source.startswith("gs://"):
    cmd = ["gcloud", "storage", "cat", source]
    deadline = time.monotonic() + _EVENT_LOG_SUBPROCESS_TIMEOUT_SECS
    try:
      proc = subprocess.Popen(
          cmd,
          stdout=subprocess.PIPE,
          stderr=subprocess.PIPE,
      )
    except OSError as exc:
      raise EventLogGateError(
          f"Failed reading GCS event log '{source}': {exc}"
      ) from exc

    gcs_timed_out, gcs_watchdog = _start_process_watchdog(proc, deadline)
    stderr_chunks: List[bytes] = []

    def _drain_gcs_stderr() -> None:
      if proc.stderr is not None:
        stderr_chunks.append(proc.stderr.read())

    err_thread = threading.Thread(target=_drain_gcs_stderr, daemon=True)
    err_thread.start()
    completed = False
    try:
      assert proc.stdout is not None
      prefix = proc.stdout.read(4)
      if gcs_timed_out.is_set() or time.monotonic() > deadline:
        raise subprocess.TimeoutExpired(cmd, _EVENT_LOG_SUBPROCESS_TIMEOUT_SECS)
      buffered = io.BufferedReader(_PrefixedBinaryStream(prefix, proc.stdout))
      if prefix.startswith(_GZIP_MAGIC) or source.endswith((".gz", ".gzip")):
        with gzip.GzipFile(fileobj=buffered) as gz:
          for line in io.TextIOWrapper(gz, encoding="utf-8", errors="replace"):
            if gcs_timed_out.is_set() or time.monotonic() > deadline:
              raise subprocess.TimeoutExpired(
                  cmd, _EVENT_LOG_SUBPROCESS_TIMEOUT_SECS
              )
            yield line
      elif prefix.startswith(_ZSTD_MAGIC) or source.endswith(
          (".zst", ".zstd", ".zstd.inprogress")
      ):
        yield from _iter_zstd_stream_lines(
            buffered,
            source,
            local_path=None,
            deadline=deadline,
            parent_timed_out=gcs_timed_out,
        )
      else:
        for line in io.TextIOWrapper(
            buffered, encoding="utf-8", errors="replace"
        ):
          if gcs_timed_out.is_set() or time.monotonic() > deadline:
            raise subprocess.TimeoutExpired(
                cmd, _EVENT_LOG_SUBPROCESS_TIMEOUT_SECS
            )
          yield line
      if gcs_timed_out.is_set():
        raise subprocess.TimeoutExpired(cmd, _EVENT_LOG_SUBPROCESS_TIMEOUT_SECS)
      remaining = max(0.1, deadline - time.monotonic())
      proc.wait(timeout=remaining)
      completed = True
    except EventLogGateError:
      raise
    except (
        OSError,
        subprocess.SubprocessError,
        gzip.BadGzipFile,
        EOFError,
        zlib.error,
    ) as exc:
      proc.kill()
      proc.wait()
      if gcs_timed_out.is_set() or isinstance(exc, subprocess.TimeoutExpired):
        raise EventLogGateError(
            f"Timed out reading GCS event log '{source}' after "
            f"{_EVENT_LOG_SUBPROCESS_TIMEOUT_SECS}s."
        ) from exc
      raise EventLogGateError(
          f"Failed reading GCS event log '{source}': {exc}"
      ) from exc
    finally:
      gcs_watchdog.cancel()
      if not completed and proc.poll() is None:
        proc.kill()
        proc.wait()
      if proc.stdout is not None:
        try:
          proc.stdout.close()
        except OSError:
          pass
      err_thread.join(timeout=5.0)

    if proc.returncode != 0:
      err_msg = (
          b"".join(stderr_chunks).decode("utf-8", errors="replace").strip()
      )
      raise EventLogGateError(
          f"Failed reading GCS event log '{source}': {err_msg}"
      )
    return

  try:
    with open(source, "rb") as fh:
      magic = fh.read(4)
    if magic.startswith(_GZIP_MAGIC) or source.endswith((".gz", ".gzip")):
      with gzip.open(source, "rt", encoding="utf-8", errors="replace") as gz:
        for line in gz:
          yield line
      return
    if magic.startswith(_ZSTD_MAGIC) or source.endswith(
        (".zst", ".zstd", ".zstd.inprogress")
    ):
      with open(source, "rb") as fh:
        yield from _iter_zstd_stream_lines(fh, source, local_path=source)
      return

    with open(source, "r", encoding="utf-8", errors="replace") as fh:
      for line in fh:
        yield line
  except EventLogGateError:
    raise
  except (OSError, gzip.BadGzipFile, EOFError, zlib.error) as exc:
    raise EventLogGateError(
        f"Failed reading Spark event log '{source}': {exc}"
    ) from exc


def _parse_numeric_acc_value(raw_val: Any) -> Optional[float]:
  """Parses Spark accumulator updates (numeric or stringified integers/bytes)."""
  if raw_val is None or isinstance(raw_val, bool):
    return None
  text = str(raw_val).strip().replace(",", "")
  if not text:
    return None
  try:
    return float(text)
  except ValueError:
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:ms|B|bytes)?\b", text)
    if m:
      try:
        return float(m.group(1))
      except ValueError:
        return None
  return None


class AccumulatorTracker:
  """Aggregates Spark task and driver accumulator values per accumulator ID."""

  def __init__(self) -> None:
    self._task_values: Dict[int, Dict[Tuple[int, int], float]] = (
        collections.defaultdict(dict)
    )
    self._driver_values: Dict[int, float] = {}

  def record_task(
      self, acc_id: int, stage_id: int, task_id: int, value: float
  ) -> None:
    self._task_values[acc_id][(stage_id, task_id)] = value

  def record_driver(self, acc_id: int, value: float) -> None:
    self._driver_values[acc_id] = value

  def total(self, acc_id: int) -> Optional[float]:
    task_vals = self._task_values.get(acc_id)
    if task_vals:
      return sum(task_vals.values())
    if acc_id in self._driver_values:
      return self._driver_values[acc_id]
    return None


def _extract_balanced_bracket(text: str, start: int) -> Tuple[str, int]:
  """Returns `(inner_text, close_idx)` for the `[` bracket at `start`."""
  depth = 0
  for pos in range(start, len(text)):
    if text[pos] == "[":
      depth += 1
    elif text[pos] == "]":
      depth -= 1
      if depth == 0:
        return text[start + 1 : pos], pos
  return text[start + 1 :], len(text) - 1


def _extract_clause_bracket(text: str, label: str) -> Optional[str]:
  """Extracts balanced bracket content following a formatted plan clause label."""
  idx = text.find(label)
  if idx < 0:
    return None
  after = text[idx + len(label) :]
  m_cnt = re.search(r"^\s*\[\d+\]\s*:\s*\[", after)
  if m_cnt:
    start = idx + len(label) + m_cnt.end() - 1
  else:
    start = text.find("[", idx + len(label))
  if start < 0:
    return None
  inner, _ = _extract_balanced_bracket(text, start)
  return inner


def _extract_read_schema(text: str) -> List[Dict[str, Any]]:
  """Extracts the richest non-truncated `ReadSchema: struct<...>` field list."""
  candidates: List[Tuple[Tuple[int, int], List[Dict[str, Any]]]] = []
  for m in re.finditer(r"ReadSchema:", text):
    sub = text[m.end() :].strip()
    if not sub.lower().startswith("struct<"):
      continue
    angle = 0
    end_pos = len(sub)
    closed = False
    for i, ch in enumerate(sub):
      if ch == "<":
        angle += 1
      elif ch == ">":
        angle -= 1
        if angle == 0:
          end_pos = i + 1
          closed = True
          break
    raw_struct = sub[:end_pos]
    not_truncated = 1 if (closed and "..." not in raw_struct) else 0
    fields = parse_catalyst_struct_fields(raw_struct)
    candidates.append(((not_truncated, len(fields)), fields))
  if not candidates:
    return []
  return max(candidates, key=lambda item: item[0])[1]


def _is_valid_location_uri(token: str) -> bool:
  """Filters out Spark plan clauses or truncated tokens from Location lists."""
  t = token.strip()
  if t.endswith("..."):
    return False
  lower_t = t.lower()
  if lower_t.startswith((
      "partitionfilters:",
      "pushedfilters:",
      "datafilters:",
      "readschema:",
      "format:",
      "batched:",
  )):
    return False
  return "://" in t or t.startswith("/")


def _extract_location_uris(text: str) -> List[str]:
  """Extracts storage URIs from `Location: InMemoryFileIndex...[uri1, uri2]`."""
  best_uris: List[str] = []
  for m in re.finditer(r"Location:", text):
    line = text[m.start() :].splitlines()[0]
    bracket = _extract_clause_bracket(line, "Location:")
    if not bracket:
      continue
    uris = [
        u.strip()
        for u in split_top_level_commas(bracket)
        if _is_valid_location_uri(u.strip())
    ]
    if len(uris) > len(best_uris):
      best_uris = uris
  return best_uris


def _extract_scan_format(header: str, body: str) -> str:
  """Infers normalized storage format (`parquet`, `csv`, `json`, etc.)."""
  m_fmt = re.search(r"\bFormat:\s*([A-Za-z0-9_.-]+)", body)
  if m_fmt:
    raw = m_fmt.group(1).strip().lower()
    for known in (
        "parquet",
        "csv",
        "json",
        "orc",
        "avro",
        "text",
        "delta",
        "iceberg",
    ):
      if known in raw:
        return known
  low_h = header.lower()
  if "bigquery" in low_h or "bigquery" in body.lower():
    return "bigquery"
  if "hivetablerelation" in low_h or "scan hive" in low_h:
    return "hive"
  for token in (
      "parquet",
      "csv",
      "json",
      "orc",
      "avro",
      "text",
      "delta",
      "iceberg",
  ):
    if re.search(rf"\b{token}\b", low_h):
      return token
  return "parquet"


def _parse_formatted_blocks(plan_text: str) -> Dict[str, List[str]]:
  """Maps formatted-plan operator headers (without `(N)` / codegen) to bodies."""
  blocks: Dict[str, List[str]] = collections.defaultdict(list)
  current_header: Optional[str] = None
  current_lines: List[str] = []
  for line in plan_text.splitlines():
    m = _FORMATTED_BLOCK_RE.match(line)
    if m:
      if current_header is not None:
        blocks[current_header].append("\n".join(current_lines))
      current_header = _CODEGEN_SUFFIX_RE.sub("", m.group(2)).strip()
      current_lines = []
    elif current_header is not None:
      current_lines.append(line)
  if current_header is not None:
    blocks[current_header].append("\n".join(current_lines))
  return blocks


def _enrich_plan_metrics(
    node: Dict[str, Any], acc_tracker: AccumulatorTracker
) -> Dict[str, float]:
  """Resolves metric totals on a single `SparkPlanInfo` node."""
  resolved: Dict[str, float] = {}
  for metric in node.get("metrics") or []:
    acc_id = metric.get("accumulatorId")
    name = (metric.get("name") or "").strip().lower()
    if acc_id is not None and name:
      val = acc_tracker.total(int(acc_id))
      if val is not None:
        resolved[name] = val
  return resolved


def _walk_plan_nodes(
    node: Optional[Dict[str, Any]],
) -> Iterator[Dict[str, Any]]:
  """Depth-first traversal over `SparkPlanInfo` JSON nodes."""
  if not isinstance(node, dict):
    return
  yield node
  for child in node.get("children") or []:
    yield from _walk_plan_nodes(child)


def _extract_filter_anchors_with_attrs(
    text: str,
) -> List[Tuple[str, Optional[str], str]]:
  """Extracts `(col_name, attr_id_or_none, literal)` anchors from filter text."""
  anchors: List[Tuple[str, Optional[str], str]] = []
  seen: Set[Tuple[str, Optional[str], str]] = set()

  def _add(col: str, attr_id: Optional[str], raw_lit: str) -> None:
    lit = raw_lit.strip().strip("'\"")
    if not lit or lit == "?" or lit.lower() in ("null", "none"):
      return
    # Skip column-to-column predicates like `a#1 = b#2`.
    if _ATTR_REF_RE.search(lit):
      return
    key = (col, attr_id, lit)
    if key not in seen:
      seen.add(key)
      anchors.append(key)

  for m in _EQUAL_TO_FILTER_RE.finditer(text):
    _add(clean_column_name(m.group(1), 0), m.group(2), m.group(3))
  for m in _IN_FILTER_RE.finditer(text):
    col = clean_column_name(m.group(1), 0)
    attr_id = m.group(2)
    for raw_v in split_top_level_commas(m.group(3)):
      _add(col, attr_id, raw_v)
  for m in _COND_EQ_FILTER_RE.finditer(text):
    _add(clean_column_name(m.group(1), 0), m.group(2), m.group(3))
  for m in _COND_IN_FILTER_RE.finditer(text):
    col = clean_column_name(m.group(1), 0)
    attr_id = m.group(2)
    for raw_v in split_top_level_commas(m.group(3)):
      _add(col, attr_id, raw_v)
  return anchors


def _extract_filter_anchors(text: str) -> Dict[str, List[str]]:
  """Extracts literal anchor values per column from PushedFilters / Filter text."""
  anchors: Dict[str, List[str]] = collections.defaultdict(list)
  for col, _, lit in _extract_filter_anchors_with_attrs(text):
    if lit not in anchors[col]:
      anchors[col].append(lit)
  return dict(anchors)


_SINK_READ_OPTION_KEYS = frozenset({
    "header",
    "sep",
    "delimiter",
    "quote",
    "escape",
    "linesep",
    "nullvalue",
    "emptyvalue",
    "nanvalue",
    "positiveinf",
    "negativeinf",
    "dateformat",
    "timestampformat",
    "encoding",
    "charset",
    "multiline",
})
_SINK_WHITESPACE_SENSITIVE_OPT_KEYS = frozenset({
    "sep",
    "delimiter",
    "quote",
    "escape",
    "linesep",
    "emptyvalue",
})


_SINK_OPT_SPLIT_RE = re.compile(r",\s*(?=[A-Za-z_][A-Za-z0-9_.-]*=)")


def _parse_sink_read_options(raw_opts: Optional[str]) -> dict[str, str]:
  """Extracts safe read-back format options from Spark's `[k=v, ...]` block."""
  if not raw_opts or not raw_opts.strip():
    return {}
  opts: dict[str, str] = {}
  for item in _SINK_OPT_SPLIT_RE.split(raw_opts):
    if "=" not in item:
      continue
    raw_k, raw_v = item.split("=", 1)
    key = raw_k.strip().lower()
    if key not in _SINK_READ_OPTION_KEYS:
      continue
    opts[key] = (
        raw_v
        if key in _SINK_WHITESPACE_SENSITIVE_OPT_KEYS
        else raw_v.strip()
    )
  return opts


def _extract_volatile_clause(line: str) -> str:
  """Extracts inner comma-separated expression list from a formatted plan line."""
  m_out = re.search(r"\boutput\s*=\s*\[", line)
  if m_out:
    clause, _ = _extract_balanced_bracket(line, m_out.end() - 1)
    return clause
  m_agg = re.search(r"\bAggregate\s*\[", line)
  if m_agg:
    _, keys_end = _extract_balanced_bracket(line, m_agg.end() - 1)
    m_res = re.search(r"^\s*,\s*\[", line[keys_end + 1 :])
    if m_res:
      clause, _ = _extract_balanced_bracket(
          line, keys_end + 1 + m_res.end() - 1
      )
      return clause
  for label in ("Output", "Project", "Results", "Arguments", "Input"):
    clause = _extract_clause_bracket(line, label)
    if clause is not None:
      return clause
  stripped = line.strip()
  if stripped.startswith("[") and stripped.endswith("]"):
    return stripped[1:-1]
  return line


def _is_folded_runtime_timestamp(
    expr_item: str,
    app_info: Optional[Dict[str, Any]],
    exec_start_ms: Optional[int] = None,
) -> bool:
  """Detects Catalyst constant-folded `current_timestamp()`/`now()` literals."""
  if not isinstance(app_info, dict):
    return False
  start_ms = _safe_int(app_info.get("start_time_ms"))
  if start_ms is None:
    return False
  end_ms = _safe_int(app_info.get("end_time_ms"))
  fallback_hi = _safe_int(exec_start_ms)
  upper_base = start_ms
  if end_ms is not None and end_ms >= upper_base:
    upper_base = end_ms
  elif fallback_hi is not None and fallback_hi >= upper_base:
    upper_base = fallback_hi
  lo_ms = start_ms - 120_000
  hi_ms = upper_base + 300_000

  m_epoch = _EPOCH_US_ALIAS_RE.match(expr_item)
  if m_epoch:
    ts_ms = int(m_epoch.group(1)) // 1000
    return lo_ms <= ts_ms <= hi_ms

  m_iso = _ISO_TS_ALIAS_RE.match(expr_item)
  if m_iso:
    iso_raw = m_iso.group(1).replace(" ", "T")
    try:
      dt = datetime.datetime.fromisoformat(iso_raw)
    except ValueError:
      return False
    if dt.tzinfo is None:
      dt = dt.replace(tzinfo=datetime.timezone.utc)
    ts_ms = int(dt.timestamp() * 1000)
    return lo_ms <= ts_ms <= hi_ms

  return False


def _extract_sink_from_plan_text(
    exec_id: int,
    plan_text: str,
    root_node: Optional[Dict[str, Any]],
    acc_tracker: AccumulatorTracker,
    app_info: Optional[Dict[str, Any]] = None,
    exec_start_ms: Optional[int] = None,
) -> List[Dict[str, Any]]:
  """Extracts output sink metadata from physical/logical plan descriptions."""
  sinks: List[Dict[str, Any]] = []
  if not plan_text and not root_node:
    return sinks

  written_rows: Optional[int] = None
  has_top_sort = False
  sort_keys: List[str] = []
  node_simple_strings: List[str] = []

  for node in _walk_plan_nodes(root_node):
    n_name = (node.get("nodeName") or "").strip()
    simple = node.get("simpleString") or ""
    if simple:
      node_simple_strings.append(simple)
    metrics = _enrich_plan_metrics(node, acc_tracker)
    if written_rows is None:
      for k in ("number of written rows", "records written", "numoutputrows"):
        if k in metrics:
          written_rows = int(round(metrics[k]))
          break
    if n_name == "Sort" and not has_top_sort:
      has_top_sort = True
      bracket = _extract_clause_bracket(simple, "Sort")
      if bracket:
        for item in split_top_level_commas(bracket):
          m_col = _ATTR_REF_RE.search(item)
          if m_col and m_col.group(1) not in sort_keys:
            sort_keys.append(m_col.group(1))
    # Stop top-level sort search once we cross a shuffle/hash aggregate below write.
    if (
        n_name in ("Exchange", "ShuffleExchangeExec", *_AGG_OPS)
        and not has_top_sort
    ):
      break

  if not has_top_sort:
    m_sort = re.search(
        r"\bSort(?:\s*\n(?:\s*Input[^\n]*\n)?\s*Arguments:\s*|\s*)"
        r"\[([^\]]+)\],\s*true",
        plan_text,
    )
    if m_sort:
      has_top_sort = True
      for item in split_top_level_commas(m_sort.group(1)):
        m_col = _ATTR_REF_RE.search(item)
        if m_col and m_col.group(1) not in sort_keys:
          sort_keys.append(m_col.group(1))

  search_text = "\n".join(p for p in [plan_text, *node_simple_strings] if p)

  volatile_cols: List[str] = []
  for line in search_text.splitlines():
    if line.lstrip().startswith("Input "):
      continue
    has_expr_pattern = any(p.search(line) for p in _VOLATILE_EXPR_PATTERNS)
    has_folded_ts = (
        app_info is not None
        and (" AS " in line)
        and (
            bool(re.search(r"\b\d{15,17}\s+AS\s+", line))
            or bool(re.search(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}", line))
        )
    )
    if has_expr_pattern or has_folded_ts:
      clause = _extract_volatile_clause(line)
      for expr_item in split_top_level_commas(clause):
        if any(p.search(expr_item) for p in _VOLATILE_EXPR_PATTERNS) or (
            _is_folded_runtime_timestamp(
                expr_item, app_info, exec_start_ms=exec_start_ms
            )
        ):
          for m_alias in re.finditer(
              r"\bAS\s+`?([A-Za-z_][A-Za-z0-9_]*)`?(?:#\d+L?)?", expr_item
          ):
            col = m_alias.group(1)
            if not col.startswith("__") and col not in volatile_cols:
              volatile_cols.append(col)

  fs_cmd_re = re.compile(
      r"InsertIntoHadoopFsRelationCommand"
      r"(?:\s*\n(?:\s*Input[^\n]*\n)?\s*Arguments:\s*|\s+)"
      r"([^\s,]+)\s*,"
      r"(?:[^,\n]*,)*?\s*([A-Za-z0-9_.-]+)\s*,"
      r"(?:\s*\[((?:[^\[\]\n]|\[[^\]\n]*\])*)\]\s*,)?\s*"
      r"(Overwrite|Append|ErrorIfExists|Ignore)\b",
      re.IGNORECASE,
  )
  seen_sinks: Dict[str, Dict[str, Any]] = {}
  for m in fs_cmd_re.finditer(search_text):
    uri = m.group(1).strip().rstrip(",")
    sink_opts = _parse_sink_read_options(m.group(3))
    if uri in seen_sinks:
      if sink_opts:
        existing_opts = seen_sinks[uri].setdefault("options", {})
        for opt_k, opt_v in sink_opts.items():
          existing_opts.setdefault(opt_k, opt_v)
      continue
    fmt_raw = m.group(2).strip().lower()
    fmt = "parquet"
    for cand in ("parquet", "csv", "json", "orc", "avro", "text", "delta"):
      if cand in fmt_raw:
        fmt = cand
        break
    sink_entry: Dict[str, Any] = {
        "sink_id": f"sink_exec_{exec_id}_{len(sinks)}",
        "execution_id": exec_id,
        "sink_uri": uri,
        "format": fmt,
        "mode": m.group(4).lower(),
        "expected_rows": written_rows,
        "ordered": has_top_sort,
        "sort_keys": sort_keys,
        "volatile_columns": volatile_cols,
    }
    if sink_opts:
      sink_entry["options"] = sink_opts
    seen_sinks[uri] = sink_entry
    sinks.append(sink_entry)

  dir_cmd_re = re.compile(
      r"InsertIntoDataSourceDirCommand"
      r"(?:\s*\n(?:\s*Input[^\n]*\n)?\s*Arguments:\s*|\s+)"
      r"Storage\(\s*Location:\s*([^),\s]+)"
      r"((?:[^()\[\]\n]|\[(?:[^\[\]\n]|\[[^\]\n]*\])*\])*)\)[^,\n]*,\s*"
      r"([A-Za-z0-9_.-]+)\s*,\s*(true|false)",
      re.IGNORECASE,
  )
  for m in dir_cmd_re.finditer(search_text):
    uri = m.group(1).strip().rstrip(",")
    props_clause = _extract_clause_bracket(m.group(2) or "", "Properties:")
    sink_opts = _parse_sink_read_options(props_clause)
    if uri in seen_sinks:
      if sink_opts:
        existing_opts = seen_sinks[uri].setdefault("options", {})
        for opt_k, opt_v in sink_opts.items():
          existing_opts.setdefault(opt_k, opt_v)
      continue
    fmt_raw = m.group(3).strip().lower()
    fmt = "parquet"
    for cand in ("parquet", "csv", "json", "orc", "avro", "text", "delta"):
      if cand in fmt_raw:
        fmt = cand
        break
    dir_entry: Dict[str, Any] = {
        "sink_id": f"sink_exec_{exec_id}_{len(sinks)}",
        "execution_id": exec_id,
        "sink_uri": uri,
        "format": fmt,
        "mode": "overwrite" if m.group(4).strip().lower() == "true" else "append",
        "expected_rows": written_rows,
        "ordered": has_top_sort,
        "sort_keys": sort_keys,
        "volatile_columns": volatile_cols,
    }
    if sink_opts:
      dir_entry["options"] = sink_opts
    seen_sinks[uri] = dir_entry
    sinks.append(dir_entry)

  bq_cmd_re = re.compile(
      r"SaveIntoDataSourceCommand\s+.*?BigQuery.*?\btable=([A-Za-z0-9_.:-]+)",
      re.IGNORECASE,
  )
  for m in bq_cmd_re.finditer(search_text):
    tbl = m.group(1).strip()
    if tbl in seen_sinks:
      continue
    bq_entry = {
        "sink_id": f"sink_exec_{exec_id}_{len(sinks)}",
        "execution_id": exec_id,
        "sink_uri": tbl,
        "format": "bigquery",
        "mode": "overwrite",
        "expected_rows": written_rows,
        "ordered": False,
        "sort_keys": [],
        "volatile_columns": volatile_cols,
    }
    seen_sinks[tbl] = bq_entry
    sinks.append(bq_entry)

  return sinks


def _safe_int(val: Any) -> Optional[int]:
  """Converts a non-bool numeric/string value to int, returning None if invalid."""
  if val is None or isinstance(val, bool):
    return None
  try:
    return int(val)
  except (TypeError, ValueError):
    return None


def _is_header_inference_probe(
    exec_desc: str, root: Optional[Dict[str, Any]], plan_txt: str
) -> bool:
  """Detects Spark's internal `CollectLimit 1` CSV/JSON header probe scan."""
  low_d = exec_desc.lower()
  low_plan = plan_txt.lower()
  has_limit1 = "collectlimit 1" in low_plan or "globallimit 1" in low_plan
  has_text_value = "readschema: struct<value:string>" in low_plan
  if (
      has_limit1
      and has_text_value
      and (
          low_d.startswith(("csv ", "json "))
          or "length(trim(value#" in low_plan
      )
  ):
    return True
  if (
      isinstance(root, dict)
      and root.get("nodeName", "").strip() == "CollectLimit"
  ):
    if (
        "collectlimit 1" in root.get("simpleString", "").lower()
        and has_text_value
    ):
      return True
  return False


def _format_metadata_detail(node: Dict[str, Any]) -> str:
  """Formats key scan metadata fields from a `SparkPlanInfo` node."""
  meta = node.get("metadata")
  if not isinstance(meta, dict):
    return ""
  lines: List[str] = []
  for k in (
      "Format",
      "Location",
      "ReadSchema",
      "PushedFilters",
      "DataFilters",
      "PartitionFilters",
  ):
    v = meta.get(k)
    if v is not None and str(v).strip():
      lines.append(f"{k}: {v}")
  return "\n".join(lines)


def _collect_subtree_scan_outputs(
    node: Optional[Dict[str, Any]],
) -> List[List[str]]:
  """Collects ordered attribute IDs from leaf scan outputs under `node`."""
  outputs: List[List[str]] = []
  for sub in _walk_plan_nodes(node):
    n_name = (sub.get("nodeName") or "").strip()
    simple = (sub.get("simpleString") or "").strip()
    if any(
        n_name.startswith(p) or simple.startswith(p)
        for p in _SCAN_NODE_PREFIXES
    ) or ("Scan" in n_name and n_name != "InMemoryTableScan"):
      bracket = _extract_clause_bracket(simple, simple.split("[", 1)[0])
      if bracket:
        ids = [m.group(2) for m in _ATTR_REF_RE.finditer(bracket)]
        if ids:
          outputs.append(ids)
  return outputs


def _read_raw_event_log(sources: List[str], path_or_uri: str) -> Tuple[
    AccumulatorTracker,
    Dict[str, Any],
    Dict[str, str],
    Dict[str, int],
    List[Dict[str, Any]],
    List[Dict[str, Any]],
    Dict[int, Dict[str, Any]],
]:
  """Streams raw Spark listener JSONL events into accumulators and SQL records."""
  acc_tracker = AccumulatorTracker()
  spark_event_count = 0
  seen_app_ids: Set[str] = set()
  app_info: Dict[str, Any] = {
      "app_id": None,
      "app_name": None,
      "spark_version": None,
      "start_time_ms": None,
      "end_time_ms": None,
      "duration_ms": None,
      "sources": sources,
  }
  spark_props: Dict[str, str] = {}
  task_metrics: Dict[str, int] = {
      "total_launched_tasks": 0,
      "total_completed_tasks": 0,
      "failed_tasks": 0,
      "killed_tasks": 0,
      "executor_run_time_ms": 0,
      "executor_cpu_time_ns": 0,
      "jvm_gc_time_ms": 0,
      "memory_bytes_spilled": 0,
      "disk_bytes_spilled": 0,
      "input_records": 0,
      "input_bytes": 0,
      "output_records": 0,
      "output_bytes": 0,
      "shuffle_read_records": 0,
      "shuffle_write_records": 0,
  }
  removed_executors: List[Dict[str, Any]] = []
  gluten_fallbacks: List[Dict[str, Any]] = []
  sql_raw: Dict[int, Dict[str, Any]] = {}

  for src in sources:
    for raw_line in iter_event_log_lines(src):
      line = raw_line.strip()
      if not line or not line.startswith("{"):
        continue
      try:
        ev = json.loads(line)
      except ValueError:
        continue
      if not isinstance(ev, dict):
        continue
      raw_etype = ev.get("Event")
      etype = raw_etype if isinstance(raw_etype, str) else ""
      if not etype:
        continue
      if etype in _SPARK_EVENT_MARKERS or etype.startswith("SparkListener"):
        spark_event_count += 1

      if etype == "SparkListenerLogStart":
        app_info["spark_version"] = ev.get("Spark Version")
      elif etype == "SparkListenerApplicationStart":
        ev_app_id = ev.get("App ID")
        if isinstance(ev_app_id, str) and ev_app_id.strip():
          seen_app_ids.add(ev_app_id.strip())
          if len(seen_app_ids) > 1:
            sorted_ids = ", ".join(sorted(seen_app_ids))
            raise EventLogGateError(
                f"Event log path '{path_or_uri}' contains logs from multiple "
                f"Spark applications ({sorted_ids}). Point --event-log at a "
                "single application's event log file or rolling-log directory."
            )
        app_info["app_id"] = ev_app_id
        app_info["app_name"] = ev.get("App Name")
        app_info["start_time_ms"] = ev.get("Timestamp")
      elif etype == "SparkListenerApplicationEnd":
        app_info["end_time_ms"] = ev.get("Timestamp")
      elif etype == "SparkListenerEnvironmentUpdate":
        props = ev.get("Spark Properties") or {}
        if isinstance(props, dict):
          spark_props.update({str(k): str(v) for k, v in props.items()})
      elif etype == "SparkListenerExecutorRemoved":
        reason = str(ev.get("Removed Reason") or "")
        low_r = reason.lower()
        abnormal = any(k in low_r for k in _ABNORMAL_EXECUTOR_EXIT_KEYWORDS)
        removed_executors.append({
            "executor_id": str(ev.get("Executor ID", "")),
            "reason": reason,
            "abnormal": abnormal,
        })
      elif "GlutenPlanFallbackEvent" in etype:
        num_fallback = _safe_int(ev.get("numFallbackNodes")) or 0
        gluten_fallbacks.append({
            "execution_id": ev.get("executionId"),
            "num_fallback_nodes": num_fallback,
            "fallback_node_to_reason": ev.get("fallbackNodeToReason") or {},
        })
      elif etype == (
          "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart"
      ):
        exec_id = _safe_int(ev.get("executionId"))
        if exec_id is None:
          continue
        sql_raw[exec_id] = {
            "execution_id": exec_id,
            "description": ev.get("description") or "",
            "physical_plan_description": (
                ev.get("physicalPlanDescription") or ""
            ),
            "spark_plan_info": ev.get("sparkPlanInfo"),
            "start_time_ms": ev.get("time"),
            "end_time_ms": None,
        }
      elif etype == (
          "org.apache.spark.sql.execution.ui."
          "SparkListenerSQLAdaptiveExecutionUpdate"
      ):
        exec_id = _safe_int(ev.get("executionId"))
        if exec_id is not None and exec_id in sql_raw:
          if ev.get("physicalPlanDescription"):
            sql_raw[exec_id]["physical_plan_description"] = ev[
                "physicalPlanDescription"
            ]
          if ev.get("sparkPlanInfo"):
            sql_raw[exec_id]["spark_plan_info"] = ev["sparkPlanInfo"]
      elif etype == (
          "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionEnd"
      ):
        exec_id = _safe_int(ev.get("executionId"))
        if exec_id is not None and exec_id in sql_raw:
          sql_raw[exec_id]["end_time_ms"] = ev.get("time")
      elif etype == (
          "org.apache.spark.sql.execution.ui.SparkListenerDriverAccumUpdates"
      ):
        for pair in ev.get("accumUpdates") or []:
          if isinstance(pair, list) and len(pair) >= 2:
            acc_id = _safe_int(pair[0])
            val = _parse_numeric_acc_value(pair[1])
            if acc_id is not None and val is not None:
              acc_tracker.record_driver(acc_id, val)
      elif etype == "SparkListenerTaskEnd":
        stage_id = _safe_int(ev.get("Stage ID")) or 0
        t_info = ev.get("Task Info")
        t_info = t_info if isinstance(t_info, dict) else {}
        task_id = _safe_int(t_info.get("Task ID")) or 0
        reason_obj = ev.get("Task End Reason") or {}
        reason_str = (
            reason_obj.get("Reason", "Success")
            if isinstance(reason_obj, dict)
            else str(reason_obj)
        )
        task_metrics["total_launched_tasks"] += 1
        tm = ev.get("Task Metrics")
        tm = tm if isinstance(tm, dict) else {}

        if reason_str == "Success":
          task_metrics["total_completed_tasks"] += 1
          for acc in t_info.get("Accumulables") or []:
            if not isinstance(acc, dict):
              continue
            acc_id = _safe_int(acc.get("ID"))
            raw_update = acc.get("Update")
            if raw_update is None:
              raw_update = acc.get("Value")
            val = _parse_numeric_acc_value(raw_update)
            if acc_id is not None and val is not None:
              acc_tracker.record_task(acc_id, stage_id, task_id, val)
          if tm:
            in_m = tm.get("Input Metrics") or {}
            out_m = tm.get("Output Metrics") or {}
            sr_m = tm.get("Shuffle Read Metrics") or {}
            sw_m = tm.get("Shuffle Write Metrics") or {}
            task_metrics["input_records"] += (
                _safe_int(in_m.get("Records Read")) or 0
            )
            task_metrics["input_bytes"] += (
                _safe_int(in_m.get("Bytes Read")) or 0
            )
            task_metrics["output_records"] += (
                _safe_int(out_m.get("Records Written")) or 0
            )
            task_metrics["output_bytes"] += (
                _safe_int(out_m.get("Bytes Written")) or 0
            )
            task_metrics["shuffle_read_records"] += (
                _safe_int(sr_m.get("Total Records Read")) or 0
            )
            task_metrics["shuffle_write_records"] += (
                _safe_int(sw_m.get("Shuffle Records Written")) or 0
            )
        elif "kill" in reason_str.lower():
          task_metrics["killed_tasks"] += 1
        else:
          task_metrics["failed_tasks"] += 1

        if tm:
          task_metrics["executor_run_time_ms"] += (
              _safe_int(tm.get("Executor Run Time")) or 0
          )
          task_metrics["executor_cpu_time_ns"] += (
              _safe_int(tm.get("Executor CPU Time")) or 0
          )
          task_metrics["jvm_gc_time_ms"] += (
              _safe_int(tm.get("JVM GC Time")) or 0
          )
          task_metrics["memory_bytes_spilled"] += (
              _safe_int(tm.get("Memory Bytes Spilled")) or 0
          )
          task_metrics["disk_bytes_spilled"] += (
              _safe_int(tm.get("Disk Bytes Spilled")) or 0
          )

  if spark_event_count == 0:
    raise EventLogGateError(
        f"File(s) at '{path_or_uri}' contained zero valid Spark listener"
        " events."
    )

  start_ms = _safe_int(app_info["start_time_ms"])
  end_ms = _safe_int(app_info["end_time_ms"])
  if start_ms is not None and end_ms is not None:
    app_info["duration_ms"] = max(0, end_ms - start_ms)

  return (
      acc_tracker,
      app_info,
      spark_props,
      task_metrics,
      removed_executors,
      gluten_fallbacks,
      sql_raw,
  )


def _register_scan_table(
    exec_id: int,
    header: str,
    detail_text: str,
    node_metrics: Dict[str, float],
    parent_filter_rows: Optional[int],
    tables_by_uri: Dict[str, Dict[str, Any]],
    attr_id_to_table_col: Dict[str, Tuple[str, str]],
) -> Optional[str]:
  """Registers or merges a scanned input table and returns its `table_id`."""
  schema_fields = _extract_read_schema(detail_text)
  uris = _extract_location_uris(detail_text)
  fmt = _extract_scan_format(header, detail_text)
  if not uris and fmt == "bigquery":
    m_bq = re.search(
        r"(?:DirectBigQueryRelation|BatchScan|table=)\[?([A-Za-z0-9_.:-]+)",
        header + " " + detail_text,
    )
    if m_bq:
      uris = [m_bq.group(1)]
  if not uris and not schema_fields:
    return None

  primary_uri = (
      uris[0]
      if uris
      else f"inferred://{fmt}/exec_{exec_id}_{len(tables_by_uri)}"
  )
  scan_rows = int(
      round(
          node_metrics.get(
              "number of output rows",
              node_metrics.get("records read", 0.0),
          )
      )
  )
  size_bytes = int(
      round(
          node_metrics.get(
              "size of files read",
              node_metrics.get("bytes read", 0.0),
          )
      )
  )
  num_files = max(1, int(round(node_metrics.get("number of files read", 1.0))))

  out_clause = _extract_clause_bracket(detail_text, "Output")
  if not out_clause:
    for line in detail_text.splitlines():
      if any(line.strip().startswith(p) for p in _SCAN_NODE_PREFIXES):
        out_clause = _extract_clause_bracket(line, line.split("[", 1)[0])
        if out_clause:
          break
  if not out_clause:
    out_clause = _extract_clause_bracket(
        header + " " + detail_text, header.split()[0]
    )

  existing = tables_by_uri.get(primary_uri)
  if existing is None:
    table_id = f"table_{len(tables_by_uri)}_{fmt}"
    existing = {
        "table_id": table_id,
        "source_uri": primary_uri,
        "all_uris": list(uris) if uris else [primary_uri],
        "format": fmt,
        "schema": schema_fields,
        "row_count": scan_rows if scan_rows > 0 else 0,
        "size_bytes": size_bytes,
        "num_files": num_files,
        "filter_selectivity": 1.0,
        "agg_reduction_ratio": None,
        "cast_hints": {},
        "try_cast_columns": [],
        "filter_anchors": {},
        "join_keys": {},
        "group_by_columns": {},
    }
    tables_by_uri[primary_uri] = existing
  else:
    table_id = existing["table_id"]
    existing["row_count"] = max(existing["row_count"], scan_rows)
    existing["size_bytes"] = max(existing["size_bytes"], size_bytes)
    existing["num_files"] = max(existing["num_files"], num_files)
    for u in uris:
      if u not in existing["all_uris"]:
        existing["all_uris"].append(u)
    seen_cols = {f["name"] for f in existing["schema"]}
    for f in schema_fields:
      if f["name"] not in seen_cols:
        existing["schema"].append(f)
        seen_cols.add(f["name"])

  if scan_rows > 0 and parent_filter_rows is not None:
    sel = max(0.01, min(1.0, parent_filter_rows / float(scan_rows)))
    existing["filter_selectivity"] = round(sel, 4)

  # Apply only scan-local filter anchors (e.g. PushedFilters) to this table.
  table_col_names = {f["name"] for f in existing["schema"]}
  for c_name, lits in _extract_filter_anchors(detail_text).items():
    if c_name in table_col_names:
      merged = list(existing["filter_anchors"].get(c_name, []))
      for v in lits:
        if v not in merged:
          merged.append(v)
      existing["filter_anchors"][c_name] = merged

  if out_clause:
    for attr_m in _ATTR_REF_RE.finditer(out_clause):
      attr_id_to_table_col[attr_m.group(2)] = (table_id, attr_m.group(1))
  return table_id


def _resolve_attr_targets(
    col_name: str,
    attr_id: Optional[str],
    attr_id_to_table_col: Dict[str, Tuple[str, str]],
    attr_equiv: Dict[str, Set[str]],
    tables_by_id: Dict[str, Dict[str, Any]],
    exec_table_ids: Set[str],
) -> List[Tuple[str, str]]:
  """Resolves a Catalyst column reference to `(table_id, col_name)` targets."""
  if attr_id is not None:
    targets: List[Tuple[str, str]] = []
    seen: Set[Tuple[str, str]] = set()
    for aid in (attr_id, *sorted(attr_equiv.get(attr_id, ()))):
      ref = attr_id_to_table_col.get(aid)
      if ref and ref[0] in tables_by_id and ref not in seen:
        seen.add(ref)
        targets.append(ref)
    return targets

  # Bare column name without Catalyst `#id` (e.g. legacy plan text).
  bare_targets: List[Tuple[str, str]] = []
  for tid in sorted(exec_table_ids):
    tbl = tables_by_id.get(tid)
    if tbl and any(f["name"] == col_name for f in tbl["schema"]):
      bare_targets.append((tid, col_name))
  return bare_targets


def _record_temp_view_sources(
    plan_text: str,
    root_node: Optional[Dict[str, Any]],
    temp_view_sources: Dict[str, Tuple[str, str]],
) -> None:
  """Records `(format, path_uri)` mappings from `CreateTempViewUsing` plans."""
  parts = [plan_text]
  for node in _walk_plan_nodes(root_node):
    simple = node.get("simpleString") or ""
    if "CreateTempViewUsing" in simple:
      parts.append(simple)
  combined = "\n".join(p for p in parts if p)
  for m in _CREATE_TEMP_VIEW_USING_RE.finditer(combined):
    view_name = (m.group(1) or "").strip().lower()
    provider = (m.group(2) or "").strip().lower()
    raw_uri = (m.group(3) or "").strip().rstrip(",")
    if not view_name or not _is_valid_location_uri(raw_uri):
      continue
    fmt = provider if provider else _extract_scan_format(raw_uri, "")
    temp_view_sources[view_name] = (fmt, raw_uri)


def _parse_formatted_plan_topology(
    plan_text: str,
) -> Tuple[Dict[str, Tuple[str, str]], Dict[str, str]]:
  """Parses `(N)` block bodies and child->parent block links from `plan_text`."""
  blocks_by_num: Dict[str, Tuple[str, str]] = {}
  cur_num: Optional[str] = None
  cur_header = ""
  cur_lines: List[str] = []
  tree_lines: List[str] = []
  in_tree = False

  for line in plan_text.splitlines():
    stripped = line.strip()
    if stripped.startswith("== Physical Plan =="):
      in_tree = True
      continue
    m_blk = _FORMATTED_BLOCK_RE.match(line)
    if m_blk:
      in_tree = False
      if cur_num is not None:
        blocks_by_num[cur_num] = (cur_header, "\n".join(cur_lines))
      cur_num = m_blk.group(1)
      cur_header = _CODEGEN_SUFFIX_RE.sub("", m_blk.group(2)).strip()
      cur_lines = []
    elif cur_num is not None:
      cur_lines.append(line)
    elif in_tree:
      if stripped:
        tree_lines.append(line)
      elif tree_lines:
        in_tree = False
  if cur_num is not None:
    blocks_by_num[cur_num] = (cur_header, "\n".join(cur_lines))

  parent_by_num: Dict[str, str] = {}
  stack: List[Tuple[int, str]] = []
  tree_node_re = re.compile(r"^([\s:+\-]*)\*?.*?\((\d+)\)\s*$")
  for line in tree_lines:
    m_node = tree_node_re.match(line.rstrip())
    if not m_node:
      continue
    depth = len(m_node.group(1))
    num = m_node.group(2)
    while stack and stack[-1][0] >= depth:
      stack.pop()
    if stack:
      parent_by_num[num] = stack[-1][1]
    stack.append((depth, num))

  return blocks_by_num, parent_by_num


def _register_logical_relation_scans(
    exec_id: int,
    plan_text: str,
    temp_view_sources: Dict[str, Tuple[str, str]],
    tables_by_uri: Dict[str, Dict[str, Any]],
    attr_id_to_table_col: Dict[str, Tuple[str, str]],
    exec_table_ids: Set[str],
) -> int:
  """Registers tables from Spark 3.1 `LogicalRelation` blocks when scans lack."""
  blocks_by_num, parent_by_num = _parse_formatted_plan_topology(plan_text)
  found = 0
  for num, (header, body) in blocks_by_num.items():
    if header != "LogicalRelation":
      continue
    args_clause = body
    for line in body.splitlines():
      if line.strip().startswith("Arguments:"):
        args_clause = line.strip()[len("Arguments:") :].strip()
        break
    bracket = _extract_clause_bracket(args_clause, "")
    if not bracket:
      m_br = re.search(r"\[([^\]]+)\]", args_clause)
      bracket = m_br.group(1) if m_br else ""
    attr_refs = _ATTR_REF_RE.findall(bracket)
    if not attr_refs:
      continue

    fmt = _extract_scan_format(args_clause.split(",", 1)[0], body)
    uris = _extract_location_uris(body)

    # Walk parent SubqueryAlias / View nodes to match `temp_view_sources`.
    cur = parent_by_num.get(num)
    visited: Set[str] = set()
    while cur and cur not in visited and not uris:
      visited.add(cur)
      p_header, p_body = blocks_by_num.get(cur, ("", ""))
      if p_header in _RELATION_BOUNDARY_OPS:
        break
      if p_header == "SubqueryAlias":
        for line in p_body.splitlines():
          if line.strip().startswith("Arguments:"):
            alias = line.strip()[len("Arguments:") :].strip().strip("`").lower()
            if alias in temp_view_sources:
              v_fmt, v_uri = temp_view_sources[alias]
              fmt = v_fmt or fmt
              uris = [v_uri]
              break
      cur = parent_by_num.get(cur)

    primary_uri = (
        uris[0]
        if uris
        else f"inferred://{fmt}/exec_{exec_id}_{len(tables_by_uri)}"
    )
    schema_fields: List[Dict[str, Any]] = []
    seen_names: Set[str] = set()
    for idx, (raw_name, _) in enumerate(attr_refs):
      c_name = clean_column_name(raw_name, idx)
      if c_name not in seen_names:
        seen_names.add(c_name)
        schema_fields.append({"name": c_name, "type": "string", "nullable": True})

    existing = tables_by_uri.get(primary_uri)
    if existing is None:
      table_id = f"table_{len(tables_by_uri)}_{fmt}"
      existing = {
          "table_id": table_id,
          "source_uri": primary_uri,
          "all_uris": list(uris) if uris else [primary_uri],
          "format": fmt,
          "schema": schema_fields,
          "row_count": 0,
          "size_bytes": 0,
          "num_files": 1,
          "filter_selectivity": 1.0,
          "agg_reduction_ratio": None,
          "cast_hints": {},
          "try_cast_columns": [],
          "filter_anchors": {},
          "join_keys": {},
          "group_by_columns": {},
      }
      tables_by_uri[primary_uri] = existing
    else:
      table_id = existing["table_id"]
      seen_cols = {f["name"] for f in existing["schema"]}
      for f in schema_fields:
        if f["name"] not in seen_cols:
          existing["schema"].append(f)
          seen_cols.add(f["name"])

    for idx, (raw_name, attr_id) in enumerate(attr_refs):
      attr_id_to_table_col[attr_id] = (
          table_id,
          clean_column_name(raw_name, idx),
      )
    exec_table_ids.add(table_id)
    found += 1
  return found


def _recover_pruned_relation_columns(
    plan_text: str,
    tables_by_uri: Dict[str, Dict[str, Any]],
    attr_id_to_table_col: Dict[str, Tuple[str, str]],
) -> None:
  """Restores Catalyst-pruned columns from Analyzed Logical Plan `Relation`."""
  if "Relation" not in plan_text or not tables_by_uri:
    return
  tables_by_id = {t["table_id"]: t for t in tables_by_uri.values()}
  for line in plan_text.splitlines():
    if not re.search(r"\bRelation\s*\[", line):
      continue
    bracket = _extract_clause_bracket(line, "Relation")
    if not bracket:
      continue
    attr_refs = _ATTR_REF_RE.findall(bracket)
    if not attr_refs:
      continue
    matched_tids = {
        attr_id_to_table_col[aid][0]
        for _, aid in attr_refs
        if aid in attr_id_to_table_col
    }
    if len(matched_tids) != 1:
      continue
    tid = next(iter(matched_tids))
    tbl = tables_by_id.get(tid)
    if tbl is None:
      continue
    seen_cols = {f["name"] for f in tbl["schema"]}
    for idx, (raw_name, aid) in enumerate(attr_refs):
      c_name = clean_column_name(raw_name, idx)
      if aid not in attr_id_to_table_col:
        attr_id_to_table_col[aid] = (tid, c_name)
      if c_name not in seen_cols:
        tbl["schema"].append({
            "name": c_name,
            "type": "string",
            "nullable": True,
        })
        seen_cols.add(c_name)


def _propagate_project_aliases(
    root_node: Optional[Dict[str, Any]],
    formatted_blocks: Dict[str, List[str]],
    plan_text: str,
    attr_id_to_table_col: Dict[str, Tuple[str, str]],
    attr_equiv: Dict[str, Set[str]],
) -> None:
  """Propagates attribute lineage across `Project` column renames/aliases."""
  clauses: List[str] = []
  for node in _walk_plan_nodes(root_node):
    n_name = (node.get("nodeName") or "").strip()
    if n_name == "Project" or n_name.startswith("Project "):
      simple = node.get("simpleString") or ""
      cl = _extract_clause_bracket(simple, "Project")
      if cl:
        clauses.append(cl)
  for blk in formatted_blocks.get("Project") or []:
    for lbl in ("Output", "Arguments"):
      cl = _extract_clause_bracket(blk, lbl)
      if cl:
        clauses.append(cl)
  for line in plan_text.splitlines():
    if "Project [" in line or "Project[" in line:
      cl = _extract_clause_bracket(line, "Project")
      if cl:
        clauses.append(cl)

  alias_edges: List[Tuple[str, str]] = []
  seen_edges: Set[Tuple[str, str]] = set()
  for cl in clauses:
    for item in split_top_level_commas(cl):
      m_al = _SIMPLE_COL_ALIAS_RE.match(item)
      if m_al:
        edge = (m_al.group(2), m_al.group(4))
        if edge[0] != edge[1] and edge not in seen_edges:
          seen_edges.add(edge)
          alias_edges.append(edge)

  if not alias_edges:
    return

  changed = True
  while changed:
    changed = False
    for src_id, dst_id in alias_edges:
      if src_id in attr_id_to_table_col and dst_id not in attr_id_to_table_col:
        attr_id_to_table_col[dst_id] = attr_id_to_table_col[src_id]
        changed = True
      if src_id in attr_id_to_table_col or src_id in attr_equiv:
        for aid in (src_id, *list(attr_equiv.get(src_id, ()))):
          if aid != dst_id and dst_id not in attr_equiv[aid]:
            attr_equiv[aid].add(dst_id)
            attr_equiv[dst_id].add(aid)
            changed = True


def _extract_sql_execution_plan(
    exec_id: int,
    rec: Dict[str, Any],
    acc_tracker: AccumulatorTracker,
    tables_by_uri: Dict[str, Dict[str, Any]],
    attr_id_to_table_col: Dict[str, Tuple[str, str]],
    attr_equiv: Dict[str, Set[str]],
    join_pairs: List[Tuple[Tuple[str, str], Tuple[str, str], Optional[int]]],
    agg_group_keys: List[Tuple[List[str], Optional[int]]],
    sinks_by_uri: Dict[str, Dict[str, Any]],
    temp_view_sources: Optional[Dict[str, Tuple[str, str]]] = None,
    app_info: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
  """Extracts scans, joins, aggregates, hints, and sinks for one SQL execution."""
  plan_text = rec["physical_plan_description"] or ""
  root_node = rec["spark_plan_info"]
  if _is_header_inference_probe(rec["description"], root_node, plan_text):
    return None

  if temp_view_sources is not None:
    _record_temp_view_sources(plan_text, root_node, temp_view_sources)

  formatted_blocks = _parse_formatted_blocks(plan_text)
  scan_block_idx: Dict[str, int] = collections.defaultdict(int)
  op_block_idx: Dict[str, int] = collections.defaultdict(int)
  operator_row_counts: List[Dict[str, Any]] = []
  exec_table_ids: Set[str] = set()
  exec_scans_found = 0
  exec_joins_found = 0

  # Pass 1: register all leaf scans so Catalyst attribute IDs are populated.
  for leaf in _walk_plan_nodes(root_node):
    n_name = (leaf.get("nodeName") or "").strip()
    simple = (leaf.get("simpleString") or "").strip()
    is_scan = any(
        n_name.startswith(p) or simple.startswith(p)
        for p in _SCAN_NODE_PREFIXES
    ) or ("Scan" in n_name and n_name != "InMemoryTableScan")
    if is_scan:
      clean_name = _CODEGEN_SUFFIX_RE.sub("", n_name).strip()
      bodies = formatted_blocks.get(clean_name) or []
      idx = scan_block_idx[clean_name]
      meta_detail = _format_metadata_detail(leaf)
      parts: List[str] = []
      if meta_detail:
        parts.append(meta_detail)
      if idx < len(bodies):
        parts.append(bodies[idx])
        scan_block_idx[clean_name] = idx + 1
      parts.append(simple)
      if not meta_detail and idx >= len(bodies) and "ReadSchema:" not in simple:
        parts.append(plan_text)
      tid = _register_scan_table(
          exec_id,
          n_name,
          "\n".join(parts),
          _enrich_plan_metrics(leaf, acc_tracker),
          None,
          tables_by_uri,
          attr_id_to_table_col,
      )
      if tid is not None:
        exec_table_ids.add(tid)
        exec_scans_found += 1

  # Record Union attribute equivalences and Project column-alias renames so all
  # joined/grouped/unioned branches resolve back to underlying scan tables.
  for node in _walk_plan_nodes(root_node):
    if (node.get("nodeName") or "").strip() == "Union":
      children = node.get("children") or []
      branch_id_lists: List[List[str]] = []
      for ch in children:
        scan_outs = _collect_subtree_scan_outputs(ch)
        if scan_outs:
          branch_id_lists.append(scan_outs[0])
      if len(branch_id_lists) >= 2:
        base_ids = branch_id_lists[0]
        for other_ids in branch_id_lists[1:]:
          if len(other_ids) == len(base_ids):
            for b_id, o_id in zip(base_ids, other_ids):
              attr_equiv[b_id].add(o_id)
              attr_equiv[o_id].add(b_id)

  _propagate_project_aliases(
      root_node, formatted_blocks, plan_text, attr_id_to_table_col, attr_equiv
  )

  # Pass 2: record operator row counts, scan filter selectivity (resetting at
  # non-row-preserving boundaries), and post-order join/agg block consumption.
  def _traverse(
      node: Optional[Dict[str, Any]],
      parent_filter_rows: Optional[int] = None,
  ) -> None:
    nonlocal exec_joins_found
    if not isinstance(node, dict):
      return
    n_name = (node.get("nodeName") or "").strip()
    simple = (node.get("simpleString") or "").strip()
    metrics = _enrich_plan_metrics(node, acc_tracker)
    out_rows_f = metrics.get("number of output rows")
    out_rows = int(round(out_rows_f)) if out_rows_f is not None else None

    if (
        n_name in ("Filter", *_JOIN_OPS, *_AGG_OPS)
        or any(n_name.startswith(p) for p in _SCAN_NODE_PREFIXES)
        or ("Scan" in n_name and n_name != "InMemoryTableScan")
    ):
      operator_row_counts.append({
          "operator": n_name,
          "output_rows": out_rows,
      })

    if n_name == "Filter":
      next_filter_rows = out_rows
    elif n_name in (
        *_JOIN_OPS,
        *_AGG_OPS,
        "Union",
        "Window",
        "Expand",
        "Generate",
    ):
      # Do not propagate post-join/post-aggregate filters (e.g. HAVING) onto
      # leaf scans.
      next_filter_rows = None
    else:
      next_filter_rows = parent_filter_rows

    if ("Scan" in n_name and n_name != "InMemoryTableScan") and (
        parent_filter_rows is not None
    ):
      meta_loc = _format_metadata_detail(node)
      uris = _extract_location_uris(meta_loc + "\n" + simple)
      if uris and uris[0] in tables_by_uri and out_rows and out_rows > 0:
        sel = max(0.01, min(1.0, parent_filter_rows / float(out_rows)))
        tables_by_uri[uris[0]]["filter_selectivity"] = round(sel, 4)

    for child in node.get("children") or []:
      _traverse(child, next_filter_rows)

    # Consume formatted blocks in post-order to match Spark's bottom-up `(N)`
    # operator numbering.
    if n_name in _AGG_OPS:
      clean_name = _CODEGEN_SUFFIX_RE.sub("", n_name).strip()
      agg_blocks = formatted_blocks.get(clean_name) or []
      blk_idx = op_block_idx[clean_name]
      blk_text = agg_blocks[blk_idx] if blk_idx < len(agg_blocks) else ""
      if blk_idx < len(agg_blocks):
        op_block_idx[clean_name] = blk_idx + 1
      keys_clause = _extract_clause_bracket(simple, "keys=")
      if not keys_clause and blk_text:
        keys_clause = _extract_clause_bracket(blk_text, "Keys")
      if keys_clause:
        key_ids = [m.group(2) for m in _ATTR_REF_RE.finditer(keys_clause)]
        if key_ids:
          agg_group_keys.append((key_ids, out_rows))

    if n_name in _JOIN_OPS:
      clean_name = _CODEGEN_SUFFIX_RE.sub("", n_name).strip()
      join_blocks = formatted_blocks.get(clean_name) or []
      blk_idx = op_block_idx[clean_name]
      blk_text = join_blocks[blk_idx] if blk_idx < len(join_blocks) else ""
      if blk_idx < len(join_blocks):
        op_block_idx[clean_name] = blk_idx + 1
      join_detail = simple + ("\n" + blk_text if blk_text else "")
      key_lists = re.findall(r"\[([^\[\]]+#\d+L?[^\[\]]*)\]", join_detail)
      if len(key_lists) >= 2:
        left_refs = _ATTR_REF_RE.findall(key_lists[0])
        right_refs = _ATTR_REF_RE.findall(key_lists[1])
        for (_, l_id), (_, r_id) in zip(left_refs, right_refs):
          if l_id in attr_id_to_table_col and r_id in attr_id_to_table_col:
            join_pairs.append((
                attr_id_to_table_col[l_id],
                attr_id_to_table_col[r_id],
                out_rows,
            ))
            exec_joins_found += 1
            for eq_l in sorted(attr_equiv.get(l_id, ())):
              if eq_l in attr_id_to_table_col:
                join_pairs.append((
                    attr_id_to_table_col[eq_l],
                    attr_id_to_table_col[r_id],
                    out_rows,
                ))
            for eq_r in sorted(attr_equiv.get(r_id, ())):
              if eq_r in attr_id_to_table_col:
                join_pairs.append((
                    attr_id_to_table_col[l_id],
                    attr_id_to_table_col[eq_r],
                    out_rows,
                ))

  _traverse(root_node, None)

  # Per-execution fallback when SparkPlanInfo is absent or lacks scan/join nodes.
  if exec_scans_found == 0 and plan_text:
    for header, bodies in formatted_blocks.items():
      if "Scan" in header and header != "InMemoryTableScan":
        for body in bodies:
          tid = _register_scan_table(
              exec_id,
              header,
              body,
              {},
              None,
              tables_by_uri,
              attr_id_to_table_col,
          )
          if tid is not None:
            exec_table_ids.add(tid)
            exec_scans_found += 1
    for line in plan_text.splitlines():
      stripped = line.lstrip("+-: *0123456789()")
      if any(stripped.startswith(p) for p in _SCAN_NODE_PREFIXES):
        tid = _register_scan_table(
            exec_id,
            stripped.split()[0],
            stripped,
            {},
            None,
            tables_by_uri,
            attr_id_to_table_col,
        )
        if tid is not None:
          exec_table_ids.add(tid)
          exec_scans_found += 1

  if exec_scans_found == 0 and plan_text:
    exec_scans_found += _register_logical_relation_scans(
        exec_id,
        plan_text,
        temp_view_sources or {},
        tables_by_uri,
        attr_id_to_table_col,
        exec_table_ids,
    )

  if plan_text:
    _recover_pruned_relation_columns(
        plan_text, tables_by_uri, attr_id_to_table_col
    )
    _propagate_project_aliases(
        root_node, formatted_blocks, plan_text, attr_id_to_table_col, attr_equiv
    )

  if exec_joins_found == 0 and plan_text:
    for line in plan_text.splitlines():
      if any(op in line for op in _JOIN_OPS):
        key_lists = re.findall(r"\[([^\[\]]+#\d+L?[^\[\]]*)\]", line)
        if len(key_lists) >= 2:
          left_refs = _ATTR_REF_RE.findall(key_lists[0])
          right_refs = _ATTR_REF_RE.findall(key_lists[1])
          for (_, l_id), (_, r_id) in zip(left_refs, right_refs):
            if l_id in attr_id_to_table_col and r_id in attr_id_to_table_col:
              join_pairs.append((
                  attr_id_to_table_col[l_id],
                  attr_id_to_table_col[r_id],
                  None,
              ))
              exec_joins_found += 1
    if exec_joins_found == 0:
      eq_join_re = re.compile(
          r"\b([A-Za-z_][A-Za-z0-9_]*)#(\d+)L?\s*=\s*"
          r"([A-Za-z_][A-Za-z0-9_]*)#(\d+)L?\b"
      )
      for blk in formatted_blocks.get("Join") or []:
        for m_eq in eq_join_re.finditer(blk):
          l_id, r_id = m_eq.group(2), m_eq.group(4)
          if l_id in attr_id_to_table_col and r_id in attr_id_to_table_col:
            join_pairs.append((
                attr_id_to_table_col[l_id],
                attr_id_to_table_col[r_id],
                None,
            ))
            exec_joins_found += 1
            for eq_l in sorted(attr_equiv.get(l_id, ())):
              if eq_l in attr_id_to_table_col:
                join_pairs.append((
                    attr_id_to_table_col[eq_l],
                    attr_id_to_table_col[r_id],
                    None,
                ))
            for eq_r in sorted(attr_equiv.get(r_id, ())):
              if eq_r in attr_id_to_table_col:
                join_pairs.append((
                    attr_id_to_table_col[l_id],
                    attr_id_to_table_col[eq_r],
                    None,
                ))

  # Scope CAST hints, TRY_CAST flags, and Filter condition anchors by Catalyst
  # `#attr_id` (falling back to bare names only when no `#attr_id` is present).
  tables_by_id = {t["table_id"]: t for t in tables_by_uri.values()}
  for m_cast in _CAST_HINT_RE.finditer(plan_text):
    col_n = clean_column_name(m_cast.group(1), 0)
    attr_id = m_cast.group(2)
    tgt_t = clean_spark_dtype(m_cast.group(3))
    for tid, target_col in _resolve_attr_targets(
        col_n,
        attr_id,
        attr_id_to_table_col,
        attr_equiv,
        tables_by_id,
        exec_table_ids,
    ):
      tables_by_id[tid]["cast_hints"][target_col] = tgt_t

  for m_tc in _TRY_CAST_COL_RE.finditer(plan_text):
    col_n = clean_column_name(m_tc.group(1), 0)
    attr_id = m_tc.group(2)
    for tid, target_col in _resolve_attr_targets(
        col_n,
        attr_id,
        attr_id_to_table_col,
        attr_equiv,
        tables_by_id,
        exec_table_ids,
    ):
      if target_col not in tables_by_id[tid]["try_cast_columns"]:
        tables_by_id[tid]["try_cast_columns"].append(target_col)

  for col_n, attr_id, lit in _extract_filter_anchors_with_attrs(plan_text):
    if attr_id is None:
      # Bare PushedFilters were already applied per-scan in _register_scan_table.
      continue
    for tid, target_col in _resolve_attr_targets(
        col_n,
        attr_id,
        attr_id_to_table_col,
        attr_equiv,
        tables_by_id,
        exec_table_ids,
    ):
      merged = list(tables_by_id[tid]["filter_anchors"].get(target_col, []))
      if lit not in merged:
        merged.append(lit)
      tables_by_id[tid]["filter_anchors"][target_col] = merged

  for sink in _extract_sink_from_plan_text(
      exec_id,
      plan_text,
      root_node,
      acc_tracker,
      app_info,
      exec_start_ms=_safe_int(rec.get("start_time_ms")),
  ):
    prev_sink = sinks_by_uri.get(sink["sink_uri"])
    if prev_sink is not None:
      if sink.get("expected_rows") is None:
        sink["expected_rows"] = prev_sink.get("expected_rows")
      if not sink.get("volatile_columns") and prev_sink.get("volatile_columns"):
        sink["volatile_columns"] = list(prev_sink["volatile_columns"])
      if not sink.get("ordered") and prev_sink.get("ordered"):
        sink["ordered"] = prev_sink["ordered"]
        sink["sort_keys"] = list(prev_sink.get("sort_keys") or [])
      if prev_sink.get("options"):
        merged_opts = dict(prev_sink["options"])
        merged_opts.update(sink.get("options") or {})
        sink["options"] = merged_opts
    sinks_by_uri[sink["sink_uri"]] = sink

  return {
      "execution_id": exec_id,
      "description": rec["description"],
      "operators": operator_row_counts,
  }


def _assign_join_domains_and_group_cards(
    tables_by_id: Dict[str, Dict[str, Any]],
    join_pairs: Sequence[
        Tuple[Tuple[str, str], Tuple[str, str], Optional[int]]
    ],
    agg_group_keys: Sequence[Tuple[List[str], Optional[int]]],
    attr_id_to_table_col: Dict[str, Tuple[str, str]],
    attr_equiv: Dict[str, Set[str]],
) -> None:
  """Groups equi-join pairs into shared domains and bounds agg key cardinalities."""
  join_parent: Dict[Tuple[str, str], Tuple[str, str]] = {}

  def _find_j(x: Tuple[str, str]) -> Tuple[str, str]:
    while join_parent.get(x, x) != x:
      join_parent[x] = join_parent.get(join_parent[x], join_parent[x])
      x = join_parent[x]
    return x

  for l_ref, r_ref, _ in join_pairs:
    if l_ref[0] in tables_by_id and r_ref[0] in tables_by_id:
      join_parent.setdefault(l_ref, l_ref)
      join_parent.setdefault(r_ref, r_ref)
      rl, rr = _find_j(l_ref), _find_j(r_ref)
      if rl != rr:
        join_parent[rr] = rl

  domain_members: Dict[Tuple[str, str], List[Tuple[str, str]]] = (
      collections.defaultdict(list)
  )
  for member in sorted(join_parent):
    domain_members[_find_j(member)].append(member)

  for idx, root_key in enumerate(sorted(domain_members)):
    members = domain_members[root_key]
    domain_id = f"join_dom_{idx}"
    min_rows_in_dom = min(
        max(10, tables_by_id[tid]["row_count"] or 100) for tid, _ in members
    )
    cardinality = max(5, min(min_rows_in_dom, 100000))
    for tid, col in members:
      tables_by_id[tid]["join_keys"][col] = {
          "domain_id": domain_id,
          "cardinality": cardinality,
      }

  for key_ids, agg_out_rows in agg_group_keys:
    resolved_keys: List[Tuple[str, str]] = []
    for k_id in key_ids:
      if k_id in attr_id_to_table_col:
        resolved_keys.append(attr_id_to_table_col[k_id])
        for eq_id in sorted(attr_equiv.get(k_id, ())):
          if eq_id in attr_id_to_table_col:
            resolved_keys.append(attr_id_to_table_col[eq_id])
    distinct_cols = len({col for _, col in resolved_keys})
    if distinct_cols <= 0:
      continue
    if agg_out_rows is not None and agg_out_rows > 0:
      est_card = max(
          3, min(64, int(round(agg_out_rows ** (1.0 / distinct_cols))))
      )
    else:
      est_card = 8
    for tid, col in resolved_keys:
      if tid in tables_by_id and col not in tables_by_id[tid]["join_keys"]:
        prev = tables_by_id[tid]["group_by_columns"].get(col)
        tables_by_id[tid]["group_by_columns"][col] = (
            min(prev, est_card) if prev is not None else est_card
        )


def parse_event_log(path_or_uri: str) -> Dict[str, Any]:
  """Parses Spark event log(s) into a structured workload & telemetry profile."""
  sources = _resolve_event_log_sources(path_or_uri)
  (
      acc_tracker,
      app_info,
      spark_props,
      task_metrics,
      removed_executors,
      gluten_fallbacks,
      sql_raw,
  ) = _read_raw_event_log(sources, path_or_uri)

  tables_by_uri: Dict[str, Dict[str, Any]] = {}
  attr_id_to_table_col: Dict[str, Tuple[str, str]] = {}
  attr_equiv: Dict[str, Set[str]] = collections.defaultdict(set)
  join_pairs: List[Tuple[Tuple[str, str], Tuple[str, str], Optional[int]]] = []
  agg_group_keys: List[Tuple[List[str], Optional[int]]] = []
  sinks_by_uri: Dict[str, Dict[str, Any]] = {}
  temp_view_sources: Dict[str, Tuple[str, str]] = {}
  sql_summaries: List[Dict[str, Any]] = []

  for exec_id in sorted(sql_raw):
    summary = _extract_sql_execution_plan(
        exec_id,
        sql_raw[exec_id],
        acc_tracker,
        tables_by_uri,
        attr_id_to_table_col,
        attr_equiv,
        join_pairs,
        agg_group_keys,
        sinks_by_uri,
        temp_view_sources,
        app_info,
    )
    if summary is not None:
      sql_summaries.append(summary)

  tables_by_id = {t["table_id"]: t for t in tables_by_uri.values()}
  _assign_join_domains_and_group_cards(
      tables_by_id,
      join_pairs,
      agg_group_keys,
      attr_id_to_table_col,
      attr_equiv,
  )

  final_tables: List[Dict[str, Any]] = []
  for tbl in tables_by_uri.values():
    if tbl["row_count"] <= 0:
      tbl["row_count"] = max(100, task_metrics["input_records"] or 200)
    if tbl["size_bytes"] > 0 and tbl["row_count"] > 0:
      tbl["bytes_per_row"] = round(
          max(4.0, tbl["size_bytes"] / float(tbl["row_count"])), 2
      )
    else:
      tbl["bytes_per_row"] = estimate_schema_bytes_per_row(
          tbl["schema"], tbl["format"]
      )
    final_tables.append(tbl)

  final_sinks = list(sinks_by_uri.values())
  if len(final_sinks) == 1 and final_sinks[0].get("expected_rows") is None:
    if task_metrics["output_records"] > 0:
      final_sinks[0]["expected_rows"] = task_metrics["output_records"]

  return {
      "datagen_version": DATAGEN_VERSION,
      "application": app_info,
      "spark_properties": spark_props,
      "task_metrics": task_metrics,
      "removed_executors": removed_executors,
      "gluten_fallbacks": gluten_fallbacks,
      "tables": final_tables,
      "sinks": final_sinks,
      "sql_executions": sql_summaries,
  }


def build_dataspec(
    profile: Dict[str, Any],
    scale: Union[float, str] = 1.0,
    min_rows: int = 50,
    include_hazards: bool = True,
) -> Dict[str, Any]:
  """Builds the deterministic `DATASET_SPEC` dictionary from a log profile."""
  if min_rows < 1:
    raise ValueError(f"--min-rows must be >= 1, got {min_rows}")
  if isinstance(scale, str):
    scale_val, parsed_size_bytes, parsed_size_label = parse_scale_argument(
        scale
    )
  else:
    scale_val = float(scale)
    if not math.isfinite(scale_val) or scale_val <= 0:
      raise ValueError(
          f"--scale must be a finite positive number, got {scale_val}"
      )
    parsed_size_bytes = None
    parsed_size_label = None

  raw_tables = list(profile.get("tables", []))
  table_orig_bytes: Dict[str, float] = {}
  for tbl in raw_tables:
    base_rows = int(tbl.get("row_count") or 200)
    bpr = float(tbl.get("bytes_per_row") or 64.0)
    orig_b = float(tbl.get("size_bytes") or 0)
    if orig_b <= 0:
      orig_b = max(1.0, base_rows * bpr)
    table_orig_bytes[tbl["table_id"]] = orig_b
  total_orig_bytes = sum(table_orig_bytes.values())

  spec_tables: Dict[str, Any] = {}
  for tbl in raw_tables:
    tid = tbl["table_id"]
    base_rows = int(tbl.get("row_count") or 200)
    bpr = float(tbl.get("bytes_per_row") or 64.0)
    orig_b = table_orig_bytes[tid]
    weight = orig_b / total_orig_bytes

    if parsed_size_bytes is not None:
      target_tbl_bytes = max(
          int(min_rows * max(8.0, bpr)),
          int(round(parsed_size_bytes * weight)),
      )
      scaled_rows = max(min_rows, int(round(target_tbl_bytes / max(4.0, bpr))))
      num_files = compute_target_partitions(
          target_tbl_bytes, scaled_rows, int(tbl.get("num_files") or 1)
      )
    else:
      scaled_rows = max(min_rows, int(round(base_rows * scale_val)))
      target_tbl_bytes = int(round(scaled_rows * bpr))
      num_files = max(1, min(scaled_rows, int(tbl.get("num_files") or 1)))

    spec_tables[tid] = {
        "table_id": tid,
        "source_uri": tbl["source_uri"],
        "all_uris": tbl.get("all_uris") or [tbl["source_uri"]],
        "format": tbl["format"],
        "schema": tbl["schema"],
        "base_rows": base_rows,
        "base_size_bytes": int(round(orig_b)),
        "size_weight": round(weight, 6),
        "target_bytes": target_tbl_bytes,
        "scaled_rows": scaled_rows,
        "num_files": num_files,
        "bytes_per_row": round(bpr, 2),
        "filter_selectivity": float(tbl.get("filter_selectivity") or 1.0),
        "cast_hints": tbl.get("cast_hints") or {},
        "try_cast_columns": tbl.get("try_cast_columns") or [],
        "filter_anchors": tbl.get("filter_anchors") or {},
        "join_keys": tbl.get("join_keys") or {},
        "group_by_columns": tbl.get("group_by_columns") or {},
    }

  # Harmonize join-key cardinalities to the scaled row counts of participating
  # tables so joins remain non-empty across every target scale (1MB to 1TB).
  domains: Dict[str, List[Tuple[str, str]]] = collections.defaultdict(list)
  for tid, t_spec in spec_tables.items():
    for col, j_info in t_spec["join_keys"].items():
      domains[str(j_info.get("domain_id"))].append((tid, col))
  for _, members in domains.items():
    eff_card = max(
        2,
        min(int(spec_tables[tid]["scaled_rows"]) for tid, _ in members),
    )
    for tid, col in members:
      spec_tables[tid]["join_keys"][col]["cardinality"] = eff_card

  app_info = profile.get("application", {})
  return {
      "datagen_version": DATAGEN_VERSION,
      "sizing_mode": (
          "target_size" if parsed_size_bytes is not None else "row_multiplier"
      ),
      "scale": scale_val,
      "target_size": parsed_size_label,
      "target_size_bytes": parsed_size_bytes,
      "supported_size_presets": list(TARGET_SIZE_PRESETS),
      "min_rows": min_rows,
      "include_hazards": include_hazards,
      "source_app_id": app_info.get("app_id"),
      "source_app_name": app_info.get("app_name"),
      "source_spark_version": app_info.get("spark_version"),
      "baseline_telemetry": {
          "duration_ms": app_info.get("duration_ms"),
          "task_metrics": profile.get("task_metrics", {}),
          "gluten_fallback_count": sum(
              int(e.get("num_fallback_nodes", 0))
              for e in profile.get("gluten_fallbacks", [])
          ),
      },
      "tables": spec_tables,
      "sinks": profile.get("sinks", []),
  }


def compare_event_log_fidelity(
    source_profile: Dict[str, Any],
    synthetic_profile: Dict[str, Any],
    manifest: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
  """Measures structural, volume, and operator fidelity of synthetic vs source runs."""
  src_tables = list(source_profile.get("tables", []))
  syn_tables = list(synthetic_profile.get("tables", []))

  def _schema_sig(tbl: Dict[str, Any]) -> Dict[str, str]:
    return {f["name"]: f["type"] for f in tbl.get("schema", [])}

  table_comparisons: List[Dict[str, Any]] = []
  syn_by_idx = list(syn_tables)
  used_syn: Set[int] = set()
  for src_t in src_tables:
    src_sig = _schema_sig(src_t)
    best_idx: Optional[int] = None
    best_overlap = 0
    for i, syn_t in enumerate(syn_by_idx):
      if i in used_syn:
        continue
      syn_sig = _schema_sig(syn_t)
      col_overlap = len(set(src_sig.items()) & set(syn_sig.items()))
      if src_sig and col_overlap == 0:
        continue
      overlap = col_overlap * 2
      if syn_t.get("format") == src_t.get("format"):
        overlap += 1
      if overlap > best_overlap:
        best_overlap = overlap
        best_idx = i
    if best_idx is not None:
      used_syn.add(best_idx)
      syn_t = syn_by_idx[best_idx]
      syn_sig = _schema_sig(syn_t)
      all_cols = set(src_sig) | set(syn_sig)
      matched_cols = sum(
          1 for k in all_cols if src_sig.get(k) == syn_sig.get(k)
      )
      schema_match_pct = (
          round(100.0 * matched_cols / len(all_cols), 2) if all_cols else 100.0
      )
      src_sel = float(src_t.get("filter_selectivity", 1.0))
      syn_sel = float(syn_t.get("filter_selectivity", 1.0))
      table_comparisons.append({
          "source_table_id": src_t["table_id"],
          "source_uri": src_t["source_uri"],
          "synthetic_uri": syn_t["source_uri"],
          "format_match": src_t.get("format") == syn_t.get("format"),
          "source_format": src_t.get("format"),
          "synthetic_format": syn_t.get("format"),
          "schema_match_pct": schema_match_pct,
          "source_rows": src_t.get("row_count"),
          "synthetic_rows": syn_t.get("row_count"),
          "source_size_bytes": src_t.get("size_bytes"),
          "synthetic_size_bytes": syn_t.get("size_bytes"),
          "source_filter_selectivity": src_sel,
          "synthetic_filter_selectivity": syn_sel,
          "selectivity_abs_diff": round(abs(src_sel - syn_sel), 4),
      })
    else:
      table_comparisons.append({
          "source_table_id": src_t["table_id"],
          "source_uri": src_t["source_uri"],
          "synthetic_uri": None,
          "format_match": False,
          "schema_match_pct": 0.0,
      })

  src_tm = source_profile.get("task_metrics", {})
  syn_tm = synthetic_profile.get("task_metrics", {})
  src_out_rows = int(src_tm.get("output_records", 0))
  syn_out_rows = int(syn_tm.get("output_records", 0))

  zero_syn_ops: List[str] = []
  for ex in synthetic_profile.get("sql_executions", []):
    for op in ex.get("operators", []):
      if op.get("output_rows") is not None and int(op["output_rows"]) <= 0:
        zero_syn_ops.append(f"exec {ex['execution_id']} {op['operator']}=0")

  size_summary: Dict[str, Any] = {}
  if manifest:
    m_tables = manifest.get("tables", {})
    actual_total = sum(int(v.get("actual_bytes", 0)) for v in m_tables.values())
    raw_target = manifest.get("target_size_bytes")
    target_total = int(raw_target) if raw_target is not None else 0
    size_summary = {
        "target_size": manifest.get("target_size"),
        "target_size_bytes": target_total,
        "actual_total_bytes": actual_total,
        "size_ratio": (
            round(actual_total / float(target_total), 3)
            if target_total > 0 and actual_total > 0
            else None
        ),
    }

  all_schemas_exact = bool(table_comparisons) and all(
      t.get("schema_match_pct") == 100.0 and t.get("format_match")
      for t in table_comparisons
  )
  non_vacuous = syn_out_rows > 0 and not zero_syn_ops
  return {
      "status": (
          "HIGH_FIDELITY"
          if (all_schemas_exact and non_vacuous)
          else "DRIFT_DETECTED"
      ),
      "source_spark_version": (
          source_profile.get("application", {}).get("spark_version")
      ),
      "synthetic_spark_version": (
          synthetic_profile.get("application", {}).get("spark_version")
      ),
      "tables_matched": sum(
          1 for t in table_comparisons if t.get("synthetic_uri") is not None
      ),
      "all_schemas_and_formats_exact": all_schemas_exact,
      "all_operators_non_vacuous": non_vacuous,
      "zero_row_operators": zero_syn_ops,
      "source_input_records": int(src_tm.get("input_records", 0)),
      "synthetic_input_records": int(syn_tm.get("input_records", 0)),
      "source_output_records": src_out_rows,
      "synthetic_output_records": syn_out_rows,
      "size_calibration": size_summary,
      "tables": table_comparisons,
  }


def emit_datagen_script(dataspec: Dict[str, Any]) -> str:
  """Emits a standalone PySpark synthetic data generator script."""
  sanitized_spec = dict(dataspec)
  if "run_id" in sanitized_spec:
    clean_run = sanitize_run_id(str(sanitized_spec.get("run_id") or ""))
    if clean_run:
      sanitized_spec["run_id"] = clean_run
    else:
      sanitized_spec.pop("run_id", None)
  # NOMUTANTS(UOI): JSON indent width is cosmetic; parsed dict is identical.
  spec_json = json.dumps(sanitized_spec, indent=2, sort_keys=True)
  return f'''#!/usr/bin/env python3
# Copyright 2026 Google LLC
# Licensed under the Apache License, Version 2.0.
"""Auto-generated event-log-calibrated PySpark synthetic dataset generator.

Supports configurable target dataset sizes (`1mb`, `10mb`, `100mb`, `1gb`,
`10gb`, `100gb`, `1tb`) and numeric row multipliers (e.g., `0.5`, `1.0`) via
`--scale=<SIZE_OR_FLOAT>` with two-point micro-sample on-disk calibration and
adaptive partitioning.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import os
import re
import uuid
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

DATASET_SPEC = json.loads(r"""{spec_json}""")

_SIZE_UNITS = {{
    "b": 1,
    "kb": 1024,
    "kib": 1024,
    "mb": 1024**2,
    "mib": 1024**2,
    "gb": 1024**3,
    "gib": 1024**3,
    "tb": 1024**4,
    "tib": 1024**4,
}}
_SIZE_RE = re.compile(
    r"^\\s*(\\d+(?:\\.\\d+)?)\\s*(tib|gib|mib|kib|tb|gb|mb|kb|b)\\s*$",
    re.IGNORECASE,
)


def _parse_size_bytes(raw: str) -> int:
  m = _SIZE_RE.match((raw or "").strip())
  if not m:
    raise ValueError(
        f"Invalid size {{raw!r}}. Supported presets: 1mb, 10mb, 100mb, 1gb, 10gb, 100gb, 1tb."
    )
  val = float(m.group(1))
  if val <= 0:
    raise ValueError(f"Size must be positive, got {{raw!r}}.")
  return max(1, int(round(val * _SIZE_UNITS[m.group(2).lower()])))


def _compute_partitions(target_bytes: int, rows: int, orig_parts: int = 1) -> int:
  if rows <= 1:
    return 1
  if target_bytes <= 0:
    return max(1, min(rows, int(orig_parts or 1)))
  if target_bytes >= 128 * 1024 * 1024:
    parts = int(math.ceil(target_bytes / float(128 * 1024 * 1024)))
  elif target_bytes >= 16 * 1024 * 1024:
    parts = int(math.ceil(target_bytes / float(16 * 1024 * 1024)))
  else:
    parts = max(1, min(4, int(math.ceil(target_bytes / float(4 * 1024 * 1024)))))
  return max(1, min(rows, parts))


def _split_top_level_commas(inner: str):
  items = []
  buf = []
  angle = paren = 0
  for ch in inner:
    if ch == "<":
      angle += 1
      buf.append(ch)
    elif ch == ">":
      angle = max(0, angle - 1)
      buf.append(ch)
    elif ch == "(":
      paren += 1
      buf.append(ch)
    elif ch == ")":
      paren = max(0, paren - 1)
      buf.append(ch)
    elif ch == "," and angle == 0 and paren == 0:
      items.append("".join(buf).strip())
      buf = []
    else:
      buf.append(ch)
  if "".join(buf).strip():
    items.append("".join(buf).strip())
  return items


def _parse_struct_fields(inner: str):
  out = []
  for item in _split_top_level_commas(inner):
    if ":" in item:
      n, dt = item.split(":", 1)
      out.append((n.strip(), dt.strip()))
  return out


def _build_col_expr(
    col_name: str,
    dtype: str,
    t_spec: dict,
    row_count: int,
    include_hazards: bool,
    domain_cardinalities: dict,
):
  dt = dtype.strip().lower()
  id_col = F.col("id")
  join_info = (t_spec.get("join_keys") or {{}}).get(col_name)
  group_card = (t_spec.get("group_by_columns") or {{}}).get(col_name)
  anchors = (t_spec.get("filter_anchors") or {{}}).get(col_name) or []
  cast_hint = (t_spec.get("cast_hints") or {{}}).get(col_name)
  is_try_cast = col_name in set(t_spec.get("try_cast_columns") or [])
  selectivity = float(t_spec.get("filter_selectivity") or 1.0)
  pass_cutoff = max(1, int(round(row_count * selectivity)))

  if join_info:
    dom_id = str(join_info.get("domain_id") or "")
    card = max(2, int(domain_cardinalities.get(dom_id) or join_info.get("cardinality") or 50))
    if dt in ("byte", "tinyint"):
      return ((id_col % F.lit(min(card, 120))) + F.lit(1)).cast("byte")
    if dt in ("short", "smallint"):
      return ((id_col % F.lit(min(card, 32000))) + F.lit(1)).cast("short")
    if dt in ("int", "integer"):
      return ((id_col % F.lit(min(card, 2147483640))) + F.lit(1)).cast("int")
    if dt in ("bigint", "long"):
      return ((id_col % F.lit(card)) + F.lit(1)).cast("long")
    return F.format_string("k_%07d", (id_col % F.lit(card)) + F.lit(1))

  if dt.startswith("array<") and dt.endswith(">"):
    elem_dt = dt[len("array<"):-1]
    e0 = _build_col_expr(col_name + "_e0", elem_dt, {{}}, row_count, False, domain_cardinalities)
    e1 = _build_col_expr(col_name + "_e1", elem_dt, {{}}, row_count, False, domain_cardinalities)
    base_arr = F.array(e0, e1)
    if include_hazards:
      return F.when((id_col % 37) == 0, F.array().cast(f"array<{{elem_dt}}>")).otherwise(base_arr)
    return base_arr

  if dt.startswith("map<") and dt.endswith(">"):
    map_parts = _split_top_level_commas(dt[len("map<"):-1])
    key_dt = map_parts[0] if len(map_parts) >= 2 else "string"
    val_dt = map_parts[1] if len(map_parts) >= 2 else "string"
    k_expr = _build_col_expr(col_name + "_mk", key_dt, {{}}, row_count, False, domain_cardinalities)
    v_expr = _build_col_expr(col_name + "_mv", val_dt, {{}}, row_count, False, domain_cardinalities)
    return F.create_map(k_expr, v_expr)

  if dt.startswith("struct<") and dt.endswith(">"):
    sub_fields = _parse_struct_fields(dt[len("struct<"):-1])
    if not sub_fields:
      return F.struct(F.lit("v").alias("f0"))
    return F.struct(*[
        _build_col_expr(
            f"{{col_name}}_{{sn}}", sdt, {{}}, row_count, False, domain_cardinalities
        ).alias(sn)
        for sn, sdt in sub_fields
    ])

  rank_expr = F.pmod(F.xxhash64(F.lit(col_name), id_col), F.lit(max(1, row_count)))
  if anchors and dt == "string":
    anchor_choices = F.array(*[F.lit(str(a)) for a in anchors])
    chosen = anchor_choices[(id_col % F.lit(len(anchors))).cast("int")]
    return F.when(rank_expr < F.lit(pass_cutoff), chosen).otherwise(
        F.concat(F.lit("other_"), (id_col % 50).cast("string"))
    )

  if group_card is not None and dt == "string" and not cast_hint:
    gc = max(2, int(group_card))
    return F.concat(
        F.lit(f"{{col_name}}_"),
        F.format_string("%02d", (id_col % F.lit(gc)).cast("int")),
    )

  effective_dt = cast_hint if (dt == "string" and cast_hint) else dt
  as_string_repr = (dt == "string" and cast_hint is not None)

  if effective_dt in ("boolean", "bool"):
    bool_expr = (rank_expr % 5) == 0
    if as_string_repr:
      base_s = F.when(bool_expr, F.lit("true")).otherwise(F.lit("false"))
      if include_hazards and is_try_cast:
        return F.when((id_col % 47) == 46, F.lit("INVALID_BOOL")).otherwise(base_s)
      return base_s
    return bool_expr

  if effective_dt in ("byte", "tinyint", "short", "smallint", "int", "integer", "bigint", "long"):
    if effective_dt in ("byte", "tinyint"):
      mod_bound, target_int_dt = 100, "byte"
    elif effective_dt in ("short", "smallint"):
      mod_bound, target_int_dt = 200, "short"
    elif effective_dt in ("int", "integer"):
      mod_bound, target_int_dt = 200, "int"
    else:
      mod_bound, target_int_dt = 200, "long"
    num_expr = ((id_col % F.lit(mod_bound)) + F.lit(1)).cast(target_int_dt)
    if as_string_repr:
      s_expr = num_expr.cast("string")
      if include_hazards and is_try_cast:
        return F.when((id_col % 41) == 40, F.lit("N/A")).otherwise(s_expr)
      return s_expr
    if include_hazards:
      return F.when((id_col % 53) == 52, F.lit(None).cast(target_int_dt)).otherwise(num_expr)
    return num_expr

  if effective_dt in ("float", "double") or effective_dt.startswith("decimal"):
    if effective_dt.startswith("decimal"):
      m_dec = re.match(r"decimal\\s*\\(\\s*(\\d+)\\s*(?:,\\s*(\\d+)\\s*)?\\)", effective_dt)
      prec = max(1, min(38, int(m_dec.group(1)))) if m_dec else 10
      scale = max(0, min(prec, int(m_dec.group(2)))) if (m_dec and m_dec.group(2) is not None) else 0
      max_units = min(50000, max(1, (10 ** min(prec, 9)) - 1))
      units = F.pmod(F.xxhash64(F.lit(col_name), id_col), F.lit(max_units)) + F.lit(1)
      eff_scale = min(scale, 15)
      dec_val = (
          F.round(units / F.lit(float(10 ** eff_scale)), eff_scale)
          if eff_scale > 0
          else units
      )
      typed_val = dec_val.cast(effective_dt)
    else:
      dec_val = F.round(
          (F.pmod(F.xxhash64(F.lit(col_name), id_col), F.lit(50000)) + F.lit(1)) * F.lit(0.17),
          2,
      )
      typed_val = dec_val.cast(effective_dt)
    if as_string_repr:
      s_expr = typed_val.cast("string")
      if include_hazards and is_try_cast:
        return F.when((id_col % 43) == 42, F.lit("N/A")).otherwise(s_expr)
      return s_expr
    if include_hazards:
      return F.when((id_col % 59) == 58, F.lit(None).cast(effective_dt)).otherwise(typed_val)
    return typed_val

  if effective_dt == "date":
    date_expr = F.date_add(F.to_date(F.lit("2025-01-01")), (id_col % 365).cast("int"))
    if as_string_repr:
      s_expr = F.date_format(date_expr, "yyyy-MM-dd")
      if include_hazards and is_try_cast:
        return F.when((id_col % 61) == 60, F.lit("not-a-date")).otherwise(s_expr)
      return s_expr
    if include_hazards:
      return F.when((id_col % 67) == 66, F.lit(None).cast("date")).otherwise(date_expr)
    return date_expr

  if effective_dt in ("timestamp", "timestamp_ntz"):
    ts_expr = F.to_timestamp(
        F.from_unixtime(F.lit(1735689600) + (id_col % 864000) * F.lit(60))
    )
    if effective_dt == "timestamp_ntz":
      ts_expr = ts_expr.cast("timestamp_ntz")
    if as_string_repr:
      return F.date_format(ts_expr, "yyyy-MM-dd HH:mm:ss")
    return ts_expr

  if effective_dt == "binary":
    return F.encode(F.concat(F.lit("bin_"), F.sha2(id_col.cast("string"), 256)), "UTF-8")

  # Deterministic hash-seeded entropy so compressed formats (Parquet/ORC) maintain
  # realistic on-disk byte density when scaling from 1MB up to 1TB.
  num_cols = max(1, len(t_spec.get("schema") or [1]))
  target_w = max(12, min(128, int(round(float(t_spec.get("bytes_per_row") or 64.0) / num_cols))))
  entropy = F.concat(
      F.lit(f"{{col_name}}_"),
      F.sha2(F.concat(F.lit(col_name), F.lit("_"), id_col.cast("string")), 256),
      F.md5(id_col.cast("string")),
  )
  str_expr = F.substring(entropy, 1, target_w)
  if include_hazards:
    return F.when((id_col % 71) == 70, F.lit(None).cast("string")).otherwise(str_expr)
  return str_expr


def _write_table(df, fmt: str, dest: str, schema_fields: list) -> str:
  """Writes `df` to `dest` and returns the actual on-disk format materialized."""
  writer = df.write.mode("overwrite")
  if fmt == "csv":
    writer.option("header", "true").csv(dest)
    return "csv"
  if fmt == "json":
    writer.json(dest)
    return "json"
  if fmt == "orc":
    writer.orc(dest)
    return "orc"
  if fmt == "avro":
    writer.format("avro").save(dest)
    return "avro"
  if fmt == "text":
    df.select(
        F.concat_ws(",", *[F.col(f["name"]).cast("string") for f in schema_fields]).alias("value")
    ).write.mode("overwrite").text(dest)
    return "text"
  if fmt == "delta":
    try:
      writer.format("delta").save(dest)
      return "delta"
    except Exception:
      # Delta Lake connector unavailable on this runtime; materialize Parquet
      # and report "parquet" in manifest.json so metadata matches on-disk files.
      df.write.mode("overwrite").parquet(dest)
      return "parquet"
  # Parquet and catalog-backed formats (bigquery, hive, iceberg) that cannot be
  # materialized as standalone path-based tables without a catalog.
  writer.parquet(dest)
  return "parquet"


def _measure_dir_bytes(spark: SparkSession, uri: str) -> tuple:
  """Returns `(data_bytes, data_file_count)` excluding `_SUCCESS`/hidden files."""
  if uri.startswith(("gs://", "hdfs://", "s3://", "s3a://")):
    jvm = spark.sparkContext._jvm
    conf = spark.sparkContext._jsc.hadoopConfiguration()
    path = jvm.org.apache.hadoop.fs.Path(uri)
    fs = path.getFileSystem(conf)
    if not fs.exists(path):
      return 0, 0
    total = 0
    files = 0
    root_str = str(path).rstrip("/")
    it = fs.listFiles(path, True)
    while it.hasNext():
      st = it.next()
      st_path = st.getPath()
      name = str(st_path.getName())
      if name.endswith(".crc"):
        continue
      skip = False
      cur = st_path
      while cur is not None and str(cur).rstrip("/") != root_str:
        if str(cur.getName()).startswith(("_", ".")):
          skip = True
          break
        cur = cur.getParent()
      if not skip:
        total += int(st.getLen())
        files += 1
    return total, files
  total = 0
  files = 0
  if not os.path.exists(uri):
    return 0, 0
  for root, dirs, fnames in os.walk(uri):
    dirs[:] = [d for d in dirs if not d.startswith(("_", "."))]
    for fn in fnames:
      if not fn.startswith(("_", ".")) and not fn.endswith(".crc"):
        total += os.path.getsize(os.path.join(root, fn))
        files += 1
  return total, files


def _delete_dir_uri(spark: SparkSession, uri: str) -> None:
  if uri.startswith(("gs://", "hdfs://", "s3://", "s3a://")):
    jvm = spark.sparkContext._jvm
    conf = spark.sparkContext._jsc.hadoopConfiguration()
    path = jvm.org.apache.hadoop.fs.Path(uri)
    fs = path.getFileSystem(conf)
    if fs.exists(path):
      fs.delete(path, True)
  elif os.path.exists(uri):
    import shutil
    shutil.rmtree(uri, ignore_errors=True)


def _write_json_uri(spark: SparkSession, uri: str, payload: dict) -> None:
  text = json.dumps(payload, indent=2, sort_keys=True)
  if uri.startswith(("gs://", "hdfs://", "s3://", "s3a://")):
    jvm = spark.sparkContext._jvm
    conf = spark.sparkContext._jsc.hadoopConfiguration()
    path = jvm.org.apache.hadoop.fs.Path(uri)
    fs = path.getFileSystem(conf)
    stream = fs.create(path, True)
    try:
      stream.write(bytearray(text.encode("utf-8")))
    finally:
      stream.close()
  else:
    abs_uri = os.path.abspath(uri)
    parent = os.path.dirname(abs_uri)
    os.makedirs(parent, exist_ok=True)
    tmp_uri = os.path.join(
        parent,
        f".{{os.path.basename(abs_uri)}}.{{os.getpid()}}.{{uuid.uuid4().hex[:8]}}.tmp",
    )
    created = False
    try:
      with open(tmp_uri, "x", encoding="utf-8") as fh:
        created = True
        fh.write(text)
      os.replace(tmp_uri, abs_uri)
    except BaseException:
      if created:
        try:
          os.remove(tmp_uri)
        except OSError:
          pass
      raise


def _resolve_app_name(spec: dict) -> str:
  run_tag = re.sub(
      r"[^a-z0-9]", "", str(spec.get("run_id") or "").strip().lower()
  )[:24]
  return (
      f"spark_upgrade_synth_datagen_{{run_tag}}"
      if run_tag
      else "spark_upgrade_synth_datagen"
  )


def main() -> None:
  parser = argparse.ArgumentParser(description="Generate calibrated synthetic Spark inputs.")
  parser.add_argument("--output-base", required=True, help="Target directory or gs:// prefix.")
  parser.add_argument(
      "--scale",
      default=str(DATASET_SPEC.get("target_size") or DATASET_SPEC.get("scale", 1.0)),
      help="Target dataset size preset (1mb, 10mb, 100mb, 1gb, 10gb, 100gb, 1tb) OR numeric row multiplier (e.g. 0.5, 1.0).",
  )
  parser.add_argument("--no-hazards", action="store_true", help="Disable upgrade-hazard canary rows.")
  parser.add_argument("--no-calibrate", action="store_true", help="Skip two-point on-disk size calibration probe.")
  args, _ = parser.parse_known_args()

  out_base = args.output_base.rstrip("/")
  include_hazards = bool(DATASET_SPEC.get("include_hazards", True)) and not args.no_hazards
  raw_min_rows = DATASET_SPEC.get("min_rows", 50)
  min_rows = 50 if raw_min_rows is None else int(raw_min_rows)
  if min_rows < 1:
    raise ValueError(f"min_rows must be >= 1, got {{min_rows}}")

  target_size_label = ""
  target_size_bytes = None
  row_scale = 1.0
  scale_str = str(args.scale or "1.0").strip()
  if _SIZE_RE.match(scale_str):
    target_size_label = scale_str.lower()
    target_size_bytes = _parse_size_bytes(target_size_label)
  else:
    row_scale = float(scale_str)
    if not math.isfinite(row_scale) or row_scale <= 0:
      raise ValueError(f"--scale must be a finite positive number, got {{row_scale}}")

  app_name = _resolve_app_name(DATASET_SPEC)
  spark = SparkSession.builder.appName(app_name).getOrCreate()
  probe_nonce = uuid.uuid4().hex[:8]
  tables_spec = DATASET_SPEC.get("tables") or {{}}

  # Phase 1: Determine per-table target byte budgets and calibrated row counts.
  n_tables = max(1, len(tables_spec))
  raw_weights = {{
      tid: max(0.0, float(t.get("size_weight") or 0.0))
      for tid, t in tables_spec.items()
  }}
  weight_sum = sum(raw_weights.values())
  initial_domains = {{}}
  for t_spec in tables_spec.values():
    for j_info in (t_spec.get("join_keys") or {{}}).values():
      did = str(j_info.get("domain_id") or "")
      initial_domains[did] = max(2, int(j_info.get("cardinality") or 50))

  planned_rows = {{}}
  planned_target_bytes = {{}}
  calibrated_bpr = {{}}

  for table_id, t_spec in sorted(tables_spec.items()):
    base_rows = int(t_spec.get("base_rows") or 200)
    fmt = (t_spec.get("format") or "parquet").lower()
    schema_fields = t_spec.get("schema") or [{{"name": "value", "type": "string", "nullable": True}}]
    est_bpr = max(4.0, float(t_spec.get("bytes_per_row") or 64.0))

    if target_size_bytes is not None:
      weight = (raw_weights[table_id] / weight_sum) if weight_sum > 0.0 else (1.0 / n_tables)
      tbl_budget = max(int(min_rows * max(8.0, est_bpr)), int(round(target_size_bytes * weight)))
      planned_target_bytes[table_id] = tbl_budget
      bpr = est_bpr
      if not args.no_calibrate:
        # Two-point marginal probe cancels fixed Parquet/ORC header & footer
        # overhead and amortizes dictionary pages on compressed formats.
        n1, n2 = (2048, 18432) if fmt in ("parquet", "orc", "delta", "iceberg") else (256, 2304)
        p1 = f"{{out_base}}/_calib_probe_{{table_id}}_{{probe_nonce}}_1"
        p2 = f"{{out_base}}/_calib_probe_{{table_id}}_{{probe_nonce}}_2"
        try:
          df1 = spark.range(0, n1, 1, 1).select(*[
              _build_col_expr(f["name"], f["type"], t_spec, n2, include_hazards, initial_domains).alias(f["name"])
              for f in schema_fields
          ])
          _write_table(df1, fmt, p1, schema_fields)
          b1, _ = _measure_dir_bytes(spark, p1)

          df2 = spark.range(0, n2, 1, 1).select(*[
              _build_col_expr(f["name"], f["type"], t_spec, n2, include_hazards, initial_domains).alias(f["name"])
              for f in schema_fields
          ])
          _write_table(df2, fmt, p2, schema_fields)
          b2, _ = _measure_dir_bytes(spark, p2)

          delta = b2 - b1
          if delta > 0:
            bpr = max(1.0, delta / float(n2 - n1))
          elif b2 > 0:
            bpr = max(1.0, b2 / float(n2))
        finally:
          _delete_dir_uri(spark, p1)
          _delete_dir_uri(spark, p2)
      calibrated_bpr[table_id] = round(bpr, 3)
      planned_rows[table_id] = max(min_rows, int(round(tbl_budget / max(1.0, bpr))))
    else:
      rows = max(min_rows, int(round(base_rows * row_scale)))
      planned_rows[table_id] = rows
      planned_target_bytes[table_id] = int(round(rows * est_bpr))
      calibrated_bpr[table_id] = round(est_bpr, 3)

  # Phase 2: Harmonize join-key domain cardinalities using final calibrated row counts.
  dom_members = collections.defaultdict(list)
  for table_id, t_spec in tables_spec.items():
    for col, j_info in (t_spec.get("join_keys") or {{}}).items():
      dom_members[str(j_info.get("domain_id") or "")].append(table_id)
  domain_cardinalities = {{}}
  for dom_id, tids in dom_members.items():
    domain_cardinalities[dom_id] = max(2, min(planned_rows[t] for t in tids))

  # Phase 3: Materialize every synthetic table with adaptive partitioning.
  manifest_tables = {{}}
  total_actual_bytes = 0
  for table_id, t_spec in sorted(tables_spec.items()):
    rows = planned_rows[table_id]
    tbl_budget = planned_target_bytes[table_id]
    num_parts = _compute_partitions(
        tbl_budget if target_size_bytes is not None else 0,
        rows,
        int(t_spec.get("num_files") or 1),
    )
    schema_fields = t_spec.get("schema") or [{{"name": "value", "type": "string", "nullable": True}}]
    df = spark.range(0, rows, 1, num_parts).select(*[
        _build_col_expr(
            f["name"], f["type"], t_spec, rows, include_hazards, domain_cardinalities
        ).alias(f["name"])
        for f in schema_fields
    ])

    fmt = (t_spec.get("format") or "parquet").lower()
    dest = f"{{out_base}}/{{table_id}}"
    written_fmt = _write_table(df, fmt, dest, schema_fields)
    actual_bytes, files_written = _measure_dir_bytes(spark, dest)
    total_actual_bytes += actual_bytes

    manifest_tables[table_id] = {{
        "destination": dest,
        "source_uri": t_spec.get("source_uri"),
        "format": written_fmt,
        "rows_written": rows,
        "partitions": num_parts,
        "files_written": files_written,
        "target_bytes": tbl_budget,
        "actual_bytes": actual_bytes,
        "calibrated_bytes_per_row": calibrated_bpr[table_id],
        "size_ratio": round(actual_bytes / float(tbl_budget), 3) if tbl_budget > 0 else None,
        "column_count": len(schema_fields),
        "hazards_seeded": include_hazards,
    }}

  _write_json_uri(spark, f"{{out_base}}/dataspec.json", DATASET_SPEC)
  _write_json_uri(
      spark,
      f"{{out_base}}/manifest.json",
      {{
          "status": "PASSED",
          "datagen_version": DATASET_SPEC.get("datagen_version", 2),
          "sizing_mode": "target_size" if target_size_bytes is not None else "row_multiplier",
          "scale": row_scale,
          "target_size": target_size_label or None,
          "target_size_bytes": target_size_bytes,
          "actual_total_bytes": total_actual_bytes,
          "size_ratio": (
              round(total_actual_bytes / float(target_size_bytes), 3)
              if target_size_bytes
              else None
          ),
          "hazards_seeded": include_hazards,
          "tables": manifest_tables,
      }},
  )
  spark.stop()


if __name__ == "__main__":
  main()
'''


def emit_io_shim_script(
    dataspec: Dict[str, Any], target_script_name: str
) -> str:
  """Emits a non-invasive PySpark I/O redirection wrapper script."""
  tables = dataspec.get("tables") or {}
  input_routes: Dict[str, str] = {}
  for table_id, t_spec in sorted(tables.items()):
    for uri in t_spec.get("all_uris") or [t_spec.get("source_uri")]:
      if uri and not str(uri).startswith("inferred://"):
        input_routes[str(uri).rstrip("/")] = table_id

  mapped_tables = set(input_routes.values())
  unmapped_tables = [tid for tid in sorted(tables) if tid not in mapped_tables]
  if unmapped_tables:
    raise EventLogGateError(
        "Discovered input table(s) have no concrete source URIs (only "
        f"inferred:// placeholders): {', '.join(unmapped_tables)}; refusing "
        "to emit an I/O shim without full input path redirection. Provide "
        "--source-script with readable source URIs or an event log containing "
        "full scan Location metadata."
    )

  sink_routes: Dict[str, str] = {}
  for sink in dataspec.get("sinks", []):
    s_uri = str(sink.get("sink_uri", "")).rstrip("/")
    if s_uri and ("://" in s_uri or s_uri.startswith("/")):
      sink_routes[s_uri] = str(sink["sink_id"])

  # NOMUTANTS(UOI): JSON indent width is cosmetic; parsed dict is identical.
  routes_json = json.dumps(
      {"inputs": input_routes, "sinks": sink_routes}, indent=2, sort_keys=True
  )
  expected_input_tables = len(tables)
  safe_doc_name = (
      target_script_name.replace("\\", "\\\\")
      .replace('"""', r"\"\"\"")
      .replace("\r", " ")
      .replace("\n", " ")
  )
  target_script_literal = json.dumps(target_script_name)
  return f'''#!/usr/bin/env python3
# Copyright 2026 Google LLC
# Licensed under the Apache License, Version 2.0.
"""Non-invasive PySpark verification I/O shim for `{safe_doc_name}`.

Redirects production input and output URIs to isolated `_temp` locations at
runtime while keeping the user's production script unmodified.
"""

from __future__ import annotations

import hashlib
import os
import re
import runpy
import sys

DEFAULT_ROUTES = {routes_json}
EXPECTED_INPUT_TABLES = {expected_input_tables}

_FS_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")

_SQL_WRITE_PREFIX_RE = re.compile(
    r"(?:INSERT\\s+(?:OVERWRITE|INTO)\\s+(?:LOCAL\\s+)?DIRECTORY\\s+['\\"`]?"
    r"|(?:CREATE|ALTER)\\b(?![^;]*\\bTEMP(?:ORARY)?\\s+VIEW\\b)[^;]*\\bLOCATION\\s+['\\"`]?"
    r"|(?:(?:CREATE|ALTER)\\b(?![^;]*\\bTEMP(?:ORARY)?\\s+VIEW\\b)|INSERT\\b)"
    r"[^;]*\\bOPTIONS\\s*\\((?:[^;)]*[\\s,])?['\\"`]?path['\\"`]?\\s*(?:=>|=|\\s)\\s*['\\"`]?)$",
    re.IGNORECASE,
)

_SQL_WRITE_URI_RE = re.compile(
    r"(?P<prefix>"
    r"INSERT\\s+(?:OVERWRITE|INTO)\\s+(?:LOCAL\\s+)?DIRECTORY\\s+"
    r"|(?:CREATE|ALTER)\\b(?![^;]*\\bTEMP(?:ORARY)?\\s+VIEW\\b)[^;]*\\bLOCATION\\s+"
    r"|(?:(?:CREATE|ALTER)\\b(?![^;]*\\bTEMP(?:ORARY)?\\s+VIEW\\b)|INSERT\\b)"
    r"[^;]*\\bOPTIONS\\s*\\((?:[^;)]*[\\s,])?['\\"`]?path['\\"`]?\\s*(?:=>|=|\\s)\\s*"
    r")(?P<q>['\\"`])(?P<uri>[^'\\"`]+)(?P=q)",
    re.IGNORECASE,
)


def _is_fs_uri(uri: str) -> bool:
  return bool(_FS_SCHEME_RE.match(uri)) or uri.startswith("/")


def _extract_shim_arg(argv: list, flag: str):
  val = ""
  kept = []
  i = 0
  while i < len(argv):
    tok = argv[i]
    if tok == "--":
      kept.extend(argv[i:])
      break
    if tok.startswith(flag + "="):
      val = tok.split("=", 1)[1]
    elif tok == flag and i + 1 < len(argv):
      val = argv[i + 1]
      i += 1
    else:
      kept.append(tok)
    i += 1
  return val, kept


def _rewrite_path(raw_path, routes: dict, base_uri: str, auto_prefix: str = ""):
  if not isinstance(raw_path, str) or not base_uri:
    return raw_path
  norm = raw_path.rstrip("/")
  base_norm = base_uri.rstrip("/")
  if norm == base_norm or norm.startswith(base_norm + "/"):
    return raw_path
  if norm in routes:
    return f"{{base_norm}}/{{routes[norm]}}"
  norm_no_glob = norm.rstrip("*").rstrip("/")
  if norm_no_glob in routes:
    return f"{{base_norm}}/{{routes[norm_no_glob]}}"
  for src_prefix, slot in sorted(routes.items(), key=lambda kv: len(kv[0]), reverse=True):
    if norm.startswith(src_prefix + "/"):
      suffix = norm[len(src_prefix) + 1:]
      return f"{{base_norm}}/{{slot}}/{{suffix}}"
  if auto_prefix and _is_fs_uri(norm):
    tail = os.path.basename(norm_no_glob) or "sink_0"
    digest = hashlib.sha256(norm_no_glob.encode("utf-8")).hexdigest()[:8]
    return f"{{base_norm}}/{{auto_prefix}}{{tail}}_{{digest}}"
  return raw_path


def _rewrite_path_arg(val, routes: dict, base_uri: str, auto_prefix: str = ""):
  if isinstance(val, list):
    return [_rewrite_path(p, routes, base_uri, auto_prefix=auto_prefix) for p in val]
  if isinstance(val, tuple):
    return tuple(_rewrite_path(p, routes, base_uri, auto_prefix=auto_prefix) for p in val)
  if isinstance(val, str):
    return _rewrite_path(val, routes, base_uri, auto_prefix=auto_prefix)
  return val


def _rewrite_sql_uris(
    sql_query,
    in_map: dict,
    synth_input_base: str,
    out_map: dict,
    test_output_base: str,
):
  if not isinstance(sql_query, str):
    return sql_query
  in_repl = {{}}
  out_repl = {{}}
  if synth_input_base:
    in_base = synth_input_base.rstrip("/")
    for src_uri, slot in in_map.items():
      norm_uri = str(src_uri).rstrip("/")
      if norm_uri and _is_fs_uri(norm_uri):
        in_repl[norm_uri] = f"{{in_base}}/{{slot}}"
  if test_output_base:
    out_base = test_output_base.rstrip("/")
    for dst_uri, slot in out_map.items():
      norm_uri = str(dst_uri).rstrip("/")
      if norm_uri and _is_fs_uri(norm_uri):
        out_repl[norm_uri] = f"{{out_base}}/{{slot}}"
  ordered_uris = sorted(set(in_repl) | set(out_repl), key=len, reverse=True)
  rewritten = sql_query
  if ordered_uris:
    pattern = re.compile(
        r"(?<![A-Za-z0-9_./-])("
        + "|".join(re.escape(u) for u in ordered_uris)
        + r")(?=/|$|[\\s'\\"`),;\\]}}?#])"
    )

    def _replace_match(m):
      uri = m.group(1)
      is_write = bool(_SQL_WRITE_PREFIX_RE.search(rewritten[:m.start()]))
      if is_write:
        if uri in out_repl:
          return out_repl[uri]
        if test_output_base:
          return uri
      if uri in in_repl:
        return in_repl[uri]
      return out_repl[uri]

    rewritten = pattern.sub(_replace_match, rewritten)

  if test_output_base:
    def _replace_write_uri(m):
      raw_uri = m.group("uri")
      if not _is_fs_uri(raw_uri):
        return m.group(0)
      target = _rewrite_path(raw_uri, out_map, test_output_base, auto_prefix="out_")
      return f"{{m.group('prefix')}}{{m.group('q')}}{{target}}{{m.group('q')}}"

    rewritten = _SQL_WRITE_URI_RE.sub(_replace_write_uri, rewritten)

  return rewritten


def _install_spark_io_hooks(synth_input_base: str, test_output_base: str, routes: dict) -> None:
  from pyspark.sql.readwriter import DataFrameReader, DataFrameWriter
  from pyspark.sql import SparkSession

  in_map = routes.get("inputs") or {{}}
  out_map = routes.get("sinks") or {{}}

  def _wrap_reader_method(orig_fn):
    def _wrapped(self, *args, **kwargs):
      new_args = tuple(
          _rewrite_path_arg(a, in_map, synth_input_base) for a in args
      )
      new_kwargs = {{
          k: (
              _rewrite_path_arg(v, in_map, synth_input_base)
              if isinstance(k, str) and k.lower() in ("path", "paths")
              else v
          )
          for k, v in kwargs.items()
      }}
      return orig_fn(self, *new_args, **new_kwargs)
    return _wrapped

  for m_name in ("parquet", "csv", "json", "orc", "text"):
    if hasattr(DataFrameReader, m_name):
      setattr(DataFrameReader, m_name, _wrap_reader_method(getattr(DataFrameReader, m_name)))

  orig_load = DataFrameReader.load
  def _patched_load(self, path=None, format=None, schema=None, **options):
    path = _rewrite_path_arg(path, in_map, synth_input_base)
    rewritten_opts = {{
        k: (
            _rewrite_path_arg(v, in_map, synth_input_base)
            if isinstance(k, str) and k.lower() in ("path", "paths")
            else v
        )
        for k, v in options.items()
    }}
    return orig_load(self, path=path, format=format, schema=schema, **rewritten_opts)
  DataFrameReader.load = _patched_load

  def _wrap_option(orig_fn, route_map, base_uri, auto_prefix=""):
    def _wrapped(self, key, value):
      if isinstance(key, str) and key.lower() in ("path", "paths"):
        value = _rewrite_path_arg(value, route_map, base_uri, auto_prefix=auto_prefix)
      return orig_fn(self, key, value)
    return _wrapped

  def _wrap_options(orig_fn, route_map, base_uri, auto_prefix=""):
    def _wrapped(self, **options):
      rewritten = {{
          k: (
              _rewrite_path_arg(v, route_map, base_uri, auto_prefix=auto_prefix)
              if isinstance(k, str) and k.lower() in ("path", "paths")
              else v
          )
          for k, v in options.items()
      }}
      return orig_fn(self, **rewritten)
    return _wrapped

  if hasattr(DataFrameReader, "option"):
    DataFrameReader.option = _wrap_option(DataFrameReader.option, in_map, synth_input_base)
  if hasattr(DataFrameReader, "options"):
    DataFrameReader.options = _wrap_options(DataFrameReader.options, in_map, synth_input_base)

  def _wrap_writer_method(orig_fn):
    def _wrapped(self, path=None, *args, **kwargs):
      if path is not None:
        path = _rewrite_path(path, out_map, test_output_base, auto_prefix="out_")
      rewritten_kwargs = {{
          k: (
              _rewrite_path(v, out_map, test_output_base, auto_prefix="out_")
              if isinstance(k, str) and k.lower() == "path"
              else v
          )
          for k, v in kwargs.items()
      }}
      if path is None and not args:
        return orig_fn(self, **rewritten_kwargs)
      return orig_fn(self, path, *args, **rewritten_kwargs)
    return _wrapped

  for m_name in ("parquet", "csv", "json", "orc", "text", "save"):
    if hasattr(DataFrameWriter, m_name):
      setattr(DataFrameWriter, m_name, _wrap_writer_method(getattr(DataFrameWriter, m_name)))

  if hasattr(DataFrameWriter, "saveAsTable"):
    orig_save_as_table = DataFrameWriter.saveAsTable
    def _patched_save_as_table(self, name, *args, **kwargs):
      rewritten_kwargs = {{
          k: (
              _rewrite_path(v, out_map, test_output_base, auto_prefix="out_")
              if isinstance(k, str) and k.lower() == "path"
              else v
          )
          for k, v in kwargs.items()
      }}
      return orig_save_as_table(self, name, *args, **rewritten_kwargs)
    DataFrameWriter.saveAsTable = _patched_save_as_table

  if hasattr(DataFrameWriter, "option"):
    DataFrameWriter.option = _wrap_option(
        DataFrameWriter.option, out_map, test_output_base, auto_prefix="out_"
    )
  if hasattr(DataFrameWriter, "options"):
    DataFrameWriter.options = _wrap_options(
        DataFrameWriter.options, out_map, test_output_base, auto_prefix="out_"
    )

  orig_sql = SparkSession.sql
  def _patched_sql(self, sqlQuery, *args, **kwargs):
    sqlQuery = _rewrite_sql_uris(
        sqlQuery, in_map, synth_input_base, out_map, test_output_base
    )
    return orig_sql(self, sqlQuery, *args, **kwargs)
  SparkSession.sql = _patched_sql


def main() -> None:
  argv = list(sys.argv[1:])
  synth_in, argv = _extract_shim_arg(argv, "--synth-input-base")
  test_out, argv = _extract_shim_arg(argv, "--test-output-base")
  target_script, argv = _extract_shim_arg(argv, "--target-script")
  if argv and argv[0] == "--":
    argv = argv[1:]

  if not test_out or not test_out.strip():
    raise ValueError(
        "Missing required --test-output-base; refusing to run without "
        "output path redirection."
    )
  mapped_input_tables = set((DEFAULT_ROUTES.get("inputs") or {{}}).values())
  if len(mapped_input_tables) < EXPECTED_INPUT_TABLES:
    raise ValueError(
        "Discovered input tables have incomplete mapped input routes "
        f"({{len(mapped_input_tables)}}/{{EXPECTED_INPUT_TABLES}}); refusing "
        "to run without full input path redirection."
    )
  if (EXPECTED_INPUT_TABLES > 0 or DEFAULT_ROUTES.get("inputs")) and (
      not synth_in or not synth_in.strip()
  ):
    raise ValueError(
        "Missing required --synth-input-base for mapped inputs; refusing to "
        "run without input path redirection."
    )

  if not target_script:
    target_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), {target_script_literal})

  _install_spark_io_hooks(synth_in, test_out, DEFAULT_ROUTES)
  sys.argv = [target_script] + argv
  runpy.run_path(target_script, run_name="__main__")


if __name__ == "__main__":
  main()
'''


_SOURCE_FS_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_SOURCE_URI_RE = re.compile(
    r"(?:gs|hdfs|s3|s3a|abfs|abfss|wasb|wasbs|file)://[A-Za-z0-9_./*@:-]+",
    re.IGNORECASE,
)
_SQL_READ_URI_RE = re.compile(
    r"(?:\b(?:FROM|JOIN)\s+(?:[A-Za-z0-9_]+\.)?"
    r"|\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:GLOBAL\s+)?TEMP(?:ORARY)?\s+VIEW\b"
    r"[^;]*\b(?:LOCATION\s+|OPTIONS\s*\((?:[^;)]*[\s,])?['\"`]?path['\"`]?\s*(?:=>|=|\s)\s*))"
    r"['\"`]([^'\"`]+)['\"`]",
    re.IGNORECASE,
)
_READ_CALL_METHODS = frozenset(
    {"parquet", "csv", "json", "orc", "text", "load", "option", "options"}
)


def _eval_ast_str_values(node: ast.AST, var_map: Dict[str, str]) -> List[str]:
  """Evaluates simple string, f-string, concat, and sequence AST nodes."""
  if isinstance(node, ast.Constant) and isinstance(node.value, str):
    return [node.value]
  if isinstance(node, ast.Name):
    val = var_map.get(node.id)
    return [val] if val is not None else []
  if isinstance(node, ast.JoinedStr):
    parts: List[str] = []
    for part in node.values:
      if isinstance(part, ast.Constant) and isinstance(part.value, str):
        parts.append(part.value)
      elif isinstance(part, ast.FormattedValue):
        sub = _eval_ast_str_values(part.value, var_map)
        if len(sub) != 1:
          return []
        parts.append(sub[0])
      else:
        return []
    return ["".join(parts)]
  if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
    left = _eval_ast_str_values(node.left, var_map)
    right = _eval_ast_str_values(node.right, var_map)
    if len(left) == 1 and len(right) == 1:
      return [left[0] + right[0]]
    return []
  if isinstance(node, (ast.List, ast.Tuple)):
    out: List[str] = []
    for elem in node.elts:
      out.extend(_eval_ast_str_values(elem, var_map))
    return out
  return []


def _call_attr_chain(node: ast.AST) -> List[str]:
  """Returns attribute names along a chained call/attribute receiver."""
  chain: List[str] = []
  cur: Optional[ast.AST] = node
  while cur is not None:
    if isinstance(cur, ast.Attribute):
      chain.append(cur.attr)
      cur = cur.value
    elif isinstance(cur, ast.Call):
      cur = cur.func
    elif isinstance(cur, ast.Name):
      chain.append(cur.id)
      break
    else:
      break
  chain.reverse()
  return chain


def _extract_read_uris_from_python_ast(code: str) -> Optional[List[str]]:
  """Extracts URIs from Python Spark read calls and SQL read clauses via AST."""
  try:
    tree = ast.parse(code)
  except SyntaxError:
    return None

  var_map: Dict[str, str] = {}
  for node in ast.walk(tree):
    if isinstance(node, ast.Assign):
      vals = _eval_ast_str_values(node.value, var_map)
      if len(vals) == 1:
        cleaned = vals[0].rstrip("/")
        for tgt in node.targets:
          if isinstance(tgt, ast.Name):
            var_map[tgt.id] = cleaned
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
      vals = _eval_ast_str_values(node.value, var_map)
      if len(vals) == 1 and isinstance(node.target, ast.Name):
        var_map[node.target.id] = vals[0].rstrip("/")

  read_uris: List[str] = []
  for node in ast.walk(tree):
    if not isinstance(node, ast.Call):
      continue
    chain = _call_attr_chain(node.func)
    if not chain:
      continue
    method = chain[-1]
    has_write = any(tok in ("write", "writeStream") for tok in chain)
    has_read = any(tok in ("read", "readStream") for tok in chain)
    if has_read and not has_write and method in _READ_CALL_METHODS:
      candidates: List[str] = []
      if method == "option":
        if len(node.args) >= 2:
          keys = _eval_ast_str_values(node.args[0], var_map)
          if any(k.lower() in ("path", "paths") for k in keys):
            candidates.extend(_eval_ast_str_values(node.args[1], var_map))
        else:
          kw_by_name = {kw.arg: kw.value for kw in node.keywords if kw.arg}
          if "key" in kw_by_name and "value" in kw_by_name:
            keys = _eval_ast_str_values(kw_by_name["key"], var_map)
            if any(k.lower() in ("path", "paths") for k in keys):
              candidates.extend(
                  _eval_ast_str_values(kw_by_name["value"], var_map)
              )
      elif method == "options":
        for kw in node.keywords:
          if kw.arg and kw.arg.lower() in ("path", "paths"):
            candidates.extend(_eval_ast_str_values(kw.value, var_map))
      else:
        for arg in node.args:
          candidates.extend(_eval_ast_str_values(arg, var_map))
        for kw in node.keywords:
          if kw.arg and kw.arg.lower() in ("path", "paths"):
            candidates.extend(_eval_ast_str_values(kw.value, var_map))
      for cand in candidates:
        if _SOURCE_FS_SCHEME_RE.match(cand):
          read_uris.append(cand)
    elif method == "sql" and not has_write:
      sql_texts: List[str] = []
      for arg in node.args[:1]:
        sql_texts.extend(_eval_ast_str_values(arg, var_map))
      for kw in node.keywords:
        if kw.arg in ("sqlQuery", "query"):
          sql_texts.extend(_eval_ast_str_values(kw.value, var_map))
      for sql_text in sql_texts:
        for matched_uri in _SQL_READ_URI_RE.findall(sql_text):
          if _SOURCE_FS_SCHEME_RE.match(matched_uri):
            read_uris.append(matched_uri)

  return read_uris


def _extract_read_uris_from_non_python_source(code: str) -> List[str]:
  """Extracts read-scoped URIs from Scala, Java, or SQL source text."""
  stripped = re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL)
  cleaned_lines: List[str] = []
  for line in stripped.splitlines():
    s = line.lstrip()
    if s.startswith(("#", "//", "--")):
      continue
    line_no_comment = re.sub(r"(?<!:)(?://|--|#).*$", "", line)
    cleaned_lines.append(line_no_comment)
  body = "\n".join(cleaned_lines)

  var_map: Dict[str, str] = {}
  for m_var in re.finditer(
      r"^\s*(?:val|var|final\s+String|String)?\s*"
      r'([A-Za-z_][A-Za-z0-9_]*)\s*=\s*["\']'
      r'((?:gs|hdfs|s3|s3a|abfs|abfss|wasb|wasbs|file)://[^"\']+)["\']',
      body,
      re.MULTILINE | re.IGNORECASE,
  ):
    var_map[m_var.group(1)] = m_var.group(2).rstrip("/")

  expanded = body
  for k, v in var_map.items():
    expanded = expanded.replace("{" + k + "}", v).replace("${" + k + "}", v)
    expanded = re.sub(
        rf"\(\s*{re.escape(k)}\s*\)",
        lambda _m, val=v: f'("{val}")',
        expanded,
    )

  read_uris: List[str] = []
  for m_read in re.finditer(
      r"\.read(?:Stream)?\b[^;\n]*(?:\n\s*\.[^;\n]*)*",
      expanded,
  ):
    snippet = m_read.group(0)
    if re.search(r"\.(?:write|writeStream|save|saveAsTable)\b", snippet):
      continue
    read_uris.extend(_SOURCE_URI_RE.findall(snippet))

  for matched_uri in _SQL_READ_URI_RE.findall(expanded):
    if _SOURCE_FS_SCHEME_RE.match(matched_uri):
      read_uris.append(matched_uri)

  return read_uris


def _augment_routes_from_source_script(
    dataspec: Dict[str, Any], source_script_path: str
) -> None:
  """Matches read-scoped URIs in source code to discovered table slots."""
  if not source_script_path or not os.path.exists(source_script_path):
    return
  with open(source_script_path, "r", encoding="utf-8", errors="replace") as fh:
    code = fh.read()

  ast_result = _extract_read_uris_from_python_ast(code)
  if ast_result is not None:
    uris = ast_result
  else:
    uris = _extract_read_uris_from_non_python_source(code)

  known_in = {
      u.rstrip("/")
      for t in dataspec.get("tables", {}).values()
      for u in t.get("all_uris", [])
  }
  known_out = {
      str(s.get("sink_uri", "")).rstrip("/") for s in dataspec.get("sinks", [])
  }
  for uri in uris:
    clean_u = uri.rstrip("/").rstrip("*")
    if clean_u in known_in or clean_u in known_out:
      continue
    base = os.path.basename(clean_u).lower()
    for t_spec in dataspec.get("tables", {}).values():
      fmt = t_spec.get("format", "")
      if base.endswith("." + fmt) and any(
          "?" in u or u.startswith("inferred://")
          for u in t_spec.get("all_uris", [])
      ):
        t_spec["all_uris"].append(clean_u)
        known_in.add(clean_u)
        break


def _build_arg_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(
      description=(
          "Extract Spark event-log schemas/metrics and generate synthetic "
          "dataset + I/O redirection scripts."
      )
  )
  parser.add_argument(
      "--event-log",
      required=True,
      help=(
          "Mandatory path or gs:// URI to a Spark event log (.jsonl, .gz, "
          ".zstd) or directory of event logs."
      ),
  )
  parser.add_argument(
      "--output-dir",
      required=True,
      help=(
          "Local directory where dataspec, datagen, and shim files are written."
      ),
  )
  parser.add_argument(
      "--app-id",
      default="spark_app",
      help=(
          "Sanitized <app_id> used to name generated"
          " *_<app_id>[_<run_id>]_temp files."
      ),
  )
  parser.add_argument(
      "--run-id",
      default="",
      help=(
          "Optional unique lowercase alphanumeric <run_id> (1-24 ASCII"
          " [a-z0-9] chars) appended before _temp in generated filenames (e.g."
          " dataspec_<app_id>_<run_id>_temp.json) so concurrent upgrade runs"
          " never collide."
      ),
  )
  parser.add_argument(
      "--scale",
      default="1.0",
      help=(
          "Target synthetic dataset size across all input tables "
          "(e.g. 1mb, 10mb, 100mb, 1gb, 10gb, 100gb, 1tb) OR row-count scale "
          "multiplier relative to the event log (e.g. 0.5, 1.0; default 1.0)."
      ),
  )
  parser.add_argument(
      "--min-rows",
      type=int,
      default=50,
      help="Minimum synthetic rows generated per input table (default 50).",
  )
  parser.add_argument(
      "--no-hazards",
      action="store_true",
      help=(
          "Disable seeding upgrade-hazard boundary rows (nulls, TRY_CAST"
          " traps)."
      ),
  )
  parser.add_argument(
      "--source-script",
      default="",
      help=(
          "Optional local PySpark script path; when given, also emits a "
          "non-invasive <script>_io_shim_<app_id>[_<run_id>]_temp.py wrapper."
      ),
  )
  parser.add_argument(
      "--compare-synthetic-log",
      default="",
      help=(
          "Optional Spark event log from a run over generated synthetic data; "
          "when given, emits a fidelity comparison against --event-log."
      ),
  )
  parser.add_argument(
      "--manifest",
      default="",
      help=(
          "Optional manifest.json path or gs:// URI for"
          " --compare-synthetic-log."
      ),
  )
  return parser


def _read_json_optional(path_or_uri: str) -> Optional[Dict[str, Any]]:
  """Reads a JSON file from a local path or gs:// URI if provided."""
  if not path_or_uri:
    return None
  if path_or_uri.startswith("gs://"):
    proc = subprocess.run(
        ["gcloud", "storage", "cat", path_or_uri],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    return json.loads(proc.stdout)
  with open(path_or_uri, "r", encoding="utf-8") as fh:
    return json.load(fh)


def main(argv: Optional[Sequence[str]] = None) -> int:
  parser = _build_arg_parser()
  try:
    args = parser.parse_args(argv)
  except SystemExit as exc:
    return int(exc.code) if isinstance(exc.code, int) else 2

  clean_run_id = ""
  if args.run_id:
    candidate_run_id = args.run_id.strip().lower()
    if not _CLI_RUN_ID_RE.fullmatch(candidate_run_id):
      print(
          f"ERROR: --run-id={args.run_id!r} must be 1-24 ASCII alphanumeric"
          " characters ([a-z0-9]).",
          file=sys.stderr,
      )
      return 2
    clean_run_id = candidate_run_id

  try:
    profile = parse_event_log(args.event_log)
    if not profile.get("tables"):
      raise EventLogGateError(
          f"Spark event log '{args.event_log}' recorded no input table scans "
          "with verifiable schemas; cannot synthesize external input datasets."
      )
    if args.compare_synthetic_log:
      syn_profile = parse_event_log(args.compare_synthetic_log)
      manifest = _read_json_optional(args.manifest)
      fidelity = compare_event_log_fidelity(profile, syn_profile, manifest)
      os.makedirs(args.output_dir, exist_ok=True)
      suffix = _temp_suffix(args.app_id, clean_run_id)
      if clean_run_id:
        fidelity["run_id"] = clean_run_id
      fid_path = os.path.join(args.output_dir, f"fidelity_{suffix}.json")
      # NOMUTANTS(UOI): JSON indent width is cosmetic; output is identical.
      atomic_write_text(
          fid_path, json.dumps(fidelity, indent=2, sort_keys=True)
      )
      fidelity["fidelity_report_path"] = fid_path
      # NOMUTANTS(UOI): JSON indent width is cosmetic; output is identical.
      print(json.dumps(fidelity, indent=2, sort_keys=True))
      return 0 if fidelity["status"] == "HIGH_FIDELITY" else 1

    dataspec = build_dataspec(
        profile,
        scale=args.scale,
        min_rows=args.min_rows,
        include_hazards=not args.no_hazards,
    )
    if clean_run_id:
      dataspec["run_id"] = clean_run_id
    if args.source_script:
      _augment_routes_from_source_script(dataspec, args.source_script)

    os.makedirs(args.output_dir, exist_ok=True)
    suffix = _temp_suffix(args.app_id, clean_run_id)
    dataspec_path = os.path.join(args.output_dir, f"dataspec_{suffix}.json")
    datagen_path = os.path.join(args.output_dir, f"datagen_{suffix}.py")

    atomic_write_text(
        dataspec_path, json.dumps(dataspec, indent=2, sort_keys=True)
    )
    atomic_write_text(datagen_path, emit_datagen_script(dataspec))

    shim_path: Optional[str] = None
    if args.source_script:
      stem = os.path.splitext(os.path.basename(args.source_script))[0]
      shim_path = os.path.join(args.output_dir, f"{stem}_io_shim_{suffix}.py")
      atomic_write_text(
          shim_path,
          emit_io_shim_script(dataspec, os.path.basename(args.source_script)),
      )

    summary = {
        "status": "READY",
        "source_app_id": dataspec.get("source_app_id"),
        "source_spark_version": dataspec.get("source_spark_version"),
        "sizing_mode": dataspec.get("sizing_mode"),
        "scale": dataspec.get("scale"),
        "target_size": dataspec.get("target_size"),
        "target_size_bytes": dataspec.get("target_size_bytes"),
        "tables_discovered": len(dataspec.get("tables") or {}),
        "sinks_discovered": len(dataspec.get("sinks") or []),
        "dataspec_path": dataspec_path,
        "datagen_script_path": datagen_path,
        "io_shim_script_path": shim_path,
    }
    if clean_run_id:
      summary["run_id"] = clean_run_id
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0
  except EventLogGateError as exc:
    print(f"ERROR (event-log gate): {exc}", file=sys.stderr)
    return 2
  except Exception as exc:  # pylint: disable=broad-exception-caught
    print(f"ERROR: {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
  sys.exit(main())
