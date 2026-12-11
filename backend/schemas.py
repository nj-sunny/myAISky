"""API 입출력용 Pydantic 모델."""

from typing import Optional

from pydantic import BaseModel


class WeatherData(BaseModel):
    location: str
    temperature: Optional[float] = None   # ℃
    humidity: Optional[float] = None      # %
    wind_speed: Optional[float] = None    # m/s
    condition: str = "알 수 없음"
    source: str
    observed_at: str
    hourly_trend: list[dict] = []         # [{"time": "HH:00", "temp": float}, ...]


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
