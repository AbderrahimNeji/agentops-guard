# Full-scale experiment: LogHub HDFS_v1

575,061 labelled blocks, 16,838 anomalous (2.93%), 29 event types. Stratified 70/30 split, seed 42: test = 172,519 blocks (5,051 anomalous).

| Model | Trained on | Precision | Recall | F1 | PR-AUC |
|---|---|---|---|---|---|
| RandomForest | full train split (event counts) | 0.999 | 0.999 | 0.999 | 1.000 |
| LogisticRegression | full train split (event counts) | 0.961 | 1.000 | 0.980 | 0.970 |
| IsolationForest | full train split, unsupervised | 0.752 | 0.592 | 0.662 | 0.738 |
| Sample-trained RF (deployed) | 7,940-block sample (the deployed model) | 0.862 | 0.662 | 0.749 | 0.700 |
| DeepLog-style LSTM | normal sequences only | 0.876 | 0.828 | 0.851 | 0.756 |

Template ids: each of the 19 event types of the sample matches the full dataset's template with the same id and no other; none differ, so the deployed model can be scored directly.
The deployed model is scored on 170,096 test blocks: the 2,423 test blocks that belong to its 100k-line training sample are left out.
DeepLog-style LSTM: window 10, top-g with g = 10 chosen on a validation split from training, trained on 370,755 normal sessions in 19 s on CPU.
Total run time: 0.5 min. Reproduce: `make full-scale` (downloads 187 MB from Zenodo).
