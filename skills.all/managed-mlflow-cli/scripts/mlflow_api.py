#!/usr/bin/env python3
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

"""CLI wrapper for Google Cloud Managed Service for MLflow REST APIs.

Covers:
  - Tier 1 (GCP Control Plane): locations, namespaces, registries, operations.
  - Tier 2 (MLflow Data Plane): experiments, runs, metric history, artifacts,
    registered models, model versions, tags, and aliases.

Uses only the Python standard library (Python 3.9+) and acquires OAuth access
tokens in-process via gcloud so tokens are never exposed in subprocess argv.
"""

from __future__ import annotations

import argparse
from http import client as http_client
import json
import re
import socket
import subprocess
import sys
import time
from typing import Any
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

_DEFAULT_ENDPOINT = "mlflow.googleapis.com"
_DEFAULT_API_VERSION = "v1alpha"

_ENDPOINT_RE = re.compile(
    r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+googleapis\.com$"
)
_API_VERSION_RE = re.compile(r"^v[0-9][A-Za-z0-9]*$")
_PROJECT_RE = re.compile(r"^[A-Za-z0-9._:-]+$")
_LOCATION_RE = re.compile(r"^[A-Za-z0-9._-]+$")
# Namespace and registry IDs: 1-63 letters, digits, underscores, or hyphens,
# starting and ending with a letter or digit (no dots).
_RESOURCE_ID_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9])?$"
)
_OPERATION_NAME_RE = re.compile(
    r"^projects/[A-Za-z0-9._:-]+/locations/[A-Za-z0-9._-]+/operations/"
    r"[A-Za-z0-9._-]+$"
)
# Cloud Storage bucket names: lowercase letters, digits, dots, underscores, and
# hyphens, 3-222 characters, starting and ending with a letter or digit.
_GCS_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]$")
# Characters rejected in storage URI object paths because they break
# downscoped (Credential Access Boundary) artifact tokens.
_GCS_PATH_FORBIDDEN_RE = re.compile(
    "[\\s'\"\\\\#?\\x00-\\x1f\\x7f-\\x9f\\u2028\\u2029]"
)
# Upper bound on pages scanned when resolving a registered model by name.
_MAX_PAGES = 20


def _quote_filter_value(value: str) -> str:
  """Quotes a value for an MLflow search filter (escaping single quotes)."""
  if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
    sys.exit(f"ERROR: Invalid name {value!r}: contains control characters.")
  return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _field(obj: dict[str, Any], snake: str, camel: str) -> Any:
  """Reads a response field in either snake_case or proto3 JSON camelCase."""
  value = obj.get(snake)
  return obj.get(camel) if value is None else value


def _validate(
    value: str | None, pattern: re.Pattern[str], flag: str, desc: str
) -> str:
  """Validates a required CLI string, rejecting dot segments at any depth."""
  if value is None:
    sys.exit(f"ERROR: {flag} is required.")
  if (
      not value
      or any(seg in (".", "..") for seg in value.split("/"))
      or not pattern.fullmatch(value)
  ):
    sys.exit(f"ERROR: {flag} {value!r} is invalid ({desc}).")
  return value


def _validate_bucket(bucket: str, flag: str = "--bucket") -> str:
  """Validates a single Cloud Storage bucket name (no path segments)."""
  if not _GCS_BUCKET_RE.fullmatch(bucket):
    sys.exit(
        f"ERROR: {flag} {bucket!r} is not a valid Cloud Storage bucket name"
        " (3-222 lowercase letters, digits, '.', '_', or '-', starting and"
        " ending with a letter or digit, and no '/')."
    )
  return bucket


def _validate_storage_uri(storage_uri: str) -> str:
  """Validates a gs://BUCKET[/PATH] URI accepted by Managed MLflow."""
  error = (
      f"ERROR: --storage-uri {storage_uri!r} must look like gs://BUCKET[/PATH]"
      " with a lowercase bucket name, no trailing '/', no empty, '.', or '..'"
      " path segments, and no whitespace, quotes, '\\', '#', '?', or control"
      " characters."
  )
  if not storage_uri.startswith("gs://") or storage_uri.endswith("/"):
    sys.exit(error)
  bucket, _, path = storage_uri.removeprefix("gs://").partition("/")
  if not _GCS_BUCKET_RE.fullmatch(bucket):
    sys.exit(error)
  if path and (
      _GCS_PATH_FORBIDDEN_RE.search(path)
      or any(seg in ("", ".", "..") for seg in path.split("/"))
  ):
    sys.exit(error)
  return storage_uri


def _require_confirmation(args: argparse.Namespace, action: str) -> None:
  """Refuses destructive operations unless --yes is explicitly passed."""
  if not getattr(args, "yes", False):
    sys.exit(
        f"ERROR: Refusing to {action} without --yes. Confirm with the user"
        " first, then pass --yes."
    )


def get_access_token() -> str:
  """Acquires an OAuth bearer token via gcloud ADC or user credentials."""
  commands = (
      ["gcloud", "auth", "application-default", "print-access-token"],
      ["gcloud", "auth", "print-access-token"],
  )
  last_err = ""
  for cmd in commands:
    try:
      proc = subprocess.run(
          cmd,
          capture_output=True,
          text=True,
          check=False,
          timeout=30,
      )
    except FileNotFoundError:
      sys.exit(
          "ERROR: 'gcloud' CLI not found on PATH. Install Google Cloud CLI and"
          " run 'gcloud auth application-default login'."
      )
    except subprocess.TimeoutExpired:
      last_err = f"timed out running {' '.join(cmd)}"
      continue
    if proc.returncode == 0 and proc.stdout.strip():
      return proc.stdout.strip()
    last_err = (proc.stderr or proc.stdout).strip()
  sys.exit(
      "ERROR: Failed to obtain a Google Cloud access token. Run 'gcloud auth"
      f" application-default login' and retry. Details: {last_err}"
  )


