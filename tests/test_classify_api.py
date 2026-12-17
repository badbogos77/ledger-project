from pathlib import Path

from ledger import classifier
from tests.conftest import HEADERS

SAMPLES = Path(__file__).parent.parent / "data" / "sample_messages.txt"
APPROVE, CANCEL, NO_TIME = [  # 앞 3개(실제 알림)만 사용
    b.strip() for b in SAMPLES.read_text(encoding="utf-8").strip().split("\n\n")
][:3]


def ingest(client, text):
    return client.post("/api/ingest", json={"text": text}, headers=HEADERS).json()["transaction"]


def test_no_model_saves_unclassified(client):
    t = ingest(client, APPROVE)
    assert (t["category"], t["source"], t["confidence"], t["model_version"]) == (
        "미분류", None, None, None)


def test_model_prediction_is_used(client, monkeypatch):
    monkeypatch.setattr(classifier, "predict", lambda m: ("교통", 0.83, "7"))
    t = ingest(client, APPROVE)
    assert (t["category"], t["source"], t["confidence"], t["model_version"]) == (
        "교통", "모델", 0.83, "7")
    assert t["confirmed"] == 0


def test_known_merchant_beats_model(client, monkeypatch):
    a = ingest(client, APPROVE)
    client.patch(f"/api/transactions/{a['id']}", json={"category": "식비"}, headers=HEADERS)
    monkeypatch.setattr(classifier, "predict", lambda m: ("교통", 0.99, "7"))
    t = ingest(client, CANCEL)  # 같은 가맹점, 새 알림
    assert (t["category"], t["source"], t["confidence"], t["model_version"]) == (
        "식비", "기억", 1.0, None)


def test_model_failure_does_not_break_ingest(client, monkeypatch):
    class Broken:
        classes_ = ["식비"]

        def predict_proba(self, X):
            raise RuntimeError("boom")

    monkeypatch.setattr(classifier, "_model", Broken())
    monkeypatch.setattr(classifier, "_version", "1")
    assert classifier.predict("스타벅스") is None
    t = ingest(client, APPROVE)
    assert t["category"] == "미분류"


def test_meta(client, monkeypatch):
    r = client.get("/api/meta", headers=HEADERS).json()
    assert r["categories"][0] == "식비" and len(r["categories"]) == 8
    assert r["model_version"] is None and r["model_loaded"] is False
    monkeypatch.setattr(classifier, "_model", object())
    monkeypatch.setattr(classifier, "_version", "5")
    r = client.get("/api/meta", headers=HEADERS).json()
    assert r["model_version"] == "5" and r["model_loaded"] is True


def test_reload_endpoint(client, monkeypatch):
    monkeypatch.setattr(classifier, "reload",
                        lambda: {"loaded": True, "model_version": "9", "error": None})
    r = client.post("/api/reload", headers=HEADERS)
    assert r.status_code == 200 and r.json()["model_version"] == "9"


def test_meta_and_reload_need_token(client):
    assert client.get("/api/meta").status_code == 401
    assert client.post("/api/reload").status_code == 401
