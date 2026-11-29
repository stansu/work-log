/**
 * 假的差勤系統 API，兩個用途：
 *   node dev/mock.js         → http://127.0.0.1:8790/      書籤版示範（面板浮在假頁面上）
 *   node dev/mock.js         → http://127.0.0.1:8790/ui    本機版介面（資料同樣是假的）
 *
 * 加 ?drive=1 會自動跑一遍「選專案 → 計時 → 寫入工時」。
 * 專案名稱全部是虛構的，不要換成真實客戶。
 */
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

const panel = fs.readFileSync(path.join(__dirname, '..', 'docs', 'wl-panel.js'), 'utf8');
const localUI = fs.readFileSync(path.join(__dirname, '..', 'ui.html'), 'utf8');

const PROJECTS = [
  { project_no: '202604077', project_name: '北灣商場一期', accounting_no: 'B27005G' },
  { project_no: 'L26058G', project_name: '內部:設計部(D2)', accounting_no: 'L26058G' },
  { project_no: '202602033', project_name: 'A21 辦公大樓', accounting_no: 'B31012A' },
  { project_no: '202607153', project_name: 'OFC 台北辦公室', accounting_no: 'B29044E' },
  { project_no: '199001001', project_name: '範例專案 E', accounting_no: '' },
  { project_no: '199301013', project_name: '範例專案 F', accounting_no: 'B88022A' },
  { project_no: '199605144', project_name: '範例專案 G', accounting_no: 'B85189' },
  { project_no: '1998092902', project_name: '範例專案 H', accounting_no: 'B88093A' },
];

const DAYS = ['2026-11-02', '2026-11-03', '2026-11-05', '2026-11-06', '2026-11-09', '2026-11-11',
  '2026-11-12', '2026-11-16', '2026-11-18', '2026-11-20', '2026-11-23', '2026-11-25',
  '2026-11-26', '2026-11-27'];

const store = {};

const logFor = date => {
  if (store[date]) return store[date];
  const i = DAYS.indexOf(date);
  if (i < 0) return [];
  const p = PROJECTS[i % 4];
  return [{
    id: 'x' + i, work: '現場施工', hours: i % 3 === 0 ? 4 : 8, overtime: false,
    project_no: p.project_no, project_name: p.project_name, accounting_no: p.accounting_no,
  }];
};

const status = () => ({
  timestamp: Math.floor(Date.now() / 1000),
  in: null, out: null, in_position: 'rh', out_position: 'rh',
  setting: { launch_begin: '12:00', lunch_end: '13:30', in_begin: '08:00', in_end: '09:30', out_begin: '17:30', out_end: '19:00' },
});

