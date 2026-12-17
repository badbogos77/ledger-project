# 똑똑한 가계부 ROADMAP

> 안드로이드 카드 결제 알림 → 자동 저장 → ML 카테고리 분류 → 고치면 재학습되는 가계부.
> 이후 구독 찾기, 이상 결제 감지, 월말 지출 예측까지 붙인다.
> 이 문서는 Claude Code로 **한 Phase씩** 진행하기 위한 계획서다. 끝난 작업은 체크박스를 `[x]`로 바꾼다.

## 1. 기술 결정 (바꾸려면 여기부터 수정)

| 영역           | 선택                               | 이유                                                          |
| -------------- | ---------------------------------- | ------------------------------------------------------------- |
| 언어           | Python 3.11+                       | ML·백엔드 한 언어로                                           |
| 웹             | FastAPI + Uvicorn                  | 검증·문서 자동, 손글씨 프로젝트와 동일                        |
| DB             | SQLite (`sqlite3` 표준 라이브러리) | 설치 없음. 나중에 PostgreSQL로 옮길 수 있게 SQL은 표준 문법만 |
| ML             | scikit-learn                       | 데이터가 작아서 충분                                          |
| 실험·모델 관리 | MLflow 3.x (로컬 서버 :5000)       | 버전, `@champion` 별칭                                        |
| 화면           | HTML + 바닐라 JS 한 파일           | 프레임워크 학습 부담 없이                                     |
| 테스트         | pytest + FastAPI TestClient        | 외부 서버 없이 테스트                                         |
| 휴대폰 연동    | MacroDroid (알림 → HTTP POST)      | 코딩 없이 안드로이드 알림 전달                                |

포트: MLflow `5000`, FastAPI `8000`.

---

## 2. 목표 구조

```
ledger/
├── ROADMAP.md, CLAUDE.md, README.md
├── requirements.txt, pytest.ini, .gitignore, .env.example
├── make_seed.py              # 처음 학습 데이터
├── train.py                  # 분류 모델 학습 → 등록 → champion 비교
├── jobs/                     # Phase 6~9 배치 작업
│   ├── retrain.py
│   ├── subscriptions.py
│   ├── anomaly.py
│   └── forecast.py
├── data/
│   ├── seed.csv
│   └── sample_messages.txt   # 개인정보 가린 실제 알림 예시
├── ledger/                   # 핵심 로직 (웹과 분리)
│   ├── parser.py
│   ├── db.py
│   ├── classifier.py
│   └── config.py             # 환경 변수 한곳에서
├── app/
│   ├── main.py
│   └── static/index.html
└── tests/
```

**원칙:** `ledger/`는 FastAPI를 모른다. `app/`은 HTTP만 다루고 `ledger/`를 부른다. 그래서 `train.py`와 `jobs/`도 같은 코드를 쓸 수 있다.

---

## 3. 데이터 모델

### transactions (Phase 2)

| 컬럼          | 타입        | 설명                                |
| ------------- | ----------- | ----------------------------------- |
| id            | INTEGER PK  |                                     |
| raw           | TEXT UNIQUE | 알림 원문. 같은 알림 중복 저장 방지 |
| card          | TEXT        | 카드사                              |
| kind          | TEXT        | 승인 / 취소                         |
| amount        | INTEGER     | 원. 취소는 음수                     |
| merchant      | TEXT        | 가맹점                              |
| paid_at       | TEXT        | ISO `2026-12-01T08:31`              |
| category      | TEXT        |                                     |
| confidence    | REAL        | 모델 확신도 0~1                     |
| source        | TEXT        | `모델` / `기억` / `사람`            |
| confirmed     | INTEGER     | 1 = 사람이 확인 (학습 데이터)       |
| model_version | TEXT        | 예측한 모델 버전                    |
| created_at    | TEXT        |                                     |

### 이후 추가

| 테이블        | Phase | 용도                                                        |
| ------------- | ----- | ----------------------------------------------------------- |
| ingest_log    | 5     | 들어온 요청 전부(성공·실패·사유). 파서 고장 감지            |
| model_runs    | 6     | 재학습 기록: 날짜, 데이터 수, 새 f1, champion f1, 교체 여부 |
| subscriptions | 7     | 가맹점, 금액, 주기, 다음 예상일                             |
| alerts        | 8     | 이상 결제: 거래 id, 점수, 이유, 확인 여부                   |
| budgets       | 9     | 카테고리별 월 예산                                          |

---

## 4. API 목록 (최종)

모든 `/api/*`는 `X-Token` 헤더 필요.

