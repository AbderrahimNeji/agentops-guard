"""CRISP-DM 4-5: modelling + evaluation, tracked in MLflow.

Compare at least 2 models and keep the best on F1 (validation):
  - IsolationForest (unsupervised baseline)
  - RandomForestClassifier (supervised, class_weight='balanced')
Log params, metrics (precision, recall, F1, PR-AUC) and the model to MLflow.
"""
import mlflow
from sklearn.ensemble import IsolationForest, RandomForestClassifier  # noqa: F401
from sklearn.model_selection import train_test_split  # noqa: F401
from sklearn.metrics import precision_recall_fscore_support, average_precision_score  # noqa: F401

from agentops_guard.config import MODELS  # noqa: F401
from agentops_guard.ml import features  # noqa: F401


def main() -> None:
    mlflow.set_experiment("agentops-guard-detector")
    # TODO 1: logs, labels = features.load_raw(); features.explore(...)
    # TODO 2: df = features.build_event_count_matrix(...)
    # TODO 3: stratified train/test split (e.g. 70/30, random_state=42)
    # TODO 4: for each model: with mlflow.start_run(run_name=...): fit, predict,
    #         log precision/recall/F1/PR-AUC
    # TODO 5: save best model + its column list with joblib to MODELS / "detector.joblib"
    # TODO 6: write the comparison table in the README (CRISP-DM "Evaluation")
    raise NotImplementedError


if __name__ == "__main__":
    main()
