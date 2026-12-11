"""경로, 위치, API 키 등 공통 설정.

비밀 값(기상청 인증키)은 코드에 넣지 않고 환경 변수에서 읽습니다.
프로젝트 루트의 .env 파일(git 제외)에 적어 두면 서버 시작 시 자동으로 불러옵니다.
"""

import os
from datetime import timedelta, timezone
from pathlib import Path

# 경로: 실행 위치와 무관하게 이 파일 기준 절대경로 사용
BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_DIR / "frontend"
STATIC_DIR = FRONTEND_DIR / "static"
IMAGES_DIR = FRONTEND_DIR / "images"
INDEX_HTML = FRONTEND_DIR / "index.html"
ENV_FILE = PROJECT_DIR / ".env"


def load_env_file(path: Path) -> None:
    """KEY=VALUE 형식의 .env 파일을 읽어 환경 변수로 등록 (이미 설정된 값은 유지)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file(ENV_FILE)

# SQLite DB 파일 (없으면 서버 시작 시 자동 생성)
DB_PATH = Path(os.getenv("MYAISKY_DB_PATH", BACKEND_DIR / "weather_logs.db"))

# 한국 표준시 (Windows에서도 tzdata 없이 동작)
KST = timezone(timedelta(hours=9), "KST")

# 관측 위치: 서울 (기상청 격자 좌표 + Open-Meteo 대체용 위경도)
LOCATION_NAME = os.getenv("MYAISKY_LOCATION", "서울")
KMA_NX = int(os.getenv("KMA_NX", "55"))
KMA_NY = int(os.getenv("KMA_NY", "127"))
LAT, LON = 37.5665, 126.9780

# 기상청 단기예보 조회서비스
KMA_SERVICE_KEY = os.getenv("KMA_SERVICE_KEY", "")
KMA_BASE_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0"

# 기상청 호출 실패 시 대체 소스
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

HTTP_TIMEOUT = 8

# 자동 수집 주기(분): 서버가 켜져 있는 동안 이 간격으로 기상청 데이터를 받아 DB에 적재
COLLECT_INTERVAL_MIN = int(os.getenv("COLLECT_INTERVAL_MIN", "10"))
# 같은 데이터를 너무 자주 부르지 않도록 하는 캐시 시간(초)
CACHE_TTL_SEC = int(os.getenv("WEATHER_CACHE_TTL_SEC", "300"))
