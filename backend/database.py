"""SQLite 적재 허브: weather_logs.db 생성, 저장, 조회.

모든 쿼리는 ? 자리표시자(파라미터 바인딩)를 사용해 SQL 인젝션을 막고,
연결마다 with 블록으로 커밋/롤백을 보장합니다.
"""

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Iterator, Optional

from .config import DB_PATH, KST
from .schemas import WeatherRecord

SCHEMA = """
CREATE TABLE IF NOT EXISTS weather_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    temperature REAL    NOT NULL,
    condition   TEXT    NOT NULL,
    timestamp   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_weather_logs_timestamp ON weather_logs (timestamp);
"""


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        with conn:  # 정상 종료 시 commit, 예외 시 rollback
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    """DB 파일과 테이블이 없으면 생성."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        conn.executescript(SCHEMA)


def insert_weather(temperature: float, condition: str, timestamp: Optional[str] = None) -> WeatherRecord:
    ts = timestamp or datetime.now(KST).isoformat(timespec="seconds")
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO weather_logs (temperature, condition, timestamp) VALUES (?, ?, ?)",
            (float(temperature), condition, ts),
        )
        return WeatherRecord(id=cur.lastrowid, temperature=float(temperature), condition=condition, timestamp=ts)


def list_weather(limit: int = 20) -> list[WeatherRecord]:
    """최신순으로 최대 limit건 조회."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [WeatherRecord(**dict(row)) for row in rows]


def get_weather(record_id: int) -> Optional[WeatherRecord]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs WHERE id = ?",
            (record_id,),
        ).fetchone()
    return WeatherRecord(**dict(row)) if row else None


def count_weather() -> int:
    with get_connection() as conn:
        return conn.execute("SELECT COUNT(*) FROM weather_logs").fetchone()[0]
