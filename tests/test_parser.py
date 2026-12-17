from datetime import datetime
from pathlib import Path

import pytest

from ledger.parser import parse

NOW = datetime(2026, 12, 16, 9, 0)
SAMPLES = Path(__file__).parent.parent / "data" / "sample_messages.txt"


def load_samples():
    blocks = SAMPLES.read_text(encoding="utf-8").strip().split("\n\n")
    return [b.strip() for b in blocks if b.strip()]


# (샘플 순서, 기대값) — 샘플은 모두 가상 값
EXPECTED = [
    {"card": "KB국민카드OOOO", "kind": "승인", "amount": 18500,
     "merchant": "카카오T일반택시", "paid_at": "2026-12-08T20:15"},
    {"card": "KB국민카드OOOO", "kind": "취소", "amount": -18500,
     "merchant": "카카오T일반택시", "paid_at": "2026-12-08T20:15"},
    {"card": "KB국민카드OOOO", "kind": "승인", "amount": 35200,
     "merchant": "SK텔레콤-자동납부", "paid_at": "2026-12-04"},
    # 위 3개와 아래 10개 모두 형식을 본떠 만든 가상 예시 (실제 알림은 data/*.local.txt 로 로컬에만 둔다)
    {"card": "KB국민카드OOOO", "kind": "승인", "amount": 32900,
     "merchant": "웅진코웨이-자동납부", "paid_at": "2026-12-10"},
    {"card": "KB국민카드OOOO", "kind": "승인", "amount": 67430,
     "merchant": "이마트", "paid_at": "2026-12-13T18:05"},
    {"card": "KB국민카드OOOO", "kind": "승인", "amount": 41280,
     "merchant": "롯데마트", "paid_at": "2026-12-07T11:42"},
    {"card": "KB국민카드OOOO", "kind": "승인", "amount": 15000,
     "merchant": "네이버파이낸셜(주)", "paid_at": "2026-12-09T21:17"},
    {"card": "KB국민카드OOOO", "kind": "승인", "amount": 54000,
     "merchant": "(주)아모레퍼시픽", "paid_at": "2026-11-28T14:03"},
    {"card": "KB국민카드OOOO", "kind": "승인", "amount": 12500,
     "merchant": "공공기관", "paid_at": "2026-12-05T09:30"},
    {"card": "KB국민카드OOOO", "kind": "승인", "amount": 89000,   # 3개월 할부
     "merchant": "CJ온스타일", "paid_at": "2026-12-03T23:11"},
    {"card": "KB국민카드OOOO", "kind": "승인", "amount": 23500,
     "merchant": "우아한형제들", "paid_at": "2026-12-11T19:48"},
    {"card": "KB국민카드OOOO", "kind": "취소", "amount": -23500,
     "merchant": "우아한형제들", "paid_at": "2026-12-11T19:48"},
    {"card": "KB국민카드OOOO", "kind": "취소", "amount": -89000,
     "merchant": "CJ온스타일", "paid_at": "2026-12-03T23:11"},
]


def test_sample_count_matches_expected():
    assert len(load_samples()) == len(EXPECTED)


@pytest.mark.parametrize("idx", range(len(EXPECTED)))
def test_real_samples(idx):
    assert parse(load_samples()[idx], now=NOW) == EXPECTED[idx]


def test_amount_ignores_cumulative():
    r = parse(load_samples()[0], now=NOW)
    assert r["amount"] == 18500  # 누적 987,600 이 아님


def test_year_is_last_year_when_month_is_ahead():
    r = parse(load_samples()[0], now=datetime(2027, 1, 5))
    assert r["paid_at"] == "2026-12-08T20:15"


def test_year_is_current_when_month_not_ahead():
    r = parse(load_samples()[0], now=datetime(2026, 12, 12, 23, 0))
    assert r["paid_at"] == "2026-12-08T20:15"


def test_crlf_and_surrounding_whitespace():
    text = "\r\n" + load_samples()[0].replace("\n", "\r\n") + "\r\n"
    assert parse(text, now=NOW) == EXPECTED[0]


@pytest.mark.parametrize("text", [
    "[Web발신]\n[인증번호 483920] 타인에게 알려주지 마세요.",
    "(광고) 12월 한정! 카드 신규 발급 시 5만원 캐시백 혜택. 수신거부 080-000-0000",
    "[택배] 고객님의 상품이 오늘 배송 예정입니다. 9,900원 결제 완료 12/08",
    "",
])
def test_non_card_messages_return_none(text):
    assert parse(text, now=NOW) is None
