"""
myAISky - AI Weather & Agent Monitoring Dashboard

실행 (프로젝트 루트에서):
    run.bat
    또는  uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
    샌드박스/외부 접속:  uvicorn backend.main:app --host 0.0.0.0 --port 8000
"""

from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import database
from .agent_log import add_log, recent_logs
from .config import DB_PATH, IMAGES_DIR, INDEX_HTML, KST, STATIC_DIR
from .schemas import LogEntry, WeatherData, WeatherRecord
from .weather import get_current_weather


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.init_db()
    add_log("myAISky 에이전트 부팅 완료")
    add_log(f"SQLite 연결: {DB_PATH.name} (적재 {database.count_weather()}건)")
    add_log("24/7 Sandbox 모니터링 시작")
    yield


app = FastAPI(
    title="myAISky",
    description="AI Weather & Agent Monitoring Dashboard",
    lifespan=lifespan,
)

# 프론트엔드 정적 파일: /static/css, /static/js, /images/sky.jpg
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")


def save_weather(weather: WeatherData) -> WeatherRecord | None:
    """기온이 있는 데이터만 DB에 적재."""
    if weather.temperature is None:
        add_log("기온 데이터가 없어 DB 적재를 건너뜀", "WARN")
        return None
    record = database.insert_weather(weather.temperature, weather.condition)
    add_log(f"DB 적재 완료 (#{record.id}) - {record.temperature}℃, {record.condition}")
    return record


# ---------------------------------------------------------------------------
# 페이지
# ---------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(INDEX_HTML)


# ---------------------------------------------------------------------------
# 기상 데이터
# ---------------------------------------------------------------------------
@app.get("/api/weather", response_model=WeatherData)
def api_weather() -> WeatherData:
    """현재 기상 데이터를 JSON으로 반환 (DB에는 저장하지 않음)."""
    weather = get_current_weather()
    add_log(f"기상 데이터 조회 ({weather.source}) - {weather.temperature}℃, {weather.condition}")
    return weather


@app.post("/api/weather/logs", response_model=WeatherRecord, status_code=201)
def api_weather_log_create() -> WeatherRecord:
    """현재 기상 데이터를 받아와 SQLite에 1건 적재."""
    add_log("DB 적재 요청 수신", "ACTION")
    record = save_weather(get_current_weather())
    if record is None:
        raise HTTPException(status_code=502, detail="기상 데이터를 받아오지 못해 저장하지 않았습니다.")
    return record


@app.get("/api/weather/logs", response_model=list[WeatherRecord])
def api_weather_log_list(limit: int = Query(20, ge=1, le=500)) -> list[WeatherRecord]:
    """적재된 기상 기록을 최신순으로 조회."""
    return database.list_weather(limit)


@app.get("/api/weather/logs/{record_id}", response_model=WeatherRecord)
def api_weather_log_detail(record_id: int) -> WeatherRecord:
    record = database.get_weather(record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="해당 기록이 없습니다.")
    return record


# ---------------------------------------------------------------------------
# 에이전트 로그 / 수동 제어
# ---------------------------------------------------------------------------
@app.get("/api/logs", response_model=list[LogEntry])
def api_logs() -> list[LogEntry]:
    """AI 에이전트 로그 (최신순)."""
    return recent_logs()


@app.post("/api/sync", response_model=WeatherData)
def api_sync() -> WeatherData:
    """수동 데이터 동기화: 최신 기상 데이터를 받아오고 DB에도 적재."""
    add_log("수동 데이터 동기화 요청 수신", "ACTION")
    weather = get_current_weather()
    save_weather(weather)
    add_log(f"동기화 완료 - 출처: {weather.source}")
    return weather


@app.post("/api/report")
def api_report() -> dict:
    """현재 기상 데이터와 DB 적재 현황으로 텍스트 리포트 생성 (AI 리포트 연동 전 초안)."""
    add_log("리포트 생성 요청 수신", "ACTION")
    w = get_current_weather()
    temps = [h["temp"] for h in w.hourly_trend if h.get("temp") is not None]
    lines = [
        f"[myAISky 기상 리포트] {w.observed_at} · {w.location}",
        f"현재 {w.temperature}℃, {w.condition}, 습도 {w.humidity}%, 풍속 {w.wind_speed}m/s",
    ]
    if temps:
        lines.append(f"오늘 기온 범위: {min(temps)}℃ ~ {max(temps)}℃")
    lines.append(f"DB 적재 기록: {database.count_weather()}건")
    lines.append(f"데이터 출처: {w.source}")
    add_log("리포트 생성 완료")
    return {"generated_at": datetime.now(KST).isoformat(timespec="seconds"), "report": "\n".join(lines)}


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "time": datetime.now(KST).isoformat(timespec="seconds"),
        "db_records": database.count_weather(),
    }
