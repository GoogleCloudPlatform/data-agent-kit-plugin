# Vertex AI Batch Prediction Export and Consumption Guide

Reference templates for PySpark-to-Vertex AI `batchInference` pipelines and
downstream BigQuery / dbt consumption.

## Model Export Signature for Batch Prediction

When creating a custom training pipeline in PySpark followed by an Agent
Platform batch inference action (`agentPlatform.batchInference`) reading from
BigQuery:

-   Agent Platform Batch Prediction passes input instances wrapped in a key
    named `"instances"` (for example, `{"instances": [...]}`).
-   Standard TensorFlow / Keras models exported with default `model.save()` name
    their input signature after layer names (for example, `dense_input`), which
    causes batch prediction jobs to fail with input signature mismatch errors.
-   Export the model with an explicit serving signature expecting `instances` as
    the input name and returning a dictionary with `"prediction"`:

```python
class ExportModel(tf.Module):

  def __init__(self, model):
    super().__init__()
    self.model = model

  @tf.function(
      input_signature=[
          tf.TensorSpec(
              shape=[None, num_features],
              dtype=tf.float32,
              name="instances",
          )
      ]
  )
  def __call__(self, instances):
    predictions = self.model(instances)
    return {"prediction": predictions}

tf.saved_model.save(
    ExportModel(model),
    export_path,
    signatures={"serving_default": ExportModel(model).__call__},
)
```

## Consuming Batch Prediction Outputs in Downstream Actions (dbt / SQL)

-   When Vertex AI writes batch predictions to BigQuery, regression or
    single-value scalar predictions are serialized as scalar columns (for
    example, `STRING` or `FLOAT64`), **not** arrays (`REPEATED`).
-   Do **not** use array offset syntax (such as `prediction[OFFSET(0)]`) when
    querying scalar prediction results in downstream dbt models or BigQuery SQL
    actions, as this causes type mismatch errors.
-   Access the scalar column directly using `SAFE_CAST(prediction AS FLOAT64)`:

```sql
SELECT
  id,
  SAFE_CAST(prediction AS FLOAT64) AS predicted_value,
  actual_value
FROM {{ source('vertex_ai_predictions', 'batch_predictions') }}
```
