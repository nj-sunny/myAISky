"""경로, 위치, API 키 등 공통 설정."""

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

# SQLite DB 파일 (없으면 서버 시작 시 자동 생성)
DB_PATH = Path(os.getenv("MYAISKY_DB_PATH", BACKEND_DIR / "weather_logs.db"))

# 한국 표준시 (Windows에서도 tzdata 없이 동작)
KST = timezone(timedelta(hours=9), "KST")

# 기본 위치: 서울 시청 (위경도 + 기상청 격자 좌표)
LOCATION_NAME = "서울"
LAT, LON = 37.5665, 126.9780
KMA_NX, KMA_NY = 60, 127

# 외부 API
KMA_SERVICE_KEY = os.getenv("KMA_SERVICE_KEY", "")
KMA_NCST_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HTTP_TIMEOUT = 5
