import pytest
from fastapi.testclient import TestClient

from ledger import classifier, config, db
from app.main import app

TOKEN = "test-token"
HEADERS = {"X-Token": TOKEN}


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    """임시 DB + 테스트 토큰. 실제 ledger.db는 건드리지 않는다."""
    monkeypatch.setattr(config, "LEDGER_DB", str(tmp_path / "test.db"))
    monkeypatch.setattr(config, "LEDGER_TOKEN", TOKEN)
    db.init_db()
    return tmp_path


@pytest.fixture
def no_model(monkeypatch):
    """모델 없음 상태. MLflow 서버에 접속하지 않는다."""
    monkeypatch.setattr(classifier, "_model", None)
    monkeypatch.setattr(classifier, "_version", None)
    monkeypatch.setattr(classifier, "reload",
                        lambda: {"loaded": False, "model_version": None, "error": "test"})


@pytest.fixture
def client(tmp_db, no_model):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def mlflow_env(tmp_path, monkeypatch):
    """서버 없이 임시 sqlite로 MLflow를 쓴다 (train.py / classifier 통합 테스트)."""
    monkeypatch.setattr(config, "MLFLOW_TRACKING_URI",
                        f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}")
    monkeypatch.setattr(classifier, "_model", None)
    monkeypatch.setattr(classifier, "_version", None)
    return (tmp_path / "artifacts").as_uri()