| 메서드    | 경로                       | Phase | 설명                              |
| --------- | -------------------------- | ----- | --------------------------------- |
| GET       | `/`                        | 4     | 웹 화면                           |
| POST      | `/api/ingest`              | 2     | JSON `{"text": ...}`              |
| POST      | `/api/ingest-text`         | 2     | 본문 그대로 (휴대폰용)            |
| GET       | `/api/transactions?month=` | 2     | 목록 + 카테고리 합계              |
| PATCH     | `/api/transactions/{id}`   | 2     | 카테고리 수정 → confirmed         |
| GET       | `/api/meta`                | 3     | 카테고리 목록, 모델 버전          |
| POST      | `/api/reload`              | 3     | champion 다시 불러오기            |
| GET       | `/api/health`              | 5     | 상태 (모델 버전, DB, 최근 실패율) |
| GET       | `/api/stats/model`         | 6     | 재학습 기록, 확인 필요 비율       |
| GET       | `/api/subscriptions`       | 7     | 정기 결제 목록                    |
| GET/PATCH | `/api/alerts`              | 8     | 이상 결제 목록, 확인 처리         |
| GET       | `/api/forecast?month=`     | 9     | 월말 예상 지출                    |
| PUT       | `/api/budgets`             | 9     | 예산 설정                         |

---

## Phase 0. 준비

**목표:** 빈 폴더를 실행 가능한 프로젝트 뼈대로 만든다.

- [x] Git 저장소 초기화, `.gitignore` (`.venv/`, `*.db`, `mlartifacts/`, `mlruns/`, `.env`)
- [x] `requirements.txt`: `mlflow==3.18.0 scikit-learn pandas fastapi uvicorn httpx pytest`
- [x] `pytest.ini`에 `pythonpath = .`
- [x] `ledger/config.py`: `LEDGER_DB`, `LEDGER_TOKEN`, `MLFLOW_TRACKING_URI`를 환경 변수에서 읽기 (기본값 포함)
- [x] `.env.example` 작성 (실제 `.env`는 커밋 금지)
- [x] 2장의 폴더 구조를 빈 파일로 만들기
- [x] `README.md`에 실행 방법 (Windows PowerShell / macOS 둘 다)

**완료 기준:** `pytest` 실행 시 "no tests ran" 외 오류 없음.

**배울 것:** 환경 변수로 설정 분리, 비밀 값을 코드에서 빼는 습관.

---

## Phase 1. 카드 알림 파서 (ML 없음)

**목표:** 알림 문장 → `카드, 승인/취소, 금액, 가맹점, 시간`.

- [ ] 내 휴대폰에서 실제 카드 알림 **10개 이상** 복사 (승인, 취소, 여러 줄 형식 포함) — 저장소의 샘플 13개는 모두 가상 예시(실제 알림은 `data/*.local.txt`로 로컬에만 보관, 커밋 금지). 실제 알림 추가 필요
- [x] 이름·카드번호 일부를 가려서 `data/sample_messages.txt`에 저장 (빈 줄로 구분)
- [x] **테스트 먼저**: 각 예시마다 기대값을 적은 `tests/test_parser.py`
- [x] `ledger/parser.py`
  - [x] 승인/취소 판단, 취소는 금액 음수
  - [x] 금액: 첫 번째 `숫자원` (누적 금액과 헷갈리지 않게)
  - [x] 가맹점: 시간 뒤 첫 덩어리, `누적/잔액/한도` 앞까지
  - [x] 연도 추정: 알림의 월이 이번 달보다 크면 작년
  - [x] 카드 결제가 아니면 `None` (인증번호, 광고 등)
- [ ] 카드사별 형식이 많이 다르면 카드사별 함수로 나누기

**완료 기준:** 내 실제 알림 전부 통과 + 카드 결제가 아닌 문자 3개는 `None`.

**배울 것:** 정답이 문장 안에 있는 값은 규칙으로. ML은 답이 문장에 없는 것에만.

---

## Phase 2. 저장과 API

**목표:** 알림을 HTTP로 받아 SQLite에 저장. 분류는 아직 `미분류`.

- [x] `ledger/db.py`: 3장의 `transactions` 테이블, `insert`, `list_month`, `set_category`, `labeled`, `known_category`
- [x] 같은 `raw`는 한 번만 저장 (UNIQUE) → 응답에 `duplicate: true`
- [x] `app/main.py`
  - [x] 토큰 검사 (`Depends`), 틀리면 401
  - [x] `POST /api/ingest` (JSON)
  - [x] `POST /api/ingest-text` (본문 그대로. 줄바꿈·따옴표가 있어도 깨지지 않게)
  - [x] `GET /api/transactions?month=YYYY-MM`: 목록 + 카테고리 합계 + 총합 (취소 반영)
  - [x] `PATCH /api/transactions/{id}`: 카테고리 수정 → `confirmed=1`, **같은 가맹점의 미확인 거래도 함께 변경**
