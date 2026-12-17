"""MLflow의 @champion 모델을 불러와 가맹점 → 카테고리를 예측한다. FastAPI를 모른다.

모델이 없거나 MLflow 서버가 꺼져 있어도 예외를 밖으로 내보내지 않는다
(앱은 '미분류'로 저장하고 계속 동작해야 하므로).
"""
import os
import threading

from . import config

MODEL_NAME = "ledger-category"
ALIAS = "champion"

_lock = threading.Lock()
_model = None
_version = None


def current_version():
    return _version


def is_loaded():
    return _model is not None


def _fetch():
    # 서버가 꺼져 있을 때 오래 매달리지 않도록 재시도/대기 시간을 짧게
    os.environ.setdefault("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
    os.environ.setdefault("MLFLOW_HTTP_REQUEST_TIMEOUT", "10")
    import mlflow
    import mlflow.sklearn

    # 웹 서버 프로세스는 MLflow 주소를 모른다 → 여기서 직접 지정
    mlflow.set_tracking_uri(config.MLFLOW_TRACKING_URI)
    mv = mlflow.MlflowClient().get_model_version_by_alias(MODEL_NAME, ALIAS)
    # 별칭이 아니라 버전 번호로 불러와야 확인한 버전과 불러온 버전이 어긋나지 않는다
    model = mlflow.sklearn.load_model(f"models:/{MODEL_NAME}/{mv.version}")
    return model, str(mv.version)


def reload():
    """champion을 다시 불러온다. 실패하면 기존 모델을 그대로 둔다."""
    global _model, _version
    try:
        model, version = _fetch()
    except Exception as e:  # noqa: BLE001 - 어떤 실패든 앱을 죽이지 않는다
        return {"loaded": False, "model_version": _version,
                "error": f"{type(e).__name__}: {e}"[:300]}
    with _lock:
        _model, _version = model, version
    return {"loaded": True, "model_version": version, "error": None}


def predict(merchant):
    """(카테고리, 확신도 0~1, 모델 버전) 또는 None(모델 없음/실패/가맹점 없음)."""
    with _lock:
        model, version = _model, _version
    if model is None or not merchant:
        return None
    try:
        proba = model.predict_proba([merchant])[0]
        i = int(proba.argmax())
        return str(model.classes_[i]), float(proba[i]), version
    except Exception:  # noqa: BLE001
        return None
