#!/usr/bin/env node
/**
 * wl.js — 差勤系統打卡 / 工時回報 小工具
 *
 * 零依賴，只用 Node 內建 fetch。每次執行都會重新走一次 SSO 登入流程。
 *
 * 用法：
 *   node wl.js status            今日打卡狀態
 *   node wl.js in  [--yes]       上班打卡
 *   node wl.js out [--yes]       下班打卡
 *   node wl.js records [--date]  打卡紀錄
 *   node wl.js logs  [--date]    工時回報紀錄
 *   node wl.js overview          特休 / 待簽核總覽
 *   node wl.js serve             開本機網頁介面（http://127.0.0.1:8787）
 */
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const readline = require('node:readline/promises');

const UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36';

// 這三個由 config.json（或環境變數）提供，程式裡不寫死任何公司資訊。
let ssoOrigin = '';   // 例如 https://sso.example.com
let appOrigin = '';   // 例如 https://app.example.com
let loginPath = '/login';
const appHost = () => new URL(appOrigin).hostname;
const APP = () => appOrigin;

// ---------------------------------------------------------------- config

function loadConfig() {
  const file = path.join(__dirname, 'config.json');
  let cfg = {};
  if (fs.existsSync(file)) cfg = JSON.parse(fs.readFileSync(file, 'utf8'));
  const username = process.env.WL_USER || cfg.username;
  const password = process.env.WL_PASS || cfg.password;
  if (!username || !password) {
    console.error('缺少帳密：請建立 config.json（username / password），或設定環境變數 WL_USER / WL_PASS。');
    process.exit(2);
  }
  const ssoOrigin = process.env.WL_SSO || cfg.ssoOrigin;
  const appOrigin = process.env.WL_APP || cfg.appOrigin;
  const loginPath = process.env.WL_LOGIN || cfg.loginPath;
  if (!ssoOrigin || !appOrigin || !loginPath) {
    console.error('config.json 需要 ssoOrigin / appOrigin / loginPath 三個欄位（見 config.example.json）。');
    process.exit(2);
  }
  return {
    username,
    password,
    ssoOrigin: ssoOrigin.replace(/\/$/, ''),
    appOrigin: appOrigin.replace(/\/$/, ''),
    loginPath,
    inLocation: cfg.inLocation || '',
    outLocation: cfg.outLocation || '',
  };
}

// ---------------------------------------------------------------- cookie jar

class Jar {
  constructor() { this.byHost = new Map(); }

  absorb(res, host) {
    const list = res.headers.getSetCookie ? res.headers.getSetCookie() : [];
    for (const sc of list) {
      const [pair, ...attrs] = sc.split(';');
      const eq = pair.indexOf('=');
      if (eq < 0) continue;
      const name = pair.slice(0, eq).trim();
      const value = pair.slice(eq + 1).trim();
      const domainAttr = attrs.map(a => a.trim()).find(a => /^domain=/i.test(a));
      const domain = domainAttr ? domainAttr.split('=')[1].replace(/^\./, '').toLowerCase() : host;
      const expired = attrs.some(a => /^max-age=0$/i.test(a.trim()));
      if (!this.byHost.has(domain)) this.byHost.set(domain, new Map());
      const m = this.byHost.get(domain);
      if (expired || value === '') m.delete(name); else m.set(name, value);
    }
  }

  header(host) {
    const names = [host];
    for (const key of this.byHost.keys()) {
      if (key !== host && host.endsWith('.' + key)) names.push(key);
    }
    const parts = [];
    for (const h of names) {
      const m = this.byHost.get(h);
      if (!m) continue;
      for (const [k, v] of m) parts.push(`${k}=${v}`);
    }
    return parts.join('; ');
  }

  get(host, name) {
    const m = this.byHost.get(host);
    return m ? m.get(name) : undefined;
  }
}

// ---------------------------------------------------------------- http

const jar = new Jar();
let base = '';

