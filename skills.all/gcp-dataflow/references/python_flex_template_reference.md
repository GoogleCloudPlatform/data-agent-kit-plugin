# Dataflow Flex Template

This document provides reference guidelines for building and launching
Dataflow Python Flex templates. It details several recommended configurations:
**Single Docker Image**, **Single Docker Image with Custom Base Image**,
**Separate Launcher and Worker Image**, and discusses when to use which.

---

## Single Docker Image

Use this configuration to build custom container images where workers run
the **exact same image** that launched the job. This configuration is
recommended by default, unless the worker requires a specialized runtime
(See: Single Docker Image with Custom Base Image), or the user needs to include
a large dependency (e.g. a large ML model) in the container image (See:
Two Docker images configuration).

### Template Image Dockerfile

```dockerfile
ARG IMAGE_PYTHON_VERSION=3.11

# --- Stage 1: Get Python Flex Template Launcher Binary ---
FROM gcr.io/dataflow-templates-base/python3-template-launcher-base:latest AS launcher

# --- Stage 2: Build Application Image ---

# Always look up and use the latest Apache Beam SDK version unless user instructed to use a specific version.
FROM apache/beam_python${IMAGE_PYTHON_VERSION}_sdk:<LATEST_VERSION>

# 1. Copy Flex Template launcher binary (Path is STRICT)
COPY --from=launcher /opt/google/dataflow/python_template_launcher /opt/google/dataflow/python_template_launcher

# 2. Set working directory
WORKDIR /template

# 3. Install Python Dependencies
COPY requirements.txt setup.py ./
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copy custom source FIRST
COPY src/ src/

# 5. Install Workspace Package
RUN pip install --no-cache-dir -e .

# 6. Specify Pipeline Entrypoint
ENV FLEX_TEMPLATE_PYTHON_PY_FILE=/template/<PATH_TO_PIPELINE_LAUNCHER_FILE>
```

> [!IMPORTANT]
> **CRITICAL RULES:**
> - Do NOT override ENTRYPOINT (Workers need /opt/apache/beam/boot).
> - Do NOT set FLEX_TEMPLATE_PYTHON_REQUIREMENTS_FILE or
>   FLEX_TEMPLATE_PYTHON_SETUP_FILE
>   (These dependencies are already installed in the image).
---

## Single Docker Image with Custom Base Image

Use this configuration when your pipeline requires a custom environment not
provided by the default Apache Beam images.

### Guidelines

* **CRITICAL**: Set `ENV RUN_PYTHON_SDK_IN_DEFAULT_ENVIRONMENT=1` and use
  `--break-system-packages` when installing packages into custom base image
  via `pip`.

### Template Image Dockerfile

```dockerfile

# --- Stage 1: Get Python Flex Template Launcher Binary. ---
FROM gcr.io/dataflow-templates-base/python3-template-launcher-base:latest AS launcher

# --- Stage 2: Get Beam SDK entrypoint. ---
# Always look up and use the latest Apache Beam SDK version unless user
# instructed to use a specific version. Any Python version supported by Beam
# (e.g. 3.12, 3.13) can be used - the entrypoint is the same for all versions.
FROM apache/beam_python3.12_sdk:<LATEST_VERSION> AS beam_sdk

# --- Stage 3: Application Image built on Custom Base ---
FROM <USE THE DESIRED CUSTOM BASE IMAGE HERE>

# 1. Copy Flex Template launcher binary (Path is STRICT)
COPY --from=launcher /opt/google/dataflow/python_template_launcher /opt/google/dataflow/python_template_launcher

# 2. Copy SDK entrypoint binary from Apache Beam image, which makes it possible
# to use the image as SDK container image (Path is STRICT).
COPY --from=beam_sdk /opt/apache/beam /opt/apache/beam

# 3. Set the entrypoint to Apache Beam SDK launcher, which allows this image
# to be used as an SDK container image.
ENTRYPOINT ["/opt/apache/beam/boot"]

# 4. Allow Beam SDK to use the default environment as creating a virtualenv
# fails on some custom images.
ENV RUN_PYTHON_SDK_IN_DEFAULT_ENVIRONMENT=1

# 5. Set working directory
WORKDIR /template

# 6. Install Python Dependencies
COPY requirements.txt setup.py ./
RUN pip install --no-cache-dir --break-system-packages -r requirements.txt

# 7. Copy custom source FIRST
COPY src/ src/

# 8. Install Workspace Package
RUN pip install --no-cache-dir --break-system-packages -e .

# 9. Specify Pipeline Entrypoint
ENV FLEX_TEMPLATE_PYTHON_PY_FILE=/template/<PATH_TO_PIPELINE_LAUNCHER_FILE>
```

> [!IMPORTANT]
> **CRITICAL RULES:**
> - Do NOT set FLEX_TEMPLATE_PYTHON_REQUIREMENTS_FILE or
>   FLEX_TEMPLATE_PYTHON_SETUP_FILE
>   (These dependencies are already installed in the image).
---

### Deployment & Flex Template Configuration for Large Models

When packaging an ML pipeline as a Dataflow Flex Template, pay attention to the
model placement and hardware accelerators. For GPU flags, worker images and
drivers, see [accelerators.md](accelerators.md).

#### The "Two-Image" Configuration (Useful for baked-in models and GPU Pipelines)

If you bake a large model (e.g., an LLM) into the container image or use a
multi-GB GPU/CUDA runtime base, use a two-image configuration to speed up
launches:

1.  **Template Launcher Image (Lightweight):** Contains the Flex Template
    launcher, matching Beam SDK, pipeline graph-construction code, and
    lightweight dependencies strictly required for pipeline submission.
2.  **SDK Worker Container Image (Heavyweight):** Contains the runtime ML
    stack (e.g., CUDA/PyTorch), matching Beam SDK, pipeline code, and/or baked
    model weights. Pass it via `--parameters sdk_container_image=<WORKER_IMAGE>`.

### Building Images with Cloud Build

Cloud Build's default `legacy` worker (Docker 20.10) fails to unpack zstd-compressed layers in recent Beam SDK and Flex launcher base images with `archive/tar: invalid tar header` (even with `DOCKER_BUILDKIT=1`). Set `options: { workerRelease: regular }` in `cloudbuild.yaml`.

## Launch Guidance

*   **Explicitly Pass Custom Worker Image**:
    *   **Example (using `gcloud`)**: Pass the custom image as a parameter
        string: `--parameters sdk_container_image="[IMAGE_URI]"`
    *   When you build Flex templates that use single image configurations,
        you **MUST supply the same template image** as sdk_container_image when
        launching the template.
    *   When you use the "Two Docker Image Configuration", you MUST supply the
        worker image as the sdk_container_image.
*   **Use sufficient worker disk space**: You MUST provision sufficient
    worker disk size. Supply it in a parameter, for example:
    `--parameters disk_size_gb=100`.

---