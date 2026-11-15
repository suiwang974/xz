'use strict';
// SniffDL 嗅探浏览器：资源分类 + 按页面分组去重（纯函数，无 Electron 依赖，可用 node 单测）。
//
// 记录（record）字段：{ id, url, origUrl, chain[], method, resourceType, page, pageTitle, reqHeaders{}, resHeaders{},
//   status, contentType, size, postData, referer, filename, ts, hits, fromDownload }
// 清单（manifests）：{ [manifestUrl]: { children:Set<url>, variants:Set<url>, keys:Set<url> } }（主进程拉清单正文后解析）

const VIDEO_EXT = ['mp4', 'webm', 'mkv', 'flv', 'mov', 'avi', 'm4v', 'wmv', '3gp', 'ogv'];
const AUDIO_EXT = ['mp3', 'm4a', 'flac', 'wav', 'ogg', 'opus', 'aac', 'wma', 'ape'];
const SEG_EXT = ['ts', 'm4s', 'cmfv', 'cmfa', 'mts'];
const FILE_EXT = ['zip', 'rar', '7z', 'tar', 'gz', 'bz2', 'xz', 'zst', 'exe', 'msi', 'apk', 'xapk', 'dmg', 'pkg', 'deb', 'rpm',
  'iso', 'img', 'pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'epub', 'mobi', 'torrent', 'bin', 'jar', 'psd', 'cbz'];
const FILE_CT = /^(application\/(zip|x-zip-compressed|x-rar|vnd\.rar|x-rar-compressed|x-7z-compressed|x-tar|gzip|x-gzip|x-bzip2|x-xz|zstd|pdf|x-msdownload|x-msi|vnd\.android\.package-archive|x-apple-diskimage|x-iso9660-image|x-bittorrent|epub\+zip|msword|vnd\.openxmlformats.*|vnd\.ms-.*|java-archive|octet-stream|force-download|x-download|binary))$/;
const NOT_FILE_CT = /^(text\/|image\/|font\/|application\/(javascript|x-javascript|json|xml|wasm|manifest\+json|x-protobuf|grpc)|application\/font)/;
const BIG = 2 * 1024 * 1024;   // 「大文件」门槛：没有明确类型时 ≥2MB 才算附件

function lowerHeaders(h) {
  const o = {};
  for (const k of Object.keys(h || {})) {
    const v = h[k];
    o[k.toLowerCase()] = Array.isArray(v) ? v.join(', ') : String(v);
  }
  return o;
}

function urlPath(u) {
  try { return new URL(u).pathname; } catch (e) { return String(u || '').split('?')[0]; }
}

function extOf(u) {
  const p = urlPath(u).toLowerCase();
  const b = p.slice(p.lastIndexOf('/') + 1);
  const i = b.lastIndexOf('.');
  return i > 0 ? b.slice(i + 1) : '';
}

function baseName(u) {
  const p = urlPath(u);
  let b = p.slice(p.lastIndexOf('/') + 1);
  try { b = decodeURIComponent(b); } catch (e) { /* 保留原样 */ }
  return b;
}

function dirOf(u) {
  try { const x = new URL(u); return x.origin + x.pathname.slice(0, x.pathname.lastIndexOf('/') + 1); } catch (e) { return ''; }
}

// Content-Disposition → 文件名（支持 filename*=UTF-8''…）
function dispositionName(cd) {
  if (!cd) return '';
  let m = /filename\*\s*=\s*([^;]+)/i.exec(cd);
  if (m) {
    let v = m[1].trim().replace(/^"|"$/g, '');
    const q = v.indexOf("''");
    if (q >= 0) v = v.slice(q + 2);
    try { return decodeURIComponent(v); } catch (e) { return v; }
  }
  m = /filename\s*=\s*("([^"]*)"|[^;]+)/i.exec(cd);
  return m ? (m[2] !== undefined ? m[2] : m[1].trim()) : '';
}

