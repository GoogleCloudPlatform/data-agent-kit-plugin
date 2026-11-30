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
"""Managed Spark Workloads and Runs from the command line.

Managed Spark (Google Cloud Managed Service for Apache Spark) was formerly
known as Dataproc. Workloads use the Dataproc v2 API, in Private Preview.

Uses only the Python 3 standard library and the gcloud CLI. The access token
comes from, in order: the CLOUDSDK_AUTH_ACCESS_TOKEN environment variable,
Application Default Credentials (`gcloud auth application-default
print-access-token`), and the gcloud user (`gcloud auth print-access-token`).

The project and region default to the Data Agent Kit settings in
~/.config/data-agent-kit/config.json, then to gcloud config.

Run `workloads.py --help` or `workloads.py <command> --help` for usage.
"""

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

API_ROOT = os.environ.get(
    "DATAPROC_V2_ENDPOINT", "https://dataproc.googleapis.com/v2"
).rstrip("/")
STORAGE_API = "https://storage.googleapis.com/storage/v1"
DAK_CONFIG = os.path.join(
    os.path.expanduser("~"), ".config", "data-agent-kit", "config.json"
)
TERMINAL_RUN_STATES = ("SUCCEEDED", "FAILED", "CANCELLED")
PAYLOAD_TYPES = ("pyspark", "sql", "jar", "notebook")
MAX_WORKLOAD_PAGES = 5
EXIT_FAILED_RUN = 2
EXIT_CANCELLED_RUN = 3
EXIT_NOT_ALLOWLISTED = 4
EXIT_NEEDS_STAGING = 5
EXIT_TIMEOUT = 6


class ApiError(Exception):
  """An HTTP or network error when calling the v2 API."""

  def __init__(self, status, message, body=""):
    prefix = f"HTTP {status}: " if status else ""
    super().__init__(f"{prefix}{message}")
    self.status = status
    self.message = message
    self.body = body


class NotAllowlistedError(Exception):
  """The v2 API is hidden from the project (Private Preview allowlist)."""


def _fail(message, code=1):
  print(f"ERROR: {message}", file=sys.stderr)
  sys.exit(code)


# --- Configuration and auth -------------------------------------------------


def _dak_config():
  try:
    with open(DAK_CONFIG, encoding="utf-8") as f:
      return json.load(f)
  except (OSError, ValueError):
    return {}


def _gcloud_value(key):
  if not shutil.which("gcloud"):
    return ""
  result = subprocess.run(
      ["gcloud", "config", "get-value", key],
      capture_output=True,
      text=True,
      check=False,
  )
  value = result.stdout.strip()
  return "" if value in ("", "(unset)") else value


def _location_from_name(args):
  """Returns (project, region) of a full resource name argument, if any."""
  for attr in ("run", "workload"):
    value = getattr(args, attr, None)
    if isinstance(value, str) and value.startswith("projects/"):
      parts = value.split("/")
      if len(parts) >= 4 and parts[2] == "locations":
        return parts[1], parts[3]
  return None, None


def resolve_location(args):
  """Returns (project, region) from flags, a resource name, then config."""
  name_project, name_region = _location_from_name(args)
  config = _dak_config()
  project = (
      args.project
      or name_project
      or config.get("projectId")
      or _gcloud_value("project")
  )
  region = (
      args.region
      or name_region
      or config.get("region")
      or _gcloud_value("dataproc/region")
  )
  if not project or not region:
    _fail(
        "Set --project and --region (or the Data Agent Kit project and"
        " region, or `gcloud config set project`)."
    )
  return project, region


_token_cache = []


def _token_sources():
  """Yields candidate access tokens from env, ADC, and gcloud."""
  env_token = os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN")
  if env_token:
    yield env_token
  if not shutil.which("gcloud"):
    return
  for cmd in (
      ["gcloud", "auth", "application-default", "print-access-token"],
      ["gcloud", "auth", "print-access-token"],
  ):
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    token = result.stdout.strip()
    if result.returncode == 0 and token:
      yield token


def _tokens():
  """Yields access tokens, the last one that worked first."""
  if _token_cache:
    yield _token_cache[0]
  for token in _token_sources():
    if not _token_cache or token != _token_cache[0]:
      yield token


# --- HTTP -------------------------------------------------------------------


