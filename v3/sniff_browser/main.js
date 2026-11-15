'use strict';
// SniffDL 嗅探浏览器（A17，对标安卓 1DM 的内置浏览器）：独立 Electron 入口。
//   窗口 = 顶部地址栏 + 左侧页面视图（WebContentsView，独立会话分区）+ 右侧「嗅探到的资源」面板。
//   session.webRequest 记录页面视图发出的全部请求（URL、方法、请求头含 Cookie/Referer、响应头、类型、大小、POST 体、302 链），
//   识别视频/音频/m3u8/mpd/分段流/附件，按页面分组去重；「用 SniffDL 下载」经内核 RPC sniffdl.task.add 推送（带 Cookie、Referer、UA、POST 体）。
//   m3u8/mpd 交内核内置分段下载合并；无清单的分段流（MSE 播放器逐个 fetch）合成 m3u8 经本机转发后同样交内核合并。
// 启动：electron sniff_browser [--runtime v3/runtime.json] [--core-port N --core-token T] [--outdir 目录]
//       [--theme dark|light|system] [--partition persist:sniffdl-browser] [--user-data 目录] [--url 起始网址]
// 入口：宿主托盘「打开嗅探浏览器」/ 设置页按钮（sniffdlHost.openSniffBrowser）用宿主自己的 Electron 拉起本程序（见 README）。
//       测试模式（SNIFFDL_SNIFF_TEST=1 + --test-insecure-localhost）才放行本机自签证书。
const path = require('path');
const fs = require('fs');
const http = require('http');
const https = require('https');
const crypto = require('crypto');
const { app, BrowserWindow, WebContentsView, ipcMain, session, nativeTheme, clipboard, Menu } = require('electron');
const C = require('./lib/classify');
const { CoreRpc } = require('./lib/core_rpc');

function arg(name, def) {
  const a = process.argv;
  for (let i = 0; i < a.length; i++) {
    if (a[i] === '--' + name && i + 1 < a.length) return a[i + 1];
    if (a[i].startsWith('--' + name + '=')) return a[i].slice(name.length + 3);
  }
  return def;
}

const HERE = __dirname;
const V3 = path.resolve(HERE, '..');
// 打包后本目录在 SniffDL/_internal/sniff_browser：程序目录（runtime.json、pet_electron/）是 _internal 的上一级
const APPDIR = path.basename(V3).toLowerCase() === '_internal' ? path.dirname(V3) : V3;
if (arg('user-data')) app.setPath('userData', path.resolve(arg('user-data')));
const RUNTIME = path.resolve(arg('runtime', process.env.SNIFFDL_RUNTIME || path.join(APPDIR, 'runtime.json')));
const OUTDIR = arg('outdir', '');
const PARTITION = arg('partition', 'persist:sniffdl-browser');
const START_URL = arg('url', '');
const rpc = new CoreRpc({ runtime: RUNTIME, port: arg('core-port', process.env.SNIFFDL_CORE_PORT || ''),
  token: arg('core-token', process.env.SNIFFDL_CORE_TOKEN || '') });
const LOG = path.join(app.getPath('userData'), 'sniff_browser.log');
const PREFS = path.join(app.getPath('userData'), 'sniff_browser.json');
const TOOLBAR_H = 52;
// 测试模式放行本机自签证书：必须同时有环境变量 SNIFFDL_SNIFF_TEST=1 和参数 --test-insecure-localhost，且只对 127.x/localhost/::1。
// 正常使用（托盘/设置页/bat 拉起）两者都不会带 → 证书照常校验，自签/过期证书的网站打不开。
const INSECURE_LOCAL = process.env.SNIFFDL_SNIFF_TEST === '1' && process.argv.includes('--test-insecure-localhost');
function isLocalHost(h) { return /^(127(\.\d{1,3}){3}|localhost|\[?::1\]?)$/i.test(String(h || '')); }