def _format_http_error(
    status: int,
    body: str,
    project: str,
    context: str,
) -> str:
  """Formats an HTTP error body with actionable Managed MLflow remediation."""
  parsed: dict[str, Any] | None = None
  try:
    raw = json.loads(body)
    if isinstance(raw, dict):
      parsed = raw
  except ValueError:
    parsed = None

  err_obj = parsed.get("error", {}) if isinstance(parsed, dict) else {}
  if not isinstance(err_obj, dict):
    err_obj = {}
  message = str(err_obj.get("message") or body.strip() or f"HTTP {status}")
  details = err_obj.get("details") or []
  reasons: set[str] = set()
  consumers: set[str] = set()
  if isinstance(details, list):
    for item in details:
      if not isinstance(item, dict):
        continue
      reason = item.get("reason")
      if isinstance(reason, str):
        reasons.add(reason)
      metadata = item.get("metadata")
      if isinstance(metadata, dict):
        consumer = metadata.get("consumer")
        if isinstance(consumer, str):
          consumers.add(consumer)

  hint = ""
  if "USER_PROJECT_DENIED" in reasons or "USER_PROJECT_DENIED" in message:
    hint = (
        " Grant roles/serviceusage.serviceUsageConsumer"
        f" (serviceusage.services.use) on project {project!r} (roles/mlflow.*"
        " do not include it)."
    )
  elif "SERVICE_DISABLED" in reasons or (
      "mlflow.googleapis.com" in message and "has not been used" in message
  ):
    consumer_note = (
        f" (consumer={', '.join(sorted(consumers))})" if consumers else ""
    )
    hint = (
        f" mlflow.googleapis.com appears disabled{consumer_note}. Once the"
        " organization or project is allowlisted for Private Preview, run:"
        f" gcloud services enable mlflow.googleapis.com --project={project}"
    )
  elif status == 409 or "ALREADY_EXISTS" in message:
    hint = (
        " The resource ID already exists. Reuse the existing resource or"
        " choose a different ID."
    )
  elif "STORAGE_BUCKET_PERMISSION_DENIED" in reasons:
    hint = (
        " The caller lacks Cloud Storage object permissions on the target"
        " bucket. Grant roles/storage.objectUser on the bucket to the caller."
    )
  elif status == 403 and context in ("create-namespace", "create-registry"):
    hint = (
        " Creating namespaces or registries requires"
        " mlflow.namespaces.create / mlflow.registries.create"
        " (roles/mlflow.admin or roles/owner; project editors receive 403)."
    )

  return f"ERROR: HTTP {status} during {context}: {message}{hint}"


class _NoRedirectHandler(urllib_request.HTTPRedirectHandler):
  """Refuses all redirects so requests fail with the 3xx HTTPError instead."""

  def redirect_request(self, req, fp, code, msg, headers, newurl):
    """Returns None so urllib raises the original 3xx HTTPError.

    Args:
      req: The original request.
      fp: The response file object.
      code: The HTTP status code.
      msg: The HTTP status message.
      headers: The response headers.
      newurl: The redirect target URL.

    Returns:
      None, which tells urllib not to follow the redirect.
    """
    del req, fp, code, msg, headers, newurl
    return None


_OPENER = urllib_request.build_opener(_NoRedirectHandler)


def _urlopen(req: urllib_request.Request, timeout: int) -> Any:
  """Opens `req` without following redirects."""
  return _OPENER.open(req, timeout=timeout)


