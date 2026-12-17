# 똑똑한 가계부

카드 결제 알림 → 자동 저장 → ML 카테고리 분류. 계획은 `ROADMAP.md` 참고.

## 설치

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
$env:LEDGER_TOKEN = "내가-정한-토큰"   # 환경 변수는 세션마다 설정
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
export LEDGER_TOKEN="내가-정한-토큰"
```

`.env`는 커밋하지 않는다. 앱은 `.env`를 자동으로 읽지 않으므로 위처럼 환경 변수로 설정한다.

## 테스트

```
pytest
```

## 실행

터미널 두 개를 쓴다. MLflow 서버를 먼저 띄운다.

```
# 1) MLflow 서버 (포트 5000). Windows에서는 워커 1개가 안정적이었다.
mlflow server --backend-store-uri sqlite:///mlflow.db --artifacts-destination ./mlartifacts --port 5000 --workers 1

# 2) 앱 (포트 8000)
uvicorn app.main:app --port 8000
```

PowerShell에서 토큰을 먼저 정한다: `$env:LEDGER_TOKEN = "내가-정한-토큰"`

## 휴대폰 연결 (Phase 5)

1. **토큰을 길고 무작위로 정한다.** 서버가 같은 Wi-Fi에 열리므로 토큰이 유일한 방어선이다. `change-me` 기본값은 쓰지 않는다.
2. **서버를 LAN에 연다:**
   ```
   $env:LEDGER_TOKEN="긴-무작위-토큰"
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
3. **PC의 Wi-Fi IP 확인:** `ipconfig`에서 *Wi-Fi* 어댑터의 IPv4 주소(예: `192.168.x.x`). `vEthernet (WSL…)` 같은 가상 어댑터 주소가 아니다.
4. **방화벽 허용** (관리자 PowerShell). **집 와이파이를 Private으로 바꾸고, 규칙도 Private에서만 적용한다:**
   ```
   Set-NetConnectionProfile -InterfaceAlias "Wi-Fi" -NetworkCategory Private
   New-NetFirewallRule -DisplayName "ledger-8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -RemoteAddress LocalSubnet -Profile Private
   ```
   - Windows는 네트워크마다 프로필을 따로 기억한다. 집은 Private, 카페 같은 다른 와이파이는 Public으로 남아서 그곳에서는 이 규칙이 적용되지 않는다.
   - **`-Profile Any`는 쓰지 않는다.** 공용 와이파이에 연결한 채 서버가 켜져 있으면 같은 와이파이의 낯선 사람이 8000 포트에 접속을 시도할 수 있고, 그때는 토큰만이 방어선이다.
   - 같은 공유기를 다른 사람과 함께 쓰는 환경(기숙사, 쉐어하우스 등)이면 `-RemoteAddress LocalSubnet` 대신 휴대폰 IP(공유기에서 고정 할당)를 적는다.
   - 쓰지 않을 때는 서버를 끄고, 필요 없어지면 `Remove-NetFirewallRule -DisplayName "ledger-8000"`로 규칙을 지운다.
   - 통신은 HTTP(암호화 없음)라서 신뢰할 수 있는 와이파이에서만 쓴다. 공유기에서 8000 포트를 외부로 포트포워딩하지 않는다. 집 밖 접속과 HTTPS는 Phase 10.
5. **휴대폰 브라우저**에서 `http://<PC IP>:8000` 이 열리는지 확인한다(PC와 같은 Wi-Fi).
6. **MacroDroid 매크로:**
   - 트리거: *알림 수신* → 카드사 앱만 선택 (또는 카드사 번호의 SMS 수신)
   - 동작: *HTTP 요청* → 방식 POST, URL `http://<PC IP>:8000/api/ingest-text`, 헤더 `X-Token: <토큰>`, 본문 형식 text/plain, 본문 = 알림 텍스트(매직 텍스트 목록에서 알림 *본문 전체*를 고른다)
   - 알림이 제목/본문으로 나뉘어 `KB국민카드OOOO승인` 첫 줄이 빠지면 파싱이 실패한다 → 웹 화면의 "파싱 실패 원문"에서 실제 모양을 확인한다.
7. **실패 원문 → 파서 수정:** 웹 화면 맨 아래 "파싱 실패 원문"에서 카드 결제 알림이 섞여 있으면 `data/sample_messages.txt`와 `tests/test_parser.py`에 추가하고 `ledger/parser.py`를 고친다. 상단 상태 줄의 실패율이 20%를 넘으면 붉게 표시된다.

주의: PC가 꺼져 있거나 다른 네트워크에 있으면 그 알림은 기록되지 않는다(재전송 없음). 집 밖 접속은 Phase 10.

## 모델 학습

```
python make_seed.py   # data/seed.csv 생성 (한 번)
python train.py       # 후보 4개 학습 → 등록 → @champion 비교
```

- `train.py`는 후보를 전부 `ledger-category`로 등록하므로 실행할 때마다 버전이 4개씩 쌓인다.
- 기존 `@champion`을 이번 테스트 데이터로 다시 평가해서, 새 최고가 **더 좋을 때만** 별칭을 옮긴다.
- 서버를 재시작하지 않고 새 모델을 적용: `POST /api/reload` (헤더 `X-Token`).
- MLflow 서버가 꺼져 있어도 앱은 뜨고, 거래는 `미분류`로 저장된다.
- 모델 등록은 PC에 따라 한 개에 몇 분씩 걸릴 수 있다.