- [x] 테스트는 임시 DB 사용 (`tmp_path` + `monkeypatch`)

**완료 기준:** 토큰 없음 401 / 중복 / 카드 아님 422 / 수정 / 월 합계(승인+취소=0) / 여러 줄 본문 테스트 통과.

**배울 것:** 중복 방지(멱등성), 인증 의존성, 테스트용 DB 분리.

---

## Phase 3. 분류 모델 v1 + MLflow

**목표:** 가맹점 → 카테고리. 가장 좋은 버전에 `@champion`.

카테고리(고정): `식비, 카페, 편의점·마트, 교통, 쇼핑, 생활·통신, 의료, 문화·여가`

- [x] `make_seed.py`: 브랜드 이름 + **업종 단어가 들어간 이름**("○○약국", "○○주유소") → `data/seed.csv` (약 300개)
- [x] `train.py`
  - [x] 데이터 = seed + `confirmed=1` 거래 (같은 가맹점은 내 것이 우선)
  - [x] 후보 4개 이상: `TfidfVectorizer(analyzer="char_wb", ngram_range=(1,3))` + LogisticRegression / MultinomialNB
  - [x] 지표: accuracy, **f1_macro**
  - [x] 모두 `ledger-category` 모델로 등록
  - [x] **기존 champion을 이번 테스트 데이터로 다시 평가** → 새 최고가 더 좋을 때만 `@champion` 이동
- [x] `ledger/classifier.py`: MLflow 주소 설정 → `models:/ledger-category@champion` 불러오기, `predict_proba`로 확신도
- [x] `ingest`: ① 확인한 적 있는 가맹점이면 기억(`source=기억`) ② 아니면 모델 ③ 모델이 없으면 `미분류`로라도 저장
- [x] `GET /api/meta`, `POST /api/reload`

**완료 기준:** `python train.py` 두 번 실행 → 두 번째는 `@champion 유지`. 서버 재시작 없이 `/api/reload`로 새 버전 적용.

**배울 것:** 텍스트를 숫자로 바꾸기(n-gram TF-IDF), 데이터가 바뀔 때 공정한 비교, 모델 핫 리로드.

---

## Phase 4. 웹 화면

**목표:** 붙여넣기, 월별 요약, 카테고리 수정이 되는 한 페이지.

- [ ] 토큰 입력 (브라우저에 기억, 저장 실패해도 동작)
- [ ] 알림 붙여넣기 → 여러 개 한 번에 등록 → `등록 N · 중복 N · 실패 N`
- [ ] 월 선택, 카테고리별 막대, 총합
- [ ] 거래 표: 카테고리 드롭다운으로 수정, 확신도 50% 미만 + 미확인 행은 강조
- [ ] 모델 버전 표시 + [모델 새로고침]
- [ ] 가맹점 이름은 `textContent`로 넣기 (HTML 주입 방지)
- [ ] 휴대폰 화면에서도 보이게 (좁은 화면)

**완료 기준:** `sample_messages.txt` 붙여넣기 → 수정 → 재학습 → 새로고침까지 브라우저로 한 바퀴.

---

## Phase 5. 안드로이드 연결

**목표:** 결제하면 몇 초 안에 가계부에 자동 기록.

- [x] `uvicorn app.main:app --host 0.0.0.0 --port 8000`
- [ ] PC IP 확인, 방화벽 허용, 휴대폰 브라우저로 접속 확인
- [ ] MacroDroid: 트리거 = **카드사 앱 알림만** (또는 카드사 번호 SMS) / 동작 = HTTP POST `/api/ingest-text`, 헤더 `X-Token`, 본문 = 알림 텍스트
- [x] `ingest_log` 테이블: 모든 요청의 시간, 결과(성공/중복/파싱 실패/인증 실패), 원문(실패 시)
- [x] `GET /api/health`: 모델 버전, 최근 24시간 요청 수, 파싱 실패율
- [ ] 파싱 실패 원문을 웹에서 보고 → 테스트에 추가 → 파서 수정하는 흐름

**완료 기준:** 실제 결제 3건이 자동으로 들어옴. 일부러 이상한 문자를 보내면 `ingest_log`에 실패로 남음.

