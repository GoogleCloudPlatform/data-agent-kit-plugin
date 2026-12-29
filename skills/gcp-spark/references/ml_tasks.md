# ML on Dataproc

**Verified patterns** for ML training:

- **XGBoost**: Use `SparkXGBClassifier`
- **Native Spark ML**: `GBTClassifier`, `RandomForestClassifier`,
  `LogisticRegression`

## LightGBM on Dataproc

> [!WARNING]
> **LightGBM has dependency conflicts on Dataproc Serverless.** The SynapseML
> LightGBM wrapper conflicts with Dataproc's internal libraries.

**Alternatives:**

1. **Use XGBoost** — Similar performance, native Spark support.
2. **Use Native Spark ML** — `GBTClassifier` provides similar gradient boosting
3. **Use Vertex AI** — Train LightGBM on Vertex, export model, load in Spark
   for inference
4. **Use Dataproc Cluster** (not Serverless) — More control over dependencies

**If you must use LightGBM**, consider:

- Training on a dedicated Dataproc cluster created with LightGBM spark packages
  set in the cluster properties:
  `spark:spark.jars.packages=com.microsoft.azure:synapseml_2.12:1.1.3`
- **MUST** disable Dataproc Autoscaling on the cluster
- Using ONNX model export for inference

---

## XGBoost Parameter Restrictions

> [!WARNING]
> **`SparkXGBClassifier` does NOT allow setting custom `objective` parameter.**
> The objective is automatically inferred from the classifier type:
> - `SparkXGBClassifier` → `binary:logistic` (inferred)
> - `SparkXGBRegressor` → `reg:squarederror` (inferred)

> [!WARNING]
> **`SparkXGBClassifier`** requires `dynamicAllocation=false`

**Prohibited** (causes `ValueError`):

```python
# ❌ DO NOT do this
xgb = SparkXGBClassifier(objective="binary:logistic", ...)
```

**Correct**:

```python
# ✅ Do this - objective is automatically set
xgb = SparkXGBClassifier(
    features_col="features",
    label_col="label",
    numRound=100,
    maxDepth=6,
)
```

See [XGBoost PySpark documentation]
(https://xgboost.readthedocs.io/en/stable/python/python_api.html#module-xgboost.spark)
for allowed parameters.

--------------------------------------------------------------------------------

## PySpark ML Vector Probability Slicing Syntax

> [!IMPORTANT] **Vector to Array Conversion Required**: `SparkXGBClassifier`,
> `RandomForestClassifier`, and Spark ML models output a `Vector` column named
> `probability`. You **CANNOT** index a Vector directly (`col("probability")[1]`
> causes a runtime crash). You MUST use `vector_to_array` from
> `pyspark.ml.functions` before filtering or slicing probabilities:

```python
from pyspark.ml.functions import vector_to_array
from pyspark.sql.functions import col

# ✅ CORRECT: Convert Vector column to Array before indexing
df_with_array = df.withColumn("prob_array", vector_to_array("probability"))
fraudulent_df = df_with_array.filter(col("prob_array")[1] >= 0.70)
```

--------------------------------------------------------------------------------

## PySpark Feature Assembly & Null/Unseen Label Handling

> [!IMPORTANT] **Null & Unseen Label Protection**: Always set
> `handleInvalid="keep"` or `handleInvalid="skip"` when initializing
> `VectorAssembler` and `StringIndexer` to prevent pipeline crashes when
> processing missing values or unseen categories.

--------------------------------------------------------------------------------

## Spark ML over Spark Connect (`ManagedSparkSession`)

> [!IMPORTANT] **Fitted models can be evicted**: with Spark Connect, every
> fitted `Model` or `PipelineModel` is a handle to an object in a server-side ML
> cache of limited size. After many fits in one session (agents hit this after
> about 15 to 25 fits in grid searches), older entries are evicted and using
> them fails with `[CONNECT_ML.CACHE_INVALID] ... Cannot retrieve object <id>
> from the ML cache. It is probably because the entry has been evicted.`

-   Read what you need from a model (metrics, `coefficients`,
    `featureImportances`, predictions converted to pandas) right after fitting
    it, and keep those Python values instead of the model.
-   In a grid search, keep the best *parameters* and refit the best
    configuration once at the end.
-   Don't reuse a fitted preprocessing `PipelineModel` after fitting many other
    models: refit it, or put the preprocessing stages and the estimator in one
    `Pipeline`.
-   Keep grids small. Once the training data is a small aggregated series,
    `toPandas()` it once and model it with scikit-learn or statsmodels instead
    of fitting many Spark ML models.

```python
# BAD: keeps fitted models; reading one after later fits can fail
best = None
for reg in [0.01, 0.1, 1.0]:
    pipeline = Pipeline(stages=[assembler, LinearRegression(regParam=reg)])
    model = pipeline.fit(train)
    rmse = evaluator.evaluate(model.transform(val))
    if best is None or rmse < best[1]:
        best = (model, rmse)
# ... other model families are fitted here ...
coefs = best[0].stages[-1].coefficients  # can raise CONNECT_ML.CACHE_INVALID

# GOOD: extract values right away, keep parameters, refit the winner once
best = None
for reg in [0.01, 0.1, 1.0]:
    pipeline = Pipeline(stages=[assembler, LinearRegression(regParam=reg)])
    model = pipeline.fit(train)
    rmse = evaluator.evaluate(model.transform(val))
    if best is None or rmse < best["rmse"]:
        best = {
            "regParam": reg,
            "rmse": rmse,
            "coefficients": model.stages[-1].coefficients.toArray().tolist(),
        }
final_model = Pipeline(
    stages=[assembler, LinearRegression(regParam=best["regParam"])]
).fit(train)
```

--------------------------------------------------------------------------------

## Native Spark ML Profiling & Drift Monitoring

Set `spark.dataproc.ai.functions.enabled=true` as a static runtime property on
Dataproc Serverless (`2.3.47+`, `4.0`)—both Iceberg and native AI functions are
built into the runtime (no `SET` at runtime, no custom JARs, no
`spark.sql.extensions` override needed; setting an Iceberg-only
`spark.sql.extensions` override clobbers `AiFunctionsExtensionsProvider`; omit
`drift_type`):

```sql
SELECT * FROM ml_profile_metrics(TABLE(<CATALOG>.<NAMESPACE>.<TABLE>));

SELECT column_name, population_stability_index, ks_test.statistic AS ks_statistic, percent_null_delta
FROM ml_drift_metrics(
  TABLE(SELECT * FROM <CATALOG>.<NAMESPACE>.<BASELINE_TABLE>),
  TABLE(SELECT * FROM <CATALOG>.<NAMESPACE>.<INFERENCE_TABLE>)
)
WHERE column_name <> ':table';
```

For delta-window, Iceberg materialization, and Orchestration Pipelines
templates, use `@skill:model-drift-detection` (`references/spark_drift_sql.md`
and `references/orchestration_pipelines_drift.md`).