// 清单/转发用的 GET（跟随跳转 ≤5 次）。用 http/https 模块而不是全局 fetch：测试模式下要对本机放行自签证书，全局 fetch 做不到。
function httpGet(url, headers, hops) {
  return new Promise((resolve, reject) => {
    let u;
    try { u = new URL(url); } catch (e) { reject(e); return; }
    const mod = u.protocol === 'https:' ? https : (u.protocol === 'http:' ? http : null);
    if (!mod) { reject(new Error('不支持的协议 ' + u.protocol)); return; }
    const opt = { method: 'GET', headers: headers || {}, timeout: 15000 };
    if (mod === https && INSECURE_LOCAL && isLocalHost(u.hostname)) opt.rejectUnauthorized = false;
    const req = mod.request(u, opt, (res) => {
      const loc = res.headers.location;
      if (res.statusCode >= 300 && res.statusCode < 400 && loc) {
        res.resume();
        if ((hops || 0) >= 5) { reject(new Error('跳转太多')); return; }
        resolve(httpGet(new URL(loc, u).href, headers, (hops || 0) + 1));
        return;
      }
      const bufs = [];
      res.on('data', (c) => bufs.push(c));
      res.on('end', () => {
        const body = Buffer.concat(bufs).toString('utf8');
        resolve({ ok: res.statusCode >= 200 && res.statusCode < 300, status: res.statusCode, url: u.href, text: async () => body });
      });
      res.on('error', reject);
    });
    req.on('timeout', () => req.destroy(new Error('timeout')));
    req.on('error', reject);
    req.end();
  });
}

function log(...a) {
  try { fs.mkdirSync(path.dirname(LOG), { recursive: true }); fs.appendFileSync(LOG, new Date().toISOString() + ' ' + a.join(' ') + '\n'); } catch (e) { /* 忽略 */ }
}
function loadPrefs() { try { return JSON.parse(fs.readFileSync(PREFS, 'utf8')); } catch (e) { return {}; } }
function savePrefs(p) { try { fs.mkdirSync(path.dirname(PREFS), { recursive: true }); fs.writeFileSync(PREFS, JSON.stringify(p)); } catch (e) { /* 忽略 */ } }

let win = null;
let view = null;
let ses = null;
let layout = { top: TOOLBAR_H, right: 400 };
const prefs = loadPrefs();
let theme = arg('theme', prefs.theme || 'system');

// ------------------------------------------------------------------ 抓包状态
const pending = new Map();     // requestId → 进行中的记录
const records = [];            // 已分类、值得列出的记录
const manifests = {};          // 清单 URL → {children, variants, keys}
const manifestTried = new Set();
const redirFrom = new Map();  // 跳转目标 URL → {chain, method, postData}
const titles = new Map();      // 页面 URL → 标题
const pushed = new Map();      // 条目 key → {gid, ok, error, at}
let current = { url: '', title: '' };
let seq = 0;

function postBody(details) {
  const parts = details.uploadData || [];
  if (!parts.length) return '';
  const bufs = [];
  for (const p of parts) if (p.bytes) bufs.push(Buffer.from(p.bytes));
  return Buffer.concat(bufs).toString('utf8');
}

function hdrGet(h, k) {
  const lk = k.toLowerCase();
  for (const n of Object.keys(h || {})) if (n.toLowerCase() === lk) return Array.isArray(h[n]) ? h[n].join(', ') : h[n];
  return '';
}

function isOurs(details) {
  return view && !view.webContents.isDestroyed() && details.webContentsId === view.webContents.id;
}

function finalize(rec) {
  if (rec._kept) return;
  const kind = C.classify(rec);
  if (!kind) return;
  rec._kept = true;
  rec.kind = kind;
  records.push(rec);
  if (records.length > 8000) records.splice(0, records.length - 8000);
  if (kind === 'm3u8' || kind === 'mpd') fetchManifest(rec, kind);
  scheduleUpdate();
}