**배울 것:** 웹훅, 실패를 기록해 두는 습관(관측 가능성). 파싱 실패율 증가 = 입력 데이터 변화의 신호.

---

## Phase 6. MLOps 순환 강화

**목표:** "고치기 → 재학습 → 비교 → 교체"를 기록이 남는 자동 작업으로.

- [ ] `jobs/retrain.py`: `train.py` 로직 실행 → `model_runs`에 결과 기록 → 교체됐으면 `/api/reload` 호출
- [ ] 새로 확인한 데이터가 **N개(예: 20개) 미만이면 건너뛰기**
- [ ] 평가 데이터 분리: seed 테스트 점수와 **내 거래로만 만든 테스트 점수**를 따로 기록 (seed끼리 비슷한 이름이라 점수가 부풀 수 있음)
- [ ] 주 1회 자동 실행: Windows 작업 스케줄러 또는 cron (README에 방법)
- [ ] `GET /api/stats/model` + 웹에 작은 표: 날짜별 f1, 데이터 수, 교체 여부, "확인 필요" 비율 추이
- [ ] 롤백 방법을 README에 (MLflow에서 별칭을 예전 버전으로 → reload)

**완료 기준:** 재학습 기록이 3회 이상 쌓이고 웹에서 추이가 보임.

**배울 것:** CT(지속 학습), 모델 레지스트리 운영, 오프라인 평가와 실제 성능의 차이.

---

## Phase 7. 구독(정기 결제) 찾기

**목표:** "매달 13,500원 넷플릭스" 같은 정기 결제 자동 발견. **2~3달 데이터 필요.**

- [ ] v1 규칙: 같은 가맹점, 금액 차이 10% 이내, 간격 25~35일이 2회 이상 → 구독
- [ ] v2 ML: 거래를 (가맹점, 금액, 날짜 간격) 특징으로 만들어 DBSCAN 군집 → v1과 결과 비교
- [ ] `subscriptions` 저장: 다음 예상 결제일, 월 합계
- [ ] 웹: 구독 목록, "다음 결제 3일 전" 표시, 금액이 오르면 표시

**완료 기준:** 내 실제 구독이 목록에 뜨고, 잘못 잡힌 것은 숨기기 가능.

**배울 것:** 규칙 기반 → 비지도 학습으로 발전시키는 과정, 특징(feature) 설계.

---

## Phase 8. 이상 결제 감지

**목표:** "평소와 다른 결제" 알림. **1~2달 데이터 필요.**

- [ ] 특징: 금액(로그), 시간대, 요일, 카테고리, 가맹점 첫 등장 여부, 같은 날 같은 금액 반복
- [ ] 모델: IsolationForest → MLflow에 `ledger-anomaly`로 등록, 별도 `@champion`
- [ ] ingest 시 점수 계산 → 기준 넘으면 `alerts` 저장 + 이유 문장 ("평소 카페 결제보다 5배 큼")
- [ ] 규칙도 함께: 1분 안에 같은 금액 2회(중복 결제 의심)
- [ ] (선택) 휴대폰 푸시: ntfy 같은 푸시 서비스나 MacroDroid 웹훅 트리거로 알림 받기
- [ ] 웹: 경고 목록, "정상이었음" 표시 → 다음 학습에서 반영

**완료 기준:** 일부러 평소와 다른 큰 금액·새벽 결제를 넣으면 경고가 뜸. 평소 결제는 경고 없음.

**배울 것:** 정답 라벨이 없는 문제, 기준값(threshold) 정하기, 오탐과 미탐의 균형.

---

## Phase 9. 월말 지출 예측 + 예산

**목표:** "이대로면 이번 달 182만 원, 예산 대비 +12%". **3달 이상 데이터 필요.**

- [ ] v1: 이번 달 누적 ÷ 지난 날짜 × 이달 일수 (기준선)
- [ ] v2: 일별 지출 + 요일 + 월초/월말 + 구독 예정액 → 회귀 모델, 기준선과 오차(MAE) 비교
- [ ] 지난달에 대해 백테스트: 매일 예측했다면 얼마나 맞았나
- [ ] MLflow `ledger-forecast` 등록
- [ ] `budgets` 테이블, 카테고리별 예산 대비 진행률 막대
- [ ] 예산 80% 넘으면 경고

**완료 기준:** 지난달 백테스트에서 v2가 v1보다 MAE가 작을 때만 v2 사용.

**배울 것:** 시계열 데이터 나누기(미래 데이터를 학습에 쓰지 않기), 기준선 모델의 중요성.

---

## Phase 10. 운영 (선택)