def _is_not_allowlisted(status, body):
  return status == 404 and (
      "not visible to labels" in body or "Method not found" in body
  )


def call(method, path, project, body=None, query=None):
  """Calls the v2 API and returns the parsed JSON response."""
  if path.startswith(("http://", "https://")):
    if not path.startswith(f"{STORAGE_API}/"):
      raise ApiError(0, f"Refusing unsupported URL: {path}")
    url = path
  else:
    url = f"{API_ROOT.rstrip('/')}/{path.lstrip('/')}"
  if any(seg == ".." for seg in urllib.parse.urlsplit(url).path.split("/")):
    raise ApiError(0, f"Invalid resource path: {path}")
  if query:
    url += ("&" if "?" in url else "?") + urllib.parse.urlencode(query)
  data = None if body is None else json.dumps(body).encode("utf-8")
  last_error = None
  tried = False
  for token in _tokens():
    tried = True
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    # Bill the API call to the project that owns the resource. ADC user
    # credentials need a quota project.
    request.add_header("X-Goog-User-Project", project)
    if data is not None:
      request.add_header("Content-Type", "application/json")
    try:
      with urllib.request.urlopen(request, timeout=120) as response:
        raw = response.read().decode("utf-8")
      _token_cache[:] = [token]
      return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
      raw = e.read().decode("utf-8", errors="replace")
      if _is_not_allowlisted(e.code, raw):
        raise NotAllowlistedError(project) from None
      try:
        message = json.loads(raw)["error"]["message"]
      except (ValueError, KeyError, TypeError):
        message = raw[:300]
      last_error = ApiError(e.code, message, raw)
      if e.code == 401:
        continue  # Try the next credential.
      raise last_error from None
    except urllib.error.URLError as e:
      raise ApiError(0, f"Network error: {e.reason}") from None
  if not tried:
    _fail(
        "No access token. Install the gcloud CLI and run `gcloud auth login`"
        " or `gcloud auth application-default login`."
    )
  raise last_error


def wait_operation(operation, project, timeout_s=600):
  """Polls a long-running operation and returns its response."""
  deadline = time.time() + timeout_s
  while not operation.get("done"):
    if time.time() > deadline:
      _fail(f"Timed out waiting for operation {operation.get('name')}.")
    time.sleep(3)
    operation = call("GET", operation["name"], project)
  if "error" in operation:
    error = operation["error"]
    raise ApiError(error.get("code", 0), error.get("message", ""))
  return operation.get("response", {})


# --- Resource names ---------------------------------------------------------


def _quote_segment(value, label):
  if not value or value in (".", "..") or "/" in value:
    _fail(f"Invalid {label}: {value!r}.")
  return urllib.parse.quote(value, safe="")


def _validate_resource_name(value, label):
  parts = value.split("/")
  if any(not part or part in (".", "..") for part in parts):
    _fail(f"Invalid {label}: {value!r}.")
  return "/".join(urllib.parse.quote(part, safe="") for part in parts)


def parent_of(project, region):
  return (
      f"projects/{_quote_segment(project, 'project')}"
      f"/locations/{_quote_segment(region, 'region')}"
  )


def workload_name(value, project, region):
  if value.startswith("projects/"):
    return _validate_resource_name(value, "workload name")
  return (
      f"{parent_of(project, region)}/workloads/"
      f"{_quote_segment(value, 'workload')}"
  )


def run_name(value, project, region, workload=None):
  if value.startswith("projects/"):
    return _validate_resource_name(value, "run name")
  if workload:
    return (
        f"{workload_name(workload, project, region)}/runs/"
        f"{_quote_segment(value, 'run')}"
    )
  return f"{parent_of(project, region)}/runs/{_quote_segment(value, 'run')}"


def project_of(name, default):
  parts = name.split("/")
  return parts[1] if len(parts) > 1 and parts[0] == "projects" else default


# --- Formatting -------------------------------------------------------------


def _payload_type(config):
  for key, label in (
      ("pyspark", "PySpark"),
      ("sparkSql", "Spark SQL"),
      ("sparkJar", "Spark JAR"),
      ("pysparkNotebook", "Notebook"),
  ):
    if key in (config or {}):
      return label
  return "Spark"


