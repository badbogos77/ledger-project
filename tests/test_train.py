import pytest
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import make_pipeline

import train
from ledger import classifier, config, db

PARSED = {"card": "KB", "kind": "승인", "amount": 1000, "paid_at": "2026-12-01"}


def test_build_dataset_user_label_overrides_seed():
    seed = [("스타벅스", "카페"), ("GS25", "편의점·마트")]
    labeled = [{"merchant": "스타벅스", "category": "식비"},
               {"merchant": "스타벅스", "category": "교통"},  # 나중 것이 우선
               {"merchant": "새가게", "category": "쇼핑"}]
    X, y = train.build_dataset(seed, labeled)
    pairs = sorted(zip(X, y))
    assert pairs == sorted([("GS25", "편의점·마트"), ("스타벅스", "교통"), ("새가게", "쇼핑")])


def test_split_is_deterministic_and_handles_tiny_classes():
    X = [f"가게{i}" for i in range(20)] + ["희귀"]
    y = ["식비"] * 10 + ["카페"] * 10 + ["의료"]  # 의료는 1개 → 층화 불가
    a = train.split(X, y)
    b = train.split(X, y)
    assert a == b


def test_should_promote():
    assert train.should_promote(0.9, None) is True
    assert train.should_promote(0.9, 0.8) is True
    assert train.should_promote(0.8, 0.8) is False   # 같으면 유지
    assert train.should_promote(0.7, 0.8) is False


def _weak():
    return {"weak": make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(1, 3)),
                                  DummyClassifier(strategy="most_frequent"))}


def test_run_twice_keeps_champion_and_reload(tmp_db, mlflow_env):
    r1 = train.run(artifact_location=mlflow_env)
    assert r1["promoted"] is True and r1["champion_before"] is None
    assert len(r1["candidates"]) >= 4

    r2 = train.run(artifact_location=mlflow_env)
    assert r2["promoted"] is False                       # @champion 유지
    assert r2["champion_f1"] == pytest.approx(r1["best_f1"])

    out = classifier.reload()
    assert out["loaded"] is True and out["model_version"] == r1["best_version"]
    cat, conf, ver = classifier.predict("행복약국")
    assert cat in config.CATEGORIES and 0 <= conf <= 1 and ver == r1["best_version"]


def test_better_model_takes_champion_and_reload_picks_it_up(tmp_db, mlflow_env):
    r1 = train.run(candidates=_weak(), artifact_location=mlflow_env)
    assert r1["promoted"] is True
    classifier.reload()
    old = classifier.current_version()

    r2 = train.run(artifact_location=mlflow_env)
    assert r2["promoted"] is True and r2["champion_before"] == old
    assert classifier.reload()["model_version"] == r2["best_version"] != old


def test_confirmed_transactions_are_used(tmp_db, mlflow_env):
    row, _ = db.insert({**PARSED, "merchant": "내단골집"}, "원문")
    db.set_category(row["id"], "의료")
    r = train.run(artifact_location=mlflow_env)
    assert r["n_user"] == 1


def test_reload_failure_keeps_old_model(monkeypatch):
    sentinel = object()
    monkeypatch.setattr(classifier, "_model", sentinel)
    monkeypatch.setattr(classifier, "_version", "3")
    monkeypatch.setattr(config, "MLFLOW_TRACKING_URI", "http://127.0.0.1:1")
    out = classifier.reload()
    assert out["loaded"] is False and out["model_version"] == "3" and out["error"]
    assert classifier._model is sentinel
