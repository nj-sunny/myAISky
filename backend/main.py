"""
myAISky - AI Weather & Agent Monitoring Dashboard

실행 (프로젝트 루트에서):
    run.bat
    또는  uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
    샌드박스/외부 접속:  uvicorn backend.main:app --host 0.0.0.0 --port 8000

기상청 인증키는 환경 변수 KMA_SERVICE_KEY (또는 프로젝트 루트 .env 파일)에서 읽습니다.
"""

import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import database
from .agent_log import add_log, recent_logs
from .config import (
    COLLECT_INTERVAL_MIN, DB_PATH, IMAGES_DIR, INDEX_HTML, KMA_NX, KMA_NY, KMA_SERVICE_KEY, KST, STATIC_DIR,
)
from .schemas import LogEntry, SaveResult, WeatherData, WeatherRecord
from .weather import SOURCE_NAME, clear_cache, get_current_weather


# ---------------------------------------------------------------------------
# 수집 + 적재
# ---------------------------------------------------------------------------
def store_weather(weather: WeatherData) -> SaveResult | None:
    """관측 데이터를 weather_logs에 INSERT. 같은 관측 시각은 한 번만 저장."""
    if weather.temperature is None:
        add_log("기온 데이터가 없어 DB 적재를 건너뜀", "WARN")
        return None
    if weather.stale:
        # 캐시 폴백 데이터는 새 관측이 아니므로 다시 적재하지 않음
        add_log("캐시된(stale) 데이터라 DB 적재를 건너뜀", "WARN")
        return None
    record, created = database.insert_weather_if_new(weather.temperature, weather.condition, weather.timestamp)
    if created:
        add_log(f"DB 적재 완료 (#{record.id}) {weather.observed_at} · {record.temperature}℃ {record.condition}")
    return SaveResult(created=created, record=record)


def collect_and_store() -> tuple[WeatherData, SaveResult | None]:
    weather = get_current_weather()
    return weather, store_weather(weather)


async def auto_collector() -> None:
    """서버가 켜져 있는 동안 주기적으로 기상청 데이터를 받아 DB에 적재."""
    while True:
        try:
            weather, _ = await asyncio.to_thread(collect_and_store)
            if weather.temperature is not None and not weather.stale:
                add_log(f"자동 수집 ({weather.source}) - {weather.temperature}℃, {weather.condition}")
        except Exception as e:  # noqa: BLE001 - 수집 루프는 멈추지 않음
            add_log(f"자동 수집 실패: {e}", "ERROR")
        await asyncio.sleep(COLLECT_INTERVAL_MIN * 60)


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.init_db()
    add_log("myAISky 에이전트 부팅 완료")
    add_log(f"SQLite 연결: {DB_PATH.name} (적재 {database.count_weather()}건)")
    if KMA_SERVICE_KEY:
        add_log(f"데이터 소스: {SOURCE_NAME} · 초단기실황 · 격자 nx={KMA_NX}, ny={KMA_NY}")
    else:
        add_log("KMA_SERVICE_KEY 없음 - .env에 기상청 인증키를 설정하세요", "ERROR")
    add_log(f"24/7 Sandbox 모니터링 시작 (자동 수집 {COLLECT_INTERVAL_MIN}분 주기)")
    task = asyncio.create_task(auto_collector())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


app = FastAPI(
    title="myAISky",
    description="AI Weather & Agent Monitoring Dashboard",
    lifespan=lifespan,
)

# 프론트엔드 정적 파일: /static/css, /static/js, /images/sky.jpg
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")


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
    """기상청 실시간 데이터를 JSON으로 반환하고, 새 관측이면 DB에 자동 적재."""
    weather, _ = collect_and_store()
    return weather


@app.post("/api/weather/logs", response_model=SaveResult, status_code=201)
def api_weather_log_create(response: Response) -> SaveResult:
    """현재 기상 데이터를 받아와 SQLite에 적재. 같은 관측 시각이 이미 있으면 200 + created=false."""
    add_log("DB 적재 요청 수신", "ACTION")
    _, result = collect_and_store()
    if result is None:
        raise HTTPException(status_code=502, detail="기상 데이터를 받아오지 못해 저장하지 않았습니다.")
    if not result.created:
        response.status_code = 200
        add_log(f"이미 저장된 관측입니다 (#{result.record.id})")
    return result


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
    """수동 동기화: 캐시를 비우고 기상청에서 새로 받아 DB에 적재."""
    add_log("수동 데이터 동기화 요청 수신", "ACTION")
    clear_cache()
    weather, _ = collect_and_store()
    add_log(f"동기화 완료 ({weather.source}) - {weather.temperature}℃, {weather.condition}")
    return weather


@app.post("/api/report")
def api_report() -> dict:
    """현재 기상 데이터와 DB 적재 현황으로 텍스트 리포트 생성 (AI 리포트 연동 전 초안)."""
    add_log("리포트 생성 요청 수신", "ACTION")
    w = get_current_weather()
    lines = [
        f"[myAISky 기상 리포트] {w.observed_at} 관측 · {w.location}",
        f"현재 {w.temperature}℃, {w.condition}, 습도 {w.humidity}%, 풍속 {w.wind_speed}m/s, 1시간 강수 {w.precipitation}mm",
    ]
    if w.today_min is not None and w.today_max is not None:
        lines.append(f"오늘 기온: 최저 {w.today_min}℃ / 최고 {w.today_max}℃")
    lines.append(f"DB 적재 기록: {database.count_weather()}건")
    lines.append(f"데이터 출처: {w.source} · {w.source_detail}")
    add_log("리포트 생성 완료")
    return {"generated_at": datetime.now(KST).isoformat(timespec="seconds"), "report": "\n".join(lines)}


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "time": datetime.now(KST).isoformat(timespec="seconds"),
        "source": SOURCE_NAME,
        "kma_key_configured": bool(KMA_SERVICE_KEY),
        "grid": {"nx": KMA_NX, "ny": KMA_NY},
        "collect_interval_min": COLLECT_INTERVAL_MIN,
        "db_records": database.count_weather(),
    }