def _placement(config):
  config = config or {}
  if "kubernetes" in config:
    return "GKE " + config["kubernetes"].get("executionTarget", "")
  if "computeCluster" in config:
    return "Cluster"
  return "Serverless"


_RFC3339_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})"
    r"(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})?$"
)


def _parse_time(value):
  """Parses an RFC 3339 timestamp into a UTC datetime."""
  match = _RFC3339_RE.match(value.strip())
  if not match:
    raise ValueError(f"Invalid timestamp: {value!r}")
  base, frac, tz = match.groups()
  frac_part = f".{frac[:6].ljust(6, '0')}" if frac else ""
  tz_part = "+00:00" if not tz or tz == "Z" else tz
  return datetime.datetime.fromisoformat(
      f"{base}{frac_part}{tz_part}"
  ).astimezone(datetime.timezone.utc)


def _duration(run):
  """Formats the elapsed duration of a run, or '' if not started."""
  try:
    start = run.get("startTime")
    if not start:
      return ""
    end = run.get("endTime")
    finish = (
        _parse_time(end)
        if end
        else datetime.datetime.now(datetime.timezone.utc)
    )
    seconds = max(0, int((finish - _parse_time(start)).total_seconds()))
  except (ValueError, TypeError):
    return ""
  if seconds >= 3600:
    hours, rem = divmod(seconds, 3600)
    mins, secs = divmod(rem, 60)
    return f"{hours}h {mins}m {secs}s"
  return f"{seconds // 60}m {seconds % 60}s" if seconds >= 60 else f"{seconds}s"


def _short(name):
  return name.rsplit("/", 1)[-1]


def print_json(value):
  """Prints a JSON value with stable indentation and sorted keys."""
  print(json.dumps(value, indent=2, sort_keys=True))


def print_run(run):
  """Prints a human-readable summary of a run resource."""
  status = run.get("status", {})
  print(f"Run:      {run.get('name')}")
  print(f"State:    {run.get('state')}")
  print(
      f"Type:     {_payload_type(run.get('config'))} on"
      f" {_placement(run.get('config'))}"
  )
  print(f"Created:  {run.get('createTime', '-')}")
  print(f"Started:  {run.get('startTime', '-')}")
  print(f"Ended:    {run.get('endTime', '-')}  ({_duration(run) or '-'})")
  if status.get("namedParameters"):
    print(f"Params:   {json.dumps(status['namedParameters'])}")
  if status.get("args"):
    print(f"Args:     {' '.join(status['args'])}")
  if run.get("expireTime"):
    print(f"Expires:  {run['expireTime']} (ad-hoc runs are deleted then)")
  if run.get("logUri"):
    print(f"Logs:     {run['logUri']}")
  for message in status.get("stateMessages", []):
    print(
        f"Message:  {message.get('severity', '')} {message.get('type', '')}:"
        f" {message.get('message', '')}"
    )


# --- Building configs -------------------------------------------------------


def _infer_type(path):
  ext = os.path.splitext(path)[1].lower()
  return {
      ".py": "pyspark",
      ".sql": "sql",
      ".jar": "jar",
      ".ipynb": "notebook",
  }.get(ext)


def _parse_pairs(values, flag):
  pairs = {}
  for item in values or []:
    if "=" not in item:
      _fail(f"{flag} expects NAME=VALUE, got {item!r}.")
    key, value = item.split("=", 1)
    pairs[key] = value
  return pairs


def stage_file(path, staging, object_prefix, dry_run):
  """Uploads a local file to Cloud Storage and returns its gs:// URI."""
  if path.startswith("gs://"):
    return path
  if not os.path.isfile(path):
    _fail(f"File not found: {path}")
  if not staging:
    print(
        f"NEEDS_STAGING: {path} is a local file, so it must be uploaded to"
        " Cloud Storage first. Ask the user where to stage it"
        " (gs://BUCKET/PREFIX), then run the command again with --staging.",
        file=sys.stderr,
    )
    sys.exit(EXIT_NEEDS_STAGING)
  if not staging.startswith("gs://") or not staging[5:].split("/", 1)[0]:
    _fail(f"--staging must be a gs://BUCKET[/PREFIX] URI, got {staging!r}.")
  uri = f"{staging.rstrip('/')}/{object_prefix}/{os.path.basename(path)}"
  if dry_run:
    print(f"[dry run] gcloud storage cp {path} {uri}", file=sys.stderr)
    return uri
  result = subprocess.run(
      ["gcloud", "storage", "cp", path, uri, "--quiet"],
      capture_output=True,
      text=True,
      check=False,
  )
  if result.returncode != 0:
    _fail(f"Upload failed: {result.stderr.strip()[-500:]}")
  print(f"Uploaded {path} to {uri}", file=sys.stderr)
  return uri