function contentType(rec) {
  const h = lowerHeaders(rec.resHeaders);
  return String(rec.contentType || h['content-type'] || '').split(';')[0].trim().toLowerCase();
}

function totalSize(rec) {
  if (rec.size > 0) return rec.size;
  const h = lowerHeaders(rec.resHeaders);
  const cr = /\/(\d+)\s*$/.exec(h['content-range'] || '');
  if (cr) return parseInt(cr[1], 10);
  const cl = parseInt(h['content-length'] || '0', 10);
  return cl > 0 ? cl : 0;
}

// 返回 kind：m3u8 / mpd / segment / video / audio / file / null（不值得列出）
function classify(rec) {
  if (!rec || !rec.url || /^(blob|data|chrome|devtools|about):/i.test(rec.url)) return null;
  if (rec.status && (rec.status < 200 || rec.status >= 400) && !rec.fromDownload) return null;
  const ct = contentType(rec);
  const ext = extOf(rec.url);
  const h = lowerHeaders(rec.resHeaders);
  const cd = h['content-disposition'] || '';
  if (rec.fromDownload) return kindByName(rec.filename || baseName(rec.url), ct) || 'file';
  if (/attachment/i.test(cd)) return kindByName(dispositionName(cd) || baseName(rec.url), ct) || 'file';
  if (ext === 'm3u8' || /mpegurl/.test(ct)) return 'm3u8';
  if (ext === 'mpd' || ct === 'application/dash+xml') return 'mpd';
  if (SEG_EXT.includes(ext) || ct === 'video/mp2t' || ct === 'video/iso.segment' || ct === 'audio/mp2t') return 'segment';
  if (rec.resourceType === 'mainFrame' || rec.resourceType === 'subFrame') {
    // 页面导航本身：只有它返回的是文件时才算
    if (!ct || ct === 'text/html') return null;
  }
  if (ct.startsWith('video/') || VIDEO_EXT.includes(ext)) return (ct.startsWith('audio/') ? 'audio' : 'video');
  if (ct.startsWith('audio/') || AUDIO_EXT.includes(ext)) return 'audio';
  if (FILE_EXT.includes(ext) || FILE_CT.test(ct)) {
    const sz = totalSize(rec);
    if (sz > 0 && sz < 16 * 1024 && rec.resourceType !== 'mainFrame') return null;   // 密钥、探测小文件之类
    if (ct === 'application/octet-stream' && !FILE_EXT.includes(ext) && totalSize(rec) < BIG && !/seg|frag|chunk/i.test(rec.url)) return null;
    if (/seg|frag|chunk/i.test(baseName(rec.url)) && /\d/.test(baseName(rec.url)) && !FILE_EXT.includes(ext)) return 'segment';
    return 'file';
  }
  if (!NOT_FILE_CT.test(ct) && totalSize(rec) >= BIG) return 'file';
  return null;
}

function kindByName(name, ct) {
  const e = extOf('http://x/' + (name || ''));
  if (e === 'm3u8') return 'm3u8';
  if (e === 'mpd') return 'mpd';
  if (VIDEO_EXT.includes(e) || (ct || '').startsWith('video/')) return 'video';
  if (AUDIO_EXT.includes(e) || (ct || '').startsWith('audio/')) return 'audio';
  return null;
}

// 去重键：同方法 + 去掉分片取数参数（range/bytes 等）的 URL；POST 再带请求体摘要
const VOLATILE = /^(range|bytes|byterange|_|t|ts|timestamp|rnd|random|nocache|cachebust)$/i;
function dedupeKey(rec) {
  let u = rec.origUrl || rec.url;
  try {
    const x = new URL(u);
    for (const k of [...x.searchParams.keys()]) if (VOLATILE.test(k)) x.searchParams.delete(k);
    x.hash = '';
    u = x.toString();
  } catch (e) { /* 非法 URL 原样 */ }
  const m = (rec.method || 'GET').toUpperCase();
  return m + ' ' + u + (m === 'POST' ? ' #' + String(rec.postData || '').length + ':' + String(rec.postData || '').slice(0, 64) : '');
}

