"""CRISP-DM 4-5: modelling + evaluation, tracked in MLflow.

Compares an unsupervised baseline (IsolationForest) with a supervised model
(RandomForest, class_weight='balanced') on a stratified 70/30 split, keeps the
best F1, and saves it with its feature columns + template table.
"""
import json

import joblib
import mlflow
import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import average_precision_score, precision_recall_fscore_support
from sklearn.model_selection import train_test_split

from agentops_guard.config import DATA_PROCESSED, MODELS
from agentops_guard.ml import features

SEED = 42


def scores(y_true, y_pred, y_score) -> dict:
    p, r, f1, _ = precision_recall_fscore_support(y_true, y_pred, average="binary", zero_division=0)
    return {"precision": p, "recall": r, "f1": f1, "pr_auc": average_precision_score(y_true, y_score)}


def observable_mask(X_tr, y_tr, X_te, y_te):
    """An anomalous test block is 'observable' if its feature vector never
    appears among NORMAL blocks. The others share their exact signature with
    normal blocks (in this 100k-line sample their anomalous lines fall outside
    the window), so they can only be caught statistically, never reliably."""
    normal_keys = set(map(tuple, X_tr[y_tr == 0].values)) | set(map(tuple, X_te[y_te == 0].values))
    keys = list(map(tuple, X_te.values))
    return np.array([(lab == 1 and k not in normal_keys) for k, lab in zip(keys, y_te)])


def main() -> None:
    mlflow.set_experiment("agentops-guard-detector")
    logs, labels = features.load_raw()
    facts = features.explore(logs, labels)
    df = features.build_event_count_matrix(logs, labels)
    X, y = df.drop(columns="label"), df["label"]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.3, stratify=y, random_state=SEED)

    results = {}
    obs = observable_mask(X_tr, y_tr, X_te, y_te)
    print(f"anomalies with a never-normal signature in test: {obs.sum()}/{int(y_te.sum())}")

    # 1) IsolationForest: trained on NORMAL blocks only (unsupervised baseline)
    with mlflow.start_run(run_name="isolation_forest"):
        contamination = float(y_tr.mean())
        iso = IsolationForest(n_estimators=200, contamination=contamination, random_state=SEED)
        iso.fit(X_tr[y_tr == 0])
        s = -iso.decision_function(X_te)  # higher = more anomalous
        thr = np.quantile(-iso.decision_function(X_tr), 1 - contamination)
        m = scores(y_te, (s > thr).astype(int), s)
        m["recall_observable"] = float((s[obs] > thr).mean())
        mlflow.log_params({"model": "IsolationForest", "n_estimators": 200, "contamination": round(contamination, 4)})
        mlflow.log_metrics(m)
        results["IsolationForest"] = m

    # 2) RandomForest: supervised, balanced classes
    with mlflow.start_run(run_name="random_forest"):
        rf = RandomForestClassifier(n_estimators=200, class_weight="balanced", random_state=SEED, n_jobs=-1)
        rf.fit(X_tr, y_tr)
        proba = rf.predict_proba(X_te)[:, 1]
        m = scores(y_te, (proba >= 0.5).astype(int), proba)
        m["recall_observable"] = float((proba[obs] >= 0.5).mean())
        mlflow.log_params({"model": "RandomForest", "n_estimators": 200, "class_weight": "balanced"})
        mlflow.log_metrics(m)
        mlflow.sklearn.log_model(rf, name="model", skops_trusted_types=["sklearn.tree._tree.Tree"])  # model trained here
        results["RandomForest"] = m

    best = max(results, key=lambda k: results[k]["f1"])
    print("\n| Model | Precision | Recall | F1 | PR-AUC | Recall on observable anomalies |\n|---|---|---|---|---|---|")
    for name, m in results.items():
        print(f"| {name} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | {m['pr_auc']:.3f} | {m['recall_observable']:.3f} |")
    print(f"\nbest: {best}")

    # The agent needs predict_proba -> we deploy the supervised model when it wins.
    if best != "RandomForest":
        print("note: IsolationForest won on F1 but the deployed detector needs probabilities; keeping RandomForest")
    MODELS.mkdir(exist_ok=True)
    # "Routine" templates = present in >=90% of normal training blocks; their
    # absence is itself a symptom (used to build the RAG query).
    routine = [e for e in X.columns if (X_tr.loc[y_tr == 0, e] > 0).mean() >= 0.9]
    joblib.dump({"model": rf, "columns": list(X.columns), "templates": features.template_table(logs),
                 "routine": routine, "name": "RandomForest"}, MODELS / "detector.joblib")

    # Held-out blocks, used by the scenario evaluation (never seen in training)
    y_te.rename("label").to_frame().assign(observable=obs).to_csv(DATA_PROCESSED / "test_blocks.csv")
    (DATA_PROCESSED / "train_report.json").write_text(json.dumps({"facts": facts, "results": results, "best": best,
                                                                  "test_size": len(y_te),
                                                                  "observable_anomalies": int(obs.sum()),
                                                                  "test_anomalies": int(y_te.sum()),
                                                                  }, indent=2))


if __name__ == "__main__":
    main()
