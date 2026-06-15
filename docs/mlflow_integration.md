## MLFlow Integration
YOLOX now supports MLFlow integration. MLFlow is an open-source platform for managing the end-to-end machine learning lifecycle. It is designed to work with any ML library, algorithm, deployment tool, or language. MLFlow can be used to track experiments, metrics, and parameters, and to log and visualize model artifacts. \
For more information, please refer to: [MLFlow Documentation](https://www.mlflow.org/docs/latest/index.html)

## Follow these steps to start logging your experiments to MLFlow:
### Step-1: Install MLFlow via pip
```bash
pip install mlflow python-dotenv
```

### Step-2: Set up MLFlow Tracking Server
Start or connect to a MLFlow tracking server like databricks. You can start a local tracking server by running the following command:
```bash
mlflow server --host 127.0.0.1 --port 8080
```
Read more about setting up MLFlow tracking server [here](https://mlflow.org/docs/latest/tracking/server.html#mlflow-tracking-server)

### Step-3: Set up MLFlow Environment Variables
Set the following environment variables in your `.env` file:
```bash
MLFLOW_TRACKING_URI="http://127.0.0.1:5000"  # set to your mlflow server URI
MLFLOW_EXPERIMENT_NAME="/path/to/experiment"  # set to your experiment name
MLFLOW_TAGS='{"release.candidate": "DEV1", "release.version": "0.0.0"}'
# config related to logging model to mlflow as pyfunc
YOLOX_MLFLOW_LOG_MODEL_ARTIFACTS="True" # whether to log model (best or historical) or not
YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS=30 # try logging model only after every n epochs
YOLOX_MLFLOW_LOG_NTH_EPOCH_MODELS="False" # whether to log step model along with best_model or not
YOLOX_MLFLOW_RUN_NAME="" # give a custom name to your run, otherwise a random name is assigned by mlflow
YOLOX_MLFLOW_FLATTEN_PARAMS="True" # flatten any sub sub params of dict to be logged as simple key value pair

MLFLOW_ENABLE_SYSTEM_METRICS_LOGGING="True" # log system gpu usage and other metrics
MLFLOW_NESTED_RUN="False" # whether to run as a nested run of given run_id
MLFLOW_RUN_ID="" # continue training from a given run_id
```
### Step-4: Provide --logger "mlflow" to the training script
```bash
python tools/train.py -l mlflow -f exps/path/to/exp.py -d 1 -b 8 --fp16 -o -c \
    pre_trained_model/<model>.pth
# note the -l mlflow flag
# one working example is this
python tools/train.py -l mlflow -f exps/example/custom/yolox_s.py -d 1 -b 8 --fp16 -o -c \
    pre_trained_model/yolox_s.pth
```
### Step-5: (optional) Start the mlflow UI and track your experiments
If you log runs to a local mlruns directory, run the following command in the directory above it, then access http://127.0.0.1:5000 in your browser.

```bash
mlflow ui --port 5000
```

---

## Environment Variable Checklist and Validation

YOLOX provides a built-in utility to **inspect and validate** all MLflow-related environment variables before starting a training run. This is especially useful when:

- You are setting up MLflow integration for the first time and want to verify your `.env` file.
- You want a quick overview of which variables are set, unset, or misconfigured.
- You need to troubleshoot connection or logging issues.

> **Important:** Validation runs **fully offline** — it never contacts the MLflow tracking server or Databricks. Sensitive values (e.g. `DATABRICKS_TOKEN`) are **masked** in all output.

### Quick validation from Python

```python
from yolox.utils.mlflow_env import validate_env_config, print_env_report

# 1. Offline validation – returns (ok: bool, checklist: list[dict])
ok, checklist = validate_env_config()
if not ok:
    for item in checklist:
        if item["status"] == "invalid":
            print(f"[!!] {item['name']}: {item['message']}")

# 2. Human-readable report (prints to stdout)
print(print_env_report())
```

### Using the MlflowLogger class

```python
from yolox.utils import MlflowLogger

# These static methods work even if mlflow is not installed:
ok, checklist = MlflowLogger.validate_env()
print(MlflowLogger.env_report())
```

### Generate a safe `.env` template

```python
from yolox.utils.mlflow_env import generate_env_template

# Print a ready-to-use .env template with placeholders
print(generate_env_template())

# Omit the Databricks section if not needed
print(generate_env_template(include_databricks=False))
```

### Example report output

```
====================================================================
  YOLOX MLflow Environment Checklist
====================================================================

  MLflow Connection:
  ------------------
    [OK] MLFLOW_TRACKING_URI                          (optional)  = http://127.0.0.1:5000
    [OK] MLFLOW_EXPERIMENT_NAME                       (optional)  = my-experiment

  Databricks:
  -----------
    [--] DATABRICKS_HOST                              (optional)  = (unset)
    [--] DATABRICKS_TOKEN                             (optional)  = (unset)

  YOLOX MLflow Options:
  ---------------------
    [OK] YOLOX_MLFLOW_LOG_MODEL_ARTIFACTS             (optional)  = True
    [OK] YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS          (optional)  = 30
    [!!] YOLOX_MLFLOW_FLATTEN_PARAMS                  (optional)  = banana
        ^^^ Invalid boolean value "banana". Accepted: 0, 1, FALSE, NO, OFF, ON, TRUE, YES.

--------------------------------------------------------------------
  Result: 1 variable(s) FAILED validation
====================================================================
```

### Reference: all recognised environment variables

| Variable | Type | Default | Description |
|---|---|---|---|
| `MLFLOW_TRACKING_URI` | str | *(unset)* | URI of the MLflow tracking server |
| `MLFLOW_EXPERIMENT_NAME` | str | *(unset)* | Experiment name for grouping runs |
| `MLFLOW_RUN_ID` | str | *(unset)* | Resume / reattach to an existing run |
| `MLFLOW_NESTED_RUN` | bool | `False` | Enable nested runs |
| `MLFLOW_TAGS` | json | *(unset)* | JSON dict of run tags |
| `MLFLOW_ENABLE_SYSTEM_METRICS_LOGGING` | bool | `False` | Enable GPU / system metrics |
| `DATABRICKS_HOST` | str | *(unset)* | Databricks workspace URL |
| `DATABRICKS_TOKEN` | str | *(unset)* | Databricks API token (**sensitive**) |
| `YOLOX_MLFLOW_RUN_NAME` | str | *(unset)* | Custom run name |
| `YOLOX_MLFLOW_LOG_MODEL_ARTIFACTS` | bool | `False` | Upload checkpoints as artifacts |
| `YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS` | int | `30` | Checkpoint upload frequency |
| `YOLOX_MLFLOW_LOG_NTH_EPOCH_MODELS` | bool | `False` | Also upload per-epoch checkpoints |
| `YOLOX_MLFLOW_FLATTEN_PARAMS` | bool | `False` | Flatten nested param dicts |

---

## Optional Databricks Integration

### Step-1: Install Databricks sdk
```bash
pip install databricks-sdk
```

### Step-2: Set up Databricks Environment Variables
Set the following environment variables in your `.env` file:
```bash
MLFLOW_TRACKING_URI="databricks"  # set to databricks
MLFLOW_EXPERIMENT_NAME="/Users/<your-user>/<your-experiment-name>"
DATABRICKS_HOST="https://dbc-<your-workspace-id>.cloud.databricks.com"  # your workspace URL
DATABRICKS_TOKEN="<your-databricks-token>"  # personal access token – NEVER commit this!
```

> **Security note:** `DATABRICKS_TOKEN` contains a personal access token. Never commit it to version control. Use a `.env` file (listed in `.gitignore`) or a secrets manager.
