"""분류 모델 학습 → MLflow 기록/등록 → 기존 champion과 같은 테스트로 비교.

실행:  python train.py      (MLflow 서버가 MLFLOW_TRACKING_URI 에서 돌고 있어야 함)
"""
import csv
from collections import Counter
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import make_pipeline

from ledger import config, db
from ledger.classifier import ALIAS, MODEL_NAME

EXPERIMENT = "ledger-category"
SEED_CSV = Path(__file__).parent / "data" / "seed.csv"
RANDOM_STATE = 42
TEST_SIZE = 0.2


def load_seed(path=SEED_CSV):
    with open(path, newline="", encoding="utf-8") as f:
        return [(r["merchant"], r["category"]) for r in csv.DictReader(f)]


def build_dataset(seed_rows, labeled_rows):
    """seed + 확인한 거래. 같은 가맹점은 내 것(가장 나중 라벨)이 우선."""
    mine = {}
    for r in labeled_rows:
        if r["merchant"]:
            mine[r["merchant"]] = r["category"]
    data = [(m, c) for m, c in seed_rows if m not in mine] + list(mine.items())
    return [m for m, _ in data], [c for _, c in data]


def split(X, y):
    """항상 같은 분할. 클래스 표본이 2개 미만이면 층화 없이 나눈다."""
    stratify = y if min(Counter(y).values()) >= 2 else None
    return train_test_split(X, y, test_size=TEST_SIZE, random_state=RANDOM_STATE,
                            stratify=stratify)


def default_candidates():
    def pipe(clf):
        return make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(1, 3)), clf)

    return {
        "logreg_C1": pipe(LogisticRegression(C=1.0, max_iter=1000)),
        "logreg_C10": pipe(LogisticRegression(C=10.0, max_iter=1000)),
        "nb_a0.1": pipe(MultinomialNB(alpha=0.1)),
        "nb_a1.0": pipe(MultinomialNB(alpha=1.0)),
    }


def evaluate(model, X, y):
    pred = model.predict(X)
    return {"accuracy": float(accuracy_score(y, pred)),
            "f1_macro": float(f1_score(y, pred, average="macro", zero_division=0))}


def should_promote(new_f1, champion_f1):
    """챔피언이 없거나 새 모델이 '엄격히' 더 좋을 때만."""
    return champion_f1 is None or new_f1 > champion_f1


def _ensure_experiment(mlflow, artifact_location):
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        mlflow.create_experiment(EXPERIMENT, artifact_location=artifact_location)
    mlflow.set_experiment(EXPERIMENT)


def _current_champion(client, mlflow_sklearn):
    """(버전, 모델) 또는 (None, None)."""
    try:
        mv = client.get_model_version_by_alias(MODEL_NAME, ALIAS)
    except Exception:  # noqa: BLE001 - 별칭/모델이 아직 없음
        return None, None
    return str(mv.version), mlflow_sklearn.load_model(f"models:/{MODEL_NAME}/{mv.version}")


def run(candidates=None, artifact_location=None, seed_path=SEED_CSV):
    import mlflow
    import mlflow.sklearn

    mlflow.set_tracking_uri(config.MLFLOW_TRACKING_URI)
    _ensure_experiment(mlflow, artifact_location)
    client = mlflow.MlflowClient()

    db.init_db()
    labeled = db.labeled()
    X, y = build_dataset(load_seed(seed_path), labeled)
    X_tr, X_te, y_tr, y_te = split(X, y)
    n_user = len({r["merchant"] for r in labeled if r["merchant"]})

    # 기존 champion을 '이번' 테스트 데이터로 다시 평가 (옛 점수와 비교하면 불공정)
    champ_version, champ_model = _current_champion(client, mlflow.sklearn)
    champ_f1 = evaluate(champ_model, X_te, y_te)["f1_macro"] if champ_model else None

    results = []
    for name, model in (candidates or default_candidates()).items():
        model.fit(X_tr, y_tr)
        m = evaluate(model, X_te, y_te)
        with mlflow.start_run(run_name=name):
            mlflow.log_params({"candidate": name, "n_train": len(X_tr), "n_test": len(X_te),
                               "n_user_merchants": n_user})
            mlflow.log_metrics(m)
            info = mlflow.sklearn.log_model(model, name="model",
                                            registered_model_name=MODEL_NAME,
                                            input_example=["스타벅스"])
        results.append({"name": name, "version": str(info.registered_model_version), **m})

    best = max(results, key=lambda r: (r["f1_macro"], r["accuracy"]))
    promoted = should_promote(best["f1_macro"], champ_f1)
    if promoted:
        client.set_registered_model_alias(MODEL_NAME, ALIAS, best["version"])

    return {"candidates": results, "best_name": best["name"], "best_version": best["version"],
            "best_f1": best["f1_macro"], "champion_before": champ_version,
            "champion_f1": champ_f1, "promoted": promoted,
            "n_train": len(X_tr), "n_test": len(X_te), "n_user": n_user}


def main():
    r = run()
    print(f"학습 {r['n_train']} / 테스트 {r['n_test']} (내가 확인한 가맹점 {r['n_user']}개)")
    for c in r["candidates"]:
        print(f"  v{c['version']:>3} {c['name']:<12} acc={c['accuracy']:.3f} f1_macro={c['f1_macro']:.3f}")
    if r["champion_before"] is None:
        print(f"@champion 없음 → v{r['best_version']}({r['best_name']}) 지정")
    else:
        print(f"기존 champion v{r['champion_before']} (이번 테스트 f1_macro={r['champion_f1']:.3f})")
        if r["promoted"]:
            print(f"@champion 이동 → v{r['best_version']}({r['best_name']}) f1_macro={r['best_f1']:.3f}")
        else:
            print(f"@champion 유지 (새 최고 f1_macro={r['best_f1']:.3f})")


if __name__ == "__main__":
    main()
