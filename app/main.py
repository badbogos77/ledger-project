"""HTTP 계층. 규칙은 ledger/ 가 갖고, 여기서는 입출력과 인증만 다룬다."""
import hmac
import re
import warnings
from contextlib import asynccontextmanager
from datetime import datetime

from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ledger import classifier, config, db
from ledger.parser import parse


@asynccontextmanager
async def lifespan(_app):
    if config.LEDGER_TOKEN == config.DEFAULT_TOKEN:
        warnings.warn("LEDGER_TOKEN이 기본값(change-me)입니다. 환경 변수로 바꾸세요.")
    db.init_db()
    result = classifier.reload()  # 실패해도 앱은 뜬다 (미분류로 저장)
    if not result["loaded"]:
        warnings.warn(f"모델을 불러오지 못했습니다 → 미분류로 저장합니다: {result['error']}")
    yield


app = FastAPI(title="똑똑한 가계부", lifespan=lifespan)


INDEX_HTML = Path(__file__).parent / "static" / "index.html"


@app.get("/", include_in_schema=False)
def index():
    """화면 껍데기. 데이터가 없으므로 토큰 없이 제공 (데이터는 /api/* 가 토큰으로 보호)."""
    return FileResponse(INDEX_HTML, media_type="text/html; charset=utf-8")


INGEST_PATHS = ("/api/ingest", "/api/ingest-text")


def _log(*args, **kwargs):
    """기록 실패 때문에 본 요청이 실패하면 안 된다."""
    try:
        db.log_ingest(*args, **kwargs)
    except Exception as e:  # noqa: BLE001
        warnings.warn(f"ingest_log 기록 실패: {e}")


def require_token(request: Request, x_token: str | None = Header(default=None)):
    expected = config.LEDGER_TOKEN.encode()
    if x_token is None or not hmac.compare_digest(x_token.encode(), expected):
        if request.url.path in INGEST_PATHS:  # 원문은 저장하지 않고 접속 IP만
            ip = request.client.host if request.client else "?"
            _log(request.url.path, "인증 실패", detail=f"ip={ip}")
        raise HTTPException(status_code=401, detail="invalid token")


class IngestBody(BaseModel):
    text: str


class CategoryBody(BaseModel):
    category: str


def _classify(merchant):
    """① 확인한 적 있는 가맹점 → 기억 ② 모델 ③ (없으면) 미분류."""
    if not merchant:
        return {}
    known = db.known_category(merchant)
    if known and known != config.UNCLASSIFIED:
        return {"category": known, "confidence": 1.0, "source": "기억"}
    pred = classifier.predict(merchant)
    if pred:
        category, confidence, version = pred
        return {"category": category, "confidence": confidence, "source": "모델",
                "model_version": version}
    return {}


def _ingest(text, endpoint):
    parsed = parse(text)
    if parsed is None:
        _log(endpoint, "파싱 실패", raw=text)  # 파서 고장 감지용: 원문을 남긴다
        raise HTTPException(status_code=422, detail="카드 결제 알림이 아닙니다")
    row, duplicate = db.insert(parsed, text, **_classify(parsed["merchant"]))
    _log(endpoint, "중복" if duplicate else "성공", transaction_id=row["id"])
    return {"duplicate": duplicate, "transaction": row}


@app.post("/api/ingest", dependencies=[Depends(require_token)])
def ingest(body: IngestBody):
    return _ingest(body.text, "/api/ingest")


@app.post("/api/ingest-text", dependencies=[Depends(require_token)])
async def ingest_text(request: Request):
    raw = (await request.body()).decode("utf-8", errors="replace")
    return _ingest(raw, "/api/ingest-text")


@app.get("/api/health", dependencies=[Depends(require_token)])
def health():
    by_result = db.log_stats(24)
    ok, dup, fail = (by_result.get(k, 0) for k in ("성공", "중복", "파싱 실패"))
    handled = ok + dup + fail  # 인증 실패는 입력 변화가 아니라 접근 문제라 제외
    return {
        "model_version": classifier.current_version(),
        "model_loaded": classifier.is_loaded(),
        "db_ok": db.ping(),
        "requests_24h": sum(by_result.values()),
        "parse_failures_24h": fail,
        "parse_failure_rate": (fail / handled) if handled else None,
        "by_result": by_result,
    }


@app.get("/api/ingest-log", dependencies=[Depends(require_token)])
def ingest_log(result: str | None = Query(default=None),
               limit: int = Query(default=50, ge=1, le=200)):
    if result is not None and result not in db.LOG_RESULTS:
        raise HTTPException(status_code=422, detail="result는 " + "/".join(db.LOG_RESULTS))
    return {"items": db.list_log(result, limit)}


@app.get("/api/transactions", dependencies=[Depends(require_token)])
def transactions(month: str | None = Query(default=None)):
    month = month or datetime.now().strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=422, detail="month는 YYYY-MM 형식")
    rows = db.list_month(month)
    by_category = {}
    for r in rows:
        by_category[r["category"]] = by_category.get(r["category"], 0) + r["amount"]
    return {"month": month, "transactions": rows,
            "by_category": by_category, "total": sum(by_category.values())}


@app.get("/api/meta", dependencies=[Depends(require_token)])
def meta():
    return {"categories": config.CATEGORIES, "unclassified": config.UNCLASSIFIED,
            "model_version": classifier.current_version(),
            "model_loaded": classifier.is_loaded()}


@app.post("/api/reload", dependencies=[Depends(require_token)])
def reload_model():
    return classifier.reload()


@app.patch("/api/transactions/{tid}", dependencies=[Depends(require_token)])
def patch_transaction(tid: int, body: CategoryBody):
    if body.category not in config.CATEGORIES + [config.UNCLASSIFIED]:
        raise HTTPException(status_code=422, detail="허용되지 않은 카테고리")
    row = db.set_category(tid, body.category)
    if row is None:
        raise HTTPException(status_code=404, detail="없는 거래")
    return row