function installSniffer(s) {
  const wr = s.webRequest;
  wr.onBeforeRequest((d, cb) => {
    if (isOurs(d)) {
      const rec = { id: ++seq, rid: d.id, url: d.url, origUrl: d.url, chain: [], method: d.method, resourceType: d.resourceType,
        page: current.url || d.url, pageTitle: titles.get(current.url) || '', referer: d.referrer || '', postData: postBody(d),
        reqHeaders: {}, resHeaders: {}, status: 0, ts: Date.now(), hits: 1 };
      const rf = redirFrom.get(d.url);   // 导航类跳转在 Chromium 里可能换了 requestId：按目标地址接上跳转链
      if (rf && Date.now() - rf.ts < 30000) { rec.chain = rf.chain.slice(); rec.origUrl = rf.chain[0]; rec.method = rf.method;
        if (!rec.postData) rec.postData = rf.postData; redirFrom.delete(d.url); }
      pending.set(d.id, rec);
      if (pending.size > 4000) pending.delete(pending.keys().next().value);
    }
    cb({});
  });
  wr.onBeforeSendHeaders((d, cb) => {
    const rec = pending.get(d.id);
    if (rec) rec.reqHeaders = Object.assign({}, d.requestHeaders);
    cb({ requestHeaders: d.requestHeaders });
  });
  wr.onHeadersReceived((d, cb) => {
    const rec = pending.get(d.id);
    if (rec) {
      rec.status = d.statusCode;
      rec.resHeaders = d.responseHeaders || {};
      rec.contentType = hdrGet(rec.resHeaders, 'content-type');
      if (d.statusCode >= 200 && d.statusCode < 300) finalize(rec);
    }
    cb({});
  });
  wr.onBeforeRedirect((d) => {
    const rec = pending.get(d.id);
    if (rec) {
      rec.chain.push(rec.url);
      // 推送时用跳转链起点（原始方法 + 请求体），由内核自己跟跳转，签名/时效地址不会过期
      redirFrom.set(d.redirectURL, { chain: rec.chain.slice(), ts: Date.now(), method: rec.method, postData: rec.postData });
      if (redirFrom.size > 500) redirFrom.delete(redirFrom.keys().next().value);
      rec.url = d.redirectURL; rec.status = d.statusCode;
    }
  });
  wr.onCompleted((d) => {
    const rec = pending.get(d.id);
    pending.delete(d.id);
    if (rec && rec._kept) scheduleUpdate();
  });
  wr.onErrorOccurred((d) => { pending.delete(d.id); });

  // 页面触发的下载（附件 / POST 表单 / 302 跳转到文件）：拦下来不让 Chromium 自己存，记成资源
  s.on('will-download', (e, item) => {
    e.preventDefault();
    const chain = item.getURLChain ? item.getURLChain() : [item.getURL()];
    const final = chain[chain.length - 1];
    let rec = null;
    for (let i = records.length - 1; i >= 0; i--) if (records[i].url === final || records[i].origUrl === chain[0]) { rec = records[i]; break; }
    if (!rec) for (const r of pending.values()) if (r.url === final) { rec = r; break; }
    if (!rec) {
      rec = { id: ++seq, url: final, origUrl: chain[0], chain: chain.slice(0, -1), method: 'GET', resourceType: 'mainFrame',
        page: current.url, pageTitle: current.title, reqHeaders: {}, resHeaders: {}, status: 200, ts: Date.now(), hits: 1 };
    }
    if (chain.length > 1 && (rec.chain || []).length < chain.length - 1) { rec.chain = chain.slice(0, -1); rec.origUrl = chain[0]; }
    rec.fromDownload = true;
    rec.filename = item.getFilename();
    rec.contentType = rec.contentType || item.getMimeType();
    rec.size = item.getTotalBytes() || rec.size || 0;
    if (!rec._kept) finalize(rec); else scheduleUpdate();
    toast('已拦下页面下载：' + rec.filename + '（在右侧面板里用 SniffDL 下载）');
    log('will-download', chain.join(' -> '), rec.filename);
  });
}

async function cookieFor(url) {
  try {
    const list = await ses.cookies.get({ url });
    return list.map((c) => c.name + '=' + c.value).join('; ');
  } catch (e) { return ''; }
}

async function fetchManifest(rec, kind) {
  if (manifestTried.has(rec.url)) return;
  manifestTried.add(rec.url);
  try {
    const h = { 'User-Agent': hdrGet(rec.reqHeaders, 'user-agent') || view.webContents.getUserAgent() };
    const ref = hdrGet(rec.reqHeaders, 'referer') || rec.referer || rec.page;
    if (ref) h.Referer = ref;
    const ck = hdrGet(rec.reqHeaders, 'cookie') || await cookieFor(rec.url);
    if (ck) h.Cookie = ck;
    const r = await httpGet(rec.url, h);
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const text = await r.text();
    const m = kind === 'mpd' ? C.parseMpd(text, r.url || rec.url) : C.parseM3u8(text, r.url || rec.url);
    manifests[rec.url] = m;
    if (r.url && r.url !== rec.url) manifests[r.url] = m;
    scheduleUpdate();
  } catch (e) { log('manifest fetch fail', rec.url, e.message); }
}

