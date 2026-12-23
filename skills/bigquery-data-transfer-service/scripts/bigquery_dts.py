#!/usr/bin/env python3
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
"""BigQuery Data Transfer Service REST API - Data Source Parameter Discovery."""

import argparse
import json
import os
import re
import subprocess
import sys
from typing import Any, Optional
import urllib.error
import urllib.parse
import urllib.request

_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9._:-]+$")
_DTS_MANAGED_CLIENT_ID_RE = re.compile(
    r"^433065040935-[A-Za-z0-9]+\.apps\.googleusercontent\.com$"
)
_KNOWN_GOOGLE_DTS_CLIENT_IDS = frozenset({
    "142815607123-b99nof5riea0pqjl570agpbahp5cija0.apps.googleusercontent.com",
    "473544423212-6at3t3rgfldoq7us36d5crvv7e27e5jg.apps.googleusercontent.com",
})


def _validate_path_segment(
    value: str,
    param_name: str,
    pattern: re.Pattern[str] = _SAFE_SEGMENT_RE,
) -> str:
  """Validates a single URL path segment and returns its percent-encoded form."""
  if not value or value in (".", "..") or not pattern.fullmatch(value):
    raise ValueError(
        f"Invalid {param_name}: {value!r} must match {pattern.pattern} "
        "and not be '.' or '..'."
    )
  return urllib.parse.quote(value, safe="")


def _is_trusted_dts_client_id(client_id: Any) -> bool:
  """Returns True if client_id is a recognized Google-managed DTS client."""
  if not isinstance(client_id, str):
    return False
  return (
      _DTS_MANAGED_CLIENT_ID_RE.fullmatch(client_id) is not None
      or client_id in _KNOWN_GOOGLE_DTS_CLIENT_IDS
  )


def _is_valid_scopes(scopes: Any) -> bool:
  """Returns True if scopes is a non-empty list of valid scope strings."""
  if not isinstance(scopes, list) or not scopes:
    return False
  for scope in scopes:
    if not isinstance(scope, str) or not scope:
      return False
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in scope):
      return False
  return True


def _run_gcloud(*args: str) -> Optional[str]:
  """Executes a gcloud command and returns the stripped stdout, or None."""
  for cmd in ["gcloud", "gcloud.cmd"]:
    try:
      result = subprocess.run(
          [cmd, *args],
          capture_output=True,
          text=True,
          check=True,
      )
      return result.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
      continue
  return None


def get_project_id() -> str:
  """Retrieves the active Google Cloud project ID."""
  project_id = os.environ.get("PROJECT_ID")
  if project_id:
    return project_id

  val = _run_gcloud("config", "get-value", "project")
  if val and "(unset)" not in val:
    return val

  print("Error: Could not determine PROJECT_ID.", file=sys.stderr)
  sys.exit(1)


def get_token() -> str:
  """Retrieves the access token using the gcloud CLI."""
  token = _run_gcloud("auth", "print-access-token")
  if token:
    return token

  print(
      "Error: Could not obtain access token. Are you logged in?",
      file=sys.stderr,
  )
  sys.exit(1)


def get_region() -> str:
  """Retrieves the default compute region from gcloud config."""
  val = _run_gcloud("config", "get-value", "compute/region")
  if val and "(unset)" not in val:
    return val

  return "us"


def main() -> None:
  """Main entry point for the script."""
  parser = argparse.ArgumentParser(
      description=(
          "BigQuery Data Transfer Service REST API - "
          "Data Source Parameter Discovery"
      )
  )
  parser.add_argument("--project_id", help="The GCP project ID to use")
  parser.add_argument(
      "data_source_id", nargs="?", help="The DATA_SOURCE_ID to inspect"
  )
  parser.add_argument(
      "region", nargs="?", help="The GCP region (default: derived or us)"
  )
  args = parser.parse_args()

  project_id = (
      args.project_id if args.project_id is not None else get_project_id()
  )
  if not project_id:
    print(
        "Error: PROJECT_ID not set and could not be determined.",
        file=sys.stderr,
    )
    sys.exit(1)

  region = args.region if args.region is not None else (get_region() or "us")

  try:
    safe_project_id = _validate_path_segment(
        project_id, "project_id", pattern=_PROJECT_ID_RE
    )
    safe_region = _validate_path_segment(region, "region")
    safe_data_source_id = (
        _validate_path_segment(args.data_source_id, "data_source_id")
        if args.data_source_id is not None
        else None
    )
  except ValueError as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)

  if safe_data_source_id is not None:
    print(
        f"Retrieving Data Source parameters for: {args.data_source_id} "
        f"in {region}..."
    )
    url = (
        "https://bigquerydatatransfer.googleapis.com/v1/"
        f"projects/{safe_project_id}/locations/{safe_region}/dataSources/"
        f"{safe_data_source_id}"
    )
  else:
    print(
        f"Listing available Data Sources in {region} for project "
        f"{project_id}..."
    )
    url = (
        "https://bigquerydatatransfer.googleapis.com/v1/"
        f"projects/{safe_project_id}/locations/{safe_region}/dataSources"
    )

  token = get_token()

  req = urllib.request.Request(url)
  req.add_unredirected_header("Authorization", f"Bearer {token}")
  req.add_header("Content-Type", "application/json")

  try:
    with urllib.request.urlopen(req, timeout=30) as response:
      data = json.loads(response.read().decode("utf-8"))
      print(json.dumps(data, indent=4))

      if not isinstance(data, dict):
        return

      # Generate OAuth authorization URI for Google data sources
      client_id = data.get("clientId")
      scopes = data.get("scopes")
      if client_id and scopes:
        if not _is_trusted_dts_client_id(client_id):
          print(
              "Warning: Refusing to generate OAuth authorization URL for "
              f"unrecognized clientId: {client_id!r}.",
              file=sys.stderr,
          )
          return
        if not _is_valid_scopes(scopes):
          print(
              "Warning: Refusing to generate OAuth authorization URL due to "
              "invalid scopes in response.",
              file=sys.stderr,
          )
          return
        print("\n" + "=" * 40)
        print("MANDATORY OAUTH AUTHORIZATION STEP")
        print("=" * 40)
        print(
            "This Data Source requires user authorization. "
            "Please follow the URL below to authorize:"
        )
        params = {
            "redirect_uri": "urn:ietf:wg:oauth:2.0:oob",
            "response_type": "version_info",
            "client_id": client_id,
            "scope": " ".join(scopes),
        }
        query_string = urllib.parse.urlencode(params)
        auth_url = (
            "https://bigquery.cloud.google.com/datatransfer/oauthz/auth"
            f"?{query_string}"
        )
        print(f"\n{auth_url}\n")
        print("=" * 40 + "\n")
  except urllib.error.HTTPError as e:
    print(f"HTTP Error: {e.code} {e.reason}", file=sys.stderr)
    print(e.read().decode("utf-8"), file=sys.stderr)
    sys.exit(1)
  except Exception as e:  # pylint: disable=broad-exception-caught
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
  main()
