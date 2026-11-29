/**
 * 書籤版的端到端測試：
 * 把安裝頁產生的 bookmarklet 原封不動拿來執行（真的從 GitHub Pages 載腳本），
 * API 則轉給 dev/mock.js。用來確認「點了書籤之後面板會不會出現」。
 *
 *   node dev/mock.js & node dev/bmtest.js → http://127.0.0.1:8791
 */
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

// 在假的 document 裡跑一次安裝頁的腳本，取出 bookmarklet 內容
function buildBookmarklet() {
  const html = fs.readFileSync(path.join(__dirname, '..', 'docs', 'index.html'), 'utf8');
  const blocks = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  const src = blocks[blocks.length - 1][1];
  const els = {};
  const el = id => els[id] || (els[id] = {
    href: '', textContent: '', addEventListener() {}, getAttribute() { return this.href; },
  });
  const sandbox = {
    location: { href: 'https://stansu.github.io/work-log/' },
    document: { getElementById: el },
    navigator: {},
  };
  const fn = new Function('location', 'document', 'navigator', 'URL', src);
  fn(sandbox.location, sandbox.document, sandbox.navigator, URL);
  return el('bm').href.replace(/^javascript:/, '');
}

const code = buildBookmarklet();
console.log('bookmarklet 長度:', code.length);

http.createServer(async (req, res) => {
  const u = new URL(req.url, 'http://x');

  if (u.pathname === '/slow.png') {
    await new Promise(r => setTimeout(r, 5000));
    res.writeHead(404);
    return res.end();
  }

  if (u.pathname.startsWith('/check/') || u.pathname.startsWith('/api/')) {
    const upstream = await fetch('http://127.0.0.1:8790' + u.pathname + u.search);
    res.writeHead(upstream.status, { 'content-type': 'application/json' });
    return res.end(await upstream.text());
  }

  res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
  res.end(`<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><title>書籤測試頁</title>
<style>body{margin:0;font:16px system-ui;background:#eef1f5;color:#334}.m{padding:40px;max-width:600px;margin:0 auto}</style>
</head><body><div class="m"><h1>測試頁</h1>
<p>下面這段就是安裝頁產生的書籤碼，原封不動執行。</p></div>
<pre id="report" style="padding:20px;color:#b3261e;font:13px/1.6 monospace;white-space:pre-wrap"></pre>
<img src="/slow.png" style="display:none">
<script>
  window.__errs = [];
  window.onerror = function (m, f, l, c, e) { window.__errs.push(m + ' @' + l + ':' + c); };
</script>
<script>${code}</script>
<script>
  setTimeout(function () {
    var r = [];
    r.push('__wlPanelLoaded = ' + (typeof window.__wlPanelLoaded));
    r.push('#wl-root = ' + (document.getElementById('wl-root') ? '有' : '沒有'));
    r.push('body 子元素數 = ' + document.body.children.length);
    r.push('錯誤 = ' + (window.__errs.join(' | ') || '無'));
    document.getElementById('report').textContent = r.join(String.fromCharCode(10));
  }, 2500);
</script>
</body></html>`);
}).listen(8791, '127.0.0.1', () => console.log('bmtest 8791'));