def build_config(args, file_uri, adhoc_values=None):
  """Builds a WorkloadConfig from flags."""
  payload_type = args.type or _infer_type(args.file)
  if payload_type not in PAYLOAD_TYPES:
    _fail("Set --type to pyspark, sql, jar or notebook.")
  properties = _parse_pairs(args.property, "--property")
  extra_args = list(args.arg or [])
  # Ad-hoc runs have no parameter declarations: send the values as
  # `--NAME VALUE` arguments (PySpark, JAR) or query variables (SQL).
  if adhoc_values and payload_type in ("pyspark", "jar"):
    for key, value in adhoc_values.items():
      extra_args += [f"--{key}", value]
  config = {}
  if payload_type == "pyspark":
    config["pyspark"] = {"mainPythonFileUri": file_uri}
    if extra_args:
      config["pyspark"]["args"] = extra_args
    if properties:
      config["pyspark"]["properties"] = properties
  elif payload_type == "sql":
    config["sparkSql"] = {"queryFileUri": file_uri}
    if adhoc_values:
      config["sparkSql"]["queryVariables"] = adhoc_values
    if properties:
      config["sparkSql"]["properties"] = properties
  elif payload_type == "jar":
    jar = {"mainClass": args.main_class} if args.main_class else {}
    if args.main_class:
      jar["jarFileUris"] = [file_uri]
    else:
      jar["mainJarFileUri"] = file_uri
    if extra_args:
      jar["args"] = extra_args
    if properties:
      jar["properties"] = properties
    config["sparkJar"] = jar
  else:
    notebook = {"notebookFileUri": file_uri}
    if adhoc_values:
      notebook["params"] = adhoc_values
    if properties:
      notebook["properties"] = properties
    config["pysparkNotebook"] = notebook
  if args.execution_target:
    config["kubernetes"] = {"executionTarget": args.execution_target}
  else:
    serverless = {}
    if args.runtime_profile:
      serverless["serverlessRuntimeProfile"] = args.runtime_profile
    config["serverless"] = serverless
  return config


def _parse_param_declarations(values, descriptions):
  """Parses --param NAME or NAME=DEFAULT into parameter declarations."""
  described = _parse_pairs(descriptions, "--param-description")
  declarations = []
  for item in values or []:
    declaration = {}
    if "=" in item:
      name, default = item.split("=", 1)
      declaration = {"name": name, "defaultValue": default}
    else:
      declaration = {"name": item}
    if declaration["name"] in described:
      declaration["description"] = described[declaration["name"]]
    declarations.append(declaration)
  return declarations


# --- Commands ---------------------------------------------------------------


def cmd_check(args):
  """Checks whether the v2 API serves the target project."""
  project, region = resolve_location(args)
  try:
    call(
        "GET",
        f"{parent_of(project, region)}/workloads",
        project,
        query={"pageSize": 1},
    )
  except NotAllowlistedError:
    if args.json:
      print_json(
          {"status": "NOT_ALLOWLISTED", "project": project, "region": region}
      )
    else:
      print(
          f"NOT_ALLOWLISTED: the v2 API is not available to project {project}."
      )
    return EXIT_NOT_ALLOWLISTED
  if args.json:
    print_json({"status": "VISIBLE", "project": project, "region": region})
  else:
    print(
        f"VISIBLE: Managed Spark Workloads is available in {project}, {region}."
    )
  return 0


def cmd_staging_buckets(args):
  """Lists the buckets that Managed Spark made for staging in the region."""
  project, region = resolve_location(args)
  # A prefix query is fast even in a project with thousands of buckets.
  prefix = f"dataproc-staging-{region}-"
  response = call(
      "GET",
      f"{STORAGE_API}/b",
      project,
      query={"project": project, "prefix": prefix, "fields": "items(name)"},
  )
  names = [f"gs://{item['name']}" for item in response.get("items", [])]
  if args.json:
    print_json(names)
    return 0
  if not names:
    print(
        f"NONE: project {project} has no {prefix}* bucket. Ask the user for a"
        " bucket."
    )
  for name in names:
    print(name)
  return 0


