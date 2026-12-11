"""기상 데이터 수집: 기상청 단기예보 조회서비스(VilageFcstInfoService_2.0).

조합 방식
  - 초단기실황 getUltraSrtNcst : 현재 기온(T1H), 습도(REH), 풍속(WSD), 1시간 강수(RN1), 강수형태(PTY)
  - 초단기예보 getUltraSrtFcst : 하늘상태(SKY) - 실황에는 하늘상태가 없어서 가장 가까운 시각 예보를 사용
  - 단기예보   getVilageFcst   : 오늘 시간별 기온(TMP), 최저(TMN)/최고(TMX)
데이터 출처: Korea Meteorological Administration (KMA)
"""

import threading
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

import requests

from . import database
from .agent_log import add_log
from .config import (
    CACHE_TTL_SEC, HTTP_TIMEOUT, KMA_BASE_URL, KMA_NX, KMA_NY, KMA_SERVICE_KEY, KST, LOCATION_NAME,
)
from .schemas import WeatherData

# 강수형태(PTY) 코드 - 초단기실황 기준
PTY_MAP = {"1": "비", "2": "비/눈", "3": "눈", "4": "소나기", "5": "빗방울", "6": "빗방울눈날림", "7": "눈날림"}
# 하늘상태(SKY) 코드
SKY_MAP = {"1": "맑음", "3": "구름많음", "4": "흐림"}

# 대시보드·로그에 표시되는 데이터 출처
SOURCE_NAME = "Korea Meteorological Administration (KMA)"
SOURCE_DETAIL = "초단기실황 getUltraSrtNcst"


