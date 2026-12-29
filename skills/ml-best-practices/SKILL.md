---
name: ml-best-practices
description: |
  Guides ML and data analysis with single-model defaults and job cleanup (clustering, classification, regression, time series forecasting, statistical testing, model comparison, model drift). Defers BigQuery ML SQL to active BigQuery skills/tools. Excludes plain SQL, non-ML DDL, Vertex AI MLOps, and job troubleshooting.
license: Apache-2.0
metadata:
  version: v3
  publisher: google
---

# ML Best Practices

I want to read a story about the data, not just run code. After each code cell
(or logical group of code cells) executes and succeeds, follow it with a
markdown cell analyzing the actual measured outputs, and end the notebook with a
summary markdown cell comprehensively answering the prompt based on verified
results. Never pre-write result-analysis or conclusion markdown cells before
execution, and never leave narrative claims for cells that failed or did not
run.

## Essential ML Practices

> [!IMPORTANT] ALWAYS follow these ML practices.

-   **Single Sensible Model by Default**: Unless the user's prompt asks to
    compare, benchmark, or explore multiple models, you MUST train **one**
    sensible model suited to the task and dataset (not necessarily the simplest
    baseline).
-   **User Approval for Hyperparameter Tuning & Extra Trainings**: Unless
    already requested in the user's prompt, you MUST ask before running
    hyperparameter tuning (e.g., grid/random search, `NUM_TRIALS`, multi-config
    loops, or iterative retraining sweeps) or training additional models
    (including extra runs for overfitting/underfitting remediation or $k$-fold
    cross-validation). This restriction does not apply to sweeping `k` to select
    the optimal cluster count in `## Clustering`. When tuning or extra models
    may help, present the single model's results, outline the proposed runs
    (including approximate extra training count and compute/cost impact), and
    ask before proceeding.
-   **Stay in BigQuery ML SQL**: When the user requires a SQL or BigQuery ML
    solution (unless BigFrames is requested), defer to `bigquery-ai-ml` (when
    available), another active BigQuery skill or tool, or BigQuery ML SQL docs
    for BigQuery ML SQL syntax, function calls, and defaults (including feature
    scaling and splitting), and to any active BigQuery tool and host policy for
    `dryRun` parameters and write confirmations. Use native BigQuery ML SQL for
    all modeling (including PCA, clustering, and forecasting), following the
    split rules in `## Shared Steps`. When the user requires a BigQuery ML SQL
    solution, you **MUST NOT** use non-SQL ML libraries (e.g., `bigframes.ml`,
    `scikit-learn`, PySpark ML) for models unless requested.
-   **Strict Featurization Ordering**: For supervised learning, you **MUST**
    split into training and test sets **BEFORE** fitting preprocessors or
    imputers. When a tool or engine handles splitting and in-model preprocessing
    internally, let it handle both; still split before any manual SQL or
    client-side preprocessing/imputation. *(For engine splitting rules, see
    `## Shared Steps`.)*
-   **No Orphaned Training Jobs**: Killing a local cell, timer, or command—or
    closing a BigFrames session—does **not** stop server-side BigQuery ML,
    BigFrames, or remote Spark jobs. Record each job identifier returned when
    you submit a job. On timeout, you **MUST NOT** re-run the cell or query—poll
    the active runtime's status tool instead. If a job is no longer progressing
    or cannot finish in this session, cancel it via the active runtime's cancel
    mechanism and wait for cancellation to finish before retrying or exiting (if
    cancellation is gated or declined, stop and report the job identifier
    without bypassing it). Before completing or terminating the task—not when
    pausing for a status update or user question—cancel any still-active job
    started by this task; do **not** enumerate, inspect, or cancel jobs this
    task did not start.
-   **Handling Missing or NULL Values**: **ALWAYS** analyze missing and NULL
    value frequency, then decide whether to keep, drop, or impute them with a
    contextually appropriate value, and explain your reasoning.

## Shared Steps

Adapt the best-matching plan below. All plans begin with schema understanding
and data-quality inspection; the splitting, encoding, standardization, and
model-training steps apply to modeling workflows (skip them for pure EDA /
Anomaly Detection), while SQL engines like BigQuery ML use native modeling
functions instead of Python preprocessing (see the split rules below):

-   Understand the schema and field descriptions (semantics).
-   Identify rows that don't make sense, and drop them if reasonable.
-   *(Supervised tasks)* Identify rows without a target value, and drop them if
    reasonable.
-   Analyze missing data (prefer keeping over dropping when possible; add
    missingness indicator features when meaningful; fit any statistical
    imputation on training data only after splitting for supervised tasks).
-   *(Supervised tasks)* Identify potential sources of group leakage
    (aggregating or grouping splits where appropriate). For client-side or
    manual pipelines, split into training, validation (optional), and test sets
    **before** fitting preprocessors (chronological for time series
    forecasting). For tools with built-in splitting (such as BigQuery ML),
    follow the active skill or docs—only overriding the default split when
    needed to prevent group leakage or to ensure a non-empty holdout set (e.g.,
    on very small datasets). Skip train/test splitting for unsupervised tasks
    (e.g., clustering, PCA). For time series forecasting, use a chronological
    History/Actuals split for evaluation. When using zero-shot row-level
    prediction on the same table for both training/context and evaluation, split
    it explicitly into non-overlapping subsets (deterministically, and by group
    key when group leakage applies).
