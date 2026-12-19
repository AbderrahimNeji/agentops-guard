"""Retrain the detector with operator feedback from the console.

Incidents labelled "confirmed" (anomaly) or "false_alarm" (normal) become extra
training rows. To keep the comparison fair, any block that received feedback is
removed from the held-out test set before BOTH models are scored: replayed blocks
come from that test set, and training on them would otherwise leak.
"""
import re
import shutil
import sys

import joblib
import mlflow
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split

from agentops_guard.config import MODELS
from agentops_guard.ml import features
from agentops_guard.ml.features import TemplateMatcher, window_to_features
from agentops_guard.ml.train import SEED, scores

BLOCK = re.compile(r"blk_-?\d+")


def feedback_rows(incidents, columns, templates) -> tuple[pd.DataFrame, np.ndarray, set[str]]:
    """(X, y, block ids) from labelled incidents; y = 1 for confirmed, 0 for false alarm."""
    matcher = TemplateMatcher(templates)
    rows, ys, blocks = [], [], set()
    for inc in incidents:
        X, _ = window_to_features(inc.log_lines, columns, matcher)
        rows.append(X)
        ys.append(1 if inc.operator_label == "confirmed" else 0)
        blocks |= {m.group(0) for line in inc.log_lines for m in BLOCK.finditer(line)}
    if not rows:
        return pd.DataFrame(columns=columns), np.array([], dtype=int), blocks
    return pd.concat(rows, ignore_index=True)[columns], np.array(ys), blocks


def main(promote: bool = False) -> dict:
    from agentops_guard.console.db import Incident, select, session
    with session() as s:
        labelled = s.exec(select(Incident).where(Incident.operator_label.is_not(None))).all()
    bundle = joblib.load(MODELS / "detector.joblib")
    columns, templates = bundle["columns"], bundle["templates"]
    X_fb, y_fb, fb_blocks = feedback_rows(labelled, columns, templates)
    print(f"operator feedback: {len(y_fb)} incidents ({int(y_fb.sum())} confirmed, {int((y_fb == 0).sum())} false alarms)")
    if len(y_fb) == 0:
        print("nothing to retrain on: label incidents in the console first")
        return {}

    logs, labels = features.load_raw()
    df = features.build_event_count_matrix(logs, labels)
    X, y = df.drop(columns="label")[columns], df["label"]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.3, stratify=y, random_state=SEED)
    keep = ~X_te.index.isin(fb_blocks)
    X_te, y_te = X_te[keep], y_te[keep]

    def fit(Xa, ya):
        return RandomForestClassifier(n_estimators=200, class_weight="balanced", random_state=SEED,
                                      n_jobs=-1).fit(Xa, ya)

    base = fit(X_tr, y_tr)
    tuned = fit(pd.concat([X_tr, X_fb], ignore_index=True), np.concatenate([y_tr.values, y_fb]))
    res = {}
    for name, m in [("baseline", base), ("with_feedback", tuned)]:
        res[name] = scores(y_te, m.predict(X_te), m.predict_proba(X_te)[:, 1])

    mlflow.set_experiment("agentops-guard-detector")
    with mlflow.start_run(run_name="random_forest+feedback"):
        mlflow.log_params({"model": "RandomForest", "n_feedback": len(y_fb), "n_confirmed": int(y_fb.sum()),
                           "test_blocks_excluded": int((~keep).sum())})
        mlflow.log_metrics({f"{k}_{n}": v for n, r in res.items() for k, v in r.items()})

    print(f"test set: {len(y_te)} blocks ({int((~keep).sum())} with feedback excluded)")
    print("| Model | Precision | Recall | F1 | PR-AUC |\n|---|---|---|---|---|")
    for n, r in res.items():
        print(f"| {n} | {r['precision']:.3f} | {r['recall']:.3f} | {r['f1']:.3f} | {r['pr_auc']:.3f} |")

    out = MODELS / "detector_feedback.joblib"
    joblib.dump({**bundle, "model": tuned, "name": "RandomForest+feedback"}, out)
    if promote:
        shutil.copy(MODELS / "detector.joblib", MODELS / "detector_before_feedback.joblib")
        shutil.copy(out, MODELS / "detector.joblib")
        print("promoted: models/detector.joblib replaced (backup: detector_before_feedback.joblib)")
    else:
        print(f"saved {out.name}; run with --promote to deploy it")
    return res


if __name__ == "__main__":
    main(promote="--promote" in sys.argv)
