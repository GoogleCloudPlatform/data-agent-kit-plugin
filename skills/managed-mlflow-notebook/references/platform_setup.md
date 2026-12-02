# Platform Setup and Troubleshooting

## macOS vs. Remote Linux Host (SSH / Cloud Workstation)

The skill runs on both macOS and Linux, but `.venv`, the Jupyter kernelspec, and
Application Default Credentials (ADC) exist **only on the machine that created
them**. Before Step 2, check `uname -s` (`Darwin` = macOS, `Linux` = Linux) and
confirm where the user opens the notebook. If your shell runs on a remote Linux
host while the user opens VS Code locally on macOS (or vice versa), tell the
user and run setup on the machine that will execute the kernel.

Platform differences:

-   **Install `uv`**:
    -   Linux: install via `pipx install uv` or the official `uv` installation
        guide (https://docs.astral.sh/uv/getting-started/installation/,
        typically installs to `~/.local/bin`)
    -   macOS: `brew install uv` (or the official `uv` installation guide)
-   **Jupyter kernelspec directory**:
    -   Linux: `~/.local/share/jupyter/kernels/`
    -   macOS: `~/Library/Jupyter/kernels/`
-   **Opening the notebook in VS Code**:
    -   Remote Linux `.venv`: connect VS Code via **Remote-SSH** to that Linux
        host; a local macOS VS Code window cannot see remote kernels.
    -   macOS `.venv`: open in local VS Code on the Mac.
-   **ADC login**:
    -   Headless / SSH Linux session without a local browser:
        `gcloud auth application-default login --no-launch-browser`
    -   macOS (or Linux desktop with a browser):
        `gcloud auth application-default login`
-   **`python3` for generator scripts**:
    -   Linux: system Python 3.11+
    -   macOS: `/usr/bin/python3` is 3.9; both Python helper scripts support
        Python 3.9+
-   **OpenMP for `xgboost`**:
    -   Linux: bundled in the wheel
    -   macOS: requires `libomp` (`brew install libomp`); see the macOS Homebrew
        / `libomp` section below

Cross-machine rules:

-   **MUST NOT copy or sync `.venv` across machines** (for example via a synced
    cloud drive or `scp -r`): interpreter symlinks and binary wheels are
    platform-specific. `setup_venv.sh` detects a non-runnable `.venv` and
    prompts you to remove and recreate it in place.
-   **Kernels are per machine**: running `setup_venv.sh` on a remote Linux host
    registers the kernel only there; if the user switches to local macOS, rerun
    Step 2 on the Mac.
-   **ADC is per machine**: running `gcloud auth application-default login` on
    macOS does not populate credentials on a remote Linux host, and SSH host
    credentials do not provide Google Cloud ADC. A `DefaultCredentialsError` or
    401/403 from the plugin or Spark Connect usually means ADC was configured on
    the other machine.
-   **Subnetwork `default`**: runtime 4.0 requires an IPv4-only subnetwork in
    `<SPARK_REGION>`. If session creation fails because `default` is missing, is
    dual-stack/IPv6-only, or lacks Private Google Access, ask the user for an
    IPv4-only subnetwork and regenerate with `--subnetwork` (this is a GCP
    project network setting, not a macOS/Linux difference).

## macOS: missing Homebrew / `libomp` for `xgboost`

If `setup_venv.sh` fails on macOS because `xgboost` cannot load `libomp.dylib`
and `brew` was not found, **ask the user before installing Homebrew** and offer
two options:

1.  **Install Homebrew + `libomp` (recommended, system-wide)**:

    -   On Apple Silicon Macs where `/opt/homebrew` is already owned by `$USER`
        (common on managed workstations where `/opt/homebrew/etc` contains
        system-managed files that make Homebrew's `install.sh` prompt for
        `sudo`), initialize Homebrew directly with `git` (no `sudo`) and install
        `libomp`:

        ```bash
        git -C /opt/homebrew init -q && \
          git -C /opt/homebrew config remote.origin.url https://github.com/Homebrew/brew && \
          git -C /opt/homebrew config remote.origin.fetch '+refs/heads/*:refs/remotes/origin/*' && \
          git -C /opt/homebrew config core.autocrlf false && \
          git -C /opt/homebrew fetch --force origin && \
          git -C /opt/homebrew fetch --force --tags origin && \
          git -C /opt/homebrew remote set-head origin --auto && \
          git -C /opt/homebrew reset --hard origin/HEAD && \
          /opt/homebrew/bin/brew install libomp
        ```

        Remind the user they can add `eval "$(/opt/homebrew/bin/brew shellenv)"`
        to `~/.zprofile` to put `brew` on `PATH`.
    -   Otherwise, ask the user to install Homebrew (for example from
        https://brew.sh) and run `brew install libomp`.
2.  **Zero-install kernel fallback**: if the user does not want Homebrew and
    `scikit-learn` is in `.venv` (`mlflow` pulls it in, and its macOS wheel
    bundles `libomp.dylib`), add `"env": {"DYLD_LIBRARY_PATH":
    "<PROJECT_DIR>/.venv/lib/python<PYTHON_VERSION>/site-packages/sklearn/.dylibs"}`
    (for example `python3.13`) to the registered `kernel.json` (path printed by
    `setup_venv.sh`). This applies to the Jupyter kernel only, not bare
    `.venv/bin/python`, and rerunning `setup_venv.sh` overwrites `kernel.json`,
    so reapply it afterward.

Then rerun the Verify step in [SKILL.md](../SKILL.md#verify).