def api_request(
    method: str,
    url: str,
    *,
    project: str,
    token: str,
    context: str,
    query: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
  """Executes an authenticated HTTPS request to Managed Service for MLflow."""
  if query:
    params: list[tuple[str, str]] = []
    for k, v in query.items():
      if v is None:
        continue
      if isinstance(v, list):
        for item in v:
          params.append((k, str(item)))
      else:
        params.append((k, str(v)))
    if params:
      sep = "&" if "?" in url else "?"
      url = f"{url}{sep}{urllib_parse.urlencode(params)}"

  data = None
  headers = {
      "x-goog-user-project": project,
      "Accept": "application/json",
  }
  if body is not None:
    data = json.dumps(body).encode("utf-8")
    headers["Content-Type"] = "application/json"

  req = urllib_request.Request(url, data=data, headers=headers, method=method)
  # Unredirected so the bearer token is never copied onto a redirected request
  # (redirects are also refused outright by _NoRedirectHandler).
  req.add_unredirected_header("Authorization", f"Bearer {token}")
  try:
    with _urlopen(req, timeout) as resp:
      raw = resp.read().decode("utf-8").strip()
  except urllib_error.HTTPError as e:
    if 300 <= e.code < 400:
      location = e.headers.get("Location", "") if e.headers else ""
      sys.exit(
          f"ERROR: HTTP {e.code} during {context}: refusing to follow a"
          f" redirect to {location or 'another URL'} (credentials are not"
          " forwarded). Check --endpoint, --api-version, and --location."
      )
    err_body = e.read().decode("utf-8", errors="replace")
    sys.exit(_format_http_error(e.code, err_body, project, context))
  except urllib_error.URLError as e:
    sys.exit(f"ERROR: Network error during {context}: {e.reason}")
  except (TimeoutError, socket.timeout):
    sys.exit(f"ERROR: Timed out after {timeout}s during {context}.")
  except http_client.HTTPException as e:
    sys.exit(f"ERROR: HTTP protocol error during {context}: {e!r}")
  if not raw:
    return {}
  try:
    parsed = json.loads(raw)
  except json.JSONDecodeError:
    sys.exit(
        f"ERROR: Non-JSON response during {context} (first 200 chars):"
        f" {raw[:200]!r}"
    )
  if not isinstance(parsed, dict):
    sys.exit(f"ERROR: Unexpected JSON response during {context}: {raw[:200]!r}")
  return parsed


def poll_operation(
    base_url: str,
    operation_name: str,
    *,
    project: str,
    token: str,
    timeout_seconds: int = 120,
    poll_interval: float = 2.0,
) -> dict[str, Any]:
  """Polls a Managed MLflow long-running operation until done or timeout."""
  op = _validate(
      operation_name,
      _OPERATION_NAME_RE,
      "--operation",
      "expected projects/{project}/locations/{location}/operations/{id}",
  )
  url = f"{base_url}/{op}"
  deadline = time.monotonic() + max(timeout_seconds, 1)
  last_resp: dict[str, Any] = {}
  while True:
    last_resp = api_request(
        "GET", url, project=project, token=token, context="poll-operation"
    )
    if last_resp.get("error"):
      err = last_resp["error"]
      sys.exit(f"ERROR: Operation {op} failed: {json.dumps(err, indent=2)}")
    if last_resp.get("done"):
      return last_resp
    if time.monotonic() >= deadline:
      sys.exit(
          f"ERROR: Timed out waiting for operation {op} after"
          f" {timeout_seconds}s. Poll later with: wait-operation --operation"
          f" {op}"
      )
    time.sleep(poll_interval)


def _base_url(args: argparse.Namespace) -> str:
  """Builds the validated https://{endpoint}/{api_version} base URL."""
  endpoint = _validate(
      args.endpoint,
      _ENDPOINT_RE,
      "--endpoint",
      "expected a *.googleapis.com hostname",
  )
  api_version = _validate(
      args.api_version,
      _API_VERSION_RE,
      "--api-version",
      "expected a version like v1alpha",
  )
  return f"https://{endpoint}/{api_version}"


def _project_location(args: argparse.Namespace) -> tuple[str, str]:
  project = _validate(
      args.project, _PROJECT_RE, "--project", "expected a GCP project ID"
  )
  location = _validate(
      args.location,
      _LOCATION_RE,
      "--location",
      "expected a GCP region like us-east5",
  )
  return project, location


def _namespace_parent(base: str, args: argparse.Namespace) -> tuple[str, str]:
  project, location = _project_location(args)
  namespace = _validate(
      args.namespace,
      _RESOURCE_ID_RE,
      "--namespace",
      "1-63 letters/digits/'_'/'-', start/end alphanumeric, no dots",
  )
  return (
      project,
      f"{base}/projects/{project}/locations/{location}/namespaces/{namespace}",
  )


def _registry_parent(base: str, args: argparse.Namespace) -> tuple[str, str]:
  project, location = _project_location(args)
  registry = _validate(
      args.registry,
      _RESOURCE_ID_RE,
      "--registry",
      "1-63 letters/digits/'_'/'-', start/end alphanumeric, no dots",
  )
  return (
      project,
      f"{base}/projects/{project}/locations/{location}/registries/{registry}",
  )


def _model_id_from_resource(resource: str, prefix: str) -> str | None:
  """Returns the `{registered_model}` segment, or None if `resource` is bad.

  Model IDs may contain spaces, `?`, `#`, `+`, `&`, or Unicode (they default to
  the creation-time MLflow model name), so callers must percent-encode the
  returned ID when building a URL.

  Args:
    resource: Full RegisteredModel resource name.
    prefix: Expected `projects/.../registries/{registry}/registeredModels/`.

  Returns:
    The single non-empty ID segment, or None if `resource` doesn't match.
  """
  if not resource.startswith(prefix):
    return None
  model_id = resource[len(prefix) :]
  if (
      not model_id
      or "/" in model_id
      or model_id in (".", "..")
      or any(ord(ch) < 32 or ord(ch) == 127 for ch in model_id)
  ):
    return None
  return model_id


def _resolve_registered_model(
    base: str,
    parent_url: str,
    args: argparse.Namespace,
    project: str,
    token: str,
) -> str:
  """Returns the server-assigned `{registered_model}` ID (not URL-encoded).

  The `{registered_model}` segment is not guaranteed to equal the MLflow model
  name (it does not change on rename), so never build it from the MLflow name.
  Use --resource-name verbatim, or resolve --name via search by display_name.

  Args:
    base: Validated https://{endpoint}/{api_version} base URL.
    parent_url: Full registry URL (base + registry resource path).
    args: Parsed CLI args with `name` or `resource_name`.
    project: Project ID used for the x-goog-user-project header.
    token: OAuth bearer token.

  Returns:
    The raw `{registered_model}` ID; percent-encode it before use in a URL.
  """
  registry_path = parent_url[len(base) + 1 :]
  prefix = f"{registry_path}/registeredModels/"
  if bool(args.name) == bool(args.resource_name):
    sys.exit("ERROR: Pass exactly one of --name or --resource-name.")
  if args.resource_name:
    model_id = _model_id_from_resource(args.resource_name, prefix)
    if model_id is None:
      sys.exit(
          f"ERROR: --resource-name {args.resource_name!r} must be"
          f" {prefix}{{registered_model}} as returned by search-models."
      )
    return model_id

  query_filter: str | None = f"name={_quote_filter_value(args.name)}"
  page_token: str | None = None
  seen_tokens: set[str] = set()
  for _ in range(_MAX_PAGES):
    resp = api_request(
        "GET",
        f"{parent_url}/api/2.0/mlflow/registered-models/search",
        project=project,
        token=token,
        context="resolve-model",
        query={
            "filter": query_filter,
            "max_results": 100,
            "page_token": page_token,
        },
    )
    for model in _field(resp, "registered_models", "registeredModels") or []:
      if (
          isinstance(model, dict)
          and _field(model, "display_name", "displayName") == args.name
          and isinstance(model.get("name"), str)
      ):
        model_id = _model_id_from_resource(model["name"], prefix)
        if model_id is None:
          sys.exit(
              f"ERROR: Server returned unexpected model name {model['name']!r}"
              f" (expected {prefix}{{registered_model}})."
          )
        return model_id
    page_token = _field(resp, "next_page_token", "nextPageToken") or None
    if not page_token:
      break
    if page_token in seen_tokens:
      sys.exit(
          f"ERROR: Server repeated page token while resolving {args.name!r}."
          " Pass --resource-name exactly as returned by search-models."
      )
    seen_tokens.add(page_token)
  if page_token:
    sys.exit(
        f"ERROR: Stopped after scanning {_MAX_PAGES} pages without finding"
        f" registered model {args.name!r} in {registry_path} (more pages"
        " remain). Pass --resource-name exactly as returned by search-models."
    )
  sys.exit(
      f"ERROR: Registered model {args.name!r} not found in {registry_path}."
      " Run search-models to list available models."
  )


def _resolve_create_storage_uri(
    args: argparse.Namespace, kind: str, resource_id: str
) -> str:
  """Resolves --storage-uri or --bucket into a resource-scoped gs:// URI."""
  if args.storage_uri and args.bucket:
    sys.exit("ERROR: Pass either --storage-uri or --bucket, not both.")
  if args.storage_uri:
    return _validate_storage_uri(args.storage_uri)
  if args.bucket:
    bucket = _validate_bucket(args.bucket.removeprefix("gs://").strip("/"))
    prefix = "mlflow-artifacts" if kind == "namespace" else "mlflow-models"
    return _validate_storage_uri(f"gs://{bucket}/{prefix}/{resource_id}")
  sys.exit("ERROR: Either --storage-uri or --bucket is required.")


def _maybe_wait(
    base: str,
    resp: dict[str, Any],
    args: argparse.Namespace,
    project: str,
    token: str,
) -> dict[str, Any]:
  """Polls the returned LRO when --wait is enabled."""
  if getattr(args, "wait", False) and isinstance(resp.get("name"), str):
    if resp.get("done"):
      if resp.get("error"):
        sys.exit(
            f"ERROR: Operation {resp['name']} failed:"
            f" {json.dumps(resp['error'], indent=2)}"
        )
      return resp
    return poll_operation(
        base,
        resp["name"],
        project=project,
        token=token,
        timeout_seconds=args.timeout,
        poll_interval=args.poll_interval,
    )
  return resp


def dispatch(args: argparse.Namespace, token: str) -> dict[str, Any]:
  """Dispatches the parsed CLI subcommand and returns the JSON response."""
  base = _base_url(args)
  project = _validate(
      args.project, _PROJECT_RE, "--project", "expected a GCP project ID"
  )
  cmd = args.command

  # --- Tier 1: GCP Control Plane ---
  if cmd == "list-locations":
    return api_request(
        "GET",
        f"{base}/projects/{project}/locations",
        project=project,
        token=token,
        context=cmd,
        query={"pageSize": args.page_size, "pageToken": args.page_token},
    )

  if cmd == "list-namespaces":
    _, location = _project_location(args)
    return api_request(
        "GET",
        f"{base}/projects/{project}/locations/{location}/namespaces",
        project=project,
        token=token,
        context=cmd,
        query={"pageSize": args.page_size, "pageToken": args.page_token},
    )

  if cmd == "get-namespace":
    _, parent = _namespace_parent(base, args)
    return api_request("GET", parent, project=project, token=token, context=cmd)

  if cmd == "create-namespace":
    _, location = _project_location(args)
    ns_id = _validate(
        args.namespace,
        _RESOURCE_ID_RE,
        "--namespace",
        "1-63 letters/digits/'_'/'-', start/end alphanumeric, no dots",
    )
    body: dict[str, Any] = {
        "storageUri": _resolve_create_storage_uri(args, "namespace", ns_id)
    }
    if args.display_name is not None:
      body["displayName"] = args.display_name
    if args.description is not None:
      body["description"] = args.description
    if args.kms_key_name is not None:
      body["kmsKeyName"] = args.kms_key_name
    resp = api_request(
        "POST",
        f"{base}/projects/{project}/locations/{location}/namespaces",
        project=project,
        token=token,
        context=cmd,
        query={"namespaceId": ns_id},
        body=body,
    )
    return _maybe_wait(base, resp, args, project, token)

  if cmd == "update-namespace":
    _, parent = _namespace_parent(base, args)
    body = {}
    masks: list[str] = []
    if args.display_name is not None:
      body["displayName"] = args.display_name
      masks.append("display_name")
    if args.description is not None:
      body["description"] = args.description
      masks.append("description")
    if not masks:
      sys.exit("ERROR: Specify --display-name and/or --description to update.")
    resp = api_request(
        "PATCH",
        parent,
        project=project,
        token=token,
        context=cmd,
        query={"updateMask": ",".join(masks)},
        body=body,
    )
    return _maybe_wait(base, resp, args, project, token)

  if cmd == "delete-namespace":
    _require_confirmation(args, f"delete namespace {args.namespace!r}")
    _, parent = _namespace_parent(base, args)
    resp = api_request(
        "DELETE", parent, project=project, token=token, context=cmd
    )
    return _maybe_wait(base, resp, args, project, token)

  if cmd == "list-registries":
    _, location = _project_location(args)
    return api_request(
        "GET",
        f"{base}/projects/{project}/locations/{location}/registries",
        project=project,
        token=token,
        context=cmd,
        query={"pageSize": args.page_size, "pageToken": args.page_token},
    )

  if cmd == "get-registry":
    _, parent = _registry_parent(base, args)
    return api_request("GET", parent, project=project, token=token, context=cmd)

  if cmd == "create-registry":
    _, location = _project_location(args)
    reg_id = _validate(
        args.registry,
        _RESOURCE_ID_RE,
        "--registry",
        "1-63 letters/digits/'_'/'-', start/end alphanumeric, no dots",
    )
    body = {"storageUri": _resolve_create_storage_uri(args, "registry", reg_id)}
    if args.display_name is not None:
      body["displayName"] = args.display_name
    if args.description is not None:
      body["description"] = args.description
    if args.kms_key_name is not None:
      body["kmsKeyName"] = args.kms_key_name
    resp = api_request(
        "POST",
        f"{base}/projects/{project}/locations/{location}/registries",
        project=project,
        token=token,
        context=cmd,
        query={"registryId": reg_id},
        body=body,
    )
    return _maybe_wait(base, resp, args, project, token)

  if cmd == "update-registry":
    _, parent = _registry_parent(base, args)
    body = {}
    masks = []
    if args.display_name is not None:
      body["displayName"] = args.display_name
      masks.append("display_name")
    if args.description is not None:
      body["description"] = args.description
      masks.append("description")
    if not masks:
      sys.exit("ERROR: Specify --display-name and/or --description to update.")
    resp = api_request(
        "PATCH",
        parent,
        project=project,
        token=token,
        context=cmd,
        query={"updateMask": ",".join(masks)},
        body=body,
    )
    return _maybe_wait(base, resp, args, project, token)

  if cmd == "delete-registry":
    _require_confirmation(args, f"delete registry {args.registry!r}")
    _, parent = _registry_parent(base, args)
    resp = api_request(
        "DELETE", parent, project=project, token=token, context=cmd
    )
    return _maybe_wait(base, resp, args, project, token)

  if cmd == "list-operations":
    _, location = _project_location(args)
    return api_request(
        "GET",
        f"{base}/projects/{project}/locations/{location}/operations",
        project=project,
        token=token,
        context=cmd,
        query={
            "filter": args.filter,
            "pageSize": args.page_size,
            "pageToken": args.page_token,
        },
    )

  if cmd == "get-operation":
    op = _validate(
        args.operation,
        _OPERATION_NAME_RE,
        "--operation",
        "expected projects/{project}/locations/{location}/operations/{id}",
    )
    return api_request(
        "GET", f"{base}/{op}", project=project, token=token, context=cmd
    )

  if cmd == "wait-operation":
    return poll_operation(
        base,
        args.operation,
        project=project,
        token=token,
        timeout_seconds=args.timeout,
        poll_interval=args.poll_interval,
    )

  if cmd == "cancel-operation":
    op = _validate(
        args.operation,
        _OPERATION_NAME_RE,
        "--operation",
        "expected projects/{project}/locations/{location}/operations/{id}",
    )
    return api_request(
        "POST",
        f"{base}/{op}:cancel",
        project=project,
        token=token,
        context=cmd,
        body={},
    )

  # --- Tier 2: MLflow Data Plane (Experiments) ---
  if cmd == "search-experiments":
    _, parent = _namespace_parent(base, args)
    body = {}
    if args.filter:
      body["filter"] = args.filter
    if args.max_results is not None:
      body["max_results"] = args.max_results
    if args.order_by:
      body["order_by"] = args.order_by
    if args.view_type:
      body["view_type"] = args.view_type
    if args.page_token:
      body["page_token"] = args.page_token
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/experiments/search",
        project=project,
        token=token,
        context=cmd,
        body=body,
    )

  if cmd == "get-experiment":
    _, parent = _namespace_parent(base, args)
    if bool(args.experiment_id) == bool(args.experiment_name):
      sys.exit(
          "ERROR: Pass exactly one of --experiment-id or --experiment-name."
      )
    if args.experiment_id:
      return api_request(
          "GET",
          f"{parent}/api/2.0/mlflow/experiments/get",
          project=project,
          token=token,
          context=cmd,
          query={"experiment_id": args.experiment_id},
      )
    return api_request(
        "GET",
        f"{parent}/api/2.0/mlflow/experiments/get-by-name",
        project=project,
        token=token,
        context=cmd,
        query={"experiment_name": args.experiment_name},
    )

  if cmd == "create-experiment":
    _, parent = _namespace_parent(base, args)
    body = {"name": args.name}
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/experiments/create",
        project=project,
        token=token,
        context=cmd,
        body=body,
    )

  if cmd == "update-experiment":
    _, parent = _namespace_parent(base, args)
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/experiments/update",
        project=project,
        token=token,
        context=cmd,
        body={"experiment_id": args.experiment_id, "new_name": args.new_name},
    )

  if cmd == "set-experiment-tag":
    _, parent = _namespace_parent(base, args)
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/experiments/set-experiment-tag",
        project=project,
        token=token,
        context=cmd,
        body={
            "experiment_id": args.experiment_id,
            "key": args.key,
            "value": args.value,
        },
    )

  if cmd == "delete-experiment":
    _require_confirmation(args, f"delete experiment {args.experiment_id!r}")
    _, parent = _namespace_parent(base, args)
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/experiments/delete",
        project=project,
        token=token,
        context=cmd,
        body={"experiment_id": args.experiment_id},
    )

  if cmd == "restore-experiment":
    _, parent = _namespace_parent(base, args)
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/experiments/restore",
        project=project,
        token=token,
        context=cmd,
        body={"experiment_id": args.experiment_id},
    )

  # --- Tier 2: MLflow Data Plane (Runs & Metrics) ---
  if cmd == "search-runs":
    _, parent = _namespace_parent(base, args)
    body = {"experiment_ids": args.experiment_id}
    if args.filter:
      body["filter"] = args.filter
    if args.max_results is not None:
      body["max_results"] = args.max_results
    if args.order_by:
      body["order_by"] = args.order_by
    if args.view_type:
      body["run_view_type"] = args.view_type
    if args.page_token:
      body["page_token"] = args.page_token
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/runs/search",
        project=project,
        token=token,
        context=cmd,
        body=body,
    )

  if cmd == "get-run":
    _, parent = _namespace_parent(base, args)
    return api_request(
        "GET",
        f"{parent}/api/2.0/mlflow/runs/get",
        project=project,
        token=token,
        context=cmd,
        query={"run_id": args.run_id},
    )

  if cmd == "get-metric-history":
    _, parent = _namespace_parent(base, args)
    return api_request(
        "GET",
        f"{parent}/api/2.0/mlflow/metrics/get-history",
        project=project,
        token=token,
        context=cmd,
        query={
            "run_id": args.run_id,
            "metric_key": args.metric_key,
            "max_results": args.max_results,
            "page_token": args.page_token,
        },
    )

  if cmd == "list-run-artifacts":
    _, parent = _namespace_parent(base, args)
    return api_request(
        "GET",
        f"{parent}/api/2.0/mlflow/artifacts/list",
        project=project,
        token=token,
        context=cmd,
        query={
            "run_id": args.run_id,
            "path": args.path,
            "page_token": args.page_token,
        },
    )

  if cmd == "delete-run":
    _require_confirmation(args, f"delete run {args.run_id!r}")
    _, parent = _namespace_parent(base, args)
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/runs/delete",
        project=project,
        token=token,
        context=cmd,
        body={"run_id": args.run_id},
    )

  if cmd == "restore-run":
    _, parent = _namespace_parent(base, args)
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/runs/restore",
        project=project,
        token=token,
        context=cmd,
        body={"run_id": args.run_id},
    )

  # --- Tier 2: MLflow Data Plane (Registered Models, Versions, Aliases) ---
  if cmd == "search-models":
    _, parent = _registry_parent(base, args)
    return api_request(
        "GET",
        f"{parent}/api/2.0/mlflow/registered-models/search",
        project=project,
        token=token,
        context=cmd,
        query={
            "filter": args.filter,
            "max_results": args.max_results,
            "order_by": args.order_by,
            "page_token": args.page_token,
        },
    )

  if cmd == "get-model":
    _, parent = _registry_parent(base, args)
    model_id = _resolve_registered_model(base, parent, args, project, token)
    return api_request(
        "GET",
        f"{parent}/registeredModels/{urllib_parse.quote(model_id, safe='')}",
        project=project,
        token=token,
        context=cmd,
    )

  if cmd == "delete-model":
    _require_confirmation(
        args, f"delete registered model {args.name or args.resource_name!r}"
    )
    _, parent = _registry_parent(base, args)
    model_id = _resolve_registered_model(base, parent, args, project, token)
    return api_request(
        "DELETE",
        f"{parent}/registeredModels/{urllib_parse.quote(model_id, safe='')}",
        project=project,
        token=token,
        context=cmd,
    )

  if cmd == "search-model-versions":
    _, parent = _registry_parent(base, args)
    return api_request(
        "GET",
        f"{parent}/api/2.0/mlflow/model-versions/search",
        project=project,
        token=token,
        context=cmd,
        query={
            "filter": args.filter,
            "max_results": args.max_results,
            "order_by": args.order_by,
            "page_token": args.page_token,
        },
    )

  if cmd == "get-model-version":
    _, parent = _registry_parent(base, args)
    return api_request(
        "GET",
        f"{parent}/api/2.0/mlflow/model-versions/get",
        project=project,
        token=token,
        context=cmd,
        query={"name": args.name, "version": args.version},
    )

  if cmd == "get-model-version-by-alias":
    _, parent = _registry_parent(base, args)
    return api_request(
        "GET",
        f"{parent}/api/2.0/mlflow/registered-models/alias",
        project=project,
        token=token,
        context=cmd,
        query={"name": args.name, "alias": args.alias},
    )

  if cmd == "set-model-alias":
    _, parent = _registry_parent(base, args)
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/registered-models/alias",
        project=project,
        token=token,
        context=cmd,
        body={"name": args.name, "alias": args.alias, "version": args.version},
    )

  if cmd == "delete-model-alias":
    _require_confirmation(
        args, f"delete alias {args.alias!r} from model {args.name!r}"
    )
    _, parent = _registry_parent(base, args)
    return api_request(
        "DELETE",
        f"{parent}/api/2.0/mlflow/registered-models/alias",
        project=project,
        token=token,
        context=cmd,
        query={"name": args.name, "alias": args.alias},
    )

  if cmd == "set-model-tag":
    _, parent = _registry_parent(base, args)
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/registered-models/set-tag",
        project=project,
        token=token,
        context=cmd,
        body={"name": args.name, "key": args.key, "value": args.value},
    )

  if cmd == "set-model-version-tag":
    _, parent = _registry_parent(base, args)
    return api_request(
        "POST",
        f"{parent}/api/2.0/mlflow/model-versions/set-tag",
        project=project,
        token=token,
        context=cmd,
        body={
            "name": args.name,
            "version": args.version,
            "key": args.key,
            "value": args.value,
        },
    )

  if cmd == "delete-model-version":
    _require_confirmation(
        args, f"delete model version {args.name!r} v{args.version}"
    )
    _, parent = _registry_parent(base, args)
    return api_request(
        "DELETE",
        f"{parent}/api/2.0/mlflow/model-versions/delete",
        project=project,
        token=token,
        context=cmd,
        query={"name": args.name, "version": args.version},
    )

  sys.exit(f"ERROR: Unsupported command: {cmd}")


