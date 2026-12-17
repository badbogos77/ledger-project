from ledger import db

PARSED = {"card": "KB국민카드OOOO", "kind": "승인", "amount": 18500,
          "merchant": "카카오T일반택시", "paid_at": "2026-12-08T20:15"}


def make(raw, **over):
    return db.insert({**PARSED, **over}, raw)


def test_insert_and_duplicate(tmp_db):
    row, dup = make("원문1")
    assert dup is False and row["category"] == "미분류" and row["confirmed"] == 0
    row2, dup2 = make("원문1")
    assert dup2 is True and row2["id"] == row["id"]
    assert len(db.list_month("2026-12")) == 1


def test_list_month_filters_and_date_only(tmp_db):
    make("a", paid_at="2026-12-08T20:15")
    make("b", paid_at="2026-12-08")  # 시간 없는 알림
    make("c", paid_at="2026-11-30T10:00")
    assert len(db.list_month("2026-12")) == 2
    assert len(db.list_month("2026-11")) == 1


def test_set_category_propagates_to_unconfirmed_same_merchant(tmp_db):
    a, _ = make("a")
    b, _ = make("b")
    other, _ = make("c", merchant="스타벅스")
    db.set_category(a["id"], "교통")
    ra, rb, ro = (db.get(x["id"]) for x in (a, b, other))
    assert (ra["category"], ra["confirmed"], ra["source"]) == ("교통", 1, "사람")
    assert (rb["category"], rb["confirmed"], rb["source"]) == ("교통", 0, "기억")
    assert ro["category"] == "미분류"


def test_set_category_does_not_override_confirmed_or_empty_merchant(tmp_db):
    a, _ = make("a")
    b, _ = make("b")
    db.set_category(b["id"], "식비")       # b는 사람이 확인
    db.set_category(a["id"], "교통")       # a 수정 → b는 그대로
    assert db.get(b["id"])["category"] == "식비"
    e1, _ = make("e1", merchant="")
    e2, _ = make("e2", merchant="")
    db.set_category(e1["id"], "의료")
    assert db.get(e2["id"])["category"] == "미분류"


def test_set_category_unknown_id(tmp_db):
    assert db.set_category(999, "교통") is None


def test_labeled_and_known_category(tmp_db):
    a, _ = make("a")
    make("b", merchant="스타벅스")
    assert db.labeled() == [] and db.known_category("카카오T일반택시") is None
    db.set_category(a["id"], "교통")
    assert [r["id"] for r in db.labeled()] == [a["id"]]
    assert db.known_category("카카오T일반택시") == "교통"
    assert db.known_category("스타벅스") is None