// 分段排序：按路径里最后一组数字（seg-2 < seg-10），再按首次出现时间
function segOrder(a, b) {
  const stem = (u) => urlPath(u).replace(/\.[a-z0-9]{1,5}$/i, '');
  const na = /(\d+)(?!.*\d)/.exec(stem(a.url));
  const nb = /(\d+)(?!.*\d)/.exec(stem(b.url));
  if (na && nb && na[1] !== nb[1]) return parseInt(na[1], 10) - parseInt(nb[1], 10);
  return (a.ts || 0) - (b.ts || 0);
}

function mergeInto(item, rec) {
  item.hits += rec.hits || 1;
  item.size = Math.max(item.size || 0, totalSize(rec));
  if (!item.cookie && rec.reqHeaders && lowerHeaders(rec.reqHeaders).cookie) item.cookie = true;
  item.lastTs = Math.max(item.lastTs || 0, rec.ts || 0);
}

function displayName(rec, kind) {
  const h = lowerHeaders(rec.resHeaders);
  return rec.filename || dispositionName(h['content-disposition']) || baseName(rec.url) || baseName(rec.origUrl) ||
    (kind === 'm3u8' ? 'index.m3u8' : 'download');
}

function makeItem(rec, kind) {
  const rh = lowerHeaders(rec.reqHeaders);
  return {
    key: dedupeKey(rec), kind, url: rec.url, origUrl: rec.origUrl || rec.url, chain: rec.chain || [],
    method: (rec.method || 'GET').toUpperCase(), postData: rec.postData || '', name: displayName(rec, kind),
    contentType: contentType(rec), size: totalSize(rec), hits: rec.hits || 1, segs: 0, variants: 0, segUrls: null,
    cookie: !!rh.cookie || !!rec.cookieJar, referer: rh.referer || rec.referer || '', ua: rh['user-agent'] || '',
    reqHeaders: rec.reqHeaders || {}, resHeaders: rec.resHeaders || {}, status: rec.status || 0, recId: rec.id,
    firstTs: rec.ts || 0, lastTs: rec.ts || 0,
  };
}