def _add_common_flags(p: argparse.ArgumentParser) -> None:
  p.add_argument("--project", required=True, help="Google Cloud project ID.")
  p.add_argument(
      "--endpoint",
      default=_DEFAULT_ENDPOINT,
      help=f"Managed MLflow API host (default: {_DEFAULT_ENDPOINT}).",
  )
  p.add_argument(
      "--api-version",
      default=_DEFAULT_API_VERSION,
      help=f"Managed MLflow API version (default: {_DEFAULT_API_VERSION}).",
  )


def _add_location_flag(p: argparse.ArgumentParser) -> None:
  p.add_argument("--location", required=True, help="Google Cloud region.")


def _add_namespace_flags(p: argparse.ArgumentParser) -> None:
  _add_location_flag(p)
  p.add_argument("--namespace", required=True, help="Managed MLflow namespace.")


def _add_registry_flags(p: argparse.ArgumentParser) -> None:
  _add_location_flag(p)
  p.add_argument("--registry", required=True, help="Managed MLflow registry.")


def _add_model_identity_flags(p: argparse.ArgumentParser) -> None:
  """Adds mutually exclusive --name / --resource-name model identity flags."""
  p.add_argument(
      "--name",
      default=None,
      help="MLflow registered model name (resolved via search-models).",
  )
  p.add_argument(
      "--resource-name",
      default=None,
      help="Full RegisteredModel.name exactly as returned by search-models.",
  )


