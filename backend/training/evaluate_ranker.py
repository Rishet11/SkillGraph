import json
import sys
from collections import defaultdict
from pathlib import Path

import lightgbm as lgb
import numpy as np
from sklearn.metrics import ndcg_score


if __package__ == "backend.training":
    from ..app.graph import (
        build_learning_subgraph,
        build_skill_graph,
        generate_learning_path,
        priority_from_features,
    )
    from .train_ranker import DOMAINS, MODEL_DIR, SEED, fit_ranker, load_split
else:
    backend_root = str(Path(__file__).resolve().parents[1])
    if backend_root not in sys.path:
        sys.path.insert(0, backend_root)

    from app.graph import (
        build_learning_subgraph,
        build_skill_graph,
        generate_learning_path,
        priority_from_features,
    )
    from training.train_ranker import DOMAINS, MODEL_DIR, SEED, fit_ranker, load_split


CUTOFFS = (5, 10)
SCOPES = ("overall", *DOMAINS)
RANDOM_SEEDS = tuple(range(SEED, SEED + 30))
ABLATIONS = {"without_gnn_score": {"gnn_score"}, "without_degrees": {"in_degree", "out_degree"}}
RESULT_NAMES = {
    "model": "LambdaRank",
    "random": "Random",
    "popularity": "Popularity",
    "priority_formula": "Priority formula alone",
    "teacher": "Teacher path",
    "without_gnn_score": "LambdaRank without Node2Vec score",
    "without_degrees": "LambdaRank without degree features",
}


def skill_names_by_profile(profiles, feature_names):
    # The saved rows omit names. The original graph scores uniquely identify skills per domain.
    score_column = feature_names.index("gnn_score")
    skill_by_score = {}
    for domain in DOMAINS:
        scores = json.loads((MODEL_DIR / f"embeddings_{domain}.json").read_text())
        skill_by_score[domain] = {score: skill for skill, score in scores.items()}
        if len(skill_by_score[domain]) != len(scores):
            raise ValueError(f"Graph scores for {domain} do not uniquely identify skills")

    return {
        profile.id: [skill_by_score[profile.domain][score] for score in profile.features[:, score_column]]
        for profile in profiles
    }


def score_holdout(holdout, scores):
    gains = [np.exp2(profile.labels) - 1 for profile in holdout]
    profile_scores = np.array([
        [ndcg_score(gain[None, :], np.asarray(prediction)[None, :], k=k) for k in CUTOFFS]
        for gain, prediction in zip(gains, scores, strict=True)
    ])
    domains = np.array([profile.domain for profile in holdout])
    return {
        scope: {
            f"ndcg@{k}": float(mean)
            for k, mean in zip(
                CUTOFFS,
                (profile_scores if scope == "overall" else profile_scores[domains == scope]).mean(axis=0),
            )
        }
        for scope in SCOPES
    }


def score_model(model, feature_names, holdout):
    columns = [feature_names.index(name) for name in model.feature_name()]
    features = np.vstack([profile.features[:, columns] for profile in holdout])
    scores = model.predict(features, num_threads=1)
    offsets = np.cumsum([len(profile.labels) for profile in holdout])
    return score_holdout(holdout, np.split(scores, offsets[:-1]))


def random_baseline(holdout):
    trials = []
    for seed in RANDOM_SEEDS:
        rng = np.random.default_rng(seed)
        trials.append(score_holdout(holdout, [rng.permutation(len(p.labels)) for p in holdout]))

    results = {}
    for scope in SCOPES:
        results[scope] = {}
        for k in CUTOFFS:
            metric = f"ndcg@{k}"
            values = [trial[scope][metric] for trial in trials]
            results[scope][metric] = float(np.mean(values))
            results[scope][f"{metric}_std"] = float(np.std(values))
    return results


def popularity_baseline(train, holdout, skills):
    labels_by_skill = defaultdict(list)
    for profile in train:
        for skill, label in zip(skills[profile.id], profile.labels, strict=True):
            labels_by_skill[skill].append(label)
    means = {skill: float(np.mean(labels)) for skill, labels in labels_by_skill.items()}
    scores = [[means.get(skill, 0.0) for skill in skills[p.id]] for p in holdout]
    return score_holdout(holdout, scores)


def teacher_baselines(feature_names, holdout, skills):
    graphs = {domain: build_skill_graph(domain) for domain in DOMAINS}
    jd_col, graph_col, mastery_col = (
        feature_names.index(name) for name in ("jd_importance", "gnn_score", "mastery")
    )
    formula_scores = []
    path_scores = []
    for profile in holdout:
        names = skills[profile.id]
        priorities = {
            skill: priority_from_features(float(jd), float(graph), float(mastery))
            for skill, (jd, graph, mastery) in zip(
                names, profile.features[:, [jd_col, graph_col, mastery_col]], strict=True
            )
        }
        mastery_scores = dict(zip(names, profile.features[:, mastery_col], strict=True))
        graph = graphs[profile.domain].subgraph(names)
        path = generate_learning_path(build_learning_subgraph(graph, mastery_scores), priorities, mastery_scores)
        ranks = {skill: len(path) - i for i, skill in enumerate(path)}
        formula_scores.append([priorities[skill] for skill in names])
        path_scores.append([ranks.get(skill, 0) for skill in names])
    return score_holdout(holdout, formula_scores), score_holdout(holdout, path_scores)


def split_counts(profiles):
    return {
        scope: {
            "groups": sum(scope == "overall" or p.domain == scope for p in profiles),
            "rows": sum(len(p.labels) for p in profiles if scope == "overall" or p.domain == scope),
        }
        for scope in SCOPES
    }


def results_table(results):
    columns = [
        (scope, f"ndcg@{k}", f"{label} @{k}")
        for scope, label in zip(SCOPES, ("Overall", "Software", "Data"))
        for k in CUTOFFS
    ]
    lines = ["| Method | " + " | ".join(title for _, _, title in columns) + " |",
             "| --- | " + " | ".join(["---:"] * len(columns)) + " |"]
    for key, name in RESULT_NAMES.items():
        cells = []
        for scope, metric, _ in columns:
            values = results[key][scope]
            cell = f"{values[metric]:.4f}"
            if key == "random":
                cell += f" ± {values[f'{metric}_std']:.4f}"
            cells.append(cell)
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main():
    feature_names, train, holdout = load_split()
    model = lgb.Booster(model_file=MODEL_DIR / "ranker.lgb")
    if model.feature_name() != feature_names:
        raise ValueError("Saved model features do not match the dataset")
    skills = skill_names_by_profile(train + holdout, feature_names)
    results = {
        "model": score_model(model, feature_names, holdout),
        "random": random_baseline(holdout),
        "popularity": popularity_baseline(train, holdout, skills),
    }
    results["priority_formula"], results["teacher"] = teacher_baselines(feature_names, holdout, skills)
    model_features = {"model": feature_names}
    for name, excluded in ABLATIONS.items():
        selected = [feature for feature in feature_names if feature not in excluded]
        ablation = fit_ranker(train, feature_names, selected)
        results[name] = score_model(ablation, feature_names, holdout)
        model_features[name] = selected

    metrics = {
        "seed": SEED,
        "random_seeds": RANDOM_SEEDS,
        "boosting_rounds": model.current_iteration(),
        "split": {"train": split_counts(train), "holdout": split_counts(holdout)},
        "model_features": model_features,
        "results": results,
    }
    (MODEL_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    print(results_table(results))


if __name__ == "__main__":
    main()