// records → [{ page, title, items:[…] }]（页面按首次出现排序；条目按首次出现排序）
function buildGroups(records, manifests) {
  manifests = manifests || {};
  // 反查：分段/子清单/密钥 URL → 所属清单
  const owner = new Map();
  const role = new Map();   // url → child / variant / key
  for (const mu of Object.keys(manifests)) {
    const m = manifests[mu] || {};
    for (const [set, r] of [[m.children, 'child'], [m.variants, 'variant'], [m.keys, 'key']]) {
      for (const s of (set || [])) if (!owner.has(s)) { owner.set(s, mu); role.set(s, r); }
    }
  }
  const pats = [];   // DASH SegmentTemplate → 正则
  for (const mu of Object.keys(manifests)) for (const re of ((manifests[mu] || {}).patterns || [])) pats.push([re, mu]);
  const lookup = (u) => {
    if (!u) return null;
    if (owner.has(u)) return { mu: owner.get(u), role: role.get(u) };
    for (const [re, mu] of pats) if (re.test(u)) return { mu, role: 'child' };
    return null;
  };
  const rootOf = (u) => { let r = u; const seen = new Set(); let l; while ((l = lookup(r)) && !seen.has(r)) { seen.add(r); r = l.mu; } return r; };

  const pages = new Map();
  const pageOf = (rec) => {
    const p = rec.page || '（未知页面）';
    if (!pages.has(p)) pages.set(p, { page: p, title: rec.pageTitle || '', items: new Map(), segs: [], firstTs: rec.ts || 0 });
    const g = pages.get(p);
    if (rec.pageTitle && !g.title) g.title = rec.pageTitle;
    return g;
  };
  const sorted = [...records].sort((a, b) => (a.ts || 0) - (b.ts || 0));
  // 先放清单与普通资源
  for (const rec of sorted) {
    const kind = classify(rec);
    if (!kind) continue;
    const g = pageOf(rec);
    const u = rec.url;
    const isKeyOrChild = !!(lookup(u) || lookup(rec.origUrl));
    if (kind === 'segment' || (isKeyOrChild && kind !== 'video' && kind !== 'file')) { g.segs.push(rec); continue; }
    if (isKeyOrChild) { g.segs.push(rec); continue; }
    const key = dedupeKey(rec);
    if (g.items.has(key)) mergeInto(g.items.get(key), rec);
    else g.items.set(key, makeItem(rec, kind));
  }
  // 分段 / 子清单 / 密钥：折进所属清单；找不到清单 → 同目录同后缀的落进同目录清单，否则合成「分段流」
  for (const g of pages.values()) {
    const manItems = [...g.items.values()].filter((it) => it.kind === 'm3u8' || it.kind === 'mpd');
    const byUrl = new Map(manItems.map((it) => [it.url, it]));
    for (const it of manItems) if (!byUrl.has(it.origUrl)) byUrl.set(it.origUrl, it);
    const streams = new Map();
    const seenSeg = new Set();
    for (const rec of g.segs) {
      const root = rootOf(rec.url) !== rec.url ? rootOf(rec.url) : rootOf(rec.origUrl || rec.url);
      let target = byUrl.get(root);
      if (!target && manItems.length) {
        const d = dirOf(rec.url);
        target = manItems.find((m) => dirOf(m.url) === d) || null;
      }
      const lk = lookup(rec.url) || lookup(rec.origUrl);
      const r = (lk && lk.role) || (classify(rec) === 'segment' ? 'child' : 'key');
      const isVariant = r === 'variant';
      const isSeg = r === 'child';
      if (target) {
        if (seenSeg.has(target.key + '|' + rec.url)) continue;
        seenSeg.add(target.key + '|' + rec.url);
        if (isVariant) target.variants += 1;
        else if (isSeg) { target.segs += 1; target.size += totalSize(rec); }
        if (!target.cookie && lowerHeaders(rec.reqHeaders).cookie) target.cookie = true;
        continue;
      }
      if (classify(rec) !== 'segment') continue;      // 无主密钥 / 子清单不单独列
      const sk = dirOf(rec.url) + '|' + extOf(rec.url);
      if (!streams.has(sk)) {
        const it = makeItem(rec, 'segments');
        it.key = 'SEGS ' + sk;
        it.segUrls = [];
        it.size = 0;
        it.hits = 0;
        it.name = (baseName(dirOf(rec.url).replace(/\/$/, '')) || 'stream') + '（分段流）';
        it._recs = [];
        streams.set(sk, it);
      }
      const it = streams.get(sk);
      if (it._recs.some((r) => r.url === rec.url)) { it.hits += 1; continue; }
      it._recs.push(rec);
      it.hits += 1;
      it.size += totalSize(rec);
      if (!it.cookie && lowerHeaders(rec.reqHeaders).cookie) it.cookie = true;
    }
    for (const it of streams.values()) {
      it._recs.sort(segOrder);
      it.segUrls = it._recs.map((r) => r.url);
      it.segs = it.segUrls.length;
      delete it._recs;
      g.items.set(it.key, it);
    }
  }
  return [...pages.values()].filter((g) => g.items.size).sort((a, b) => a.firstTs - b.firstTs).map((g) => ({
    page: g.page, title: g.title,
    items: [...g.items.values()].sort((a, b) => a.firstTs - b.firstTs),
  }));
}