def _list_runs(parent, project, page_size):
  response = call(
      "GET", f"{parent}/runs", project, query={"pageSize": page_size}
  )
  runs = response.get("runs", [])
  runs.sort(
      key=lambda r: r.get("startTime") or r.get("createTime") or "",
      reverse=True,
  )
  return runs


def cmd_list(args):
  """Lists non-deleted workloads in the project and region."""
  project, region = resolve_location(args)
  workloads, token = [], ""
  pages = 0
  while pages < MAX_WORKLOAD_PAGES:
    query = {"pageSize": 100}
    if token:
      query["pageToken"] = token
    response = call(
        "GET", f"{parent_of(project, region)}/workloads", project, query=query
    )
    workloads += response.get("workloads", [])
    token = response.get("nextPageToken", "")
    pages += 1
    if not token:
      break
  if token:
    print(
        f"WARNING: Showing the first {len(workloads)} workloads"
        f" ({MAX_WORKLOAD_PAGES} pages); more exist in {project}, {region}.",
        file=sys.stderr,
    )
  workloads = [
      w for w in workloads if w.get("state") not in ("DELETING", "DELETED")
  ]
  rows = []
  for workload in workloads:
    last = None
    last_error = None
    if not args.no_runs:
      try:
        runs = _list_runs(workload["name"], project, 5)
        last = runs[0] if runs else None
      except ApiError as e:
        last_error = str(e)
    row = {"workload": workload, "lastRun": last}
    if last_error:
      row["lastRunError"] = last_error
    rows.append(row)
  if args.json:
    print_json(rows)
    return 0
  if not rows:
    print(f"No workloads in {project}, {region}.")
    return 0
  for row in rows:
    w, last = row["workload"], row["lastRun"]
    if last:
      last_time = last.get("startTime") or last.get("createTime", "")
      last_text = f"{last.get('state')} {last_time}"
    elif row.get("lastRunError"):
      last_text = "error loading runs"
    else:
      last_text = "never ran"
    print(
        f"{_short(w['name']):32} {w.get('state', ''):9} "
        f"{_payload_type(w.get('config')):9} last run: {last_text}"
        f"  ({w.get('displayName', '')})"
    )
  return 0


def cmd_get(args):
  """Prints a workload resource as JSON."""
  project, region = resolve_location(args)
  workload = call("GET", workload_name(args.workload, project, region), project)
  print_json(workload)
  return 0


def cmd_create(args):
  """Creates a workload from a local or Cloud Storage code file."""
  project, region = resolve_location(args)
  _quote_segment(args.workload_id, "workload ID")
  parent = parent_of(project, region)
  file_uri = stage_file(
      args.file, args.staging, f"workloads/{args.workload_id}", args.dry_run
  )
  config = build_config(args, file_uri)
  declarations = _parse_param_declarations(args.param, args.param_description)
  if declarations:
    config["parameterDeclarations"] = declarations
  workload = {
      "displayName": args.display_name or args.workload_id,
      "config": config,
  }
  if args.description:
    workload["description"] = args.description
  query = {"workloadId": args.workload_id, "requestId": str(uuid.uuid4())}
  if args.dry_run:
    qs = urllib.parse.urlencode({"workloadId": args.workload_id})
    print(f"[dry run] POST {API_ROOT.rstrip('/')}/{parent}/workloads?{qs}")
    print_json(workload)
    return 0
  operation = call(
      "POST", f"{parent}/workloads", project, body=workload, query=query
  )
  created = wait_operation(operation, project)
  if args.json:
    print_json(created)
  else:
    print(
        "Created workload"
        f" {created.get('name', parent + '/workloads/' + args.workload_id)}"
    )
  return 0


