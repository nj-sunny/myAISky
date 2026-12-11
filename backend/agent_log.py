"""AI 에이전트 로그 (메모리 저장, 최근 50건)."""

from collections import deque
from datetime import datetime

from .config import KST
from .schemas import LogEntry

AGENT_LOGS: deque[LogEntry] = deque(maxlen=50)


def add_log(message: str, level: str = "INFO") -> None:
    AGENT_LOGS.append(
        LogEntry(time=datetime.now(KST).strftime("%H:%M:%S"), level=level, message=message)
    )


def recent_logs() -> list[LogEntry]:
    """최신순 로그."""
    return list(reversed(AGENT_LOGS))