def _add_wait_flags(p: argparse.ArgumentParser) -> None:
  """Adds --wait, --timeout, and --poll-interval flags to a subparser."""
  p.add_argument(
      "--wait",
      action="store_true",
      help="Poll the returned long-running operation until done.",
  )
  p.add_argument(
      "--timeout",
      type=int,
      default=120,
      help="Max seconds to wait when --wait is set (default: 120).",
  )
  p.add_argument(
      "--poll-interval",
      type=float,
      default=2.0,
      help="Seconds between poll requests (default: 2.0).",
  )


def _add_paging_flags(p: argparse.ArgumentParser) -> None:
  p.add_argument("--page-size", type=int, default=None)
  p.add_argument("--page-token", default=None)


def build_parser() -> argparse.ArgumentParser:
  """Builds the argument parser for all Tier 1 and Tier 2 subcommands."""
  parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
  sub = parser.add_subparsers(dest="command", required=True)

  def add_cmd(name: str, help_text: str) -> argparse.ArgumentParser:
    p = sub.add_parser(name, help=help_text)
    _add_common_flags(p)
    return p

  # Tier 1: Locations, Namespaces, Registries, Operations
  p = add_cmd("list-locations", "List supported Managed MLflow locations.")
  _add_paging_flags(p)

  p = add_cmd("list-namespaces", "List namespaces in a location.")
  _add_location_flag(p)
  _add_paging_flags(p)

  p = add_cmd("get-namespace", "Get a namespace.")
  _add_namespace_flags(p)

  p = add_cmd("create-namespace", "Create a namespace (LRO).")
  _add_namespace_flags(p)
  p.add_argument("--storage-uri", default=None, help="Explicit gs:// URI.")
  p.add_argument(
      "--bucket",
      default=None,
      help="Existing GCS bucket; constructs gs://BUCKET/mlflow-artifacts/NS.",
  )
  p.add_argument("--display-name", default=None)
  p.add_argument("--description", default=None)
  p.add_argument("--kms-key-name", default=None)
  _add_wait_flags(p)

  p = add_cmd("update-namespace", "Update namespace metadata (LRO).")
  _add_namespace_flags(p)
  p.add_argument("--display-name", default=None)
  p.add_argument("--description", default=None)
  _add_wait_flags(p)

  p = add_cmd("delete-namespace", "Delete a namespace (LRO, destructive).")
  _add_namespace_flags(p)
  p.add_argument("--yes", action="store_true", help="Confirm deletion.")
  _add_wait_flags(p)

  p = add_cmd("list-registries", "List model registries in a location.")
  _add_location_flag(p)
  _add_paging_flags(p)

  p = add_cmd("get-registry", "Get a model registry.")
  _add_registry_flags(p)

  p = add_cmd("create-registry", "Create a model registry (LRO).")
  _add_registry_flags(p)
  p.add_argument("--storage-uri", default=None, help="Explicit gs:// URI.")
  p.add_argument(
      "--bucket",
      default=None,
      help="Existing GCS bucket; constructs gs://BUCKET/mlflow-models/REG.",
  )
  p.add_argument("--display-name", default=None)
  p.add_argument("--description", default=None)
  p.add_argument("--kms-key-name", default=None)
  _add_wait_flags(p)

  p = add_cmd("update-registry", "Update registry metadata (LRO).")
  _add_registry_flags(p)
  p.add_argument("--display-name", default=None)
  p.add_argument("--description", default=None)
  _add_wait_flags(p)

  p = add_cmd("delete-registry", "Delete a model registry (LRO, destructive).")
  _add_registry_flags(p)
  p.add_argument("--yes", action="store_true", help="Confirm deletion.")
  _add_wait_flags(p)

  p = add_cmd("list-operations", "List long-running operations in a location.")
  _add_location_flag(p)
  p.add_argument("--filter", default=None)
  _add_paging_flags(p)

  p = add_cmd("get-operation", "Get status of a long-running operation.")
  p.add_argument("--operation", required=True, help="Full operation name.")

  p = add_cmd("wait-operation", "Poll a long-running operation until done.")
  p.add_argument("--operation", required=True, help="Full operation name.")
  p.add_argument("--timeout", type=int, default=120)
  p.add_argument("--poll-interval", type=float, default=2.0)

  p = add_cmd("cancel-operation", "Cancel a long-running operation.")
  p.add_argument("--operation", required=True, help="Full operation name.")

  # Tier 2: Experiments
  p = add_cmd("search-experiments", "Search experiments in a namespace.")
  _add_namespace_flags(p)
  p.add_argument("--filter", default=None)
  p.add_argument("--max-results", type=int, default=None)
  p.add_argument("--order-by", action="append", default=None)
  p.add_argument(
      "--view-type",
      choices=("ACTIVE_ONLY", "DELETED_ONLY", "ALL"),
      default=None,
  )
  p.add_argument("--page-token", default=None)

  p = add_cmd("get-experiment", "Get an experiment by ID or name.")
  _add_namespace_flags(p)
  p.add_argument("--experiment-id", default=None)
  p.add_argument("--experiment-name", default=None)

  p = add_cmd("create-experiment", "Create an experiment in a namespace.")
  _add_namespace_flags(p)
  p.add_argument("--name", required=True)
  # artifact_location is unsupported: experiments are stored under the
  # namespace's storage_uri.

  p = add_cmd("update-experiment", "Rename an experiment.")
  _add_namespace_flags(p)
  p.add_argument("--experiment-id", required=True)
  p.add_argument("--new-name", required=True)

  p = add_cmd("set-experiment-tag", "Set a tag on an experiment.")
  _add_namespace_flags(p)
  p.add_argument("--experiment-id", required=True)
  p.add_argument("--key", required=True)
  p.add_argument("--value", required=True)

  p = add_cmd("delete-experiment", "Delete an experiment (destructive).")
  _add_namespace_flags(p)
  p.add_argument("--experiment-id", required=True)
  p.add_argument("--yes", action="store_true", help="Confirm deletion.")

  p = add_cmd("restore-experiment", "Restore a deleted experiment.")
  _add_namespace_flags(p)
  p.add_argument("--experiment-id", required=True)

  # Tier 2: Runs & Metrics
  p = add_cmd("search-runs", "Search runs across experiment IDs.")
  _add_namespace_flags(p)
  p.add_argument(
      "--experiment-id",
      action="append",
      required=True,
      help="Experiment ID (repeatable).",
  )
  p.add_argument("--filter", default=None)
  p.add_argument("--max-results", type=int, default=None)
  p.add_argument("--order-by", action="append", default=None)
  p.add_argument(
      "--view-type",
      choices=("ACTIVE_ONLY", "DELETED_ONLY", "ALL"),
      default=None,
  )
  p.add_argument("--page-token", default=None)

  p = add_cmd("get-run", "Get a run by ID.")
  _add_namespace_flags(p)
  p.add_argument("--run-id", required=True)

  p = add_cmd("get-metric-history", "Get full metric history for a run.")
  _add_namespace_flags(p)
  p.add_argument("--run-id", required=True)
  p.add_argument("--metric-key", required=True)
  p.add_argument("--max-results", type=int, default=None)
  p.add_argument("--page-token", default=None)

  p = add_cmd("list-run-artifacts", "List artifacts logged to a run.")
  _add_namespace_flags(p)
  p.add_argument("--run-id", required=True)
  p.add_argument("--path", default=None)
  p.add_argument("--page-token", default=None)

  p = add_cmd("delete-run", "Delete a run (destructive).")
  _add_namespace_flags(p)
  p.add_argument("--run-id", required=True)
  p.add_argument("--yes", action="store_true", help="Confirm deletion.")

  p = add_cmd("restore-run", "Restore a deleted run.")
  _add_namespace_flags(p)
  p.add_argument("--run-id", required=True)

  # Tier 2: Registered Models, Versions & Aliases
  p = add_cmd("search-models", "Search registered models in a registry.")
  _add_registry_flags(p)
  p.add_argument("--filter", default=None)
  p.add_argument("--max-results", type=int, default=None)
  p.add_argument("--order-by", action="append", default=None)
  p.add_argument("--page-token", default=None)

  p = add_cmd(
      "get-model",
      "Get a registered model (resolves the server-assigned resource name).",
  )
  _add_registry_flags(p)
  _add_model_identity_flags(p)

  p = add_cmd("delete-model", "Delete a registered model (destructive).")
  _add_registry_flags(p)
  _add_model_identity_flags(p)
  p.add_argument("--yes", action="store_true", help="Confirm deletion.")

  p = add_cmd("search-model-versions", "Search model versions in a registry.")
  _add_registry_flags(p)
  p.add_argument("--filter", default=None)
  p.add_argument("--max-results", type=int, default=None)
  p.add_argument("--order-by", action="append", default=None)
  p.add_argument("--page-token", default=None)

  p = add_cmd("get-model-version", "Get a specific model version.")
  _add_registry_flags(p)
  p.add_argument("--name", required=True)
  p.add_argument("--version", required=True)

  p = add_cmd(
      "get-model-version-by-alias",
      "Resolve a registered model alias (e.g. champion) to its version.",
  )
  _add_registry_flags(p)
  p.add_argument("--name", required=True)
  p.add_argument("--alias", required=True)

  p = add_cmd("set-model-alias", "Assign an alias to a model version.")
  _add_registry_flags(p)
  p.add_argument("--name", required=True)
  p.add_argument("--alias", required=True)
  p.add_argument("--version", required=True)

  p = add_cmd("delete-model-alias", "Delete an alias from a registered model.")
  _add_registry_flags(p)
  p.add_argument("--name", required=True)
  p.add_argument("--alias", required=True)
  p.add_argument("--yes", action="store_true", help="Confirm alias deletion.")

  p = add_cmd("set-model-tag", "Set a tag on a registered model.")
  _add_registry_flags(p)
  p.add_argument("--name", required=True)
  p.add_argument("--key", required=True)
  p.add_argument("--value", required=True)

  p = add_cmd("set-model-version-tag", "Set a tag on a model version.")
  _add_registry_flags(p)
  p.add_argument("--name", required=True)
  p.add_argument("--version", required=True)
  p.add_argument("--key", required=True)
  p.add_argument("--value", required=True)

  p = add_cmd("delete-model-version", "Delete a model version (destructive).")
  _add_registry_flags(p)
  p.add_argument("--name", required=True)
  p.add_argument("--version", required=True)
  p.add_argument("--yes", action="store_true", help="Confirm deletion.")

  return parser


def main(argv: list[str] | None = None) -> None:
  """CLI entrypoint."""
  parser = build_parser()
  args = parser.parse_args(argv)
  token = get_access_token()
  result = dispatch(args, token)
  print(json.dumps(result, indent=2))


if __name__ == "__main__":
  main()