const json = (res, body, code = 200) => {
  res.writeHead(code, { 'content-type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(body));
};

const readBody = async req => {
  let s = '';
  for await (const c of req) s += c;
  return s;
};

const DRIVE = `<script>
  const tick = (ms, fn) => setTimeout(fn, ms);
  tick(400, () => { const i = document.querySelector('#wl-root .wl-search'); if (!i) return;
    i.focus(); i.value = '商'; i.dispatchEvent(new Event('input', { bubbles: true })); });
  tick(700, () => { const o = document.querySelector('#wl-root .wl-opt[data-i="0"]');
    if (o) o.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); });
  tick(950, () => { const b = document.querySelector('#wl-root .wl-start'); if (b) b.click(); });
  tick(1400, () => { const b = document.querySelector('#wl-root .wl-t-stop'); if (b) b.click(); });
  tick(1800, () => { const b = document.querySelector('#wl-root .wl-pend-save'); if (b) b.click(); });
</script>`;

http.createServer(async (req, res) => {
  const u = new URL(req.url, 'http://x');
  const p = u.pathname;

  // ---- 延後 load，讓截圖能等到資料 ----
  if (p === '/slow.png') {
    await new Promise(r => setTimeout(r, 5000));
    res.writeHead(404);
    return res.end();
  }

  // ---- 書籤版示範頁 ----
  if (p === '/' || p === '/index.html') {
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8', 'set-cookie': 'XSRF-TOKEN=mock-token; Path=/' });
    return res.end(`<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><title>模擬打卡頁</title>
<style>body{margin:0;font:16px system-ui;background:#eef1f5;color:#334}.m{padding:40px;max-width:600px;margin:0 auto}h1{font-size:20px}</style>
</head><body><div class="m"><h1>模擬的打卡頁</h1>
<p>這裡代表差勤系統的網頁。右下角那顆按鈕是書籤注入的。</p>
<p>資料全部來自本機的假 API，專案名稱是虛構的。</p></div>
<img src="/slow.png" style="display:none">
<script>try { localStorage.removeItem('wl_timer_v1'); localStorage.removeItem('wl_theme_v1'); } catch (e) {}</script>
<script src="/wl-panel.js"></script>
${u.searchParams.has('drive') ? DRIVE : ''}
</body></html>`);
  }

  if (p === '/wl-panel.js') {
    res.writeHead(200, { 'content-type': 'application/javascript; charset=utf-8' });
    return res.end(panel);
  }

  // ---- 本機版介面（資料走假 API）----
  if (p === '/ui') {
    let h = localUI;
    if (u.searchParams.has('open')) {
      h = h.replace('<details id="hours-card">', '<details id="hours-card" open>')
           .replace('<details id="records-card">', '<details id="records-card" open>');
    }
    if (!u.searchParams.has('theme')) {
      h = h.replace('<script>\nconst $ = id', `<script>localStorage.removeItem('wl_theme_v1');</script>\n<script>\nconst $ = id`);
    }
    if (!u.searchParams.has('run')) {
      h = h.replace('<script>\nconst $ = id', `<script>localStorage.removeItem('wl_timer_v1');</script>\n<script>\nconst $ = id`);
    }
    if (u.searchParams.has('run')) {
      const t = { no: '202604077', name: '北灣商場一期', acc: 'B27005G', work: '現場施工', start: Date.now() - 2 * 3600e3 - 23 * 60e3 };
      h = h.replace('<script>\nconst $ = id', `<script>localStorage.setItem('wl_timer_v1', ${JSON.stringify(JSON.stringify(t))});</script>\n<script>\nconst $ = id`);
    }
    if (u.searchParams.has('theme')) {
      const theme = { mode: u.searchParams.get('theme'), accent: u.searchParams.get('accent') || '#1e5bb8', accent2: u.searchParams.get('accent2') || '#1a7f4b' };
      h = h.replace('<script>\nconst $ = id', `<script>localStorage.setItem('wl_theme_v1', ${JSON.stringify(JSON.stringify(theme))});</script>\n<script>\nconst $ = id`);
    }
    if (u.searchParams.get('q')) {
      const q = u.searchParams.get('q');
      h = h.replace('</body>', `<script>setTimeout(() => {
        const i = document.getElementById('t-search');
        if (i) i.value = ${JSON.stringify(q)};
        query = ${JSON.stringify(q)}; optsOpen = true; renderOpts();
      }, 1600);</script></body>`);
    }
    if (u.searchParams.has('sheet')) {
      h = h.replace('</body>', `<script>setTimeout(() => document.getElementById('gear').click(), 900);</script></body>`);
    }
    h = h.replace('</body>', '<img src="/slow.png" style="display:none"></body>');
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    return res.end(h);
  }

  // ---- 假 API：本機版 (/api/*) ----
  if (p === '/api/status') return json(res, Object.assign({ date: u.searchParams.get('date') || new Date().toISOString().slice(0, 10) }, status()));
  if (p === '/api/projects') return json(res, PROJECTS);
  if (p === '/api/overview') {
    return json(res, [
      { name: '當年度剩餘特休', count: 192, unit: '小時', deadline: '2027/08/24' },
      { name: '上年度剩餘特休', count: 48, unit: '小時', deadline: '2027/08/24' },
      { key: 'sign_off', name: '待簽核申請單', count: 0, unit: '張' },
    ]);
  }
  if (p === '/api/logs') return json(res, { records: logFor(u.searchParams.get('date') || '') });
  if (p === '/api/records') {
    return json(res, { records: DAYS.slice().reverse().map(d => ({ date: d, in: '08:5' + (d.slice(-1) % 6), out: '18:3' + (d.slice(-1) % 6), punch_status: '' })) });
  }
  if (p === '/api/hours') {
    const days = DAYS.map(d => {
      const rows = logFor(d);
      return { date: d, hours: rows.reduce((s, r) => s + r.hours, 0), count: rows.length };
    });
    const total = Math.round(days.reduce((s, d) => s + d.hours, 0) * 100) / 100;
    const used = new Map();
    DAYS.forEach(d => logFor(d).forEach(r => {
      const cur = used.get(r.project_no) || { project_no: r.project_no, project_name: r.project_name, accounting_no: r.accounting_no, lastUsed: d, uses: 0, hours: 0 };
      cur.lastUsed = d; cur.uses++; cur.hours += r.hours;
      used.set(r.project_no, cur);
    }));
    return json(res, { days, total, projects: [...used.values()].sort((a, b) => b.lastUsed.localeCompare(a.lastUsed)) });
  }

  // ---- 假 API：書籤版 (/check/*) ----
  if (p === '/check/status') return json(res, status());
  if (p === '/check/records') {
    return json(res, { records: DAYS.slice().reverse().map(d => ({ date: d, in: '08:5' + (d.slice(-1) % 6), out: '18:3' + (d.slice(-1) % 6), punch_status: '' })) });
  }
  if (p === '/check/overview') {
    return json(res, [
      { name: '當年度剩餘特休', count: 192, unit: '小時', deadline: '2027/08/24' },
      { name: '上年度剩餘特休', count: 48, unit: '小時', deadline: '2027/08/24' },
    ]);
  }
  if (p === '/check/breakdown/overview') {
    return json(res, { records: DAYS.slice().reverse().map(d => ({ date: d })) });
  }
  if (p === '/check/breakdown/autocomplete') return json(res, PROJECTS);
  if (p === '/check/breakdown/records' && req.method === 'GET') {
    return json(res, { records: logFor(u.searchParams.get('date') || '') });
  }
  if (p === '/check/breakdown/records' && req.method === 'POST') {
    const parsed = JSON.parse((await readBody(req)) || '{}');
    store[parsed.date] = (parsed.payload || []).map((r, i) => Object.assign({ id: 'n' + i, overtime: false }, r));
    return json(res, []);
  }
  if (p === '/check/punch-in' || p === '/check/punch-out') {
    return json(res, Math.floor(Date.now() / 1000));
  }

  json(res, { error: 'not found' }, 404);
}).listen(8790, '127.0.0.1', () => console.log('mock 8790'));