// ------------------------------------------------------------------ 分组视图
function groups() {
  const gs = C.buildGroups(records, manifests);
  for (const g of gs) {
    g.title = titles.get(g.page) || g.title || '';
    for (const it of g.items) {
      const p = pushed.get(it.key);
      it.pushed = p || null;
      it.label = C.KIND_LABEL[it.kind] || it.kind;
      delete it.resHeaders;
      it.reqHeaders = Object.fromEntries(Object.entries(it.reqHeaders || {}).map(([k, v]) =>
        [k, /^(cookie|authorization)$/i.test(k) ? '（' + String(v).length + ' 字符，已隐藏）' : v]));
    }
  }
  return gs;
}

let updTimer = null;
function scheduleUpdate() {
  if (updTimer) return;
  updTimer = setTimeout(() => {
    updTimer = null;
    if (win && !win.isDestroyed()) win.webContents.send('sb:update', groups());
  }, 150);
}

function toast(msg, kind) { if (win && !win.isDestroyed()) win.webContents.send('sb:toast', { msg, kind: kind || 'info' }); }

// ------------------------------------------------------------------ 本机转发（合成 / 绝对化的 m3u8 给内核）
const SYN_TOKEN = crypto.randomBytes(12).toString('hex');
const synth = new Map();   // id → {type:'text', body} | {type:'proxy', url, headers}
let synthPort = 0;
const synthSrv = http.createServer(async (req, res) => {
  const m = /^\/([0-9a-f]+)\/(\w+)\/[^/]*$/.exec(req.url.split('?')[0]);
  const e = m && m[1] === SYN_TOKEN ? synth.get(m[2]) : null;
  if (!e) { res.writeHead(404); res.end(); return; }
  try {
    let body = e.body;
    if (e.type === 'proxy') {
      const r = await httpGet(e.url, e.headers);
      if (!r.ok) { res.writeHead(r.status); res.end(); return; }
      body = C.absolutizeM3u8(await r.text(), r.url || e.url);
    }
    res.writeHead(200, { 'Content-Type': 'application/vnd.apple.mpegurl', 'Content-Length': Buffer.byteLength(body) });
    res.end(body);
  } catch (err) { res.writeHead(502); res.end(String(err.message)); }
});
synthSrv.listen(0, '127.0.0.1', () => { synthPort = synthSrv.address().port; });
function synthUrl(entry, fname) {
  const id = crypto.randomBytes(6).toString('hex');
  synth.set(id, entry);
  return 'http://127.0.0.1:' + synthPort + '/' + SYN_TOKEN + '/' + id + '/' + fname;
}

