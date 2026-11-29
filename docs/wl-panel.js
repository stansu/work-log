/**
 * 打卡小工具 — Bookmarklet 版
 *
 * 在差勤系統的頁面上執行，直接用同源 API，所以沒有 CORS / SameSite 問題，
 * 也不需要任何伺服器。密碼從頭到尾不經過這個腳本 —— 用的是你瀏覽器裡現成的登入狀態。
 *
 * 由 bookmarklet 以 <script> 注入：
 *   javascript:(function(){var s=document.createElement('script');
 *     s.src='<你的網址>/wl-panel.js?'+Date.now();document.body.appendChild(s)})()
 */
(function () {
  'use strict';

  if (window.__wlPanelLoaded) {
    // 已經載入過就只把面板叫出來
    if (window.__wlPanelToggle) window.__wlPanelToggle();
    return;
  }
  window.__wlPanelLoaded = true;

  // ---------------------------------------------------------------- 樣式

  const CSS = `
  #wl-root {
    position: fixed; inset: 0; z-index: 2147483000; pointer-events: none;
    font-family: -apple-system, "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", system-ui, sans-serif;
    font-size: 16px; line-height: 1.55; text-align: left;
    color-scheme: light;
    --bg: #f5f6f8; --card: #fff; --ink: #1b2330; --muted: #6b7684; --line: #e3e7ec;
    --accent: #1e5bb8; --accent-ink: #fff; --accent-dark: #17458c;
    --accent2: #1a7f4b; --accent2-ink: #fff;
    --red: #b3261e;
  }
  #wl-root[data-theme="dark"] {
    color-scheme: dark;
    --bg: #14181d; --card: #1c2229; --ink: #e8edf3; --muted: #98a3b0; --line: #2b333d;
    --red: #f2726a;
  }
  @media (prefers-color-scheme: dark) {
    #wl-root[data-theme="auto"] {
      color-scheme: dark;
      --bg: #14181d; --card: #1c2229; --ink: #e8edf3; --muted: #98a3b0; --line: #2b333d;
      --red: #f2726a;
    }
  }
  #wl-root, #wl-root * { box-sizing: border-box; }

  #wl-root .wl-fab {
    position: fixed; right: 20px; bottom: 20px; width: 54px; height: 54px; border-radius: 50%;
    border: 0; background: var(--accent); color: var(--accent-ink); font-size: 22px;
    box-shadow: 0 6px 20px rgba(0,0,0,.28); cursor: pointer; pointer-events: auto;
    display: grid; place-items: center; padding: 0;
  }
  #wl-root .wl-fab:hover { background: var(--accent-dark); }

  #wl-root .wl-mask {
    position: fixed; inset: 0; background: rgba(10,14,20,.45); pointer-events: auto;
    display: grid; place-items: center; padding: 20px; overflow: auto;
  }
  #wl-root .wl-mask[hidden] { display: none; }

  #wl-root .wl-panel {
    width: 100%; max-width: 520px; max-height: calc(100vh - 40px); overflow: auto;
    background: var(--bg); color: var(--ink); border-radius: 16px;
    box-shadow: 0 24px 60px rgba(0,0,0,.35); padding: 20px 18px 26px; position: relative;
  }

  #wl-root .wl-top { position: relative; text-align: center; margin-bottom: 18px; }
  #wl-root .wl-date { color: var(--muted); font-size: 14px; letter-spacing: .08em; }
  #wl-root .wl-time { font-size: 42px; font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.15; }
  #wl-root .wl-x, #wl-root .wl-gear {
    position: absolute; top: 0; width: 34px; height: 34px; border-radius: 50%;
    border: 1px solid var(--line); background: var(--card); color: var(--muted);
    font-size: 15px; line-height: 1; cursor: pointer; display: grid; place-items: center; padding: 0;
  }
  #wl-root .wl-x { right: 0; }
  #wl-root .wl-gear { right: 42px; }

  #wl-root .wl-card {
    background: var(--card); border: 1px solid var(--line); border-radius: 14px;
    padding: 14px 16px; margin-bottom: 12px;
  }
  #wl-root .wl-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 6px 0; }
  #wl-root .wl-row + .wl-row { border-top: 1px solid var(--line); }
  #wl-root .wl-k { color: var(--muted); font-size: 14px; }
  #wl-root .wl-v { font-variant-numeric: tabular-nums; font-weight: 600; }
  #wl-root .wl-v.set { color: var(--accent2); }
  #wl-root .wl-v.miss { color: var(--muted); font-weight: 400; }
  #wl-root .wl-sub { color: var(--muted); font-size: 13px; font-weight: 400; }

  #wl-root .wl-acts { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 6px; }
  #wl-root .wl-punch {
    position: relative; overflow: hidden; font: inherit; font-weight: 600; border: 0;
    border-radius: 12px; padding: 16px 10px; background: var(--accent); color: var(--accent-ink);
    cursor: pointer; touch-action: none; user-select: none;
  }
  #wl-root .wl-punch:disabled { opacity: .45; cursor: default; }
  #wl-root .wl-punch .wl-fill { position: absolute; inset: 0 auto 0 0; width: 0; background: rgba(0,0,0,.22); }
  #wl-root .wl-punch .wl-lbl { position: relative; }
  #wl-root .wl-hint { text-align: center; color: var(--muted); font-size: 12.5px; margin-bottom: 14px; }

  #wl-root h2 { font-size: 13.5px; color: var(--muted); font-weight: 600; letter-spacing: .06em; margin: 0 0 8px; }
  #wl-root table { width: 100%; border-collapse: collapse; font-size: 14px; font-variant-numeric: tabular-nums; }
  #wl-root td { padding: 5px 0; border-bottom: 1px solid var(--line); }
  #wl-root tr:last-child td { border-bottom: 0; }
  #wl-root td.wl-n { text-align: right; white-space: nowrap; }
  #wl-root td.wl-d { width: 58px; color: var(--muted); }
  #wl-root .wl-muted { color: var(--muted); font-size: 13px; }
  #wl-root a { color: var(--accent); }

  #wl-root details { background: var(--card); border: 1px solid var(--line); border-radius: 14px; margin-bottom: 12px; }
  #wl-root summary {
    list-style: none; cursor: pointer; padding: 14px 16px; display: flex;
    justify-content: space-between; align-items: center; font-size: 13.5px;
    font-weight: 600; color: var(--muted); letter-spacing: .06em;
  }
  #wl-root summary::-webkit-details-marker { display: none; }
  #wl-root .wl-chev {
    width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent;
    border-top: 6px solid var(--muted); transition: transform .2s;
  }
  #wl-root details[open] .wl-chev { transform: rotate(180deg); }
  #wl-root details[open] summary { border-bottom: 1px solid var(--line); }
  #wl-root .wl-body { padding: 6px 16px 12px; }
  #wl-root .wl-total {
    display: flex; justify-content: space-between; padding-top: 8px; margin-top: 6px;
    border-top: 1px solid var(--line); font-weight: 700;
  }

  #wl-root .wl-timer { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin: 2px 0 10px; }
  #wl-root .wl-tp { font-weight: 600; font-size: 15px; }
  #wl-root .wl-el { font-variant-numeric: tabular-nums; font-size: 24px; font-weight: 700; }
  #wl-root .wl-st { color: var(--muted); font-size: 12.5px; }

  #wl-root .wl-field { margin-bottom: 9px; }
  #wl-root .wl-field > label { display: block; font-size: 12.5px; color: var(--muted); margin-bottom: 5px; }
  #wl-root select, #wl-root input[type="text"], #wl-root input[type="number"] {
    width: 100%; font: inherit; font-size: 14px; padding: 9px 11px; border-radius: 10px;
    border: 1px solid var(--line); background: var(--bg); color: var(--ink);
  }
  #wl-root .wl-btns { display: flex; gap: 10px; }
  #wl-root .wl-btn {
    flex: 1; font: inherit; font-size: 14px; font-weight: 600; padding: 11px; border-radius: 10px;
    border: 1px solid var(--line); background: transparent; color: var(--ink); cursor: pointer;
  }
  #wl-root .wl-btn.primary { background: var(--accent); color: var(--accent-ink); border-color: var(--accent); }
  #wl-root .wl-btn.good { background: var(--accent2); color: var(--accent2-ink); border-color: var(--accent2); }
  #wl-root .wl-btn:disabled { opacity: .45; cursor: default; }

  #wl-root .wl-combo { position: relative; }
  #wl-root .wl-opts {
    position: absolute; left: 0; right: 0; top: calc(100% + 4px); z-index: 5;
    background: var(--card); border: 1px solid var(--line); border-radius: 10px;
    max-height: 240px; overflow: auto; box-shadow: 0 10px 28px rgba(0,0,0,.18);
  }
  #wl-root .wl-grp {
    position: sticky; top: 0; padding: 5px 12px; font-size: 11.5px; letter-spacing: .06em;
    color: var(--muted); background: var(--bg); border-bottom: 1px solid var(--line);
  }
  #wl-root .wl-opt { display: flex; gap: 8px; align-items: baseline; padding: 8px 12px; font-size: 14px; cursor: pointer; }
  #wl-root .wl-opt:hover, #wl-root .wl-opt.act { background: var(--bg); }
  #wl-root .wl-no { color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
  #wl-root .wl-nm { flex: 1; }
  #wl-root .wl-lu { color: var(--muted); font-size: 12px; }
  #wl-root .wl-picked {
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
    padding: 9px 11px; border: 1px solid var(--line); border-radius: 10px; background: var(--bg); font-size: 14px;
  }
  #wl-root .wl-change { border: 0; background: transparent; color: var(--accent); font: inherit; font-size: 13px; cursor: pointer; }

  #wl-root .wl-sheet { position: fixed; inset: 0; background: rgba(0,0,0,.45); display: grid; place-items: center; z-index: 10; padding: 18px; pointer-events: auto; }
  #wl-root .wl-sheet[hidden] { display: none; }
  #wl-root .wl-sheet-in { background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 20px; width: 100%; max-width: 320px; }
  #wl-root .wl-sheet-in h3 { margin: 0 0 14px; font-size: 15px; color: var(--ink); }
  #wl-root .wl-seg { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }
  #wl-root .wl-seg button {
    padding: 8px; border-radius: 9px; border: 1px solid var(--line); background: var(--bg);
    color: var(--ink); font: inherit; font-size: 13px; cursor: pointer;
  }
  #wl-root .wl-seg button.on { background: var(--accent); color: var(--accent-ink); border-color: var(--accent); }
  #wl-root .wl-sheet-in > label { display: block; font-size: 12.5px; color: var(--muted); margin: 14px 0 7px; }
  #wl-root .wl-sw-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  #wl-root .wl-sw { width: 28px; height: 28px; border-radius: 50%; border: 2px solid transparent; cursor: pointer; padding: 0; }
  #wl-root .wl-sw.on { border-color: var(--ink); }
  #wl-root .wl-sw.custom {
    display: grid; place-items: center; border: 1px dashed var(--line); background: var(--bg);
    color: var(--muted); font-size: 14px; position: relative; overflow: hidden;
  }
  #wl-root .wl-sw.custom input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
  #wl-root .wl-done { margin-top: 18px; width: 100%; }

  #wl-root .wl-toast {
    position: fixed; left: 50%; bottom: 88px; transform: translate(-50%, 16px);
    background: var(--ink); color: var(--bg); padding: 10px 18px; border-radius: 999px;
    font-size: 14px; font-weight: 500; opacity: 0; transition: opacity .2s, transform .2s;
    max-width: 80vw; text-align: center; pointer-events: none;
  }
  #wl-root .wl-toast.show { opacity: 1; transform: translate(-50%, 0); }
  #wl-root .wl-toast.err { background: var(--red); color: #fff; }
  `;

  // ---------------------------------------------------------------- 工具

  const PHASES = ['設計合約', '設計圖', '預算', '施工圖', '工程合約', '現場施工', '收尾', '其他'];
  const TKEY = 'wl_theme_v1';
  const TMKEY = 'wl_timer_v1';
  const ACCENTS = ['#1e5bb8', '#0f766e', '#7c3aed', '#c2410c', '#be123c', '#475569'];
  const ACCENTS2 = ['#1a7f4b', '#0e7490', '#b45309', '#7c3aed', '#b3261e', '#475569'];

  const p2 = n => String(n).padStart(2, '0');
  const round = n => Math.round(n * 100) / 100;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const stamp = d => p2(d.getHours()) + ':' + p2(d.getMinutes());
  const today = () => {
    const d = new Date();
    return d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate());
  };

  function hhmmss(ms) {
    const s = Math.max(0, Math.floor(ms / 1000));
    return p2(Math.floor(s / 3600)) + ':' + p2(Math.floor(s / 60) % 60) + ':' + p2(s % 60);
  }

  // ---------------------------------------------------------------- 資料層

  async function apiGet(path) {
    const res = await fetch(path, {
      credentials: 'same-origin',
      headers: { accept: 'application/json', 'x-requested-with': 'XMLHttpRequest' },
    });
    const text = await res.text();
    if (/^\s*<!DOCTYPE/i.test(text)) throw new Error('登入狀態失效，請重新登入後再按一次書籤');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    try { return JSON.parse(text); } catch { throw new Error('回應格式不對'); }
  }

  async function apiPost(path, body) {
    const m = document.cookie.match(/(?:^|;\s*)XSRF-TOKEN=([^;]+)/);
    const headers = {
      accept: 'application/json',
      'x-requested-with': 'XMLHttpRequest',
      'content-type': 'application/json',
    };
    if (m) headers['x-xsrf-token'] = decodeURIComponent(m[1]);
    const res = await fetch(path, {
      method: 'POST',
      credentials: 'same-origin',
      headers,
      body: JSON.stringify(body),
    });
    const text = await res.text();
    if (res.status === 419) throw new Error('CSRF 驗證失敗，請重新整理頁面再試');
    if (/^\s*<!DOCTYPE/i.test(text)) throw new Error('登入狀態失效，請重新登入');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    try { return JSON.parse(text); } catch { return text; }
  }

  const api = {
    status: date => apiGet('/check/status?date=' + date),
    records: async () => {
      const d = today();
      const start = d.slice(0, 8) + '01';
      const data = await apiGet(`/check/records?start=${start}&end=${d}`);
      return (data.records || []).filter(r => r.date >= start && r.date <= d);
    },
    logs: date => apiGet('/check/breakdown/records?date=' + date),
    projects: () => apiGet('/check/breakdown/autocomplete?q=&c=project_no'),
    overview: () => apiGet('/check/overview'),
    punch: (kind, location, date) => apiPost('/check/punch-' + kind, { location, date }),
    addHours: (date, payload) => apiPost('/check/breakdown/records', { date, payload }),
    async month() {
      const d = today();
      const start = d.slice(0, 8) + '01';
      const ov = await apiGet(`/check/breakdown/overview?start=${start}&end=${d}`);
      const dates = (ov.records || []).map(r => r.date).filter(x => x >= start && x <= d).sort();

      const perDay = await Promise.all(dates.map(async date => {
        const rec = await apiGet('/check/breakdown/records?date=' + date);
        return { date, rows: rec.records || [] };
      }));

      const used = new Map();
      for (const { date, rows } of perDay) {
        for (const r of rows) {
          if (!r.project_no) continue;
          const cur = used.get(r.project_no) || {
            project_no: r.project_no,
            project_name: r.project_name || '',
            accounting_no: r.accounting_no || '',
            lastUsed: date, uses: 0, hours: 0,
          };
          cur.lastUsed = date;
          cur.uses += 1;
          cur.hours = round(cur.hours + Number(r.hours || 0));
          used.set(r.project_no, cur);
        }
      }

      const days = perDay.map(({ date, rows }) => ({
        date,
        hours: round(rows.reduce((s, r) => s + Number(r.hours || 0), 0)),
        count: rows.length,
      }));

      return {
        days,
        total: round(days.reduce((s, x) => s + x.hours, 0)),
        projects: [...used.values()].sort((a, b) => b.lastUsed.localeCompare(a.lastUsed) || b.uses - a.uses),
      };
    },
  };

  // ---------------------------------------------------------------- 主題

  let theme = { mode: 'auto', accent: ACCENTS[0], accent2: ACCENTS2[0] };
  try { Object.assign(theme, JSON.parse(localStorage.getItem(TKEY) || '{}')); } catch (e) { /* 忽略 */ }

  function hexToRgb(h) {
    h = String(h).replace('#', '');
    if (h.length === 3) h = h.split('').map(c => c + c).join('');
    const n = parseInt(h, 16);
    if (Number.isNaN(n)) return [30, 91, 184];
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  const toHex = c => '#' + c.map(v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('');
  const shade = (hex, t) => toHex(hexToRgb(hex).map(v => v * (1 - t)));
  const tint = (hex, t) => toHex(hexToRgb(hex).map(v => v + (255 - v) * t));

  function luminance(hex) {
    const [r, g, b] = hexToRgb(hex).map(v => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  const mqDark = matchMedia('(prefers-color-scheme: dark)');

  function applyTheme() {
    if (!root) return;
    root.dataset.theme = theme.mode;
    const dark = theme.mode === 'dark' || (theme.mode === 'auto' && mqDark.matches);

    let a = theme.accent;
    let a2 = theme.accent2;
    if (dark) {
      if (luminance(a) < 0.3) a = tint(a, 0.42);
      if (luminance(a2) < 0.3) a2 = tint(a2, 0.42);
    }

    root.style.setProperty('--accent', a);
    root.style.setProperty('--accent-dark', shade(a, 0.18));
    root.style.setProperty('--accent-ink', luminance(a) > 0.55 ? '#101418' : '#ffffff');
    root.style.setProperty('--accent2', a2);
    root.style.setProperty('--accent2-ink', luminance(a2) > 0.55 ? '#101418' : '#ffffff');
  }

  const saveTheme = () => localStorage.setItem(TKEY, JSON.stringify(theme));

  // ---------------------------------------------------------------- 狀態

  let root = null;
  let state = { date: today(), status: null };
  let allProjects = [];
  let recentProjects = [];
  let picked = null;
  let query = '';
  let optsOpen = false;
  let activeIdx = -1;
  let timer = null;
  let pending = null;
  let monthCache = null;

  try { timer = JSON.parse(localStorage.getItem(TMKEY) || 'null'); } catch (e) { timer = null; }

  const saveTimer = () => {
    if (timer) localStorage.setItem(TMKEY, JSON.stringify(timer));
    else localStorage.removeItem(TMKEY);
  };

  // ---------------------------------------------------------------- 介面

  const $ = sel => root.querySelector(sel);

  function toast(msg, isErr) {
    const t = $('.wl-toast');
    if (!t) return;
    t.textContent = msg;
    t.className = 'wl-toast show' + (isErr ? ' err' : '');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => { t.className = 'wl-toast'; }, isErr ? 6500 : 2500);
  }

  const SHELL = `
    <button class="wl-fab" title="打卡小工具">⏱</button>
    <div class="wl-mask" hidden>
      <div class="wl-panel">
        <div class="wl-top">
          <div class="wl-date">—</div>
          <div class="wl-time">--:--</div>
          <button class="wl-x" title="關閉">✕</button>
          <button class="wl-gear" title="外觀">⚙</button>
        </div>
        <div class="wl-body-in"></div>
      </div>
    </div>
    <div class="wl-sheet" hidden>
      <div class="wl-sheet-in">
        <h3>外觀</h3>
        <div class="wl-seg">
          <button data-mode="auto">跟隨系統</button>
          <button data-mode="light">亮</button>
          <button data-mode="dark">暗</button>
        </div>
        <label>主色</label>
        <div class="wl-sw-row" data-sw="accent"></div>
        <label>副色</label>
        <div class="wl-sw-row" data-sw="accent2"></div>
        <button class="wl-btn wl-done">完成</button>
      </div>
    </div>
    <div class="wl-toast"></div>
  `;

  function bodyHTML() {
    return `
      <div class="wl-card">
        <div class="wl-row"><span class="wl-k">上班</span><span class="wl-v miss wl-in">—</span></div>
        <div class="wl-row"><span class="wl-k">下班</span><span class="wl-v miss wl-out">—</span></div>
        <div class="wl-row"><span class="wl-k">上班時段</span><span class="wl-v wl-inwin">—</span></div>
        <div class="wl-row"><span class="wl-k">下班時段</span><span class="wl-v wl-outwin">—</span></div>
      </div>

      <div class="wl-acts">
        <button class="wl-punch" data-kind="in"><span class="wl-fill"></span><span class="wl-lbl">上班打卡</span></button>
        <button class="wl-punch" data-kind="out"><span class="wl-fill"></span><span class="wl-lbl">下班打卡</span></button>
      </div>
      <div class="wl-hint">按住 1.2 秒才會送出（防誤觸）</div>

      <div class="wl-card">
        <h2>專案計時</h2>
        <div class="wl-timer-slot"></div>
      </div>

      <div class="wl-card">
        <h2>今日工時回報</h2>
        <div class="wl-logs wl-muted">載入中…</div>
      </div>

      <details class="wl-hours-card">
        <summary><span>本月工時 <span class="wl-muted wl-hours-sum"></span></span><span class="wl-chev"></span></summary>
        <div class="wl-body">
          <table><tbody class="wl-hours"><tr><td class="wl-muted">載入中…</td></tr></tbody></table>
          <div class="wl-total"><span>總計</span><span class="wl-hours-total">—</span></div>
        </div>
      </details>

      <details>
        <summary><span>本月打卡紀錄</span><span class="wl-chev"></span></summary>
        <div class="wl-body">
          <table><tbody class="wl-records"><tr><td class="wl-muted">載入中…</td></tr></tbody></table>
        </div>
      </details>

      <div class="wl-card">
        <h2>假勤</h2>
        <div class="wl-overview wl-muted">載入中…</div>
        <div style="margin-top:10px"><a href="/attendance/punch" target="_blank" rel="noopener">打錯卡？去申請補打卡 →</a></div>
      </div>
    `;
  }

  // ---------------------------------------------------------------- 渲染

  function paintStatus() {
    const s = state.status;
    if (!s) return;
    const wd = '日一二三四五六'[new Date(state.date + 'T00:00:00').getDay()];
    const [y, m, d] = state.date.split('-');
    $('.wl-date').textContent = `${y} 年 ${+m} 月 ${+d} 日　週${wd}`;

    $('.wl-in').textContent = s.in || '—';
    $('.wl-in').className = 'wl-v wl-in ' + (s.in ? 'set' : 'miss');
    $('.wl-out').textContent = s.out || '—';
    $('.wl-out').className = 'wl-v wl-out ' + (s.out ? 'set' : 'miss');

    const st = s.setting || {};
    $('.wl-inwin').textContent = st.in_begin ? `${st.in_begin}–${st.in_end}` : '—';
    $('.wl-outwin').textContent = st.out_begin ? `${st.out_begin}–${st.out_end}` : '—';

    const btnIn = $('.wl-punch[data-kind="in"]');
    const btnOut = $('.wl-punch[data-kind="out"]');
    btnIn.disabled = !!s.in;
    btnOut.disabled = !!s.out || !s.in;
    btnIn.querySelector('.wl-lbl').textContent = s.in ? '已打上班卡' : '上班打卡';
    btnOut.querySelector('.wl-lbl').textContent = s.out ? '已打下班卡' : '下班打卡';
  }

  function renderTimerCard() {
    const box = $('.wl-timer-slot');
    if (!box) return;

    if (pending) {
      box.innerHTML = `
        <div class="wl-timer">
          <div>
            <div class="wl-tp">${esc(pending.name)}</div>
            <div class="wl-st">${stamp(new Date(pending.start))} → ${stamp(new Date(pending.end))}</div>
          </div>
          <div class="wl-el">${pending.hours} h</div>
        </div>
        <div class="wl-field">
          <label>要寫入的時數（可改）</label>
          <input type="number" class="wl-pend-hours" step="0.25" min="0.25" max="24" value="${pending.hours}">
        </div>
        <div class="wl-field">
          <label>工作階段</label>
          <select class="wl-pend-work">${PHASES.map(p => `<option${p === pending.work ? ' selected' : ''}>${p}</option>`).join('')}</select>
        </div>
        <div class="wl-btns">
          <button class="wl-btn wl-pend-cancel">放棄</button>
          <button class="wl-btn good wl-pend-save">寫入工時回報</button>
        </div>`;
      $('.wl-pend-cancel').onclick = () => { pending = null; renderTimerCard(); };
      $('.wl-pend-save').onclick = commitPending;
      return;
    }

    if (timer) {
      box.innerHTML = `
        <div class="wl-timer">
          <div>
            <div class="wl-tp">${esc(timer.name)}</div>
            <div class="wl-st">${timer.no} · ${esc(timer.work)} · ${stamp(new Date(timer.start))} 開始</div>
          </div>
          <div class="wl-el wl-elapsed">${hhmmss(Date.now() - timer.start)}</div>
        </div>
        <div class="wl-btns">
          <button class="wl-btn wl-t-cancel">取消</button>
          <button class="wl-btn primary wl-t-stop">結束</button>
        </div>`;
      $('.wl-t-cancel').onclick = () => {
        if (!confirm('取消這次計時？不會寫入任何紀錄。')) return;
        timer = null; saveTimer(); renderTimerCard();
      };
      $('.wl-t-stop').onclick = () => {
        const end = Date.now();
        const hours = Math.max(0.25, Math.round((end - timer.start) / 3600000 * 4) / 4);
        pending = Object.assign({}, timer, { end, hours });
        timer = null; saveTimer(); renderTimerCard();
      };
      return;
    }

    box.innerHTML = `
      <div class="wl-field">
        <label>專案</label>
        <div class="wl-pick-slot"></div>
      </div>
      <div class="wl-field">
        <label>工作階段</label>
        <select class="wl-work">${PHASES.map(p => `<option>${p}</option>`).join('')}</select>
      </div>
      <div class="wl-btns"><button class="wl-btn primary wl-start">開始計時</button></div>`;

    $('.wl-start').onclick = () => {
      if (!picked) { toast('先選一個專案', true); return; }
      timer = {
        no: picked.project_no,
        name: picked.project_name,
        acc: picked.accounting_no || '',
        work: $('.wl-work').value,
        start: Date.now(),
      };
      saveTimer(); renderTimerCard();
      toast('開始計時：' + picked.project_name);
    };

    renderPick();
  }

  function visibleProjects() {
    const seen = new Set();
    const out = [];
    for (const p of recentProjects) {
      if (seen.has(p.project_no)) continue;
      seen.add(p.project_no);
      out.push(Object.assign({ recent: true }, p));
    }
    for (const p of allProjects) {
      if (seen.has(p.project_no)) continue;
      seen.add(p.project_no);
      out.push(Object.assign({ recent: false }, p));
    }
    const q = query.trim().toLowerCase();
    if (!q) return out;
    return out.filter(p => (p.project_no + ' ' + p.project_name).toLowerCase().includes(q));
  }

  function renderPick() {
    const slot = $('.wl-pick-slot');
    if (!slot) return;

    if (picked) {
      slot.innerHTML = `<div class="wl-picked">
          <span><b>${esc(picked.project_no)}</b>　${esc(picked.project_name)}</span>
          <button class="wl-change">更換</button>
        </div>`;
      $('.wl-change').onclick = () => { picked = null; query = ''; renderPick(); };
      return;
    }

    slot.innerHTML = `<div class="wl-combo">
        <input type="text" class="wl-search" placeholder="輸入代號或名稱，例如 T101" autocomplete="off" spellcheck="false">
        <div class="wl-opts" style="display:none"></div>
      </div>`;

    const input = $('.wl-search');
    input.value = query;
    input.addEventListener('input', () => { query = input.value; activeIdx = -1; optsOpen = true; renderOpts(); });
    input.addEventListener('focus', () => { optsOpen = true; renderOpts(); });
    input.addEventListener('blur', () => { optsOpen = false; renderOpts(); });
    input.addEventListener('keydown', onComboKey);
    optsOpen = false;
    renderOpts();
  }

  function renderOpts() {
    const box = $('.wl-opts');
    if (!box) return;
    box.style.display = optsOpen ? 'block' : 'none';
    if (!optsOpen) return;

    const list = visibleProjects();
    if (!list.length) { box.innerHTML = '<div class="wl-opt wl-muted">找不到符合的專案</div>'; return; }

    let html = '';
    let prev = null;
    list.forEach((p, i) => {
      if (p.recent !== prev) {
        html += `<div class="wl-grp">${p.recent ? '最近使用' : '其他專案'}</div>`;
        prev = p.recent;
      }
      html += `<div class="wl-opt${i === activeIdx ? ' act' : ''}" data-i="${i}">
          <span class="wl-no">${esc(p.project_no)}</span>
          <span class="wl-nm">${esc(p.project_name)}</span>
          ${p.lastUsed ? `<span class="wl-lu">${p.lastUsed.slice(5)}</span>` : ''}
        </div>`;
    });
    box.innerHTML = html;

    box.querySelectorAll('.wl-opt[data-i]').forEach(el => {
      el.onmousedown = ev => { ev.preventDefault(); choose(list[Number(el.dataset.i)]); };
    });
  }

  function choose(p) {
    picked = p; query = ''; activeIdx = -1;
    renderPick();
  }

  function onComboKey(ev) {
    const list = visibleProjects();
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      ev.preventDefault();
      if (!list.length) return;
      optsOpen = true;
      const d = ev.key === 'ArrowDown' ? 1 : -1;
      activeIdx = (activeIdx + d + list.length) % list.length;
      renderOpts();
      const act = $('.wl-opts .wl-opt.act');
      if (act) act.scrollIntoView({ block: 'nearest' });
    } else if (ev.key === 'Enter') {
      ev.preventDefault();
      const p = list[activeIdx >= 0 ? activeIdx : 0];
      if (p) choose(p);
    } else if (ev.key === 'Escape') {
      ev.target.blur();
    }
  }

  function renderLogs(rows) {
    const box = $('.wl-logs');
    if (!box) return;
    if (!rows.length) { box.textContent = '今天還沒填'; return; }
    const total = rows.reduce((s, r) => s + Number(r.hours || 0), 0);
    box.className = 'wl-logs';
    box.innerHTML = rows.map(r =>
      `<div class="wl-row"><span>${esc(r.project_name || r.project_no)}<span class="wl-sub"> · ${esc(r.work || '未分階段')}</span></span><span class="wl-v">${r.hours} h</span></div>`
    ).join('') + `<div class="wl-row"><span class="wl-k">合計</span><span class="wl-v">${round(total)} h</span></div>`;
  }

  function renderMonth(m) {
    $('.wl-hours-sum').textContent = m.days.length ? `· ${m.days.length} 天 ${m.total} h` : '';
    $('.wl-hours-total').textContent = m.total + ' h';

    const tb = $('.wl-hours');
    tb.innerHTML = m.days.length
      ? m.days.slice().reverse().map(d =>
        `<tr><td class="wl-d">${d.date.slice(5)}</td><td class="wl-muted">${d.count} 筆</td><td class="wl-n">${d.hours} h</td></tr>`).join('')
      : '<tr><td class="wl-muted">這個月還沒有工時回報</td></tr>';
  }

  function renderRecords(rows) {
    const tb = $('.wl-records');
    if (!rows.length) { tb.innerHTML = '<tr><td class="wl-muted">這個月還沒有紀錄</td></tr>'; return; }
    tb.innerHTML = rows.slice().reverse().map(r =>
      `<tr><td class="wl-d">${r.date.slice(5)}</td><td>${r.in || '—'}</td><td>${r.out || '—'}</td><td class="wl-n wl-muted">${r.punch_status || ''}</td></tr>`
    ).join('');
  }

  function renderOverview(list) {
    $('.wl-overview').className = 'wl-overview';
    $('.wl-overview').innerHTML = list.map(o =>
      `<div class="wl-row"><span class="wl-k">${o.name}</span><span class="wl-v">${o.count} ${o.unit}</span></div>`).join('');
  }

  // ---------------------------------------------------------------- 動作

  async function refreshAll() {
    try {
      state.status = await api.status(state.date);
      paintStatus();
    } catch (e) {
      toast(e.message, true);
      return;
    }

    api.records().then(renderRecords).catch(() => {});
    api.logs(state.date).then(d => renderLogs(d.records || [])).catch(() => {});
    api.overview().then(renderOverview).catch(() => {});
    api.projects().then(list => {
      allProjects = list || [];
      if (!timer && !pending && $('.wl-search')) renderOpts();
      else renderTimerCard();
    }).catch(() => {});

    api.month().then(m => {
      monthCache = m;
      recentProjects = m.projects || [];
      renderMonth(m);
      if (!timer && !pending && $('.wl-search')) renderOpts();
    }).catch(() => {});
  }

  async function punch(kind) {
    const btn = $(`.wl-punch[data-kind="${kind}"]`);
    btn.disabled = true;
    try {
      const s = state.status || {};
      const location = (kind === 'in' ? s.in_position : s.out_position) || 'rh';
      await api.punch(kind, location, state.date);
      toast(`✔ ${kind === 'in' ? '上班' : '下班'}打卡完成`);
    } catch (e) {
      toast(e.message, true);
    }
    try {
      state.status = await api.status(state.date);
      paintStatus();
    } catch (e) { /* 保持原狀 */ }
  }

  async function commitPending() {
    const hours = Number($('.wl-pend-hours').value);
    const work = $('.wl-pend-work').value;
    if (!(hours > 0)) { toast('時數怪怪的', true); return; }

    const btn = $('.wl-pend-save');
    btn.disabled = true;
    try {
      const cur = await api.logs(state.date);
      const rows = (cur.records || []).map(r => {
        const copy = Object.assign({}, r);
        delete copy.is_new;
        return copy;
      });
      const before = rows.length;

      rows.push({
        project_no: pending.no,
        project_name: pending.name,
        accounting_no: pending.acc || '',
        work,
        hours,
      });

      await api.addHours(state.date, rows);

      const after = await api.logs(state.date);
      const saved = after.records || [];
      if (saved.length <= before) throw new Error('送出後筆數沒增加，請手動確認');

      const total = saved.reduce((s, r) => s + Number(r.hours || 0), 0);
      toast(`✔ 已寫入 ${hours} h，今日合計 ${round(total)} h`);
      pending = null;
      renderTimerCard();
      renderLogs(saved);
      api.month().then(m => { recentProjects = m.projects || []; renderMonth(m); }).catch(() => {});
    } catch (e) {
      toast(e.message, true);
      btn.disabled = false;
    }
  }

  // ---------------------------------------------------------------- 長按

  function holdToFire(btn, done) {
    const fill = btn.querySelector('.wl-fill');
    const HOLD = 1200;
    let raf = 0;
    let t0 = 0;

    const stop = () => {
      cancelAnimationFrame(raf);
      raf = 0;
      btn.classList.remove('holding');
      if (fill) fill.style.width = '0%';
    };

    const start = ev => {
      if (btn.disabled || raf) return;
      if (ev.type === 'keydown' && ev.repeat) return;
      ev.preventDefault();
      t0 = performance.now();
      const step = now => {
        const p = Math.min(1, (now - t0) / HOLD);
        if (fill) fill.style.width = (p * 100) + '%';
        if (p >= 1) { stop(); done(); return; }
        raf = requestAnimationFrame(step);
      };
      raf = requestAnimationFrame(step);
    };

    btn.addEventListener('pointerdown', start);
    btn.addEventListener('pointerup', stop);
    btn.addEventListener('pointerleave', stop);
    btn.addEventListener('pointercancel', stop);
    btn.addEventListener('keydown', e => { if (e.key === ' ' || e.key === 'Enter') start(e); });
    btn.addEventListener('keyup', stop);
  }

  // ---------------------------------------------------------------- 設定面板

  function renderSheet() {
    root.querySelectorAll('.wl-seg button').forEach(b => {
      b.classList.toggle('on', b.dataset.mode === theme.mode);
    });

    const draw = (el, colors, key) => {
      el.innerHTML = colors.map(c =>
        `<button class="wl-sw${theme[key].toLowerCase() === c ? ' on' : ''}" style="background:${c}" data-c="${c}" title="${c}"></button>`
      ).join('') + `<label class="wl-sw custom" title="自訂顏色">＋<input type="color" value="${theme[key]}" data-custom="${key}"></label>`;

      el.querySelectorAll('.wl-sw[data-c]').forEach(b => {
        b.onclick = () => { theme[key] = b.dataset.c; applyTheme(); saveTheme(); renderSheet(); };
      });
      const inp = el.querySelector('input[data-custom]');
      inp.oninput = () => { theme[key] = inp.value; applyTheme(); saveTheme(); };
      inp.onchange = () => renderSheet();
    };

    draw(root.querySelector('[data-sw="accent"]'), ACCENTS, 'accent');
    draw(root.querySelector('[data-sw="accent2"]'), ACCENTS2, 'accent2');
  }

  // ---------------------------------------------------------------- 掛載

  function mount() {
    const host = document.createElement('div');
    host.id = 'wl-root';
    host.dataset.theme = theme.mode;
    document.body.appendChild(host);
    root = host;

    const style = document.createElement('style');
    style.textContent = CSS;
    document.head.appendChild(style);

    root.innerHTML = SHELL;
    root.querySelector('.wl-body-in').innerHTML = bodyHTML();

    applyTheme();
    mqDark.addEventListener('change', applyTheme);

    const mask = root.querySelector('.wl-mask');
    const open = () => { mask.hidden = false; refreshAll(); };
    const close = () => { mask.hidden = true; };

    root.querySelector('.wl-fab').onclick = open;
    root.querySelector('.wl-x').onclick = close;
    root.querySelector('.wl-gear').onclick = () => { renderSheet(); root.querySelector('.wl-sheet').hidden = false; };
    root.querySelector('.wl-done').onclick = () => { root.querySelector('.wl-sheet').hidden = true; };
    root.querySelector('.wl-sheet').onclick = ev => {
      if (ev.target === root.querySelector('.wl-sheet')) root.querySelector('.wl-sheet').hidden = true;
    };
    root.querySelectorAll('.wl-seg button').forEach(b => {
      b.onclick = () => { theme.mode = b.dataset.mode; applyTheme(); saveTheme(); renderSheet(); };
    });
    mask.onclick = ev => { if (ev.target === mask) close(); };

    holdToFire(root.querySelector('.wl-punch[data-kind="in"]'), () => punch('in'));
    holdToFire(root.querySelector('.wl-punch[data-kind="out"]'), () => punch('out'));

    renderTimerCard();

    setInterval(() => {
      const el = root.querySelector('.wl-elapsed');
      if (el && timer) el.textContent = hhmmss(Date.now() - timer.start);
      const t = root.querySelector('.wl-time');
      if (t) {
        const d = new Date();
        t.textContent = p2(d.getHours()) + ':' + p2(d.getMinutes()) + ':' + p2(d.getSeconds());
      }
    }, 1000);

    // 讓重複點擊書籤時只是開關面板
    window.__wlPanelToggle = () => {
      if (mask.hidden) open(); else close();
    };

    open();
  }

  if (document.body) mount();
  else document.addEventListener('DOMContentLoaded', mount);
})();
