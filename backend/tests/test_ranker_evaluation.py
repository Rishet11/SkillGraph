import json
import subprocess
import sys
from collections import Counter
from itertools import accumulate
from textwrap import dedent

import lightgbm as lgb
import numpy as np
import pytest

from training.evaluate_ranker import popularity_baseline, random_baseline, score_model, skill_names_by_profile
from training.train_ranker import BACKEND, MODEL_DIR, load_split


@pytest.fixture(scope="module")
def dataset():
    return load_split()


@pytest.fixture(scope="module")
def model_scores(dataset):
    feature_names, _, holdout = dataset
    model = lgb.Booster(model_file=MODEL_DIR / "ranker.lgb")
    assert model.feature_name() == feature_names
    return score_model(model, feature_names, holdout)


def test_package_import_uses_the_package_profile():
    subprocess.run(
        [sys.executable, "-E", "-c", dedent("""\
            import sys

            initial_path = sys.path.copy()
            from backend.training import evaluate_ranker
            from backend.training.train_ranker import Profile

            _, train, _ = evaluate_ranker.load_split()
            assert isinstance(train[0], Profile), type(train[0])
            assert sys.path == initial_path
        """)],
        cwd=BACKEND.parent,
        check=True,
    )


def test_split_keeps_whole_profiles_and_both_domains(dataset):
    _, train, holdout = dataset
    train_ids = {profile.id for profile in train}
    holdout_ids = {profile.id for profile in holdout}
    assert train_ids.isdisjoint(holdout_ids)
    assert train_ids | holdout_ids == set(range(1000))
    assert Counter(profile.domain for profile in train) == {"swe": 400, "data": 400}
    assert Counter(profile.domain for profile in holdout) == {"swe": 100, "data": 100}

    source = json.loads((BACKEND / "training" / "synthetic_data.json").read_text())
    offsets = list(accumulate(source["groups"], initial=0))
    for profile in train + holdout:
        start, end = offsets[profile.id:profile.id + 2]
        np.testing.assert_array_equal(profile.features, source["X"][start:end])
        np.testing.assert_array_equal(profile.labels, source["y"][start:end])

    def blocks(profiles):
        return {
            (tuple(map(tuple, profile.features)), tuple(profile.labels))
            for profile in profiles
        }

    assert blocks(train).isdisjoint(blocks(holdout))


def test_saved_model_reproduces_reported_ndcg(model_scores):
    metrics = json.loads((MODEL_DIR / "metrics.json").read_text())
    expected = metrics["results"]["model"]
    assert model_scores.keys() == expected.keys()
    for scope, scores in model_scores.items():
        assert scores == pytest.approx(expected[scope], rel=0, abs=1e-6)


def test_saved_model_beats_random_and_popularity_on_ndcg_at_10(dataset, model_scores):
    feature_names, train, holdout = dataset
    skills = skill_names_by_profile(train + holdout, feature_names)
    random = random_baseline(holdout)
    popularity = popularity_baseline(train, holdout, skills)
    assert model_scores["overall"]["ndcg@10"] > random["overall"]["ndcg@10"]
    assert model_scores["overall"]["ndcg@10"] > popularity["overall"]["ndcg@10"]
