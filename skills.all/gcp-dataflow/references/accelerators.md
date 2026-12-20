# Running Pipelines on Dataflow GPUs

Read this when authoring, packaging, or troubleshooting GPU pipelines.

## Launch options
- (L4 example) `--dataflow_service_options="worker_accelerator=type:nvidia-l4;count:1;install-nvidia-driver:latest"`.
- Use `;` inside `worker_accelerator`, not `,`, and always prefer `:latest` drivers.
- Use `--sdk_container_image=<GPU_WORKER_IMAGE>` and increase the default disk size: `--disk_size_gb=50`
  (`100`+ when incorporating large resources like LLMs into the image).
- Use a compatible machine type, for example: `--machine_type=g2-standard-4`.
- **Flex Templates (`gcloud dataflow flex-template run`)**: pass the accelerator via
  `--additional-pipeline-options="dataflow_service_options=worker_accelerator=..."`, **not** `--parameters`. Pass
  `--parameters sdk_container_image=<WORKER_IMAGE>,disk_size_gb=100`, a compatible `--worker-machine-type=...`,
  and `--launcher-machine-type=n1-standard-8 --launcher-vm-timeout-secs=1800` (default 720s).
- **`ZONE_RESOURCE_POOL_EXHAUSTED` (resource availability error)**: omit `--worker_zone` so Dataflow retries zones in
  `--region`. Early single-zone stockout logs are normal. Do not launch the job in a different region without the user's
  permission or instruction to do so.

## Worker & launcher container images
- Prefer an off-the-shelf slim CUDA/ML runtime base image from a reputable registry
  (e.g., `pytorch/pytorch:*-runtime` or `nvidia/cuda:*-runtime`; avoid `devel` images)
  whose Python minor version is supported by the Beam SDK.
- If building on a non-CUDA base image (e.g., `apache/beam_python3.X_sdk`), set
  `ENV LD_LIBRARY_PATH=/usr/local/nvidia/lib64:/usr/local/nvidia/lib:${LD_LIBRARY_PATH}`
  so workers can load the host-mounted NVIDIA drivers (otherwise `torch.cuda.is_available()` silently returns `False`).
- Use the latest stable Beam release. Match the exact Beam and Python minor version
  across launcher, `requirements.txt`, and worker image.
- **Never** install NVIDIA drivers in the container image (Dataflow mounts host drivers at `/usr/local/nvidia`).
- `COPY --from=apache/beam_python3.X_sdk:<beam-version> /opt/apache/beam /opt/apache/beam`, keep
  `ENTRYPOINT ["/opt/apache/beam/boot"]`, and set `ENV RUN_PYTHON_SDK_IN_DEFAULT_ENVIRONMENT=1`
  (`pip install --break-system-packages` if needed).
- Install `apache-beam[gcp]==<beam-version>` plus explicitly pinned ML packages.
- Bake model weights into the **worker** image at build time, **never** into the Flex Template launcher image (keep launcher slim).

## Verify GPU use
Verify that the GPU is available and used at runtime. You must prevent a situation where a pipeline is scheduled to run on GPU workers, but computations fall back to CPUs due to a misconfigured software stack.

## Using Beam RunInference on GPUs
- Dataflow runs **one Python SDK process per vCPU**.
  Set `large_model=True` on the `ModelHandler`—regardless of model size—so all processes on the VM
  share one GPU model copy via `MultiProcessShared`; otherwise each process loads its own copy onto
  the GPU (`CUDA out of memory`, wasted VRAM). Use `model_copies=N` (with `;use_nvidia_mps`) for `N` copies.

## Building images
- Prefer Cloud Build instead of local Docker to build container images; inspect remote image tags/manifests instead of pulling layers locally.
