"""
myAISky - AI Weather & Agent Monitoring Dashboard (1교시: 미니 백엔드)

실행:
    pip install -r requirements.txt
    uvicorn app:app --reload --host 127.0.0.1 --port 8000      # 로컬
    uvicorn app:app --host 0.0.0.0 --port 8000                  # 샌드박스/외부 접속

기상 데이터:
    - 환경변수 KMA_SERVICE_KEY 가 있으면 기상청 초단기실황(getUltraSrtNcst) API 사용
    - 없거나 실패하면 Open-Meteo(무료, 키 불필요)로 자동 대체
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import requests
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# 기본 설정
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
IMAGES_DIR = BASE_DIR / "images"
KST = timezone(timedelta(hours=9), "KST")  # 한국 표준시 (Windows에서도 tzdata 없이 동작)

# 기본 위치: 서울 시청 (위경도 + 기상청 격자 좌표)
LOCATION_NAME = "서울"
LAT, LON = 37.5665, 126.9780
KMA_NX, KMA_NY = 60, 127

KMA_SERVICE_KEY = os.getenv("KMA_SERVICE_KEY", "")
KMA_NCST_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HTTP_TIMEOUT = 5

@asynccontextmanager
async def lifespan(_: FastAPI):
    add_log("myAISky 에이전트 부팅 완료")
    add_log("24/7 Sandbox 모니터링 시작")
    yield


app = FastAPI(title="myAISky", lifespan=lifespan,description="AI Weather & Agent Monitoring Dashboard")

# 배경 이미지 등 정적 파일: /images/sky.jpg 로 제공 (실행 위치와 무관하게 절대경로 사용)
app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")


# ---------------------------------------------------------------------------
# 데이터 모델
# ---------------------------------------------------------------------------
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


# AI 에이전트 로그 (메모리 저장, 최근 50건)
AGENT_LOGS: deque[LogEntry] = deque(maxlen=50)


def add_log(message: str, level: str = "INFO") -> None:
    AGENT_LOGS.append(
        LogEntry(time=datetime.now(KST).strftime("%H:%M:%S"), level=level, message=message)
    )


# ---------------------------------------------------------------------------
# 기상 데이터 수집
# ---------------------------------------------------------------------------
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
    except Exception as e:  # noqa: BLE001 - 초안 단계: 어떤 오류든 대체 소스로 넘어감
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


# ---------------------------------------------------------------------------
# API 엔드포인트
# ---------------------------------------------------------------------------
@app.get("/api/weather", response_model=WeatherData)
def api_weather() -> WeatherData:
    """현재 기상 데이터를 JSON으로 반환."""
    weather = get_current_weather()
    add_log(f"기상 데이터 조회 ({weather.source}) - {weather.temperature}℃, {weather.condition}")
    return weather


@app.get("/api/logs", response_model=list[LogEntry])
def api_logs() -> list[LogEntry]:
    """AI 에이전트 로그 (최신순)."""
    return list(reversed(AGENT_LOGS))


@app.post("/api/sync", response_model=WeatherData)
def api_sync() -> WeatherData:
    """수동 데이터 동기화."""
    add_log("수동 데이터 동기화 요청 수신", "ACTION")
    weather = get_current_weather()
    add_log(f"동기화 완료 - 출처: {weather.source}")
    return weather


@app.post("/api/report")
def api_report() -> dict:
    """현재 기상 데이터로 간단한 텍스트 리포트 생성 (AI 리포트 연동 전 초안)."""
    add_log("리포트 생성 요청 수신", "ACTION")
    w = get_current_weather()
    temps = [h["temp"] for h in w.hourly_trend if h.get("temp") is not None]
    lines = [
        f"[myAISky 기상 리포트] {w.observed_at} · {w.location}",
        f"현재 {w.temperature}℃, {w.condition}, 습도 {w.humidity}%, 풍속 {w.wind_speed}m/s",
    ]
    if temps:
        lines.append(f"오늘 기온 범위: {min(temps)}℃ ~ {max(temps)}℃")
    lines.append(f"데이터 출처: {w.source}")
    report = "\n".join(lines)
    add_log("리포트 생성 완료")
    return {"generated_at": datetime.now(KST).isoformat(timespec="seconds"), "report": report}


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "time": datetime.now(KST).isoformat(timespec="seconds")}


# ---------------------------------------------------------------------------
# 대시보드 HTML
# ---------------------------------------------------------------------------
DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>myAISky · AI Weather & Agent Monitoring Dashboard</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700&family=Playfair+Display:wght@600&display=swap" rel="stylesheet">
<style>
  :root {
    --cream: #F8F5EE;
    --ink: #2E2A25;
    --muted: #7A7268;
    --line: #E6DFD2;
    --accent: #C9803E;
    --sky: #5B8DB8;
    --charcoal: #24262B;
    --ok: #3E9B6A;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: 'Noto Sans KR', system-ui, sans-serif;
    color: var(--ink);
    min-height: 100vh;
    padding: 40px 20px;
    background-image: url('/images/sky.jpg');
    background-size: cover;
    background-position: center;
    background-attachment: fixed;
    background-color: #9DB8D3;
  }
  .container {
    max-width: 1200px;
    margin: 0 auto;
    background: rgba(248, 245, 238, 0.94);
    border-radius: 24px;
    box-shadow: 0 20px 60px rgba(30, 40, 60, 0.25), 0 2px 8px rgba(30, 40, 60, 0.08);
    padding: 36px 40px;
    backdrop-filter: blur(6px);
  }

  /* Header */
  header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 28px; }
  h1 { font-family: 'Playfair Display', serif; font-size: 40px; letter-spacing: -0.5px; }
  h1 span { color: var(--sky); }
  .subtitle { color: var(--muted); font-size: 15px; margin-top: 4px; }
  .badge {
    display: inline-flex; align-items: center; gap: 8px;
    background: #fff; border: 1px solid var(--line);
    padding: 8px 16px; border-radius: 999px; font-size: 13px; font-weight: 500;
    box-shadow: 0 2px 6px rgba(0,0,0,0.05); white-space: nowrap;
  }
  .dot { width: 9px; height: 9px; border-radius: 50%; background: var(--ok); box-shadow: 0 0 0 0 rgba(62,155,106,.6); animation: pulse 2s infinite; }
  @keyframes pulse { 70% { box-shadow: 0 0 0 8px rgba(62,155,106,0); } 100% { box-shadow: 0 0 0 0 rgba(62,155,106,0); } }

  /* Cards */
  .card { background: #fff; border: 1px solid var(--line); border-radius: 18px; padding: 22px; box-shadow: 0 4px 14px rgba(60, 50, 30, 0.05); }
  .card h2 { font-size: 16px; font-weight: 700; margin-bottom: 14px; display: flex; justify-content: space-between; align-items: center; }
  .card h2 small { font-weight: 400; color: var(--muted); font-size: 12px; }

  .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 20px; }
  .stat .label { font-size: 12px; color: var(--muted); }
  .stat .value { font-size: 30px; font-weight: 700; margin-top: 6px; }
  .stat .value small { font-size: 15px; font-weight: 500; color: var(--muted); margin-left: 2px; }

  .main { display: grid; grid-template-columns: 1.4fr 1fr; gap: 20px; margin-bottom: 20px; }
  .left { display: flex; flex-direction: column; gap: 20px; }

  .analysis { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 20px; font-size: 14px; }
  .analysis div { display: flex; justify-content: space-between; border-bottom: 1px dashed var(--line); padding: 8px 0; }
  .analysis span:first-child { color: var(--muted); }

  #chart { width: 100%; height: 200px; }
  #chart text { font-size: 10px; fill: var(--muted); }

  /* Log panel */
  .logs { background: var(--charcoal); color: #D8DADF; border: none; display: flex; flex-direction: column; }
  .logs h2 { color: #fff; }
  .logs h2 small { color: #8A8F99; }
  .log-list { font-family: 'Consolas', 'D2Coding', monospace; font-size: 12.5px; line-height: 1.7; overflow-y: auto; max-height: 470px; flex: 1; }
  .log-list .row { display: flex; gap: 10px; padding: 3px 0; border-bottom: 1px solid #30333A; }
  .log-list .t { color: #6F7683; }
  .lv { font-weight: 700; min-width: 54px; }
  .lv-INFO { color: #7FC8A9; } .lv-WARN { color: #F2C14E; } .lv-ACTION { color: #82AAFF; } .lv-ERROR { color: #F07178; }

  /* Control panel */
  .controls { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
  button {
    font-family: inherit; font-size: 14px; font-weight: 500; cursor: pointer;
    padding: 11px 20px; border-radius: 12px; border: 1px solid var(--line); background: var(--cream); color: var(--ink);
    transition: transform .1s, box-shadow .2s;
  }
  button:hover { box-shadow: 0 4px 12px rgba(0,0,0,0.08); }
  button:active { transform: translateY(1px); }
  button.primary { background: var(--ink); color: #fff; border-color: var(--ink); }
  button:disabled { opacity: .55; cursor: wait; }
  .status { font-size: 13px; color: var(--muted); margin-left: auto; }
  #report { display: none; margin-top: 14px; white-space: pre-wrap; background: var(--cream); border-radius: 12px; padding: 14px 16px; font-size: 14px; line-height: 1.7; }

  footer { text-align: center; color: var(--muted); font-size: 12px; margin-top: 22px; }

  @media (max-width: 900px) {
    .stats { grid-template-columns: repeat(2, 1fr); }
    .main { grid-template-columns: 1fr; }
    .container { padding: 24px 20px; }
    header { flex-direction: column; }
  }
</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>my<span>AI</span>Sky</h1>
      <p class="subtitle">AI Weather &amp; Agent Monitoring Dashboard</p>
    </div>
    <div class="badge"><span class="dot"></span> 24/7 Sandbox Active</div>
  </header>

  <!-- 상단 통계 카드 -->
  <section class="stats">
    <div class="card stat"><div class="label">현재 기온</div><div class="value" id="s-temp">--<small>℃</small></div></div>
    <div class="card stat"><div class="label">습도</div><div class="value" id="s-hum">--<small>%</small></div></div>
    <div class="card stat"><div class="label">풍속</div><div class="value" id="s-wind">--<small>m/s</small></div></div>
    <div class="card stat"><div class="label">하늘 상태</div><div class="value" id="s-cond" style="font-size:22px;padding-top:6px">--</div></div>
  </section>

  <section class="main">
    <div class="left">
      <div class="card">
        <h2>실시간 기상 데이터 분석 <small id="observed">--</small></h2>
        <div class="analysis">
          <div><span>관측 지역</span><span id="a-loc">--</span></div>
          <div><span>데이터 출처</span><span id="a-src">--</span></div>
          <div><span>오늘 최고</span><span id="a-max">--</span></div>
          <div><span>오늘 최저</span><span id="a-min">--</span></div>
        </div>
      </div>
      <div class="card">
        <h2>온도 트렌드 <small>오늘 시간별 (℃)</small></h2>
        <svg id="chart" viewBox="0 0 600 200" preserveAspectRatio="none"></svg>
      </div>
    </div>

    <div class="card logs">
      <h2>AI 에이전트 실시간 로그 <small>auto-refresh 5s</small></h2>
      <div class="log-list" id="logs"></div>
    </div>
  </section>

  <!-- 수동 제어 패널 -->
  <section class="card">
    <h2>Manual Control Panel</h2>
    <div class="controls">
      <button class="primary" id="btn-sync">데이터 동기화</button>
      <button id="btn-report">리포트 생성</button>
      <span class="status" id="status">대기 중</span>
    </div>
    <div id="report"></div>
  </section>

  <footer>myAISky · FastAPI mini backend · /api/weather</footer>
</div>

<script>
const $ = (id) => document.getElementById(id);
const fmt = (v, d = 1) => (v === null || v === undefined) ? '--' : Number(v).toFixed(d);

function render(w) {
  $('s-temp').innerHTML = fmt(w.temperature) + '<small>℃</small>';
  $('s-hum').innerHTML = fmt(w.humidity, 0) + '<small>%</small>';
  $('s-wind').innerHTML = fmt(w.wind_speed) + '<small>m/s</small>';
  $('s-cond').textContent = w.condition;
  $('observed').textContent = '관측 ' + w.observed_at;
  $('a-loc').textContent = w.location;
  $('a-src').textContent = w.source;
  const temps = w.hourly_trend.map(h => h.temp).filter(t => t !== null);
  $('a-max').textContent = temps.length ? Math.max(...temps).toFixed(1) + '℃' : '--';
  $('a-min').textContent = temps.length ? Math.min(...temps).toFixed(1) + '℃' : '--';
  drawChart(w.hourly_trend);
}

function drawChart(trend) {
  const svg = $('chart');
  if (!trend.length) { svg.innerHTML = '<text x="300" y="100" text-anchor="middle">추이 데이터 없음</text>'; return; }
  const W = 600, H = 200, P = { l: 30, r: 10, t: 15, b: 25 };
  const temps = trend.map(h => h.temp);
  const min = Math.floor(Math.min(...temps) - 1), max = Math.ceil(Math.max(...temps) + 1);
  const x = i => P.l + i * (W - P.l - P.r) / (trend.length - 1);
  const y = t => P.t + (max - t) * (H - P.t - P.b) / (max - min);
  const pts = trend.map((h, i) => `${x(i)},${y(h.temp)}`).join(' ');
  const nowH = new Date().getHours();
  let g = '';
  [min, (min + max) / 2, max].forEach(v => {
    g += `<line x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}" stroke="#EEE8DC"/>`;
    g += `<text x="${P.l - 6}" y="${y(v) + 3}" text-anchor="end">${v.toFixed(0)}</text>`;
  });
  trend.forEach((h, i) => { if (i % 3 === 0) g += `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${h.time}</text>`; });
  g += `<polygon points="${P.l},${H - P.b} ${pts} ${x(trend.length - 1)},${H - P.b}" fill="rgba(91,141,184,0.12)"/>`;
  g += `<polyline points="${pts}" fill="none" stroke="#5B8DB8" stroke-width="2.5" stroke-linejoin="round"/>`;
  if (trend[nowH]) g += `<circle cx="${x(nowH)}" cy="${y(trend[nowH].temp)}" r="5" fill="#C9803E" stroke="#fff" stroke-width="2"/>`;
  svg.innerHTML = g;
}

async function loadLogs() {
  try {
    const logs = await (await fetch('/api/logs')).json();
    $('logs').innerHTML = logs.map(l =>
      `<div class="row"><span class="t">${l.time}</span><span class="lv lv-${l.level}">${l.level}</span><span>${escapeHtml(l.message)}</span></div>`
    ).join('');
  } catch (e) { /* 서버 재시작 중일 수 있음 */ }
}

function escapeHtml(s) { return s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

async function call(url, method, label) {
  const btns = document.querySelectorAll('button');
  btns.forEach(b => b.disabled = true);
  $('status').textContent = label + ' 진행 중…';
  try {
    const res = await fetch(url, { method });
    if (!res.ok) throw new Error(res.status);
    const data = await res.json();
    $('status').textContent = label + ' 완료 · ' + new Date().toLocaleTimeString('ko-KR');
    return data;
  } catch (e) {
    $('status').textContent = label + ' 실패 (' + e.message + ')';
  } finally {
    btns.forEach(b => b.disabled = false);
    loadLogs();
  }
}

$('btn-sync').onclick = async () => { const w = await call('/api/sync', 'POST', '데이터 동기화'); if (w) render(w); };
$('btn-report').onclick = async () => {
  const r = await call('/api/report', 'POST', '리포트 생성');
  if (r) { $('report').style.display = 'block'; $('report').textContent = r.report; }
};

call('/api/weather', 'GET', '초기 데이터 로드').then(w => w && render(w));
setInterval(loadLogs, 5000);
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    return HTMLResponse(DASHBOARD_HTML)


if __name__ == "__main__":
    import uvicorn

    print("=" * 60)
    print(" myAISky 서버 실행 안내")
    print("-" * 60)
    print(" [로컬]     uvicorn app:app --reload --host 127.0.0.1 --port 8000")
    print(" [샌드박스] uvicorn app:app --host 0.0.0.0 --port 8000")
    print(" 대시보드:  http://127.0.0.1:8000")
    print(" 날씨 API:  http://127.0.0.1:8000/api/weather")
    print(" API 문서:  http://127.0.0.1:8000/docs")
    print("=" * 60)
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)