// ------------------------------------------------------------------ 推送到内核
function safeStem(s) {
  return String(s || '').replace(/[\\/:*?"<>|\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80);
}

function findItem(key) {
  for (const g of C.buildGroups(records, manifests)) for (const it of g.items) if (it.key === key) return { g, it };
  return null;
}

async function buildTask(g, it) {
  const rh = it.reqHeaders || {};
  const ua = hdrGet(rh, 'user-agent') || view.webContents.getUserAgent();
  const ref = hdrGet(rh, 'referer') || it.referer || g.page;
  const ck = (await cookieFor(it.origUrl)) || hdrGet(rh, 'cookie');
  const headers = { 'User-Agent': ua };
  if (ref && /^https?:/i.test(ref)) headers.Referer = ref;
  if (ck) headers.Cookie = ck;
  for (const k of ['authorization', 'origin']) { const v = hdrGet(rh, k); if (v) headers[k.replace(/^./, (c) => c.toUpperCase())] = v; }
  for (const k of Object.keys(headers)) { headers[k] = latin1(headers[k]); if (!headers[k]) delete headers[k]; }
  const info = { headers };
  if (OUTDIR) info.dir = OUTDIR;
  const stemOf = (fallback) => safeStem(fallback.replace(/\.(m3u8|mpd)$/i, '')) || safeStem(titles.get(g.page)) || 'video';
  if (it.kind === 'segments') {
    info.url = synthUrl({ type: 'text', body: C.synthM3u8(it.segUrls) }, 'stream.m3u8');
    info.name = stemOf(it.name.replace('（分段流）', '')) + '.m3u8';
  } else if (it.kind === 'm3u8' || it.kind === 'mpd') {
    const ext = it.kind === 'm3u8' ? 'm3u8' : 'mpd';
    const p = (() => { try { return new URL(it.url).pathname.toLowerCase(); } catch (e) { return ''; } })();
    if (p.endsWith('.' + ext) || ext === 'mpd') info.url = it.url;
    else info.url = synthUrl({ type: 'proxy', url: it.url, headers }, 'index.m3u8');   // 清单地址不以 .m3u8 结尾 → 本机转发
    info.name = stemOf(C.baseName(it.url) === 'index.m3u8' || C.baseName(it.url) === 'playlist.m3u8'
      ? (titles.get(g.page) || C.baseName(it.url)) : it.name) + '.' + ext;
  } else {
    info.url = it.origUrl || it.url;
    info.name = safeStem(it.name) || undefined;
    if (it.method === 'POST') {
      info.method = 'POST';
      info.post_data = it.postData || '';
      const ct = hdrGet(rh, 'content-type');
      if (ct) headers['Content-Type'] = ct;
    }
  }
  return info;
}

async function pushKeys(keys) {
  const out = [];
  for (const key of keys) {
    const f = findItem(key);
    if (!f) { out.push({ key, ok: false, error: '条目已不在' }); continue; }
    try {
      const info = await buildTask(f.g, f.it);
      const r = await rpc.call('sniffdl.task.add', [info]);
      const ok = !!(r && (r.ok !== false) && r.gid);
      const st = { ok, gid: r && r.gid, name: r && r.name, error: ok ? '' : ((r && r.error) || '内核没接'), at: Date.now() };
      pushed.set(key, st);
      out.push(Object.assign({ key }, st));
      log('push', f.it.kind, info.url, ok ? 'gid=' + st.gid : st.error);
    } catch (e) {
      pushed.set(key, { ok: false, error: e.message, at: Date.now() });
      out.push({ key, ok: false, error: e.message });
      log('push fail', key, e.message);
    }
  }
  scheduleUpdate();
  const n = out.filter((x) => x.ok).length;
  toast(n === out.length ? '已推送 ' + n + ' 项到 SniffDL' : '推送 ' + n + '/' + out.length + ' 项成功：' + (out.find((x) => !x.ok) || {}).error,
    n === out.length ? 'ok' : 'err');
  return out;
}

// 推送后跟踪内核任务进度（2 秒一轮，只在还有未结束的任务时问）
let trackBusy = false;
setInterval(async () => {
  const live = [...pushed.values()].filter((p) => p.ok && p.gid && !['complete', 'error', 'removed'].includes(p.status));
  if (!live.length || trackBusy) return;
  trackBusy = true;
  try {
    const tasks = await rpc.call('sniffdl.tasks', [], 4000);
    const by = new Map((tasks || []).map((t) => [t.gid, t]));
    let changed = false;
    for (const p of live) {
      const t = by.get(p.gid);
      const st = t ? t.status : 'removed';
      const pct = t && t.total ? Math.floor(100 * t.done / t.total) : null;
      if (st !== p.status || pct !== p.pct) { p.status = st; p.pct = pct; p.name = (t && t.name) || p.name; changed = true; }
    }
    if (changed) scheduleUpdate();
  } catch (e) { /* 内核暂时不在：下轮再问 */ }
  trackBusy = false;
}, 2000);

// ------------------------------------------------------------------ 窗口
function applyTheme() {
  nativeTheme.themeSource = theme === 'dark' || theme === 'light' ? theme : 'system';
  const dark = nativeTheme.shouldUseDarkColors;
  if (win && !win.isDestroyed()) {
    win.setBackgroundColor(dark ? '#0F1726' : '#EEF3FB');
    win.webContents.send('sb:theme', { theme, dark });
  }
}

function fitView() {
  if (!win || !view) return;
  const b = win.getContentBounds();
  const w = Math.max(0, b.width - layout.right);
  const h = Math.max(0, b.height - layout.top);
  view.setBounds({ x: 0, y: layout.top, width: w, height: h });
}

function navState() {
  if (!win || win.isDestroyed() || !view) return;
  const wc = view.webContents;
  const nh = wc.navigationHistory;
  win.webContents.send('sb:nav', { url: wc.getURL(), title: wc.getTitle(), loading: wc.isLoading(),
    canBack: nh ? nh.canGoBack() : wc.canGoBack(), canFwd: nh ? nh.canGoForward() : wc.canGoForward() });
}

function normalizeUrl(s) {
  s = String(s || '').trim();
  if (!s) return '';
  if (/^[a-z][a-z0-9+.-]*:/i.test(s)) return s;
  if (/^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?(\/|$)/i.test(s) || (/^[^\s]+\.[^\s]{2,}/.test(s) && !/\s/.test(s))) {
    return (/^(localhost|127\.|\d{1,3}(\.\d{1,3}){3})/.test(s) ? 'http://' : 'https://') + s;
  }
  return 'https://www.bing.com/search?q=' + encodeURIComponent(s);
}

// 标准 Chrome UA：去掉 Electron 默认塞进去的程序名（含中文，内核按 latin-1 发头会炸）和 Electron/ 标记（部分站点会拦）
function cleanUA(ua) {
  return String(ua || '').split(' ').filter((t) => t && /^[\x20-\x7e]+$/.test(t) && !/^(Electron|sniffdl[^/]*)\//i.test(t)).join(' ');
}
// 推送给内核的头只留 latin-1 可编码的值（HTTP 头本就只能这样）
function latin1(v) { return String(v == null ? '' : v).replace(/[^\x20-\x7e\xa0-\xff]/g, ''); }

function createWindow() {
  ses = session.fromPartition(PARTITION);
  ses.setUserAgent(cleanUA(ses.getUserAgent()));
  if (INSECURE_LOCAL) {
    log('测试模式：放行本机（127.x/localhost）自签证书');
    ses.setCertificateVerifyProc((req, cb) => cb(isLocalHost(req.hostname) ? 0 : -3));   // -3 = 按 Chromium 自己的校验结果
  }
  installSniffer(ses);
  win = new BrowserWindow({ width: 1360, height: 880, minWidth: 960, minHeight: 600, title: 'SniffDL 嗅探浏览器',
    icon: path.join(APPDIR, 'pet_electron', 'app', 'icon.png'), show: true,
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#0F1726' : '#EEF3FB',
    webPreferences: { preload: path.join(HERE, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: false } });
  Menu.setApplicationMenu(null);
  win.loadFile(path.join(HERE, 'ui', 'index.html'));
  view = new WebContentsView({ webPreferences: { partition: PARTITION, contextIsolation: true, sandbox: true } });
  win.contentView.addChildView(view);
  view.setVisible(false);
  view.webContents.loadURL('about:blank');   // 先有一个已提交的文档（CDP 附着/测试需要）
  fitView();
  win.on('resize', fitView);
  const wc = view.webContents;
  wc.setWindowOpenHandler(({ url }) => { setImmediate(() => wc.loadURL(url)); return { action: 'deny' }; });  // 新窗口在本视图打开，保证请求都被嗅探
  wc.on('did-navigate', (e, url) => { if (url !== 'about:blank') current = { url, title: wc.getTitle() }; navState(); });
  wc.on('did-navigate-in-page', (e, url, isMain) => { if (isMain) { current.url = url; navState(); } });
  wc.on('page-title-updated', (e, t) => {
    current.title = t; titles.set(wc.getURL(), t);
    for (const r of records) if (r.page === wc.getURL() && !r.pageTitle) r.pageTitle = t;
    navState(); scheduleUpdate();
  });
  wc.on('did-start-loading', navState);
  wc.on('did-stop-loading', navState);
  wc.on('did-fail-load', (e, code, desc, url, isMain) => {
    if (!isMain || code === -3) return;
    // -200…-299 = 证书错误（自签、过期、域名不符）：说人话，并说明是有意不打开
    if (code <= -200 && code > -300) toast('打不开：网站证书不受信任（' + desc + '），为安全起见没有打开', 'err');
    else toast('打不开：' + desc + '（' + code + '）', 'err');
  });
  win.webContents.on('did-finish-load', () => {
    applyTheme(); navState(); scheduleUpdate();
    if (START_URL) { view.setVisible(true); wc.loadURL(normalizeUrl(START_URL)); }
  });
  win.on('closed', () => { win = null; });
}

ipcMain.handle('sb:navigate', (e, u) => {
  const url = normalizeUrl(u);
  if (!url) return { ok: false };
  view.setVisible(true);
  fitView();
  view.webContents.loadURL(url).catch(() => {});
  return { ok: true, url };
});
ipcMain.handle('sb:go', (e, what) => {
  const wc = view.webContents;
  const nh = wc.navigationHistory;
  if (what === 'back') (nh ? nh.goBack() : wc.goBack());
  else if (what === 'forward') (nh ? nh.goForward() : wc.goForward());
  else if (what === 'reload') wc.reload();
  else if (what === 'stop') wc.stop();
  return true;
});
ipcMain.handle('sb:layout', (e, l) => {
  layout = { top: Math.max(0, Math.round(l.top || TOOLBAR_H)), right: Math.max(0, Math.round(l.right || 0)) };
  if (l.hidePage !== undefined) view.setVisible(!l.hidePage && /^(https?|file|ftp):/i.test(view.webContents.getURL()));
  fitView();
  return layout;
});
ipcMain.handle('sb:state', () => ({ groups: groups(), conn: rpc.conn(), theme, dark: nativeTheme.shouldUseDarkColors, insecureLocal: INSECURE_LOCAL,
  page: current, outdir: OUTDIR, bounds: win ? win.getContentBounds() : null }));
ipcMain.handle('sb:push', (e, keys) => pushKeys(Array.isArray(keys) ? keys : [keys]));
ipcMain.handle('sb:pushAll', (e, onlyNew) => {
  const keys = [];
  for (const g of C.buildGroups(records, manifests)) for (const it of g.items) {
    const p = pushed.get(it.key);
    if (!(onlyNew !== false && p && p.ok)) keys.push(it.key);
  }
  return pushKeys(keys);
});
ipcMain.handle('sb:clear', () => { records.length = 0; pushed.clear(); scheduleUpdate(); return true; });
ipcMain.handle('sb:copy', (e, text) => { clipboard.writeText(String(text || '')); return true; });
ipcMain.handle('sb:theme', (e, t) => { theme = t; prefs.theme = t; savePrefs(prefs); applyTheme(); return { theme, dark: nativeTheme.shouldUseDarkColors }; });
ipcMain.handle('sb:ping', async () => {
  try { const r = await rpc.call('sniffdl.ping', [], 2500); return { ok: true, port: r.port, version: r.version }; } catch (e) { return { ok: false, error: e.message }; }
});
nativeTheme.on('updated', () => { if (theme === 'system') applyTheme(); });

// 起始网址经 additionalData 交给已开的实例：second-instance 的 argv 是 Chromium 整理过的命令行（开关被挪到前面、
// 「--url 值」会被拆开，实测值变成了 --allow-file-access-from-files），不能靠它取参数
const gotLock = arg('user-data') ? true : app.requestSingleInstanceLock({ url: START_URL || '' });
if (!gotLock) app.quit();
else {
  // 再次从托盘/设置页打开：拉到前台；带 --url 时在已开的窗口里打开该网址
  app.on('second-instance', (e, argv, cwd, data) => {
    if (!win) return;
    if (win.isMinimized()) win.restore();
    win.show(); win.focus();
    const u = data && typeof data.url === 'string' && data.url ? normalizeUrl(data.url) : '';
    log('second-instance url=' + (u || '-'));
    if (u && view) { view.setVisible(true); fitView(); view.webContents.loadURL(u).catch(() => {}); }
  });
  app.whenReady().then(() => { log('start runtime=' + RUNTIME + ' partition=' + PARTITION); createWindow(); });
  app.on('window-all-closed', () => app.quit());
}
