from pathlib import Path

INDEX = Path(__file__).parent.parent / "app" / "static" / "index.html"


def test_index_served_without_token(client):
    r = client.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "<title>" in r.text


def test_data_still_needs_token(client):
    assert client.get("/api/transactions").status_code == 401
    assert client.get("/api/meta").status_code == 401


def test_page_uses_expected_api_and_token_header():
    html = INDEX.read_text(encoding="utf-8")
    for needle in ("/api/meta", "/api/ingest", "/api/transactions", "/api/reload",
                   "X-Token", 'name="viewport"'):
        assert needle in html, needle


def test_page_never_injects_html():
    """가맹점 이름 등 서버 문자열은 textContent로만 넣는다."""
    html = INDEX.read_text(encoding="utf-8")
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert banned not in html, banned
    assert "textContent" in html
