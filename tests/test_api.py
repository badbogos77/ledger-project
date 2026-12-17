from pathlib import Path

from tests.conftest import HEADERS

SAMPLES = Path(__file__).parent.parent / "data" / "sample_messages.txt"
APPROVE, CANCEL, NO_TIME = [  # 앞 3개(실제 알림)만 사용
    b.strip() for b in SAMPLES.read_text(encoding="utf-8").strip().split("\n\n")
][:3]


def ingest(client, text):
    return client.post("/api/ingest", json={"text": text}, headers=HEADERS)


def month_of(resp):
    return resp.json()["transaction"]["paid_at"][:7]


def test_no_token_or_wrong_token_401(client):
    assert client.post("/api/ingest", json={"text": APPROVE}).status_code == 401
    bad = {"X-Token": "wrong"}
    assert client.post("/api/ingest", json={"text": APPROVE}, headers=bad).status_code == 401
    assert client.get("/api/transactions", headers=bad).status_code == 401
    assert client.patch("/api/transactions/1", json={"category": "교통"}).status_code == 401
    assert client.post("/api/ingest-text", content=APPROVE.encode()).status_code == 401


def test_ingest_saves_unclassified(client):
    r = ingest(client, APPROVE)
    assert r.status_code == 200
    body = r.json()
    assert body["duplicate"] is False
    t = body["transaction"]
    assert (t["amount"], t["merchant"], t["category"], t["confirmed"]) == (
        18500, "카카오T일반택시", "미분류", 0)


def test_duplicate(client):
    ingest(client, APPROVE)
    r = ingest(client, APPROVE)
    assert r.status_code == 200 and r.json()["duplicate"] is True
    month = month_of(r)
    assert len(client.get(f"/api/transactions?month={month}", headers=HEADERS).json()["transactions"]) == 1


def test_not_card_message_422(client):
    r = ingest(client, "[Web발신]\n[인증번호 483920] 타인에게 알려주지 마세요.")
    assert r.status_code == 422
    r = client.post("/api/ingest-text", content="광고입니다", headers=HEADERS)
    assert r.status_code == 422


def test_ingest_text_multiline_and_quotes(client):
    text = APPROVE.replace("카카오T일반택시", '카카오T "일반"택시')
    r = client.post("/api/ingest-text", content=text.encode("utf-8"),
                    headers={**HEADERS, "Content-Type": "text/plain; charset=utf-8"})
    assert r.status_code == 200
    assert r.json()["transaction"]["merchant"] == '카카오T "일반"택시'
    assert r.json()["transaction"]["amount"] == 18500


def test_month_total_approve_plus_cancel_is_zero(client):
    r1 = ingest(client, APPROVE)
    ingest(client, CANCEL)
    month = month_of(r1)
    r = client.get(f"/api/transactions?month={month}", headers=HEADERS).json()
    assert len(r["transactions"]) == 2
    assert r["total"] == 0
    assert r["by_category"] == {"미분류": 0}


def test_month_total_sums_by_category(client):
    r1 = ingest(client, APPROVE)
    ingest(client, NO_TIME)
    month = month_of(r1)
    r = client.get(f"/api/transactions?month={month}", headers=HEADERS).json()
    assert r["total"] == 53700 and r["by_category"] == {"미분류": 53700}


def test_bad_month_422(client):
    assert client.get("/api/transactions?month=2026-13", headers=HEADERS).status_code == 422
    assert client.get("/api/transactions?month=abc", headers=HEADERS).status_code == 422


def test_patch_updates_and_propagates(client):
    a = ingest(client, APPROVE).json()["transaction"]
    b = ingest(client, CANCEL).json()["transaction"]  # 같은 가맹점, 미확인
    r = client.patch(f"/api/transactions/{a['id']}", json={"category": "교통"}, headers=HEADERS)
    assert r.status_code == 200
    assert (r.json()["category"], r.json()["confirmed"], r.json()["source"]) == ("교통", 1, "사람")
    month = a["paid_at"][:7]
    rows = {t["id"]: t for t in client.get(f"/api/transactions?month={month}", headers=HEADERS).json()["transactions"]}
    assert (rows[b["id"]]["category"], rows[b["id"]]["confirmed"]) == ("교통", 0)


def test_patch_invalid_category_and_missing_id(client):
    a = ingest(client, APPROVE).json()["transaction"]
    assert client.patch(f"/api/transactions/{a['id']}", json={"category": "없는분류"},
                        headers=HEADERS).status_code == 422
    assert client.patch("/api/transactions/9999", json={"category": "교통"},
                        headers=HEADERS).status_code == 404