-   *(Manual/client-side preprocessing)* Before encoding, check for pre-encoded
    features and prefer existing numerical representations for ML feature
    encodings. Encode ordinal features with an ordinal encoder, nominal features
    with one-hot encoding (restricting high-cardinality features to a tractable
    size), and standardize numerical features *(fit on training data only for
    supervised tasks; omit explicit `OneHotEncoder` / `StandardScaler` only if
    an internal auto-preprocessing estimator handles them and explicit
    transforms are not needed)*.
-   *(Supervised tasks)* Train one sensible model (see Essential ML Practices
    before adding models, tuning, or retraining), evaluate on the validation set
    (when used) and test set (for zero-shot models, use aggregate evaluation
    directly on the holdout where provided, or evaluate row-level predictions
    against held-out labels by keeping the label column or a join key in the
    prediction subset), and diagnose any overfitting or underfitting before
    proposing follow-up runs.

## Clustering

Identify distinct groups based on their features.

-   Visualize raw features referenced in the prompt (e.g., histograms,
    scatterplots) before preprocessing, then follow the Shared Steps
    (transforming dates into timestamps before encoding and standardization).
-   Sweep a range of cluster counts (`k`) and choose the optimal `k` (using a
    cluster-separation metric supported by the active tool—e.g., silhouette
    score for client-side clustering, or Davies-Bouldin index, where lower is
    better, when silhouette score is unavailable).
-   Project the data to two dimensions (e.g., PCA).
-   Scatterplot samples in 2D with cluster labels as hue, and again with a
    discrete feature as hue.
-   Describe clusters by feature distributions or typical feature values.

## Time Series Forecasting

Develop a predictive model to estimate future values from historical trends.

-   Follow the Shared Steps (using a chronological split).
-   Before modeling, visualize the target feature over time at a reasonable
    granularity, check for seasonal trends, and test for stationarity; for
    trainable models, briefly discuss modeling options and choose one sensible
    model (use those findings for manual starting settings in libraries like
    `statsmodels`; otherwise rely on automatic defaults unless tuning is
    requested or justified).
-   Evaluate and visualize predictions on the holdout set (deferring
    engine-specific function names and parameters to the active skill or docs):
    -   **Trainable models supporting arbitrary splits (e.g., `statsmodels`)**:
        Predict and visualize actual vs. predicted values over time on the
        training and validation sets (or test set if no validation split),
        evaluate holdout performance with error metrics (e.g., MAE, RMSE, MAPE),
        and visualize the target series alongside test predictions.
    -   **Trainable horizon-only forecasting models (e.g., BigQuery ML
        `ARIMA_PLUS`)**: Train on History, forecast the holdout horizon and
        visualize against Actuals, evaluate holdout forecast accuracy with the
        engine's evaluation function, and optionally inspect in-sample model
        diagnostics separately.
    -   **Zero-shot forecasting models**: Forecast from the History split to
        visualize the historical series alongside predictions on the actuals
        holdout, and compute aggregate holdout error metrics.

## Exploratory Data Analysis / Anomaly Detection

Identify and describe outliers, unusual patterns, or significant trends with
supporting visualizations.

-   Follow only the schema understanding, invalid-row, and missing-data steps
    from `## Shared Steps` (skip splitting, encoding, standardization, and model
    training).
-   Visualize the target distribution to show outliers, then identify and
    describe them.
-   Visualize relationships between the target and other features.
-   Identify, describe, and visualize unusual patterns or significant trends.

## Classification

Predict a categorical target feature.

-   Follow the Shared Steps.
-   Create confusion matrices.

## Regression

Predict a continuous target feature.

-   Follow the Shared Steps, visualizing the target feature before training the
    model.
-   Visualize actual vs. predicted values on the training and validation sets
    (or test set if no validation split).

## Comparing ML Models

Use this plan only when the user's prompt asks to compare, benchmark, or explore
multiple models.

-   Follow the data-understanding, cleaning, leakage, and preprocessing steps in
    `## Shared Steps` before comparing multiple models.
-   Align metrics beyond accuracy (e.g., F1-Score, PR-AUC, MAE, RMSE) with
    business goals (e.g., cost of false positives vs. false negatives).
-   Establish a naive baseline (majority class/mean) and a simple ML baseline
    (e.g., Logistic/Linear Regression).
-   Use identical, fixed data splits for all models (chronological for temporal
    data); use $k$-fold cross-validation only when requested or after user
    approval.
-   Use bootstrapping for 95% confidence intervals where helpful for statistical
    significance.
-   Perform slice-based error analysis across key subpopulations to identify
    bias or failure modes.
-   Compare confusion matrices, residual plots, and calibration curves, plus
    operational trade-offs (latency, training time, compute cost, model size)
    and interpretability (e.g., SHAP, LIME) where relevant.
-   Recommend the optimal model, justifying both performance and production
    viability.

If no plan matches, follow the Shared Steps and end with a summary markdown
cell.

## Model Drift Detection

For production model drift monitoring—Managed Service for Apache Spark
(`ml_profile_metrics` / `ml_drift_metrics`), BigQuery (`ML.VALIDATE_DATA_DRIFT`
table-to-table and `ML.VALIDATE_DATA_SKEW` model-to-table), and Orchestration
Pipelines drift gates/retraining—use `@skill:model-drift-detection`.