def _wait_run(name, project, timeout_s, interval_s=15):
  """Polls a run until it reaches a terminal state or times out."""
  deadline = time.time() + timeout_s
  last_state = None
  while True:
    run = call("GET", name, project)
    state = run.get("state")
    if state != last_state:
      print(
          f"{time.strftime('%H:%M:%S')} {_short(name)}: {state}",
          file=sys.stderr,
      )
      last_state = state
    if state in TERMINAL_RUN_STATES:
      return run
    if time.time() > deadline:
      print(
          f"Still {state} after {timeout_s}s. Check again with `status`.",
          file=sys.stderr,
      )
      return run
    time.sleep(interval_s)


def _run_exit_code(run):
  """Maps a run state after waiting to the CLI exit code."""
  state = run.get("state")
  if state == "SUCCEEDED":
    return 0
  if state == "FAILED":
    return EXIT_FAILED_RUN
  if state == "CANCELLED":
    return EXIT_CANCELLED_RUN
  return EXIT_TIMEOUT


def _finish_run(run_resource, project, args):
  """Prints a started run and optionally waits until it ends."""
  name = run_resource.get("name", "")
  if not args.wait or not name:
    if args.json:
      print_json(run_resource)
    else:
      print(f"Run: {name}")
    return 0
  if not args.json:
    print(f"Run: {name}")
  run = _wait_run(name, project, args.timeout)
  if args.json:
    print_json(run)
  else:
    print_run(run)
  return _run_exit_code(run)


def cmd_run(args):
  """Starts a run of an existing workload."""
  project, region = resolve_location(args)
  name = workload_name(args.workload, project, region)
  body = {"requestId": str(uuid.uuid4())}
  values = _parse_pairs(args.set, "--set")
  if values:
    body["namedParameters"] = values
  if args.arg:
    body["args"] = args.arg
  if args.dry_run:
    print(f"[dry run] POST {API_ROOT.rstrip('/')}/{name}:run")
    print_json(body)
    return 0
  operation = call("POST", f"{name}:run", project_of(name, project), body=body)
  response = wait_operation(operation, project_of(name, project))
  return _finish_run(
      response.get("run", response), project_of(name, project), args
  )


def cmd_adhoc(args):
  """Starts a one-off ad-hoc run without creating a workload."""
  project, region = resolve_location(args)
  parent = parent_of(project, region)
  values = _parse_pairs(args.set, "--set")
  file_uri = stage_file(
      args.file, args.staging, f"adhoc/{uuid.uuid4().hex[:8]}", args.dry_run
  )
  run = {"config": build_config(args, file_uri, adhoc_values=values)}
  query = {"requestId": str(uuid.uuid4())}
  if args.dry_run:
    print(f"[dry run] POST {API_ROOT.rstrip('/')}/{parent}/runs")
    print_json(run)
    return 0
  operation = call("POST", f"{parent}/runs", project, body=run, query=query)
  created = (
      operation if "state" in operation else wait_operation(operation, project)
  )
  return _finish_run(created, project, args)


def cmd_runs(args):
  """Lists runs of a workload, or ad-hoc runs when no workload is given."""
  project, region = resolve_location(args)
  parent = (
      workload_name(args.workload, project, region)
      if args.workload
      else parent_of(project, region)
  )
  runs = _list_runs(parent, project, args.limit)
  if args.json:
    print_json(runs)
    return 0
  if not runs:
    print(
        "No runs."
        if args.workload
        else "No ad-hoc runs (they are kept 14 days)."
    )
  for run in runs:
    print(
        f"{run.get('name')}\n    {run.get('state', ''):10} "
        f"{run.get('startTime') or run.get('createTime', '')}  {_duration(run)}"
    )
  return 0


def cmd_status(args):
  """Shows the status and details of a single run."""
  project, region = resolve_location(args)
  name = run_name(args.run, project, region, args.workload)
  run = call("GET", name, project_of(name, project))
  if args.json:
    print_json(run)
  else:
    print_run(run)
  return 0


def cmd_wait(args):
  """Waits for a run to finish and prints its final state."""
  project, region = resolve_location(args)
  name = run_name(args.run, project, region, args.workload)
  run = _wait_run(name, project_of(name, project), args.timeout)
  if args.json:
    print_json(run)
  else:
    print_run(run)
  return _run_exit_code(run)


