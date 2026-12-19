"""Full-scale experiment on LogHub HDFS_v1 (all 575,061 labelled blocks).

The deployed detector is trained on a 100k-line sample (7,940 blocks) so the
whole project runs in minutes. This script measures what the full dataset
changes, with the same stratified 70/30 split (seed 42):

A. Event-count models (RandomForest, LogisticRegression, IsolationForest)
   trained on the full training split.
B. Transfer: the deployed sample-trained detector scored on the full test split
   (only after checking that both datasets give the same template text to each EventId).
C. A DeepLog-style LSTM: learns the next event of NORMAL sequences only; a block
   is anomalous when an event falls outside the model's top-g predictions.
   g is chosen on a validation split carved from training, never on test.

Input: data/full/HDFS_v1.zip (Zenodo record 8196385). Output:
eval/full_scale_results.md, data/processed/full_scale_report.json, MLflow runs.
Usage: python -m agentops_guard.ml.full_scale [--max-train-sessions N]
"""
import json
import re
import sys
import time
import zipfile
from collections import Counter

import joblib
import mlflow
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split

from agentops_guard.config import DATA_PROCESSED, MODELS, ROOT
from agentops_guard.ml.train import SEED, scores

FULL = ROOT / "data/full"
PRE = FULL / "preprocessed"


# ---------------------------------------------------------------- data
def ensure_extracted() -> None:
    if (PRE / "Event_traces.csv").exists():
        return
    with zipfile.ZipFile(FULL / "HDFS_v1.zip") as z:
        members = [m for m in z.namelist() if "preprocessed/" in m and not m.endswith("/")]
        for m in members:  # the 1.5 GB raw log is not needed
            target = PRE / m.split("preprocessed/")[-1]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(m))


def fits(full_template: str, sample_template: str) -> bool:
    """LogHub writes templates as keyword fragments ("[*]Receiving block[*]src:[*]"), the sample as Drain
    templates ("Receiving block <*> src: /<*>"): they agree when every fragment appears, in order."""
    s, pos = sample_template.lower(), 0
    for frag in (f.strip().lower() for f in full_template.split("[*]") if f.strip()):
        i = s.find(frag, pos)
        if i < 0:
            return False
        pos = i + len(frag)
    return True


def template_compatibility(sample_templates: dict[str, str]) -> dict:
    """An EventId is compatible when the sample template fits the full template with the same id and no other."""
    full = pd.read_csv(PRE / "HDFS.log_templates.csv")
    full_map = dict(zip(full["EventId"], full["EventTemplate"]))
    same, differ = [], []
    for eid, tmpl in sorted(sample_templates.items()):
        matches = [k for k, v in full_map.items() if fits(v, tmpl)]
        (same if matches == [eid] else differ).append(eid)
    return {"same": same, "different": differ, "full_templates": len(full_map)}


def parse_trace(s: str) -> list[str]:
    return re.findall(r"E\d+", s)


# ---------------------------------------------------------------- DeepLog-style LSTM
H = 10  # history window


