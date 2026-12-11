const $ = (id) => document.getElementById(id);
const fmt = (v, d = 1) => (v === null || v === undefined) ? '--' : Number(v).toFixed(d);
const escapeHtml = (s) => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// 날씨 상태 → 아이콘 / 배경 테마
function weatherLook(cond, hour) {
  const night = hour < 6 || hour >= 19;
  const c = cond || '';
  if (/뇌우/.test(c)) return ['⛈️', 'rain'];
  if (/눈/.test(c) && /비|빗방울/.test(c)) return ['🌨️', 'snow'];
  if (/눈/.test(c)) return ['❄️', 'snow'];
  if (/빗방울|소나기/.test(c)) return ['🌦️', 'rain'];
  if (/비|강수/.test(c)) return ['🌧️', 'rain'];
  if (/안개/.test(c)) return ['🌫️', 'overcast'];
  if (/흐림/.test(c)) return ['☁️', 'overcast'];
  if (/구름/.test(c)) return [night ? '☁️' : '⛅', night ? 'night' : 'cloudy'];
  if (/맑음/.test(c)) return [night ? '🌙' : '☀️', night ? 'night' : 'sunny'];
  return ['🌤️', 'cloudy'];
}

function windDesc(v) {
  if (v === null || v === undefined) return '--';
  if (v < 1) return '고요함';
  if (v < 4) return '약한 바람';
  if (v < 9) return '약간 강한 바람';
  if (v < 14) return '강한 바람';
  return '매우 강한 바람';
}

function rainDesc(v) {
  if (v === null || v === undefined) return '--';
  if (v === 0) return '강수 없음';
  if (v < 3) return '약한 비';
  if (v < 15) return '보통 비';
  return '강한 비';
}

function render(w) {
  const [icon, theme] = weatherLook(w.condition, new Date().getHours());
  $('hero').dataset.theme = theme;
  $('h-icon').textContent = icon;
  $('h-temp').textContent = fmt(w.temperature);
  $('h-cond').textContent = w.condition;
  $('h-loc').textContent = w.grid ? `${w.location} · 격자 ${w.grid}` : w.location;
  $('h-src').textContent = w.stale ? 'KMA 초단기실황 · 캐시된 데이터' : 'KMA 초단기실황';
  $('h-src').title = w.source + (w.source_detail ? ' · ' + w.source_detail : '');
  $('h-max').textContent = w.today_max != null ? fmt(w.today_max) + '℃' : '--';
  $('h-min').textContent = w.today_min != null ? fmt(w.today_min) + '℃' : '--';
  $('h-time').textContent = w.observed_at.slice(11) + ' 관측' + (w.stale ? ' (캐시된 데이터)' : '');
  $('h-time').title = w.stale ? `기상청 수신 실패: ${w.error || ''}` : '';

  $('s-hum').innerHTML = fmt(w.humidity, 0) + '<small>%</small>';
  $('m-hum').style.width = (w.humidity ?? 0) + '%';
  $('s-wind').innerHTML = fmt(w.wind_speed) + '<small>m/s</small>';
  $('s-wind-desc').textContent = windDesc(w.wind_speed);
  $('s-rain').innerHTML = fmt(w.precipitation) + '<small>mm</small>';
  $('s-rain-desc').textContent = rainDesc(w.precipitation);

  $('observed').textContent = w.source;
  $('a-loc').textContent = w.grid ? `${w.location} (nx=${w.grid.split(',')[0]}, ny=${w.grid.split(',')[1]})` : w.location;
  $('a-src').textContent = w.source;
  $('a-src').title = w.source_detail || '';
  $('a-obs').textContent = w.observed_at;
  $('a-range').textContent = (w.today_max != null && w.today_min != null) ? fmt(w.today_max - w.today_min) + '℃' : '--';
  $('a-updated').textContent = new Date().toLocaleTimeString('ko-KR');
  $('chart-src').textContent = 'KMA 단기예보 · 오늘 시간별 (℃)';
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
  const ni = trend.findIndex(h => parseInt(h.time, 10) === nowH);
  if (ni >= 0) {
    g += `<line x1="${x(ni)}" x2="${x(ni)}" y1="${P.t}" y2="${H - P.b}" stroke="#C9803E" stroke-dasharray="3 3" opacity=".6"/>`;
    g += `<circle cx="${x(ni)}" cy="${y(trend[ni].temp)}" r="5" fill="#C9803E" stroke="#fff" stroke-width="2"/>`;
    g += `<text x="${x(ni)}" y="${y(trend[ni].temp) - 10}" text-anchor="middle" style="fill:#C9803E;font-weight:700">${trend[ni].temp}°</text>`;
  }
  svg.innerHTML = g;
}

async function loadLogs() {
  try {
    const logs = await (await fetch('/api/logs')).json();
    $('logs').innerHTML = logs.map(l =>
      `<div class="row"><span class="t">${l.time}</span><span class="lv lv-${escapeHtml(l.level)}">${escapeHtml(l.level)}</span><span>${escapeHtml(l.message)}</span></div>`
    ).join('');
  } catch (e) { /* 서버 재시작 중일 수 있음 */ }
}

async function loadRecords() {
  try {
    const rows = await (await fetch('/api/weather/logs?limit=50')).json();
    $('db-count').textContent = `weather_logs.db · 최근 ${rows.length}건`;
    $('db-rows').innerHTML = rows.length
      ? rows.map(r => `<tr><td>#${r.id}</td><td>${fmt(r.temperature)}℃</td><td>${escapeHtml(r.condition)}</td><td>${escapeHtml(r.timestamp.replace('T', ' ').slice(0, 16))}</td></tr>`).join('')
      : '<tr><td colspan="4" class="empty">아직 적재된 기록이 없습니다.</td></tr>';
  } catch (e) { /* 무시 */ }
}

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

$('btn-sync').onclick = async () => {
  const w = await call('/api/sync', 'POST', '데이터 동기화');
  if (w) { render(w); loadRecords(); }
};
$('btn-save').onclick = async () => {
  const r = await call('/api/weather/logs', 'POST', 'DB 저장');
  if (r) {
    loadRecords();
    $('status').textContent = r.created ? `DB 저장 완료 (#${r.record.id})` : `이미 저장된 관측입니다 (#${r.record.id})`;
  }
};
$('btn-report').onclick = async () => {
  const r = await call('/api/report', 'POST', '리포트 생성');
  if (r) { $('report').style.display = 'block'; $('report').textContent = r.report; }
};

// 실시간 반영: 처음 로드 후 5분마다 기상청 데이터 다시 조회 (백엔드가 새 관측이면 DB에 자동 적재)
async function refreshWeather() {
  try {
    const res = await fetch('/api/weather');
    if (res.ok) { render(await res.json()); loadRecords(); }
  } catch (e) { /* 다음 주기에 재시도 */ }
}

call('/api/weather', 'GET', '기상청 데이터 로드').then(w => { if (w) render(w); loadRecords(); });
setInterval(refreshWeather, 5 * 60 * 1000);
setInterval(loadLogs, 5000);
