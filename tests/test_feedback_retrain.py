from types import SimpleNamespace

import pytest

from agentops_guard.config import MODELS


@pytest.mark.skipif(not (MODELS / "detector.joblib").exists(), reason="needs `make train`")
def test_labelled_incidents_become_training_rows():
    import joblib
    from agentops_guard.ml.feedback_retrain import feedback_rows
    b = joblib.load(MODELS / "detector.joblib")
    lines = ["081109 203518 143 INFO dfs.DataNode$DataXceiver: Receiving block blk_123 src: /10.0.0.1:1 dest: /10.0.0.1:2"]
    incs = [SimpleNamespace(log_lines=lines, operator_label="false_alarm"),
            SimpleNamespace(log_lines=lines, operator_label="confirmed")]
    X, y, blocks = feedback_rows(incs, b["columns"], b["templates"])
    assert list(X.columns) == b["columns"] and X.shape == (2, len(b["columns"]))
    assert list(y) == [0, 1] and blocks == {"blk_123"}
    assert X.iloc[0].sum() == 1  # the one line matched one template


def test_loghub_and_drain_templates_are_matched_by_fragments():
    from agentops_guard.ml.full_scale import fits
    assert fits("[*]Receiving block[*]src:[*]dest:[*]", "Receiving block <*> src: /<*> dest: /<*>")
    assert not fits("[*]Received block[*]of size[*]from[*]", "Receiving block <*> src: /<*> dest: /<*>")
    assert not fits("[*]src:[*]Receiving block[*]", "Receiving block <*> src: /<*>")  # order matters