// 解析 m3u8 正文 → { children, variants, keys }（都转绝对地址）
function parseM3u8(text, base) {
  const out = { children: new Set(), variants: new Set(), keys: new Set(), master: false, ended: false };
  const abs = (u) => { try { return new URL(u, base).toString(); } catch (e) { return u; } };
  let nextIsVariant = false;
  for (let ln of String(text || '').split(/\r?\n/)) {
    ln = ln.trim();
    if (!ln) continue;
    if (ln.startsWith('#')) {
      if (ln.startsWith('#EXT-X-STREAM-INF')) { nextIsVariant = true; out.master = true; }
      if (ln.startsWith('#EXT-X-ENDLIST')) out.ended = true;
      const m = /URI="([^"]+)"/.exec(ln);
      if (m) {
        if (ln.startsWith('#EXT-X-KEY') || ln.startsWith('#EXT-X-SESSION-KEY')) out.keys.add(abs(m[1]));
        else if (ln.startsWith('#EXT-X-MEDIA') || ln.startsWith('#EXT-X-I-FRAME-STREAM-INF')) out.variants.add(abs(m[1]));
        else if (ln.startsWith('#EXT-X-MAP')) out.children.add(abs(m[1]));
      }
      continue;
    }
    if (nextIsVariant) { out.variants.add(abs(ln)); nextIsVariant = false; } else out.children.add(abs(ln));
  }
  return out;
}

// 解析 MPD（够用版）：BaseURL、SegmentTemplate initialization/media（$Number$/$Time$/$RepresentationID$/$Bandwidth$，含 %05d）、
// SegmentURL media、Initialization sourceURL → { children:Set, patterns:[RegExp] }
function parseMpd(text, base) {
  const out = { children: new Set(), variants: new Set(), keys: new Set(), patterns: [] };
  const t = String(text || '');
  const bm = /<BaseURL>\s*([^<\s]+)\s*<\/BaseURL>/i.exec(t);
  let b = base;
  try { if (bm) b = new URL(bm[1], base).toString(); } catch (e) { /* 用清单地址 */ }
  const abs = (u) => { try { return new URL(u, b).toString(); } catch (e) { return u; } };
  const esc = (x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const tpl = (u) => {
    const a = abs(u.replace(/\$(Number|Time|RepresentationID|Bandwidth)(%0\d+d)?\$/g, 'SDLVAR'));
    return new RegExp('^' + esc(a).replace(/SDLVAR/g, '[^/?#]+') + '(\\?.*)?$');
  };
  for (const m of t.matchAll(/\b(initialization|media|sourceURL)="([^"]+)"/g)) {
    const v = m[2].replace(/&amp;/g, '&');
    if (/\$(Number|Time|RepresentationID|Bandwidth)/.test(v)) out.patterns.push(tpl(v)); else out.children.add(abs(v));
  }
  return out;
}

// 把 m3u8 正文里的相对地址改成绝对地址（给不以 .m3u8 结尾的清单做本地转发）
function absolutizeM3u8(text, base) {
  const abs = (u) => { try { return new URL(u, base).toString(); } catch (e) { return u; } };
  return String(text || '').split(/\r?\n/).map((ln) => {
    const t = ln.trim();
    if (!t) return ln;
    if (t.startsWith('#')) return ln.replace(/URI="([^"]+)"/g, (m, u) => 'URI="' + abs(u) + '"');
    return abs(t);
  }).join('\n');
}

// 分段流（无清单，MSE 播放器逐个 fetch 的分段）→ 合成点播 m3u8
function synthM3u8(segUrls, dur) {
  const d = dur || 4;
  const out = ['#EXTM3U', '#EXT-X-VERSION:3', '#EXT-X-TARGETDURATION:' + Math.ceil(d), '#EXT-X-MEDIA-SEQUENCE:0'];
  for (const u of segUrls) out.push('#EXTINF:' + d.toFixed(1) + ',', u);
  out.push('#EXT-X-ENDLIST');
  return out.join('\n') + '\n';
}

const KIND_LABEL = { m3u8: 'M3U8', mpd: 'DASH', segments: '分段流', video: '视频', audio: '音频', file: '附件', segment: '分段' };

module.exports = {
  classify, buildGroups, parseM3u8, parseMpd, absolutizeM3u8, synthM3u8, dedupeKey, dispositionName, extOf, baseName,
  lowerHeaders, totalSize, KIND_LABEL,
};