- [ ] GitHub Actions: push마다 `pytest`
- [ ] Docker Compose: `mlflow` + `api` 두 서비스, DB와 모델 파일은 볼륨
- [ ] 매일 `ledger.db`, `mlflow.db`, `mlartifacts/` 백업 (최근 7개 보관)
- [ ] 집 밖에서 접속: 공유기 포트 개방 대신 Cloudflare Tunnel + HTTPS + 토큰
- [ ] 입력 변화 감시: 주간 파싱 실패율, 확신도 평균, 새 가맹점 비율을 기록하고 급변하면 경고

---

## Phase 11. 다음 프로젝트로 연결 (선택, RAG 예고)

- [ ] 확신도가 낮은 가맹점은 LLM에게 카테고리 추천받기 (사람이 최종 확인)
- [ ] 자연어 질문: "지난달 카페에 얼마 썼어?" → SQL로 변환해 답하기
- [ ] 이 경험을 **실거래가 예측 → RAG** 프로젝트로 이어가기

---

## 5. 지난번에 겪은 함정 (Claude Code에도 알려줄 것)

| 함정                               | 증상                                         | 해결                                                 |
| ---------------------------------- | -------------------------------------------- | ---------------------------------------------------- |
| 브랜드 이름만으로 학습             | 정확도 32%                                   | 업종 단어가 든 이름 추가 → 76%. 확인한 가맹점은 기억 |
| 웹 서버가 MLflow 주소를 모름       | 모델 못 불러옴, 전부 미분류                  | `classifier.py`에서 `MLFLOW_TRACKING_URI` 설정       |
| 모델이 없으면 앱이 죽음            | 시작 실패                                    | 모델 로딩 실패해도 `미분류`로 저장되게               |
| 데이터가 바뀌는데 예전 점수와 비교 | 잘못된 champion 교체                         | 기존 champion을 새 테스트로 재평가                   |
| 알림 본문을 JSON에 넣음            | 줄바꿈·따옴표로 깨짐                         | `/api/ingest-text`로 본문 그대로                     |
| 같은 가맹점 하나만 수정            | 다른 행은 여전히 틀림                        | 같은 가맹점 미확인 거래 함께 변경                    |
| `pkill -f uvicorn`                 | MLflow 서버까지 꺼짐 (MLflow도 uvicorn 사용) | 프로세스를 정확히 지정해서 종료                      |
| seed끼리 비슷한 이름               | 점수가 실제보다 높음                         | 내 거래로만 만든 테스트 점수 따로 보기               |

---

## 6. 진행 기록

| 날짜 | Phase | 한 일 / 배운 것 |
| ---- | ----- | --------------- |
|      |       |                 |
| 2026-12-16 | 0, 1 | 뼈대 생성. 규칙 기반 파서(KB국민 3개 샘플, 12 테스트 통과). 미완: 실제 알림 10개+, 카드사별 형식, 카드 아닌 실제 문자 3개 |
| 2026-12-16 | 2 | db.py + FastAPI 4개 API, 테스트 28개 통과. 같은 가맹점 일괄 변경은 카테고리만(confirmed=0, source=기억), 카테고리/토큰 검증 추가. 배움: config를 모듈 속성으로 읽어야 monkeypatch가 먹음 |
| 2026-12-16 | 3 | seed 371개 + 후보 4개(f1_macro 0.69~0.72, seed 기준이라 부풀려진 값). train.py 2회 실행 → 2회차 @champion 유지, 서버 재시작 없이 /api/reload로 v2→v8 적용 확인. 배움: Windows에서 MLflow 서버는 --workers 1이 안정적(기본값은 워커가 죽어 등록 실패), 모델 등록 4개에 3분 |
| 2026-12-16 | 4 | app/static/index.html(한 파일) + GET /. 자동 테스트와 JS 문법 검사만 통과, 브라우저 한 바퀴(붙여넣기→수정→재학습→새로고침)는 사용자 확인 대기 → 체크박스는 확인 후 [x] |
| 2026-12-16 | 5 | ingest_log(최근 5000건 보관, 인증 실패는 원문 없이 IP만) + /api/health + /api/ingest-log + 웹 상태줄/실패 원문. 테스트 67개 통과, LAN IP(192.168.50.172)로 정상/중복/이상문자/틀린토큰 실검증. 미완: 방화벽·휴대폰 접속·MacroDroid·실제 결제 3건(사용자 확인 대기). 배움: 네트워크가 Public이면 방화벽 허용 필요, WSL 가상 어댑터 IP와 Wi-Fi IP를 헷갈리지 말 것 |
