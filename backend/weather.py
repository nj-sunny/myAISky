"""기상 데이터 수집: 기상청 단기예보 조회서비스(VilageFcstInfoService_2.0).

조합 방식
  - 초단기실황 getUltraSrtNcst : 현재 기온(T1H), 습도(REH), 풍속(WSD), 1시간 강수(RN1), 강수형태(PTY)
  - 초단기예보 getUltraSrtFcst : 하늘상태(SKY) - 실황에는 하늘상태가 없어서 가장 가까운 시각 예보를 사용
  - 단기예보   getVilageFcst   : 오늘 시간별 기온(TMP), 최저(TMN)/최고(TMX)
기상청 호출이 모두 실패하면 Open-Meteo로 대체합니다.
"""

import threading
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

import requests

from .agent_log import add_log
from .config import (
    CACHE_TTL_SEC, HTTP_TIMEOUT, KMA_BASE_URL, KMA_NX, KMA_NY, KMA_SERVICE_KEY, KST,
    LAT, LOCATION_NAME, LON, OPEN_METEO_URL,
)
from .schemas import WeatherData

# 강수형태(PTY) 코드 - 초단기실황 기준
PTY_MAP = {"1": "비", "2": "비/눈", "3": "눈", "4": "소나기", "5": "빗방울", "6": "빗방울눈날림", "7": "눈날림"}
# 하늘상태(SKY) 코드
SKY_MAP = {"1": "맑음", "3": "구름많음", "4": "흐림"}

WMO_MAP = {
    0: "맑음", 1: "맑음", 2: "구름많음", 3: "흐림", 45: "안개", 48: "안개",
    51: "빗방울", 53: "빗방울", 55: "빗방울", 61: "비", 63: "비", 65: "비",
    71: "눈", 73: "눈", 75: "눈", 80: "소나기", 81: "소나기", 82: "소나기",
    95: "뇌우", 96: "뇌우", 99: "뇌우",
}


class KmaApiError(RuntimeError):
    pass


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
    try:
        res = requests.get(f"{KMA_BASE_URL}/{operation}", params=params, timeout=HTTP_TIMEOUT)
        res.raise_for_status()
    except requests.RequestException as e:
        # requests 오류 메시지에는 serviceKey가 담긴 URL이 들어가므로 그대로 노출하지 않음
        status = getattr(e.response, "status_code", None)
        raise KmaApiError(f"{operation} 요청 실패 ({type(e).__name__}{f' {status}' if status else ''})") from None
    try:
        body = res.json()["response"]
    except ValueError:
        # 인증 오류 등은 XML로 내려옴
        raise KmaApiError(f"{operation} 응답 해석 실패: {res.text[:120]}") from None
    code = body["header"]["resultCode"]
    if code != "00":
        raise KmaApiError(f"{operation} 오류 {code}: {body['header']['resultMsg']}")
    return body["body"]["items"]["item"]


def fetch_ultra_srt_ncst(now: datetime) -> tuple[datetime, dict[str, str]]:
    """초단기실황: 매시 정각 자료가 약 40분 이후 제공 → 40분 전이면 1시간 전 자료."""
    base = (now - timedelta(hours=1)) if now.minute < 40 else now
    base = base.replace(minute=0, second=0, microsecond=0)
    items = _cached(
        f"ncst:{base:%Y%m%d%H}", CACHE_TTL_SEC,
        lambda: _kma_request("getUltraSrtNcst", base, base.strftime("%H00"), 20),
    )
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
        source="기상청 초단기실황",
        observed_at=base.strftime("%Y-%m-%d %H:%M"),
        timestamp=base.isoformat(timespec="seconds"),
        hourly_trend=trend,
    )


# ---------------------------------------------------------------------------
# 대체 소스: Open-Meteo
# ---------------------------------------------------------------------------
def fetch_open_meteo_weather() -> WeatherData:
    params = {
        "latitude": LAT,
        "longitude": LON,
        "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,precipitation",
        "hourly": "temperature_2m",
        "wind_speed_unit": "ms",
        "timezone": "Asia/Seoul",
        "forecast_days": 1,
    }
    res = requests.get(OPEN_METEO_URL, params=params, timeout=HTTP_TIMEOUT)
    res.raise_for_status()
    data = res.json()
    cur, hourly = data["current"], data["hourly"]
    trend = [{"time": t[-5:], "temp": v} for t, v in zip(hourly["time"], hourly["temperature_2m"])]
    temps = [h["temp"] for h in trend if h["temp"] is not None]
    observed = datetime.fromisoformat(cur["time"]).replace(tzinfo=KST)
    return WeatherData(
        location=LOCATION_NAME,
        temperature=cur["temperature_2m"],
        humidity=cur["relative_humidity_2m"],
        wind_speed=cur["wind_speed_10m"],
        precipitation=cur.get("precipitation"),
        condition=WMO_MAP.get(cur["weather_code"], "알 수 없음"),
        today_max=max(temps) if temps else None,
        today_min=min(temps) if temps else None,
        source="Open-Meteo (대체)",
        observed_at=observed.strftime("%Y-%m-%d %H:%M"),
        timestamp=observed.isoformat(timespec="seconds"),
        hourly_trend=trend,
    )


def get_current_weather() -> WeatherData:
    """기상청 → Open-Meteo 순으로 시도하고, 모두 실패하면 빈 데이터 반환."""
    try:
        return fetch_kma_weather()
    except Exception as e:  # noqa: BLE001
        add_log(f"기상청 API 조회 실패, 대체 소스 사용: {e}", "WARN")
    try:
        return fetch_open_meteo_weather()
    except Exception as e:  # noqa: BLE001
        add_log(f"Open-Meteo 조회 실패: {e}", "ERROR")
    now = datetime.now(KST)
    return WeatherData(
        location=LOCATION_NAME,
        condition="데이터 수신 실패",
        source="없음",
        observed_at=now.strftime("%Y-%m-%d %H:%M"),
        timestamp=now.isoformat(timespec="seconds"),
    )