def windows(seqs: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    X, y = [], []
    for s in seqs:
        padded = [0] * H + s
        for i in range(H, len(padded)):
            X.append(padded[i - H:i])
            y.append(padded[i])
    return np.array(X, dtype=np.int64), np.array(y, dtype=np.int64)


def train_lstm(train_seqs: list[list[int]], vocab: int, epochs: int = 8):
    import torch
    from torch import nn
    torch.manual_seed(SEED)
    X, y = windows(train_seqs)
    # identical (window, next) pairs are frequent: train on unique pairs weighted by their count
    keys, counts = np.unique(np.concatenate([X, y[:, None]], axis=1), axis=0, return_counts=True)
    Xu, yu, w = torch.tensor(keys[:, :H]), torch.tensor(keys[:, H]), torch.tensor(counts, dtype=torch.float32)

    class DeepLog(nn.Module):
        def __init__(self):
            super().__init__()
            self.emb = nn.Embedding(vocab, 32)
            self.lstm = nn.LSTM(32, 64, num_layers=2, batch_first=True)
            self.out = nn.Linear(64, vocab)

        def forward(self, x):
            h, _ = self.lstm(self.emb(x))
            return self.out(h[:, -1])

    model = DeepLog()
    opt = torch.optim.Adam(model.parameters(), lr=2e-3)
    loss_fn = nn.CrossEntropyLoss(reduction="none")
    for ep in range(epochs):
        perm = torch.randperm(len(Xu))
        total = 0.0
        for i in range(0, len(perm), 1024):
            b = perm[i:i + 1024]
            loss = (loss_fn(model(Xu[b]), yu[b]) * w[b]).sum() / w[b].sum()
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += loss.item() * len(b)
        print(f"  epoch {ep + 1}/{epochs} loss {total / len(perm):.4f} ({len(Xu)} unique windows, {int(w.sum())} total)")
    return model.eval()


def max_ranks(model, seqs: list[list[int]]) -> np.ndarray:
    """For each sequence, the worst rank of a true next event among the model's predictions (0 = top-1)."""
    import torch
    uniq = {tuple(s): None for s in seqs}
    keys = list(uniq)
    X, y = windows([list(k) for k in keys])
    owner = np.repeat(np.arange(len(keys)), [len(k) for k in keys])
    ranks = np.empty(len(y), dtype=np.int64)
    with torch.no_grad():
        for i in range(0, len(y), 8192):
            logits = model(torch.tensor(X[i:i + 8192]))
            true = logits.gather(1, torch.tensor(y[i:i + 8192])[:, None])
            ranks[i:i + 8192] = (logits > true).sum(1).numpy()
    worst = np.zeros(len(keys), dtype=np.int64)
    np.maximum.at(worst, owner, ranks)
    for k, r in zip(keys, worst):
        uniq[k] = r
    return np.array([uniq[tuple(s)] for s in seqs])


# ---------------------------------------------------------------- main
def main(max_train_sessions: int | None = None) -> dict:
    ensure_extracted()
    t0 = time.time()
    occ = pd.read_csv(PRE / "Event_occurrence_matrix.csv")
    traces = pd.read_csv(PRE / "Event_traces.csv")
    y_all = (occ["Label"].astype(str).str.lower().isin(["fail", "anomaly", "1"])).astype(int).values
    ev_cols = [c for c in occ.columns if re.fullmatch(r"E\d+", c)]
    X_all = occ[ev_cols]
    print(f"{len(occ)} blocks, {y_all.sum()} anomalies ({y_all.mean():.2%}), {len(ev_cols)} event types")
    idx_tr, idx_te = train_test_split(np.arange(len(occ)), test_size=0.3, stratify=y_all, random_state=SEED)
    report = {"blocks": int(len(occ)), "anomalies": int(y_all.sum()), "event_types": len(ev_cols),
              "test_blocks": int(len(idx_te)), "test_anomalies": int(y_all[idx_te].sum()), "models": {}}
    mlflow.set_experiment("agentops-guard-full-scale")

    # A. count models
    models = {
        "RandomForest": RandomForestClassifier(n_estimators=200, class_weight="balanced", random_state=SEED, n_jobs=-1),
        "LogisticRegression": LogisticRegression(max_iter=2000, class_weight="balanced"),
    }
    for name, m in models.items():
        t = time.time()
        m.fit(X_all.iloc[idx_tr], y_all[idx_tr])
        proba = m.predict_proba(X_all.iloc[idx_te])[:, 1]
        r = scores(y_all[idx_te], (proba >= 0.5).astype(int), proba) | {"fit_s": time.time() - t}
        report["models"][name] = r
        with mlflow.start_run(run_name=f"full_{name}"):
            mlflow.log_metrics(r)
        print(f"A {name}: {r}")
    iso = IsolationForest(n_estimators=200, contamination=float(y_all[idx_tr].mean()), random_state=SEED, n_jobs=-1)
    t = time.time()
    iso.fit(X_all.iloc[idx_tr])
    s = -iso.score_samples(X_all.iloc[idx_te])
    r = scores(y_all[idx_te], (iso.predict(X_all.iloc[idx_te]) == -1).astype(int), s) | {"fit_s": time.time() - t}
    report["models"]["IsolationForest"] = r
    print(f"A IsolationForest: {r}")

    # B. transfer of the deployed sample-trained detector
    bundle = joblib.load(MODELS / "detector.joblib")
    compat = template_compatibility(bundle["templates"])
    report["template_compatibility"] = compat
    if not compat["different"]:
        # the sample's blocks are a subset of the full dataset: leave them all out of this test
        sample_blocks = set(pd.read_csv(DATA_PROCESSED / "event_counts.csv", usecols=["BlockId"])["BlockId"])
        te = idx_te[~occ["BlockId"].iloc[idx_te].isin(sample_blocks).values]
        Xs = X_all.iloc[te].reindex(columns=bundle["columns"], fill_value=0)
        proba = bundle["model"].predict_proba(Xs)[:, 1]
        report["models"]["Sample-trained RF (deployed)"] = scores(y_all[te], (proba >= 0.5).astype(int), proba) | {
            "test_blocks": int(len(te)), "excluded_sample_blocks": int(len(idx_te) - len(te))}
        print(f"B transfer: {report['models']['Sample-trained RF (deployed)']}")
    else:
        print(f"B skipped: template ids differ for {compat['different']}")

    # C. DeepLog-style LSTM on event sequences (normal training sessions only)
    seq_by_block = dict(zip(traces["BlockId"], traces["Features"].map(parse_trace)))
    blocks = occ["BlockId"].values
    vocab_ids = {e: i + 1 for i, e in enumerate(sorted({e for s in seq_by_block.values() for e in s},
                                                        key=lambda e: int(e[1:])))}
    enc = lambda b: [vocab_ids[e] for e in seq_by_block[b]]  # noqa: E731
    rng = np.random.default_rng(SEED)
    normal_tr = idx_tr[y_all[idx_tr] == 0]
    rng.shuffle(normal_tr)
    val_n = min(20000, len(idx_tr) // 10)
    val_idx = np.concatenate([normal_tr[:val_n], rng.choice(idx_tr[y_all[idx_tr] == 1], size=val_n // 30, replace=False)])
    fit_idx = normal_tr[val_n:][:max_train_sessions] if max_train_sessions else normal_tr[val_n:]
    t = time.time()
    lstm = train_lstm([enc(b) for b in blocks[fit_idx]], vocab=len(vocab_ids) + 1)
    fit_s = time.time() - t
    val_rank = max_ranks(lstm, [enc(b) for b in blocks[val_idx]])
    best_g, best_f1 = 1, -1.0
    for g in range(1, 16):
        f1 = scores(y_all[val_idx], (val_rank >= g).astype(int), val_rank)["f1"]
        if f1 > best_f1:
            best_g, best_f1 = g, f1
    te_rank = max_ranks(lstm, [enc(b) for b in blocks[idx_te]])
    r = scores(y_all[idx_te], (te_rank >= best_g).astype(int), te_rank) | {
        "g": best_g, "fit_s": fit_s, "train_sessions": int(len(fit_idx))}
    report["models"]["DeepLog-style LSTM"] = r
    with mlflow.start_run(run_name="full_deeplog_lstm"):
        mlflow.log_params({"h": H, "g": best_g, "train_sessions": int(len(fit_idx))})
        mlflow.log_metrics({k: v for k, v in r.items() if isinstance(v, float)})
    print(f"C DeepLog: {r}")

    report["seconds"] = time.time() - t0
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    (DATA_PROCESSED / "full_scale_report.json").write_text(json.dumps(report, indent=2))
    write_markdown(report)
    return report


def write_markdown(rep: dict) -> None:
    c = rep["template_compatibility"]
    lines = [
        "# Full-scale experiment: LogHub HDFS_v1",
        "",
        f"{rep['blocks']:,} labelled blocks, {rep['anomalies']:,} anomalous ({rep['anomalies'] / rep['blocks']:.2%}), "
        f"{rep['event_types']} event types. Stratified 70/30 split, seed 42: test = {rep['test_blocks']:,} blocks "
        f"({rep['test_anomalies']:,} anomalous).",
        "",
        "| Model | Trained on | Precision | Recall | F1 | PR-AUC |",
        "|---|---|---|---|---|---|",
    ]
    trained_on = {"RandomForest": "full train split (event counts)", "LogisticRegression": "full train split (event counts)",
                  "IsolationForest": "full train split, unsupervised",
                  "Sample-trained RF (deployed)": "7,940-block sample (the deployed model)",
                  "DeepLog-style LSTM": "normal sequences only"}
    for name, r in rep["models"].items():
        lines.append(f"| {name} | {trained_on.get(name, '')} | {r['precision']:.3f} | {r['recall']:.3f} | "
                     f"{r['f1']:.3f} | {r['pr_auc']:.3f} |")
    t = rep["models"].get("Sample-trained RF (deployed)")
    d = rep["models"].get("DeepLog-style LSTM")
    lines += ["",
              f"Template ids: each of the {len(c['same'])} event types of the sample matches the full dataset's template with the same id and no other"
              + (f"; differing: {', '.join(c['different'])}." if c["different"] else "; none differ, so the deployed model can be scored directly."),
              ]
    if t:
        lines.append(f"The deployed model is scored on {t['test_blocks']:,} test blocks: the {t['excluded_sample_blocks']:,} "
                     "test blocks that belong to its 100k-line training sample are left out.")
    if d:
        lines.append(f"DeepLog-style LSTM: window {H}, top-g with g = {d['g']} chosen on a validation split from training, "
                     f"trained on {d['train_sessions']:,} normal sessions in {d['fit_s']:.0f} s on CPU.")
    lines.append(f"Total run time: {rep['seconds'] / 60:.1f} min. Reproduce: `make full-scale` (downloads 187 MB from Zenodo).")
    (ROOT / "eval/full_scale_results.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    n = int(sys.argv[sys.argv.index("--max-train-sessions") + 1]) if "--max-train-sessions" in sys.argv else None
    main(n)
