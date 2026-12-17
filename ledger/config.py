"""환경 변수 설정을 한곳에서 읽는다. 비밀 값은 코드에 두지 않는다."""
import os

LEDGER_DB = os.environ.get("LEDGER_DB", "ledger.db")
LEDGER_TOKEN = os.environ.get("LEDGER_TOKEN", "change-me")
MLFLOW_TRACKING_URI = os.environ.get("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000")

DEFAULT_TOKEN = "change-me"
UNCLASSIFIED = "미분류"
CATEGORIES = ["식비", "카페", "편의점·마트", "교통", "쇼핑", "생활·통신", "의료", "문화·여가"]
