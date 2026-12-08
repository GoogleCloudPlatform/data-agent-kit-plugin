# Beam ML Framework

This document provides reference guidelines for building and launching
Dataflow pipelines that machine learning capabilities of Apache Beam,
such as the RunInference APIs.
---

## Machine Learning Inference with RunInference

Use this section when authoring Dataflow inference pipelines.

When building pipelines that run ML inferences, you **MUST** use the
Beam RunInference API.

The Apache Beam `RunInference` pairs the RunInference PTransform with a
framework-specific ModelHandler for local inference with frameworks like
PyTorch, TensorFlow, HuggingFace, vLLM, Scikit-learn, XGBoost, ONNX, TensorRT
or RemoteModelHandler for external APIs like Vertex AI, Gemini, OpenAI,
Anthropic, or a custom Model Handler.

Using the Beam Python SDK is strongly recommended though
it is possible to use RunInference transform through Beam cross-language
framework.

### Core RunInference Features

The `RunInference` transform provides built-in production features for ML
pipelines. When authoring a pipeline, always review if these features apply
before writing custom logic in DoFns:

*   **Memory Management for Large Models:** Shares a single model instance
    across worker processes (`large_model=True`) to prevent OOM errors.
    You **MUST** use this setting when running inferences on large models and
    on GPUs (Dataflow starts one SDK process per vCPU).
*   **Model Updates:** Hot-swaps models in streaming pipelines via side
    inputs. For cases that require updating models dynamically in a streaming
    pipeline without downtime, RunInference allows using
    Event-Driven Updates via Side Inputs supplied via the
    `model_metadata_pcoll`. Model updates can be triggered by messages on a
    Pub/Sub topic or when new model artifacts are written to GCS.
    Dataflow workers retain old side input values for extended periods in the
    global window. To make side input updates faster and avoid unpredictable
    delays, you **MUST** pass the following pipeline option:
    `--experiments=disable_global_windowed_args_caching`.
*   **Fault Tolerance (dead-letter queue):** Use
    `RunInference(...).with_exception_handling(...)` to capture failed
    inferences in a separate PCollection.
*   **Multi-model Support:** When different keys require different models,
    use `KeyedModelHandler` with `KeyModelMapping`.
*   **Model Reuse:** Use the `model_identifier` on `RunInference` when a
    pipeline has multiple `RunInference` transforms. This way you can
    share the same in-memory instance of the model rather than loading it twice.
*   **Preprocessing and Postprocessing:** Run preprocessing and postprocessing
    functions within the `ModelHandler`.

### References

When looking for information about Beam ML, refer to the following resources:
-   Pydoc: https://beam.apache.org/releases/pydoc/current/apache_beam.ml.html
-   Pydoc: https://beam.apache.org/releases/pydoc/current/apache_beam.ml.inference.base.html
-   Source code: https://github.com/apache/beam/tree/master/sdks/python/apache_beam/ml, particularly [`base.py`](https://github.com/apache/beam/tree/master/sdks/python/apache_beam/ml/inference/base.py).
-   Example Notebooks: https://github.com/apache/beam/tree/master/examples/notebooks/beam-ml
-   Example Python pipelines: https://github.com/apache/beam/tree/master/sdks/python/apache_beam/examples/inference

When researching how to use a particular Beam ML features, you must always refer
to the documentation available in Pydoc or Source code for the latest
version of Beam.

You must ensure that the features you are using are available in the version of
the Beam Python SDK you are using.


## Use Hardware Accelerators

Running model inference on CPU is often too slow. Dataflow supports GPU and TPU
accelerators (if the user has not specified whether to use accelerators, ask
whether they want to use GPUs).
When running inference on GPUs (authoring, packaging, or troubleshooting GPU
pipelines), **you MUST read [references/accelerators.md](accelerators.md)**.

## Local Inference Guidelines

If the user prefers local inference for large models (e.g., LLMs),
follow these guidelines:

-   **Set `large_model=True`**: You MUST enable this setting when configuring
    the relevant `ModelHandler`, including custom model ModelHandler.
-   **Model Storage Strategy**: Proactively discuss how the model is provided to
    workers. The options are:
    -   Baking the model into the worker container image. This is the
        recommended configuration for running inference pipelines on a
        predefined model (see the two-image configuration in
        [python_flex_template_reference.md](python_flex_template_reference.md)).
        Download large resources like model weights in Dockerfile layers before `COPY src/` so
        code edits do not invalidate the model layer.
    -   Downloading from a remote repository at runtime.
    -   Storing in GCS and downloading at worker startup.
-   **Worker Disk Size**: You MUST explicitly configure appropriate
    Dataflow Worker disk size to avoid `No Space Left on Device` errors.

## Tuning and Optimization

Do not engage in premature optimization when first authoring the pipeline:
prioritize getting it to work. Only use this section if the user asked to
optimize a pipeline that uses RunInference, or if there is evidence that
inference is inefficient (e.g. the workers are underutilized or OOMing). When
optimizing, first find the bottleneck.

Refer to the latest RunInference documentation or code to understand the details
of each feature:

*   `max_models_per_worker_hint` caps how many keyed models are held in memory
    per worker process.
*   `max_batch_size` and `max_batch_duration_secs` control how many elements
    are batched together for inference.
*   `model_copies=N` Loads exactly `N` cross-process shared copies of the model
    per machine and routes batches round-robin.
*   `use_model_manager=True` Monitors GPU usage via `nvidia-smi`, to profile
    models in isolation, estimates VRAM footprints, and dynamically
    spawns/evicts model copies in LRU cache.
