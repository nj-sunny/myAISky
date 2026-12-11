const $ = (id) => document.getElementById(id);
const fmt = (v, d = 1) => (v === null || v === undefined) ? '--' : Number(v).toFixed(d);
const escapeHtml = (s) => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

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
      `<div class="row"><span class="t">${l.time}</span><span class="lv lv-${escapeHtml(l.level)}">${escapeHtml(l.level)}</span><span>${escapeHtml(l.message)}</span></div>`
    ).join('');
  } catch (e) { /* 서버 재시작 중일 수 있음 */ }
}

async function loadRecords() {
  try {
    const rows = await (await fetch('/api/weather/logs?limit=50')).json();
    $('db-count').textContent = `weather_logs.db · 최근 ${rows.length}건`;
    $('db-rows').innerHTML = rows.length
      ? rows.map(r => `<tr><td>#${r.id}</td><td>${fmt(r.temperature)}℃</td><td>${escapeHtml(r.condition)}</td><td>${escapeHtml(r.timestamp.replace('T', ' '))}</td></tr>`).join('')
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
  if (r) loadRecords();
};
$('btn-report').onclick = async () => {
  const r = await call('/api/report', 'POST', '리포트 생성');
  if (r) { $('report').style.display = 'block'; $('report').textContent = r.report; }
};

call('/api/weather', 'GET', '초기 데이터 로드').then(w => w && render(w));
loadRecords();
setInterval(loadLogs, 5000);
