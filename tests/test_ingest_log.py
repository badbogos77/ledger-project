from datetime import datetime, timedelta
from pathlib import Path

import pytest

from ledger import db
from tests.conftest import HEADERS

SAMPLES = Path(__file__).parent.parent / "data" / "sample_messages.txt"
APPROVE = SAMPLES.read_text(encoding="utf-8").strip().split("\n\n")[0].strip()
JUNK = "[Web발신]\n[인증번호 483920] 타인에게 알려주지 마세요."


def post(client, text, path="/api/ingest"):
    if path == "/api/ingest":
        return client.post(path, json={"text": text}, headers=HEADERS)
    return client.post(path, content=text.encode(), headers=HEADERS)


def log_items(client, **params):
    r = client.get("/api/ingest-log", params=params, headers=HEADERS)
    assert r.status_code == 200
    return r.json()["items"]


def test_success_and_duplicate_are_logged(client):
    tid = post(client, APPROVE).json()["transaction"]["id"]
    post(client, APPROVE)
    items = log_items(client)
    assert [i["result"] for i in items] == ["중복", "성공"]  # 최신순
    assert items[1]["transaction_id"] == tid
    assert items[1]["raw"] is None and items[1]["endpoint"] == "/api/ingest"


def test_parse_failure_keeps_raw(client):
    assert post(client, JUNK).status_code == 422
    assert post(client, "광고입니다", "/api/ingest-text").status_code == 422
    items = log_items(client, result="파싱 실패")
    assert [i["raw"] for i in items] == ["광고입니다", JUNK]
    assert items[0]["endpoint"] == "/api/ingest-text"


def test_long_raw_is_truncated(client):
    post(client, "가" * 5000)
    assert len(log_items(client)[0]["raw"]) == 2000


def test_auth_failure_logged_for_ingest_only_without_raw(client):
    r = client.post("/api/ingest", json={"text": APPROVE}, headers={"X-Token": "bad"})
    assert r.status_code == 401
    client.get("/api/meta", headers={"X-Token": "bad"})  # ingest가 아니므로 기록 안 함
    items = log_items(client)
    assert len(items) == 1
    assert items[0]["result"] == "인증 실패" and items[0]["raw"] is None
    assert items[0]["detail"]  # 접속 IP
    assert client.get("/api/transactions?month=2026-12", headers=HEADERS).json()["transactions"] == []


def test_log_endpoint_filter_and_validation(client):
    post(client, APPROVE)
    post(client, JUNK)
    assert len(log_items(client)) == 2
    assert [i["result"] for i in log_items(client, result="성공")] == ["성공"]
    assert len(log_items(client, limit=1)) == 1
    r = client.get("/api/ingest-log", params={"result": "없는값"}, headers=HEADERS)
    assert r.status_code == 422
    assert client.get("/api/ingest-log", params={"limit": 0}, headers=HEADERS).status_code == 422
    assert client.get("/api/ingest-log").status_code == 401


def test_health_empty(client):
    r = client.get("/api/health", headers=HEADERS).json()
    assert r["db_ok"] is True and r["requests_24h"] == 0
    assert r["parse_failure_rate"] is None and r["model_loaded"] is False


def test_health_counts_and_rate(client):
    post(client, APPROVE)
    post(client, APPROVE)               # 중복
    post(client, JUNK)                  # 파싱 실패
    post(client, "광고", "/api/ingest-text")  # 파싱 실패
    client.post("/api/ingest", json={"text": APPROVE}, headers={"X-Token": "bad"})
    r = client.get("/api/health", headers=HEADERS).json()
    assert r["requests_24h"] == 5       # 인증 실패 포함
    assert r["parse_failures_24h"] == 2
    assert r["parse_failure_rate"] == pytest.approx(2 / 4)  # 인증 실패는 분모에서 제외
    assert r["by_result"] == {"성공": 1, "중복": 1, "파싱 실패": 2, "인증 실패": 1}


def test_health_ignores_old_requests(client):
    old = (datetime.now() - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%S")
    db.log_ingest("/api/ingest", "파싱 실패", raw="옛날", at=old)
    r = client.get("/api/health", headers=HEADERS).json()
    assert r["requests_24h"] == 0 and r["parse_failure_rate"] is None


def test_health_needs_token(client):
    assert client.get("/api/health").status_code == 401


def test_log_keeps_only_recent(tmp_db, monkeypatch):
    monkeypatch.setattr(db, "LOG_KEEP", 3)
    for i in range(5):
        db.log_ingest("/api/ingest", "파싱 실패", raw=f"r{i}")
    assert [r["raw"] for r in db.list_log()] == ["r4", "r3", "r2"]


def test_web_page_shows_health_and_failures():
    html = (Path(__file__).parent.parent / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert "/api/health" in html and "/api/ingest-log" in html
    assert "innerHTML" not in html