async function go(url, opts = {}) {
  const u = new URL(url, base || ssoOrigin);
  const headers = {
    'user-agent': UA,
    'accept-language': 'zh-TW,zh;q=0.9',
    ...(opts.headers || {}),
  };
  const cookie = jar.header(u.hostname);
  if (cookie) headers.cookie = cookie;

  const res = await fetch(u, { ...opts, headers, redirect: 'manual' });
  jar.absorb(res, u.hostname);
  base = u.origin;
  return { res, url: u };
}

/** 跟著 3xx 走，回傳最後一頁 */
async function follow(res, url, max = 10) {
  let cur = { res, url };
  for (let i = 0; i < max; i++) {
    const loc = cur.res.headers.get('location');
    if (![301, 302, 303, 307, 308].includes(cur.res.status) || !loc) return cur;
    cur = await go(loc);
  }
  return cur;
}

async function login() {
  const cfg = loadConfig();
  const { username, password } = cfg;
  ssoOrigin = cfg.ssoOrigin;
  appOrigin = cfg.appOrigin;
  loginPath = cfg.loginPath;
  base = ssoOrigin;

  let r = await go(ssoOrigin + loginPath);
  const html = await r.res.text();
  const token = /name="_token"\s+value="([^"]+)"/.exec(html);
  if (!token) throw new Error('登入頁找不到 CSRF token，網站可能改版了');

  r = await go(ssoOrigin + loginPath, {
    method: 'POST',
    headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ _token: token[1], username, password }).toString(),
  });

  if (r.res.status !== 302) {
    throw new Error(`登入失敗（HTTP ${r.res.status}）— 帳號或密碼錯誤？`);
  }
  const page = await follow(r.res, r.url);
  if (page.res.status === 200 && /login/i.test(page.url.pathname) && page.url.hostname === new URL(ssoOrigin).hostname) {
    throw new Error('登入後又被踢回登入頁，請確認帳密');
  }
  return page;
}

