# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 프로젝트

안드로이드 카드 결제 알림(MacroDroid가 HTTP POST) → 규칙 파서 → SQLite 저장 → scikit-learn 카테고리 분류(MLflow `@champion`) → 사람이 고치면 재학습되는 가계부. 한국어 프로젝트이며 코드 주석, 커밋 메시지, 문서는 한국어를 쓴다. 진행 계획과 체크박스는 `ROADMAP.md`가 기준이고, **한 번에 한 Phase씩** 진행한다(현재 Phase 0~5 구현, Phase 6 이후와 `jobs/*.py`는 빈 파일).

## 명령어 (Windows PowerShell, 프로젝트 `.venv` 사용)

```powershell
.\.venv\Scripts\python.exe -m pytest -q                     # 전체 (test_train.py 때문에 2~3분)
.\.venv\Scripts\python.exe -m pytest tests/test_parser.py -q # 빠른 테스트 (MLflow 안 씀)
.\.venv\Scripts\python.exe -m pytest tests/test_api.py::test_duplicate -q   # 단일 테스트

# MLflow 서버: Windows에서는 --workers 1 필수 (기본 워커 수는 워커가 죽어 모델 등록이 끊김)
.\.venv\Scripts\mlflow.exe server --backend-store-uri sqlite:///mlflow.db --artifacts-destination ./mlartifacts --port 5000 --workers 1
$env:LEDGER_TOKEN="토큰"; .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
.\.venv\Scripts\python.exe make_seed.py   # data/seed.csv 재생성 (결정적)
.\.venv\Scripts\python.exe train.py       # 후보 4개 학습/등록 → champion 비교 (약 3분)
```

린터/포매터 설정은 없다. `.env`는 자동으로 읽지 않으므로 환경 변수로 직접 설정한다(`ledger/config.py`).

## 아키텍처

**원칙: `ledger/`는 FastAPI를 모른다.** `app/`은 HTTP·인증만 다루고 `ledger/`를 호출한다. 그래서 `train.py`와 `jobs/`가 같은 코드를 쓴다.

- `ledger/parser.py` — `parse(text, now=None) -> dict | None`. 카드 결제가 아니면 `None`. 취소는 금액 음수. 시간 없는 알림은 `paid_at`이 날짜만(`2026-12-04`), 있으면 `2026-12-08T20:15`. 연도는 알림의 월이 `now`의 월보다 크면 작년.
- `ledger/db.py` — `sqlite3` 직접 사용, SQL은 표준 문법만. 호출마다 연결을 열고 경로를 `config.LEDGER_DB`에서 읽는다. `transactions`(`raw UNIQUE`로 중복 방지)와 `ingest_log`(최근 5000건 보관) 두 테이블.
- `ledger/classifier.py` — 모듈 전역에 모델 하나를 들고 있다. `reload()`는 실패해도 예외를 던지지 않고 기존 모델을 유지한다. `predict()`도 실패하면 `None`.
- `train.py` — seed + `confirmed=1` 거래(같은 가맹점은 내 것 우선) → 고정 `random_state` 분할 → 후보 4개를 모두 `ledger-category`로 등록 → **기존 champion을 이번 테스트 세트로 다시 평가**해서 새 최고가 *엄격히* 더 좋을 때만 `@champion` 이동.
- `app/main.py` — 모든 `/api/*`는 `X-Token` 필요(`GET /`만 예외). 인증 실패는 ingest 경로에서만 `ingest_log`에 기록. `app/static/index.html`은 CSS+JS가 한 파일이고 서버 문자열은 `textContent`로만 넣는다(`innerHTML` 금지, `tests/test_web.py`가 검사).

### 분류 흐름 (`app/main.py`의 `_classify`)
확인한 적 있는 가맹점 → `source='기억'`(확신도 1.0) → 아니면 모델 `source='모델'` → 모델이 없거나 가맹점이 비어 있으면 `미분류`로 저장. 모델 로딩 실패가 ingest를 막으면 안 된다.

### 수정 흐름 (`db.set_category`)
`PATCH`는 그 거래를 `confirmed=1, source='사람'`으로, 같은 가맹점의 *미확인* 거래는 카테고리만 바꾸고 `confirmed=0, source='기억'`으로 둔다(학습 데이터 중복 방지). 가맹점이 빈 문자열이면 전파하지 않는다.

## 테스트에서 알아둘 점

- DB 경로와 토큰은 **`config.LEDGER_DB`처럼 모듈 속성으로 읽어야** `monkeypatch`가 먹는다(`from ledger.config import LEDGER_DB`로 가져오면 import 시점에 고정됨). `tests/conftest.py`의 `tmp_db`, `no_model`, `client`, `mlflow_env` 픽스처를 쓴다.
- `no_model`은 `classifier.reload/predict` 상태를 비워 MLflow 서버에 접속하지 않게 한다. `mlflow_env`는 서버 없이 임시 sqlite 추적 저장소를 쓴다(그래서 `test_train.py`가 느리다).
- `data/sample_messages.txt`는 빈 줄로 구분한 알림 13개이고 **모두 가상 값**이다. `tests/test_parser.py`의 `EXPECTED`가 순서대로 대응하므로 샘플을 추가하면 기대값도 같은 순서로 추가한다. `test_api.py` 등은 앞 3개(`[:3]`)만 쓴다.
- **실제 카드 알림은 커밋하지 않는다.** 로컬 전용 `data/*.local.txt`에만 두고(`.gitignore`로 제외), 저장소는 공개 상태다.

## 알려진 함정 (ROADMAP 5장 요약)

- `pkill -f uvicorn` 금지: MLflow 서버도 uvicorn을 쓴다. 띄운 프로세스를 PID로 종료한다.
- 웹 서버 프로세스는 MLflow 주소를 모르므로 `classifier.py`가 `config.MLFLOW_TRACKING_URI`를 직접 설정한다.
- 알림 본문은 JSON이 아니라 `/api/ingest-text`로 그대로 보낸다(줄바꿈·따옴표 깨짐 방지).
- seed 데이터끼리 이름이 비슷해 점수(f1 약 0.7)가 실제보다 높다. 내 거래만으로 만든 테스트 점수는 Phase 6에서 따로 본다.
- Git: 이 저장소의 커밋 작성자는 GitHub noreply 주소(`--local` 설정)다. 개인 이메일로 push하면 GH007로 거부된다.
