"""API 입출력용 Pydantic 모델."""

from typing import Optional

from pydantic import BaseModel


class WeatherData(BaseModel):
    location: str
    grid: Optional[str] = None             # 기상청 격자 "nx,ny"
    temperature: Optional[float] = None    # ℃
    humidity: Optional[float] = None       # %
    wind_speed: Optional[float] = None     # m/s
    precipitation: Optional[float] = None  # 1시간 강수량 mm
    condition: str = "알 수 없음"          # 맑음 / 구름많음 / 흐림 / 비 / 눈 ...
    today_max: Optional[float] = None      # 오늘 최고기온 ℃
    today_min: Optional[float] = None      # 오늘 최저기온 ℃
    source: str                            # Korea Meteorological Administration (KMA)
    source_detail: Optional[str] = None    # 사용한 기상청 API (초단기실황 등)
    observed_at: str                       # 화면 표시용 "YYYY-MM-DD HH:MM"
    timestamp: str                         # 관측 시각 ISO 8601 (DB 적재 기준)
    hourly_trend: list[dict] = []          # [{"time": "HH:00", "temp": float}, ...]
    # 기상청 호출 실패 시 캐시 폴백 정보 (정상 응답이면 stale=False, 나머지 None)
    stale: Optional[bool] = False          # True면 마지막 성공 응답(또는 DB 최신 기록)을 재사용한 데이터
    cached_at: Optional[str] = None        # 폴백 데이터를 받은 시각 ISO 8601
    error: Optional[str] = None            # 실패 사유 (인증키·URL 미포함)


class LogEntry(BaseModel):
    time: str
    level: str
    message: str


class WeatherRecord(BaseModel):
    """SQLite weather_logs 테이블의 한 행."""
    id: int
    temperature: float
    condition: str
    timestamp: str


class SaveResult(BaseModel):
    """DB 적재 결과: 같은 관측 시각이 이미 있으면 created=False."""
    created: bool
    record: WeatherRecord