class KmaApiError(RuntimeError):
    """기상청 호출 오류. code: resultCode(있으면), retryable: 일시 장애로 재시도할 만한지."""

    def __init__(self, message: str, code: Optional[str] = None, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.retryable = retryable


# 일시 장애(Timeout/ConnectionError/HTTP 5xx) 재시도: 추가 1회, 짧은 백오프
KMA_MAX_RETRIES = 1
KMA_RETRY_BACKOFF_SEC = 1.0


def _redact(text: str) -> str:
    """로그·에러 메시지에서 인증키 값을 제거 (원문·URL 인코딩 형태 모두)."""
    if KMA_SERVICE_KEY:
        text = text.replace(KMA_SERVICE_KEY, "***").replace(requests.utils.quote(KMA_SERVICE_KEY, safe=""), "***")
    return text


# ---------------------------------------------------------------------------
# 간단한 메모리 캐시 (같은 발표 자료를 반복 호출하지 않도록)
# ---------------------------------------------------------------------------
_cache: dict[str, tuple[float, Any]] = {}
_cache_lock = threading.Lock()


def _cached(key: str, ttl: int, loader: Callable[[], Any]) -> Any:
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and hit[0] > now:
            return hit[1]
    value = loader()
    with _cache_lock:
        _cache[key] = (now + ttl, value)
    return value


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


# ---------------------------------------------------------------------------
# 기상청 API
# ---------------------------------------------------------------------------
def _kma_request(operation: str, base: datetime, base_time: str, rows: int) -> list[dict]:
    """기상청 API 호출 → item 리스트. 오류 응답이면 KmaApiError."""
    if not KMA_SERVICE_KEY:
        raise KmaApiError("KMA_SERVICE_KEY 환경 변수가 설정되지 않았습니다.")
    params = {
        "serviceKey": KMA_SERVICE_KEY,
        "pageNo": 1,
        "numOfRows": rows,
        "dataType": "JSON",
        "base_date": base.strftime("%Y%m%d"),
        "base_time": base_time,
        "nx": KMA_NX,
        "ny": KMA_NY,
    }
    for attempt in range(KMA_MAX_RETRIES + 1):
        try:
            return _kma_request_once(operation, params)
        except KmaApiError as e:
            # 401/403/resultCode 30·31 같은 인증 오류는 retryable=False → 즉시 실패
            if not e.retryable or attempt >= KMA_MAX_RETRIES:
                raise
            add_log(f"{e} → {KMA_RETRY_BACKOFF_SEC * (attempt + 1):g}초 후 재시도", "WARN")
            time.sleep(KMA_RETRY_BACKOFF_SEC * (attempt + 1))
    raise AssertionError("unreachable")


def _kma_request_once(operation: str, params: dict) -> list[dict]:
    try:
        res = requests.get(f"{KMA_BASE_URL}/{operation}", params=params, timeout=HTTP_TIMEOUT)
        res.raise_for_status()
    except requests.RequestException as e:
        # requests 오류 메시지에는 serviceKey가 담긴 URL이 들어가므로 그대로 노출하지 않음
        status = getattr(e.response, "status_code", None)
        retryable = isinstance(e, (requests.Timeout, requests.ConnectionError)) or (status is not None and status >= 500)
        raise KmaApiError(
            f"{operation} 요청 실패 ({type(e).__name__}{f' {status}' if status else ''})",
            code=str(status) if status else None, retryable=retryable,
        ) from None
    try:
        body = res.json()["response"]
    except (ValueError, KeyError, TypeError):
        # 인증 오류 등은 XML로 내려옴
        raise KmaApiError(f"{operation} 응답 해석 실패: {_redact(res.text[:120])}") from None
    try:
        code = body["header"]["resultCode"]
        if code != "00":
            raise KmaApiError(f"{operation} 오류 {code}: {_redact(str(body['header'].get('resultMsg', '')))}", code=code)
        return body["body"]["items"]["item"]
    except (KeyError, TypeError) as e:
        raise KmaApiError(f"{operation} 응답 구조 오류 (필드 누락: {e})") from None


def fetch_ultra_srt_ncst(now: datetime) -> tuple[datetime, dict[str, str]]:
    """초단기실황: 매시 정각 자료가 약 40분 이후 제공 → 40분 전이면 1시간 전 자료."""
    base = (now - timedelta(hours=1)) if now.minute < 40 else now
    base = base.replace(minute=0, second=0, microsecond=0)

    def load(b: datetime) -> list[dict]:
        return _cached(
            f"ncst:{b:%Y%m%d%H}", CACHE_TTL_SEC,
            lambda: _kma_request("getUltraSrtNcst", b, b.strftime("%H00"), 20),
        )

    try:
        items = load(base)
    except KmaApiError as e:
        if e.code != "03":
            raise
        # NO_DATA: 아직 발표 전 → 한 시간 전 자료로 1회 재시도
        add_log(f"초단기실황 {base:%H}00 자료 없음(03) → 한 시간 전 자료로 재시도", "WARN")
        base -= timedelta(hours=1)
        items = load(base)
    return base, {i["category"]: i["obsrValue"] for i in items}


def fetch_sky_condition(now: datetime) -> Optional[str]:
    """초단기예보에서 현재와 가장 가까운 시각의 하늘상태(SKY) 코드."""
    base = (now - timedelta(hours=1)) if now.minute < 45 else now
    try:
        items = _cached(
            f"ufcst:{base:%Y%m%d%H}", CACHE_TTL_SEC,
            lambda: _kma_request("getUltraSrtFcst", base, base.strftime("%H30"), 60),
        )
    except Exception as e:  # noqa: BLE001 - 하늘상태는 보조 정보이므로 없어도 진행
        add_log(f"초단기예보(하늘상태) 조회 실패: {e}", "WARN")
        return None
    sky = sorted((i["fcstDate"] + i["fcstTime"], i["fcstValue"]) for i in items if i["category"] == "SKY")
    return sky[0][1] if sky else None


def fetch_today_forecast(now: datetime) -> tuple[list[dict], Optional[float], Optional[float]]:
    """단기예보(전날 23시 발표)로 오늘 00~23시 기온 추이와 최저/최고."""
    base = now - timedelta(days=1)
    today = now.strftime("%Y%m%d")
    try:
        items = _cached(
            f"vilage:{today}", 3600,
            lambda: _kma_request("getVilageFcst", base, "2300", 400),
        )
    except Exception as e:  # noqa: BLE001
        add_log(f"단기예보(기온 추이) 조회 실패: {e}", "WARN")
        return [], None, None
    trend, tmax, tmin = [], None, None
    for i in items:
        if i["fcstDate"] != today:
            continue
        if i["category"] == "TMP":
            trend.append({"time": f"{i['fcstTime'][:2]}:00", "temp": float(i["fcstValue"])})
        elif i["category"] == "TMX":
            tmax = float(i["fcstValue"])
        elif i["category"] == "TMN":
            tmin = float(i["fcstValue"])
    trend.sort(key=lambda h: h["time"])
    temps = [h["temp"] for h in trend]
    if temps:
        tmax = tmax if tmax is not None else max(temps)
        tmin = tmin if tmin is not None else min(temps)
    return trend, tmax, tmin


def _to_float(value: Optional[str]) -> Optional[float]:
    """'강수없음', '1mm 미만' 같은 문자열도 숫자로 변환."""
    if value is None:
        return None
    if "없음" in value:
        return 0.0
    if "미만" in value:
        return 0.5
    try:
        return float(value.replace("mm", "").strip())
    except ValueError:
        return None


def fetch_kma_weather() -> WeatherData:
    """기상청 실제 데이터로 현재 날씨 구성. 실황 조회 실패 시 KmaApiError 등 예외 발생."""
    now = datetime.now(KST)
    base, ncst = fetch_ultra_srt_ncst(now)

    pty = ncst.get("PTY", "0")
    if pty != "0":
        condition = PTY_MAP.get(pty, "강수")
    else:
        sky = fetch_sky_condition(now)
        condition = SKY_MAP.get(sky or "", "강수 없음")

    trend, tmax, tmin = fetch_today_forecast(now)
    temperature = float(ncst["T1H"])
    # 실측 기온이 예보 최고/최저를 넘으면 실측값 반영
    if tmax is not None:
        tmax = max(tmax, temperature)
    if tmin is not None:
        tmin = min(tmin, temperature)

    return WeatherData(
        location=LOCATION_NAME,
        grid=f"{KMA_NX},{KMA_NY}",
        temperature=temperature,
        humidity=_to_float(ncst.get("REH")),
        wind_speed=_to_float(ncst.get("WSD")),
        precipitation=_to_float(ncst.get("RN1")),
        condition=condition,
        today_max=tmax,
        today_min=tmin,
        source=SOURCE_NAME,
        source_detail=SOURCE_DETAIL,
        observed_at=base.strftime("%Y-%m-%d %H:%M"),
        timestamp=base.isoformat(timespec="seconds"),
        hourly_trend=trend,
    )


# ---------------------------------------------------------------------------
# 진입점
# ---------------------------------------------------------------------------
# 마지막으로 성공한 기상청 응답 (last-known-good) 과 받은 시각
_last_good: Optional[tuple[WeatherData, datetime]] = None


def _db_fallback() -> Optional[tuple[WeatherData, datetime]]:
    """서버 재시작 직후 메모리 캐시가 없을 때: DB 최신 적재 행으로 최소한의 데이터 구성."""
    try:
        rows = database.list_weather(1)
    except Exception:  # noqa: BLE001 - DB가 없거나 초기화 전이면 폴백 없음
        return None
    if not rows:
        return None
    r = rows[0]
    try:
        ts = datetime.fromisoformat(r.timestamp)
    except ValueError:
        return None
    data = WeatherData(
        location=LOCATION_NAME,
        grid=f"{KMA_NX},{KMA_NY}",
        temperature=r.temperature,
        condition=r.condition,
        source=SOURCE_NAME,
        source_detail=f"{SOURCE_DETAIL} (DB 최신 적재 #{r.id})",
        observed_at=ts.strftime("%Y-%m-%d %H:%M"),
        timestamp=r.timestamp,
    )
    return data, ts


def get_current_weather() -> WeatherData:
    """기상청(KMA) 초단기실황 기준 현재 날씨.
    실패하면 마지막 성공 응답(없으면 DB 최신 적재 행)을 stale=True로 반환하고,
    그것도 없으면 기온 없는 빈 데이터 반환. 어느 쪽이든 DB에는 저장되지 않음."""
    global _last_good
    try:
        weather = fetch_kma_weather()
        with _cache_lock:
            _last_good = (weather, datetime.now(KST))
        return weather
    except Exception as e:  # noqa: BLE001
        reason = _redact(str(e) if isinstance(e, KmaApiError) else f"응답 파싱 실패 ({type(e).__name__}: {e})")
        add_log(f"KMA 초단기실황 조회 실패: {reason}", "ERROR")

    with _cache_lock:
        fallback = _last_good
    origin = "메모리 캐시"
    if fallback is None:
        fallback, origin = _db_fallback(), "DB 최신 적재 기록"
    if fallback is not None:
        data, cached_at = fallback
        add_log(f"캐시 폴백: {origin}({data.observed_at} 관측) 데이터를 반환합니다", "WARN")
        return data.model_copy(update={
            "stale": True,
            "cached_at": cached_at.isoformat(timespec="seconds"),
            "error": reason,
        })

    now = datetime.now(KST)
    return WeatherData(
        location=LOCATION_NAME,
        grid=f"{KMA_NX},{KMA_NY}",
        condition="데이터 수신 실패",
        source=SOURCE_NAME,
        source_detail=SOURCE_DETAIL,
        observed_at=now.strftime("%Y-%m-%d %H:%M"),
        timestamp=now.isoformat(timespec="seconds"),
        error=reason,
    )
