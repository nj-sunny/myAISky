"""기상 데이터 수집: 기상청 초단기실황 → Open-Meteo 순으로 시도."""

from datetime import datetime, timedelta
from typing import Optional

import requests

from .agent_log import add_log
from .config import (
    HTTP_TIMEOUT, KMA_NCST_URL, KMA_NX, KMA_NY, KMA_SERVICE_KEY, KST,
    LAT, LOCATION_NAME, LON, OPEN_METEO_URL,
)
from .schemas import WeatherData

PTY_MAP = {"0": "맑음/흐림(강수 없음)", "1": "비", "2": "비/눈", "3": "눈", "5": "빗방울", "6": "빗방울/눈날림", "7": "눈날림"}

WMO_MAP = {
    0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림", 45: "안개", 48: "안개",
    51: "이슬비", 53: "이슬비", 55: "이슬비", 61: "비", 63: "비", 65: "강한 비",
    71: "눈", 73: "눈", 75: "강한 눈", 80: "소나기", 81: "소나기", 82: "강한 소나기",
    95: "뇌우", 96: "뇌우(우박)", 99: "뇌우(우박)",
}


def fetch_kma_weather() -> Optional[WeatherData]:
    """기상청 초단기실황 조회 (공공데이터포털 서비스키 필요). 실패 시 None."""
    if not KMA_SERVICE_KEY:
        return None

    # 초단기실황은 매시 정각 자료가 약 40분 이후 제공됨 → 40분 전이면 이전 시각 사용
    now = datetime.now(KST)
    base = now - timedelta(hours=1) if now.minute < 40 else now
    params = {
        "serviceKey": KMA_SERVICE_KEY,
        "pageNo": 1,
        "numOfRows": 20,
        "dataType": "JSON",
        "base_date": base.strftime("%Y%m%d"),
        "base_time": base.strftime("%H00"),
        "nx": KMA_NX,
        "ny": KMA_NY,
    }
    try:
        res = requests.get(KMA_NCST_URL, params=params, timeout=HTTP_TIMEOUT)
        res.raise_for_status()
        items = res.json()["response"]["body"]["items"]["item"]
        values = {item["category"]: item["obsrValue"] for item in items}
        return WeatherData(
            location=LOCATION_NAME,
            temperature=float(values["T1H"]),
            humidity=float(values.get("REH", 0)),
            wind_speed=float(values.get("WSD", 0)),
            condition=PTY_MAP.get(str(values.get("PTY", "0")), "알 수 없음"),
            source="기상청 초단기실황",
            observed_at=base.strftime("%Y-%m-%d %H:00"),
        )
    except Exception as e:  # noqa: BLE001 - 어떤 오류든 대체 소스로 넘어감
        add_log(f"기상청 API 호출 실패: {e}", "WARN")
        return None


def fetch_open_meteo_weather() -> Optional[WeatherData]:
    """Open-Meteo 현재 날씨 + 오늘 시간별 기온 (API 키 불필요). 실패 시 None."""
    params = {
        "latitude": LAT,
        "longitude": LON,
        "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
        "hourly": "temperature_2m",
        "wind_speed_unit": "ms",
        "timezone": "Asia/Seoul",
        "forecast_days": 1,
    }
    try:
        res = requests.get(OPEN_METEO_URL, params=params, timeout=HTTP_TIMEOUT)
        res.raise_for_status()
        data = res.json()
        cur = data["current"]
        hourly = data["hourly"]
        trend = [
            {"time": t[-5:], "temp": temp}
            for t, temp in zip(hourly["time"], hourly["temperature_2m"])
        ]
        return WeatherData(
            location=LOCATION_NAME,
            temperature=cur["temperature_2m"],
            humidity=cur["relative_humidity_2m"],
            wind_speed=cur["wind_speed_10m"],
            condition=WMO_MAP.get(cur["weather_code"], "알 수 없음"),
            source="Open-Meteo",
            observed_at=cur["time"].replace("T", " "),
            hourly_trend=trend,
        )
    except Exception as e:  # noqa: BLE001
        add_log(f"Open-Meteo API 호출 실패: {e}", "WARN")
        return None


def get_current_weather() -> WeatherData:
    """기상청 → Open-Meteo 순으로 시도하고, 모두 실패하면 빈 데이터 반환."""
    kma = fetch_kma_weather()
    meteo = fetch_open_meteo_weather()

    if kma:
        # 기상청 실황에는 시간별 추이가 없으므로 Open-Meteo 추이를 보조로 사용
        if meteo:
            kma.hourly_trend = meteo.hourly_trend
        return kma
    if meteo:
        return meteo
    return WeatherData(
        location=LOCATION_NAME,
        condition="데이터 수신 실패",
        source="없음",
        observed_at=datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
    )
