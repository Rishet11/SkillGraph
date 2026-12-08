# Ranker training and evaluation

The saved data contains 1,000 synthetic profiles and 19,756 skill-label pairs.
The split shuffles whole profiles with seed 42 and holds out 20% of each domain.

| Domain | Train profiles | Train pairs | Holdout profiles | Holdout pairs |
| --- | ---: | ---: | ---: | ---: |
| Software engineering | 400 | 7,664 | 100 | 1,952 |
| Data science | 400 | 8,095 | 100 | 2,045 |
| Total | 800 | 15,759 | 200 | 3,997 |

The full model and both ablations train for 100 rounds on the training split.
The holdout is used only for evaluation. The saved model scores 0.8405 at NDCG@5
and 0.8907 at NDCG@10. See [metrics.json](metrics.json) for all methods and domains.

## How the evaluation works

NDCG measures how close an ordering is to the label order, with more weight on
the top positions. The evaluator uses [LightGBM's default label gains](https://lightgbm.readthedocs.io/en/stable/Parameters.html#label_gain)
(`2^label - 1`), [averages across tied prediction scores](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.ndcg_score.html),
and gives each profile equal weight. The random row shows the mean and population
standard deviation of the scores across 30 seeds.

The data file stores neither domains nor skill names. The evaluator uses the
generator's group order for domains and looks up names using the original graph
scores, which are unique within each domain. Popularity uses each skill's mean
training label, including zero labels. The teacher uses the same priority formula
and prerequisite traversal that produced the labels. The formula row sorts by
priority alone.

The model uses job-description importance, mastery, in-degree, out-degree, and
one graph-structure score per skill. The graph score is the min-max normalized
L2 norm of that skill's Node2Vec embedding. Its saved feature name is `gnn_score`.

## Reproduce

Run these commands from the repository root using the saved data and graph scores.
The reference run used Python 3.12.10.

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python numpy==2.5.5 lightgbm==4.7.0 networkx==3.7 \
  scikit-learn==1.9.1 scipy==1.18.1 pytest==9.2.0
.venv/bin/python backend/training/train_ranker.py
.venv/bin/python backend/training/evaluate_ranker.py
.venv/bin/python -m pytest -q backend/tests/test_ranker_evaluation.py
```
