import json
import random
from dataclasses import dataclass
from pathlib import Path

import lightgbm as lgb
import numpy as np
from sklearn.model_selection import train_test_split


BACKEND = Path(__file__).resolve().parents[1]
MODEL_DIR = BACKEND / "models"
SEED = 42
DOMAINS = ("swe", "data")
BOOST_ROUNDS = 100


@dataclass(frozen=True)
class Profile:
    id: int
    domain: str
    features: np.ndarray
    labels: np.ndarray


def load_split():
    data = json.loads((BACKEND / "training" / "synthetic_data.json").read_text())
    features = np.asarray(data["X"])
    labels = np.asarray(data["y"])
    sizes = data["groups"]
    # The saved generator output has 500 SWE groups followed by 500 data groups.
    domains = ["swe"] * 500 + ["data"] * 500
    if len(sizes) != len(domains) or sum(sizes) != len(features) or len(features) != len(labels):
        raise ValueError("Synthetic data does not match the saved profile layout")

    offsets = np.r_[0, np.cumsum(sizes)]
    profiles = [
        Profile(i, domain, features[start:end], labels[start:end])
        for i, (domain, start, end) in enumerate(zip(domains, offsets, offsets[1:]))
    ]
    train, holdout = train_test_split(
        profiles, test_size=0.2, random_state=SEED, stratify=domains
    )
    return data["feature_names"], train, holdout


def fit_ranker(profiles, feature_names, selected_features=None):
    random.seed(SEED)
    np.random.seed(SEED)
    if selected_features is None:
        selected_features = feature_names
    columns = [feature_names.index(name) for name in selected_features]
    train_data = lgb.Dataset(
        np.vstack([profile.features[:, columns] for profile in profiles]),
        label=np.concatenate([profile.labels for profile in profiles]),
        group=[len(profile.labels) for profile in profiles],
        feature_name=selected_features,
    )
    # Fixed training length keeps the holdout out of model selection.
    return lgb.train(
        {
            "objective": "lambdarank",
            "num_leaves": 31,
            "learning_rate": 0.05,
            "seed": SEED,
            "deterministic": True,
            "force_col_wise": True,
            "num_threads": 1,
            "verbosity": -1,
        },
        train_data,
        num_boost_round=BOOST_ROUNDS,
    )


def main():
    feature_names, train, _ = load_split()
    model = fit_ranker(train, feature_names)
    model.save_model(MODEL_DIR / "ranker.lgb")
    print(f"Trained {model.current_iteration()} rounds on {len(train)} profiles "
          f"and {sum(len(profile.labels) for profile in train):,} rows (seed {SEED}).")


if __name__ == "__main__":
    main()