def _simple_action(args, verb, name, project, method="POST", suffix=""):
  """Executes a state-change API call (cancel, disable, enable, delete)."""
  billing_project = project_of(name, project)
  if args.dry_run:
    print(f"[dry run] {method} {API_ROOT.rstrip('/')}/{name}{suffix}")
    return 0
  if method == "DELETE":
    operation = call(
        "DELETE", name, billing_project, query={"requestId": str(uuid.uuid4())}
    )
  else:
    operation = call(
        method,
        f"{name}{suffix}",
        billing_project,
        body={"requestId": str(uuid.uuid4())},
    )
  result = operation
  if operation.get("name", "").find("/operations/") >= 0:
    result = wait_operation(operation, billing_project)
  if args.json:
    print_json(result)
  else:
    print(f"{verb} {name}")
  return 0


def cmd_cancel(args):
  """Cancels a pending or running run."""
  project, region = resolve_location(args)
  return _simple_action(
      args,
      "Cancelled",
      run_name(args.run, project, region, args.workload),
      project,
      suffix=":cancel",
  )


def cmd_disable(args):
  """Disables a workload so no new runs start."""
  project, region = resolve_location(args)
  return _simple_action(
      args,
      "Disabled",
      workload_name(args.workload, project, region),
      project,
      suffix=":disable",
  )


def cmd_enable(args):
  """Enables a disabled workload."""
  project, region = resolve_location(args)
  return _simple_action(
      args,
      "Enabled",
      workload_name(args.workload, project, region),
      project,
      suffix=":enable",
  )


def cmd_delete(args):
  """Soft-deletes a workload (restorable for 30 days)."""
  project, region = resolve_location(args)
  return _simple_action(
      args,
      "Deleted",
      workload_name(args.workload, project, region),
      project,
      method="DELETE",
  )


# --- CLI ----------------------------------------------------------------------


def _add_payload_flags(parser):
  """Adds payload and compute placement flags to create/adhoc subparsers."""
  parser.add_argument(
      "--file",
      required=True,
      help="Local file or gs:// URI: .py, .sql, .jar or .ipynb.",
  )
  parser.add_argument(
      "--type",
      choices=PAYLOAD_TYPES,
      help="Payload type. Default: from the file extension.",
  )
  parser.add_argument(
      "--staging", help="gs://BUCKET/PREFIX to upload a local file to."
  )
  parser.add_argument(
      "--main-class",
      help="Main class, for a JAR that has no main class in its manifest.",
  )
  parser.add_argument(
      "--arg",
      action="append",
      help="Base argument for PySpark or JAR. Repeat for more.",
  )
  parser.add_argument(
      "--property",
      action="append",
      help="Spark property NAME=VALUE. Repeat for more.",
  )
  placement = parser.add_mutually_exclusive_group()
  placement.add_argument(
      "--execution-target",
      help=(
          "Run on GKE. A path like"
          " projects/P/locations/R/attachments/A/virtualClusters/V."
      ),
  )
  placement.add_argument(
      "--runtime-profile",
      help=(
          "Serverless runtime profile. Default: the default Serverless runtime."
      ),
  )