/** 呼叫 APP 的 JSON API */
async function api(pathname, { method = 'GET', body } = {}) {
  const headers = {
    accept: 'application/json',
    'x-requested-with': 'XMLHttpRequest',
    referer: `${APP()}/check`,
  };
  if (method !== 'GET') {
    const raw = jar.get(appHost(), 'XSRF-TOKEN');
    if (raw) headers['x-xsrf-token'] = decodeURIComponent(raw);
    headers['content-type'] = 'application/json';
  }
  const cookie = jar.header(appHost());
  if (cookie) headers.cookie = cookie;
  const res = await fetch(`${APP()}${pathname}`, {
    method,
    headers: { 'user-agent': UA, ...headers },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  if (/^\s*<!DOCTYPE html>/i.test(text)) throw new Error('session 沒帶上（拿到登入頁），登入流程有問題');
  if (res.status === 419) throw new Error('CSRF 驗證失敗（419）— 請重跑一次');
  if (res.status === 401 || res.status === 302) throw new Error('登入狀態失效，請重跑一次');
  if (!res.ok) throw new Error(`${method} ${pathname} → HTTP ${res.status}\n${text.slice(0, 300)}`);
  try { return JSON.parse(text); } catch { return text; }
}

// ---------------------------------------------------------------- helpers

const pad = n => String(n).padStart(2, '0');
const today = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const nowHM = () => { const d = new Date(); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; };

function arg(name, fallback) {
  const i = process.argv.indexOf(name);
  return i > 0 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
}
const has = name => process.argv.includes(name);

async function confirm(question) {
  if (has('--yes')) return true;
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
  let a = '';
  try { a = (await rl.question(`${question} (y/N) `)) || ''; } catch { a = ''; }
  rl.close();
  return /^y(es)?$/i.test(a.trim());
}

// ---------------------------------------------------------------- commands

async function cmdStatus() {
  const date = arg('--date', today());
  const s = await api(`/check/status?date=${date}`);
  const st = s.setting || {};
  console.log(`日期      ${date}`);
  console.log(`上班      ${s.in || '—'}${s.in && s.in_position ? `（${s.in_position}）` : ''}`);
  console.log(`下班      ${s.out || '—'}${s.out && s.out_position ? `（${s.out_position}）` : ''}`);
  console.log(`上班時段  ${st.in_begin || '?'}–${st.in_end || '?'}　下班時段 ${st.out_begin || '?'}–${st.out_end || '?'}`);
  if (!s.in && date === today()) console.log(`\n現在 ${nowHM()}，還沒打上班卡。 → node wl.js in`);
  if (s.in && !s.out && date === today()) console.log(`\n還沒打下班卡。 → node wl.js out`);
}

async function cmdPunch(kind) {
  const date = today();
  const s = await api(`/check/status?date=${date}`);
  if (kind === 'in' && s.in) { console.log(`今天已經打過上班卡：${s.in}`); return; }
  if (kind === 'out' && s.out) { console.log(`今天已經打過下班卡：${s.out}`); return; }
  if (kind === 'out' && !s.in) { console.log('今天還沒上班打卡，先不打下班的卡。'); process.exit(1); }

  const cfg = loadConfig();
  const location = arg('--location', kind === 'in' ? cfg.inLocation : cfg.outLocation);
  const label = kind === 'in' ? '上班' : '下班';

  console.log(`準備打${label}卡： ${date} ${nowHM()} @ ${location}`);
  if (!(await confirm('確定送出？'))) { console.log('已取消。'); return; }

  const ts = await api(`/check/punch-${kind}`, { method: 'POST', body: { location, date } });
  const after = await api(`/check/status?date=${date}`);
  const got = kind === 'in' ? after.in : after.out;
  if (!got) throw new Error(`${label}卡送出後狀態沒更新，請手動確認`);
  console.log(`✔ ${label}打卡完成：${got}`);
}

async function cmdRecords() {
  const date = arg('--date', today());
  const start = arg('--from', date.slice(0, 8) + '01');
  const data = await api(`/check/records?start=${start}&end=${date}`);
  const rows = (data.records || [])
    .filter(r => r.date >= start && r.date <= date)
    .sort((a, b) => a.date.localeCompare(b.date));
  if (!rows.length) { console.log(`${start} ~ ${date} 查無紀錄`); return; }
  console.log(`日期        上班    下班    備註`);
  for (const r of rows) {
    console.log(`${r.date}  ${(r.in || '—').padEnd(6)}  ${(r.out || '—').padEnd(6)}  ${r.punch_status || ''}`);
  }
}

async function cmdLogs() {
  const date = arg('--date', today());
  const data = await api(`/check/breakdown/records?date=${date}`);
  const rows = data.records || [];
  console.log(`工時回報 ${date}：${rows.length} 筆`);
  for (const r of rows) {
    console.log(`  ${r.project_no} ${r.project_name} | ${r.work} | ${r.hours}h`);
  }
  if (!rows.length) console.log('  （空白，還沒填）');
}

async function cmdOverview() {
  const data = await api('/check/overview');
  for (const o of data) {
    const d = o.deadline ? `（期限 ${o.deadline}）` : '';
    console.log(`${o.name}：${o.count} ${o.unit}${d}`);
  }
}

// ---------------------------------------------------------------- 本機網頁介面

let loggedIn = false;
let hoursCache = null;

async function ensure() {
  if (!loggedIn) {
    await login();
    base = appOrigin;
    loggedIn = true;
  }
}

/** 呼叫 API，session 掉了就自動重新登入一次 */
async function call(fn) {
  await ensure();
  try {
    return await fn();
  } catch (err) {
    if (/session|419|401|狀態失效/.test(err.message)) {
      loggedIn = false;
      await ensure();
      return fn();
    }
    throw err;
  }
}

/**
 * overview 只回「有填過」的日期，沒有時數，所以得一天一天抓 records。
 * 抓下來的東西同時拿來算：每日小計、月總計、專案使用紀錄。
 */
async function monthData() {
  if (hoursCache && Date.now() - hoursCache.at < 300_000) return hoursCache.data;

  const t = today();
  const start = t.slice(0, 8) + '01';
  const ov = await call(() => api(`/check/breakdown/overview?start=${start}&end=${t}`));
  const dates = (ov.records || [])
    .map(r => r.date)
    .filter(d => d >= start && d <= t)
    .sort();

  const perDay = await Promise.all(dates.map(async date => {
    const rec = await call(() => api(`/check/breakdown/records?date=${date}`));
    return { date, rows: rec.records || [] };
  }));

  const days = perDay.map(({ date, rows }) => ({
    date,
    hours: Math.round(rows.reduce((s, r) => s + Number(r.hours || 0), 0) * 100) / 100,
    count: rows.length,
  }));

  // 專案使用紀錄：日期已排序，後面的蓋掉前面的 → 最後就是「最近一次」
  const used = new Map();
  for (const { date, rows } of perDay) {
    for (const r of rows) {
      if (!r.project_no) continue;
      const cur = used.get(r.project_no) || {
        project_no: r.project_no,
        project_name: r.project_name || '',
        accounting_no: r.accounting_no || '',
        lastUsed: date,
        uses: 0,
        hours: 0,
      };
      cur.lastUsed = date;
      cur.uses += 1;
      cur.hours = Math.round((cur.hours + Number(r.hours || 0)) * 100) / 100;
      used.set(r.project_no, cur);
    }
  }

  const data = {
    days,
    total: Math.round(days.reduce((s, d) => s + d.hours, 0) * 100) / 100,
    projects: [...used.values()].sort((a, b) => b.lastUsed.localeCompare(a.lastUsed) || b.uses - a.uses),
  };
  hoursCache = { at: Date.now(), data };
  return data;
}

function json(res, code, body) {
  res.writeHead(code, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
  res.end(JSON.stringify(body));
}

async function cmdServe() {
  await ensure();

  const port = Number(arg('--port', process.env.WL_PORT || 8787));
  const html = fs.readFileSync(path.join(__dirname, 'ui.html'), 'utf8').replace(/\{\{APP_ORIGIN\}\}/g, appOrigin);

  const routes = {
    'GET /api/status': async () => {
      const date = today();
      const s = await call(() => api(`/check/status?date=${date}`));
      return { date, ...s };
    },

    'GET /api/records': async () => {
      const t = today();
      const start = t.slice(0, 8) + '01';
      // 這支 API 會無視 start/end，固定回傳 5 個月的區間，所以自己篩
      const data = await call(() => api(`/check/records?start=${start}&end=${t}`));
      const records = (data.records || []).filter(r => r.date >= start && r.date <= t);
      return { records };
    },

    'GET /api/logs': async () => call(() => api(`/check/breakdown/records?date=${today()}`)),
    'GET /api/overview': async () => call(() => api('/check/overview')),
    'GET /api/projects': async () => call(() => api('/check/breakdown/autocomplete?q=&c=project_no')),

    // 本月每日工時小計 + 總計 + 用過的專案（依最近使用排序）
    'GET /api/hours': async () => monthData(),

    // 把計時器算出來的一段工時，附加到當天的工時回報
    'POST /api/breakdown': async (_req, body) => {
      const { date, project_no, project_name, accounting_no, work, hours } = body || {};
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date || '')) throw new Error('日期格式不對');
      if (!project_no) throw new Error('沒有選專案');
      const h = Number(hours);
      if (!(h > 0) || h > 24) throw new Error('時數要在 0–24 之間');

      // 先讀當天現有的列，附加一列後整包送回去（這支 API 是整批覆蓋）
      const cur = await call(() => api(`/check/breakdown/records?date=${date}`));
      const rows = (cur.records || []).map(({ is_new, ...r }) => r);
      const before = rows.length;
      rows.push({
        project_no,
        project_name: project_name || '',
        accounting_no: accounting_no || '',
        work: work || null,
        hours: h,
      });

      await call(() => api('/check/breakdown/records', { method: 'POST', body: { date, payload: rows } }));

      const after = await call(() => api(`/check/breakdown/records?date=${date}`));
      const saved = after.records || [];
      if (saved.length <= before) throw new Error('送出後筆數沒增加，請手動確認');

      hoursCache = null;
      const total = saved.reduce((s, r) => s + Number(r.hours || 0), 0);
      return { ok: true, records: saved, dayTotal: Math.round(total * 100) / 100 };
    },

    'POST /api/punch': async (_req, body) => {
      const kind = body && body.kind;
      if (kind !== 'in' && kind !== 'out') throw new Error('kind 只能是 in 或 out');
      const date = today();
      const s = await call(() => api(`/check/status?date=${date}`));
      if (kind === 'in' && s.in) return { ok: true, time: s.in, note: '今天已經打過上班卡' };
      if (kind === 'out' && s.out) return { ok: true, time: s.out, note: '今天已經打過下班卡' };
      if (kind === 'out' && !s.in) throw new Error('今天還沒上班打卡');
      const cfg = loadConfig();
      const location = kind === 'in' ? cfg.inLocation : cfg.outLocation;
      await call(() => api(`/check/punch-${kind}`, { method: 'POST', body: { location, date } }));
      const after = await call(() => api(`/check/status?date=${date}`));
      const time = kind === 'in' ? after.in : after.out;
      if (!time) throw new Error('送出後狀態沒更新，請手動確認');
      return { ok: true, time };
    },
  };

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, `http://${req.headers.host}`);
    const key = `${req.method} ${url.pathname}`;

    // 只接受本機來源；--lan 時放行同網段
    if (req.method === 'POST') {
      const origin = req.headers.origin;
      if (origin && !/^https?:\/\/(127\.0\.0\.1|localhost|\[::1\]|192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)/.test(origin)) {
        return json(res, 403, { error: 'origin not allowed' });
      }
    }

    if (req.method === 'GET' && (url.pathname === '/' || url.pathname === '/index.html')) {
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' });
      return res.end(html);
    }

    const handler = routes[key];
    if (!handler) return json(res, 404, { error: 'not found' });

    let body = null;
    if (req.method === 'POST') {
      const chunks = [];
      for await (const c of req) chunks.push(c);
      try { body = JSON.parse(Buffer.concat(chunks).toString() || '{}'); } catch { body = null; }
    }

    try {
      json(res, 200, await handler(req, body));
    } catch (err) {
      console.error('✖', key, err.message);
      json(res, 500, { error: err.message });
    }
  });

  const lan = has('--lan');
  const host = lan ? '0.0.0.0' : '127.0.0.1';

  server.listen(port, host, () => {
    console.log(`打卡介面： http://127.0.0.1:${port}`);
    if (lan) {
      const nets = require('node:os').networkInterfaces();
      for (const list of Object.values(nets)) {
        for (const n of list || []) {
          if (n.family === 'IPv4' && !n.internal) console.log(`　手機用： http://${n.address}:${port}`);
        }
      }
      console.log('（--lan 開放同網段裝置連線，出門在外不要開）');
    } else {
      console.log('（只綁在本機，關掉這個終端機就結束）');
    }
  });
}

async function main() {
  const cmd = process.argv[2] || 'status';
  if (!['status', 'in', 'out', 'records', 'logs', 'overview', 'serve'].includes(cmd)) {
    console.log(fs.readFileSync(__filename, 'utf8').split('*/')[0].split('/**')[1].replace(/^\s*\* ?/gm, ''));
    process.exit(1);
  }
  if (cmd === 'serve') return cmdServe();
  await login();
  base = appOrigin;
  if (cmd === 'status') return cmdStatus();
  if (cmd === 'in' || cmd === 'out') return cmdPunch(cmd);
  if (cmd === 'records') return cmdRecords();
  if (cmd === 'logs') return cmdLogs();
  if (cmd === 'overview') return cmdOverview();
}

main().catch(err => { console.error('✖', err.message); process.exit(1); });
