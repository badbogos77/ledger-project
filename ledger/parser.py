"""카드 결제 알림 문장 → 구조화된 값. 규칙 기반(ML 없음).

현재 지원 형식(KB국민카드):
    KB국민카드OOOO승인
    O*O님
    18,500원 일시불
    12/08 20:15            (시간이 없고 금액과 같은 줄에 날짜만 있는 형식도 있음)
    가맹점
    누적987,600원
"""
import re
from datetime import datetime

_HEADER = re.compile(r"^\s*(?:\[Web발신\]\s*)?(\S*카드\S*?)(승인|취소)\s*$", re.M)
_AMOUNT = re.compile(r"(\d[\d,]*)원")
_DATE = re.compile(r"(\d{1,2})/(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?")
_STOP = re.compile(r"누적|잔액|한도")


def parse(text, now=None):
    """카드 결제 알림이면 dict, 아니면 None."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    header = _HEADER.search(text)
    if not header:
        return None

    lines = [ln.strip() for ln in text[header.end():].split("\n") if ln.strip()]

    amount = date_idx = None
    for i, ln in enumerate(lines):
        if amount is None:
            m = _AMOUNT.search(ln)
            if m:
                amount = int(m.group(1).replace(",", ""))
        if date_idx is None:
            d = _DATE.search(ln)
            if d:
                date_idx = i
                date_m = d
        if amount is not None and date_idx is not None:
            break
    if amount is None or date_idx is None:
        return None

    now = now or datetime.now()
    month, day = int(date_m.group(1)), int(date_m.group(2))
    year = now.year - 1 if month > now.month else now.year
    try:
        if date_m.group(3) is not None:
            paid_at = datetime(year, month, day, int(date_m.group(3)),
                               int(date_m.group(4))).strftime("%Y-%m-%dT%H:%M")
        else:
            paid_at = datetime(year, month, day).strftime("%Y-%m-%d")
    except ValueError:
        return None

    merchant = ""
    if date_idx + 1 < len(lines):
        merchant = _STOP.split(lines[date_idx + 1])[0].strip()

    kind = header.group(2)
    return {
        "card": header.group(1),
        "kind": kind,
        "amount": -amount if kind == "취소" else amount,
        "merchant": merchant,
        "paid_at": paid_at,
    }