def build_parser():
  """Builds the top-level CLI argument parser."""
  parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
  common = argparse.ArgumentParser(add_help=False)
  common.add_argument(
      "--project", help="Project ID. Default: DAK config, then gcloud config."
  )
  common.add_argument(
      "--region", help="Region, for example us-central1. Default: DAK config."
  )
  common.add_argument("--json", action="store_true", help="Print raw JSON.")
  common.add_argument(
      "--dry-run",
      action="store_true",
      help="Print the request and change nothing.",
  )
  sub = parser.add_subparsers(dest="command", required=True)

  sub.add_parser(
      "check",
      parents=[common],
      help="Check that the v2 API serves the project.",
  ).set_defaults(fn=cmd_check)

  sub.add_parser(
      "staging-buckets",
      parents=[common],
      help="List the Managed Spark staging buckets of the project and region.",
  ).set_defaults(fn=cmd_staging_buckets)

  p = sub.add_parser(
      "list", parents=[common], help="List workloads with their last run."
  )
  p.add_argument(
      "--no-runs", action="store_true", help="Skip the last-run lookups."
  )
  p.set_defaults(fn=cmd_list)

  p = sub.add_parser("get", parents=[common], help="Show a workload as JSON.")
  p.add_argument("workload", help="Workload ID or full resource name.")
  p.set_defaults(fn=cmd_get)

  p = sub.add_parser(
      "create", parents=[common], help="Create a workload from a file."
  )
  p.add_argument(
      "--workload-id",
      required=True,
      help="ID: lowercase letters, digits and hyphens.",
  )
  p.add_argument("--display-name")
  p.add_argument("--description")
  p.add_argument(
      "--param",
      action="append",
      help="Parameter NAME (required at each run) or NAME=DEFAULT.",
  )
  p.add_argument(
      "--param-description",
      action="append",
      help="NAME=TEXT shown when someone runs the workload.",
  )
  _add_payload_flags(p)
  p.set_defaults(fn=cmd_create)

  p = sub.add_parser(
      "run", parents=[common], help="Start a run of a workload now."
  )
  p.add_argument("workload", help="Workload ID or full resource name.")
  p.add_argument(
      "--set",
      action="append",
      help="Parameter value NAME=VALUE. Repeat for more.",
  )
  p.add_argument(
      "--arg",
      action="append",
      help="Replace the base args for this run (PySpark, JAR).",
  )
  p.add_argument("--wait", action="store_true", help="Wait until the run ends.")
  p.add_argument(
      "--timeout", type=int, default=1800, help="Seconds to wait. Default 1800."
  )
  p.set_defaults(fn=cmd_run)

  p = sub.add_parser(
      "adhoc",
      parents=[common],
      help="Run a file once, without a workload (kept 14 days).",
  )
  p.add_argument(
      "--set",
      action="append",
      help=(
          "Value NAME=VALUE, sent as --NAME VALUE, a SQL variable, or a"
          " notebook parameter."
      ),
  )
  p.add_argument("--wait", action="store_true", help="Wait until the run ends.")
  p.add_argument("--timeout", type=int, default=1800)
  _add_payload_flags(p)
  p.set_defaults(fn=cmd_adhoc)

  p = sub.add_parser(
      "runs", parents=[common], help="List runs of a workload, or ad-hoc runs."
  )
  p.add_argument(
      "workload", nargs="?", help="Workload ID. Omit for ad-hoc runs."
  )
  p.add_argument("--limit", type=int, default=10)
  p.set_defaults(fn=cmd_runs)

  for command, fn, text in (
      ("status", cmd_status, "Show a run: state, times, parameters, errors."),
      ("wait", cmd_wait, "Wait until a run ends, then show it."),
      ("cancel", cmd_cancel, "Cancel a pending or running run."),
  ):
    p = sub.add_parser(command, parents=[common], help=text)
    p.add_argument(
        "run",
        help=(
            "Full run name, or a run ID with --workload (ad-hoc if no"
            " --workload)."
        ),
    )
    p.add_argument("--workload", help="Workload ID of the run.")
    if command == "wait":
      p.add_argument("--timeout", type=int, default=1800)
    p.set_defaults(fn=fn)

  for command, fn, text in (
      ("disable", cmd_disable, "Disable a workload: it starts no new runs."),
      ("enable", cmd_enable, "Enable a disabled workload."),
      ("delete", cmd_delete, "Delete a workload."),
  ):
    p = sub.add_parser(command, parents=[common], help=text)
    p.add_argument("workload", help="Workload ID or full resource name.")
    p.set_defaults(fn=fn)
  return parser


def main(argv=None):
  """CLI entry point; returns the process exit code."""
  args = build_parser().parse_args(argv)
  try:
    return args.fn(args)
  except NotAllowlistedError as e:
    print(
        "NOT_ALLOWLISTED: Managed Spark Workloads is in Private Preview,"
        f" and project {e} is not on the allowlist. Ask your Google Cloud"
        " account team to join the preview.",
        file=sys.stderr,
    )
    return EXIT_NOT_ALLOWLISTED
  except ApiError as e:
    hint = ""
    if e.status == 400 and "serverless placement is not supported" in e.message:
      hint = (
          " Serverless placement is not available for this project yet."
          " Create the workload (or ad-hoc run) with --execution-target."
      )
    if e.status == 403:
      hint = (
          " Reading needs the basic Viewer role. Create, run, cancel, disable"
          " and delete need the basic Editor role, or a custom role with the"
          " same v2 permissions."
      )
    print(f"ERROR: {e}{hint}", file=sys.stderr)
    return 1


if __name__ == "__main__":
  sys.exit(main())
