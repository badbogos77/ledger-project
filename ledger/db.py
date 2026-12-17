"""SQLite 저장소. FastAPI를 모른다. SQL은 표준 문법만 쓴다.

DB 경로는 호출할 때마다 config에서 읽는다(테스트에서 임시 DB로 바꾸기 위해).
"""
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    raw           TEXT NOT NULL UNIQUE,
    card          TEXT,
    kind          TEXT,
    amount        INTEGER,
    merchant      TEXT,
    paid_at       TEXT,
    category      TEXT,
    confidence    REAL,
    source        TEXT,
    confirmed     INTEGER NOT NULL DEFAULT 0,
    model_version TEXT,
    created_at    TEXT
)
"""


LOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS ingest_log (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at     TEXT NOT NULL,
    endpoint       TEXT,
    result         TEXT NOT NULL,
    raw            TEXT,
    detail         TEXT,
    transaction_id INTEGER
)
"""
LOG_RESULTS = ("성공", "중복", "파싱 실패", "인증 실패")
LOG_KEEP = 5000        # 최근 이 개수만 보관
LOG_RAW_MAX = 2000     # 원문 저장 길이 상한


def _now():
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _connect():
    conn = sqlite3.connect(config.LEDGER_DB)
    conn.row_factory = sqlite3.Row
    return conn


def normalize_raw(text):
    """같은 알림이 줄바꿈/공백 차이로 다르게 보이지 않게 정리."""
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def init_db():
    with closing(_connect()) as conn:
        conn.execute(SCHEMA)
        conn.execute(LOG_SCHEMA)
        conn.commit()


def ping():
    """DB가 열리고 읽히는지."""
    try:
        with closing(_connect()) as conn:
            conn.execute("SELECT 1").fetchone()
        return True
    except sqlite3.Error:
        return False


def log_ingest(endpoint, result, raw=None, detail=None, transaction_id=None, at=None):
    """들어온 요청을 기록한다. 원문은 실패일 때만 넘기고, 길이를 잘라 저장한다."""
    if result not in LOG_RESULTS:
        raise ValueError(result)
    if raw is not None:
        raw = raw[:LOG_RAW_MAX]
    with closing(_connect()) as conn:
        cur = conn.execute(
            "INSERT INTO ingest_log (created_at, endpoint, result, raw, detail, transaction_id)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (at or _now(), endpoint, result, raw, detail, transaction_id))
        conn.execute("DELETE FROM ingest_log WHERE id <= ?", (cur.lastrowid - LOG_KEEP,))
        conn.commit()


def list_log(result=None, limit=50):
    """최신순."""
    sql, args = "SELECT * FROM ingest_log", []
    if result:
        sql += " WHERE result = ?"
        args.append(result)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with closing(_connect()) as conn:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]


def log_stats(hours=24):
    """최근 N시간 결과별 요청 수 {결과: 개수}."""
    since = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT result, COUNT(*) AS n FROM ingest_log WHERE created_at >= ?"
            " GROUP BY result", (since,)).fetchall()
        return {r["result"]: r["n"] for r in rows}


def _get(conn, tid):
    row = conn.execute("SELECT * FROM transactions WHERE id = ?", (tid,)).fetchone()
    return dict(row) if row else None


def get(tid):
    with closing(_connect()) as conn:
        return _get(conn, tid)


def insert(parsed, raw, category=None, confidence=None, source=None, model_version=None):
    """저장하고 (행, duplicate)를 돌려준다. 같은 raw면 기존 행과 True."""
    raw = normalize_raw(raw)
    with closing(_connect()) as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO transactions (raw, card, kind, amount, merchant, paid_at,"
            " category, confidence, source, confirmed, model_version, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
            (raw, parsed["card"], parsed["kind"], parsed["amount"], parsed["merchant"],
             parsed["paid_at"], category or config.UNCLASSIFIED, confidence, source,
             model_version, _now()),
        )
        conn.commit()
        duplicate = cur.rowcount == 0
        if duplicate:
            row = conn.execute("SELECT * FROM transactions WHERE raw = ?", (raw,)).fetchone()
            return dict(row), True
        return _get(conn, cur.lastrowid), False


def list_month(month):
    """month = 'YYYY-MM'. paid_at이 날짜만 있어도 앞 7글자로 거른다."""
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM transactions WHERE substr(paid_at, 1, 7) = ?"
            " ORDER BY paid_at DESC, id DESC", (month,)).fetchall()
        return [dict(r) for r in rows]


def set_category(tid, category):
    """사람이 수정: 그 거래는 confirmed=1/사람.
    같은 가맹점의 미확인 거래는 카테고리만 바꾸고 confirmed=0/기억 (가맹점이 빈 값이면 제외).
    없는 id면 None.
    """
    with closing(_connect()) as conn:
        row = _get(conn, tid)
        if not row:
            return None
        conn.execute(
            "UPDATE transactions SET category = ?, confirmed = 1, source = '사람',"
            " confidence = NULL WHERE id = ?", (category, tid))
        if row["merchant"]:
            conn.execute(
                "UPDATE transactions SET category = ?, source = '기억', confidence = NULL"
                " WHERE merchant = ? AND confirmed = 0 AND id <> ?",
                (category, row["merchant"], tid))
        conn.commit()
        return _get(conn, tid)


def labeled():
    """사람이 확인한 거래 (학습 데이터)."""
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM transactions WHERE confirmed = 1 ORDER BY id").fetchall()
        return [dict(r) for r in rows]


def known_category(merchant):
    """사람이 확인한 적 있는 가맹점의 가장 최근 카테고리. 없으면 None."""
    if not merchant:
        return None
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT category FROM transactions WHERE merchant = ? AND confirmed = 1"
            " ORDER BY id DESC LIMIT 1", (merchant,)).fetchone()
        return row["category"] if row else None
