'use strict';
// 嗅探浏览器界面：地址栏、资源面板渲染、推送。数据都来自主进程（window.sb）。
(function () {
  const $ = (id) => document.getElementById(id);
  const S = { groups: [], filter: 'all', open: new Set(), panel: true };
  window.__sb = S;   // 测试钩子

  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  function fmtSize(n) {
    if (!n) return '大小未知';
    const u = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0; while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return (i ? n.toFixed(n < 10 ? 2 : 1) : n) + ' ' + u[i];
  }
  const FILTER = { all: () => true, video: (k) => k === 'video', stream: (k) => ['m3u8', 'mpd', 'segments'].includes(k), audio: (k) => k === 'audio', file: (k) => k === 'file' };

  function layout() {
    const panelW = S.panel ? $('panel').getBoundingClientRect().width : 0;
    window.sb.layout({ top: $('bar').getBoundingClientRect().height, right: Math.round(panelW) });
  }

  function itemHtml(it) {
    const meta = [fmtSize(it.size)];
    if (it.contentType) meta.push(esc(it.contentType));
    if (it.kind === 'm3u8' || it.kind === 'mpd') {
      if (it.segs) meta.push('已折叠 ' + it.segs + ' 个分段');
      if (it.variants) meta.push(it.variants + ' 个码率');
    }
    if (it.kind === 'segments') meta.push(it.segs + ' 个分段，下载时拼成整段');
    if (it.hits > 1) meta.push('请求 ' + it.hits + ' 次');
    const b = [];
    if (it.cookie) b.push('<span class="bdg ck">带 Cookie</span>');
    if (it.referer) b.push('<span class="bdg">Referer</span>');
    if (it.method === 'POST') b.push('<span class="bdg post">POST ' + (it.postData ? it.postData.length + ' 字节' : '') + '</span>');
    if (it.chain && it.chain.length) b.push('<span class="bdg rd">' + it.chain.length + ' 次跳转</span>');
    const p = it.pushed;
    const ST = { complete: '✓ 已下载完成', error: '✗ 内核下载失败', paused: '已暂停', waiting: '排队中', removed: '任务已删除' };
    const stx = p && p.ok ? (ST[p.status] || (p.status === 'active' ? '下载中' + (p.pct != null ? ' ' + p.pct + '%' : '…') : '✓ 已交给 SniffDL')) : '';
    const st = p ? (p.ok ? '<span class="st ' + (p.status === 'error' ? 'err' : 'ok') + '" title="' + esc(p.name || '') + '">' + stx + '</span>' : '<span class="st err" title="' + esc(p.error) + '">✗ ' + esc(p.error) + '</span>') : '';
    const hdrs = Object.entries(it.reqHeaders || {}).map(([k, v]) => '<b>' + esc(k) + ':</b> ' + esc(v)).join('<br>');
    return '<div class="item' + (p && p.ok ? ' done' : '') + (S.open.has(it.key) ? ' open' : '') + '" data-key="' + esc(it.key) + '" data-kind="' + it.kind + '">' +
      '<div class="irow"><span class="kind ' + it.kind + '">' + esc(it.label) + '</span><span class="iname" title="' + esc(it.name) + '">' + esc(it.name) + '</span></div>' +
      '<div class="meta">' + meta.map((m) => '<span>' + m + '</span>').join('') + '</div>' +
      (b.length ? '<div class="badges">' + b.join('') + '</div>' : '') +
      '<div class="iact"><button class="pri sm dl">' + (p && p.ok ? '再次下载' : '用 SniffDL 下载') + '</button>' +
      '<button class="ghost sm cp">复制链接</button><button class="ghost sm dt">详情</button>' + st + '</div>' +
      '<div class="det"><b>地址：</b>' + esc(it.origUrl) + (it.url !== it.origUrl ? '<br><b>跳转到：</b>' + esc(it.url) : '') +
      (it.referer ? '<br><b>来源页：</b>' + esc(it.referer) : '') + (it.postData ? '<br><b>请求体：</b>' + esc(it.postData.slice(0, 300)) : '') +
      (hdrs ? '<br><br>' + hdrs : '') + '</div></div>';
  }

  function render() {
    let total = 0;
    const html = [];
    for (const g of S.groups) {
      const items = g.items.filter((it) => FILTER[S.filter](it.kind));
      total += g.items.length;
      if (!items.length) continue;
      html.push('<div class="grp" data-page="' + esc(g.page) + '"><div class="ghd"><span class="gt">' + esc(g.title || '页面') + '</span>' +
        '<span class="gu" title="' + esc(g.page) + '">' + esc(g.page) + '</span><span>' + items.length + ' 项</span></div>' +
        items.map(itemHtml).join('') + '</div>');
    }
    $('count').textContent = total;
    $('allBtn').disabled = !total;
    $('list').innerHTML = html.length ? html.join('') :
      '<div class="none">' + (total ? '这个分类下没有资源。' : '还没有嗅探到可下载的资源。<br>打开页面并播放视频或点下载试试。') + '</div>';
  }

  function findItem(key) { for (const g of S.groups) for (const it of g.items) if (it.key === key) return it; return null; }

  $('list').addEventListener('click', async (e) => {
    const card = e.target.closest('.item');
    if (!card) return;
    const key = card.dataset.key;
    if (e.target.classList.contains('dl')) { e.target.disabled = true; e.target.textContent = '推送中…'; await window.sb.push([key]); }
    else if (e.target.classList.contains('cp')) { const it = findItem(key); if (it) { await window.sb.copy(it.origUrl); toast('链接已复制'); } }
    else if (e.target.classList.contains('dt')) { S.open.has(key) ? S.open.delete(key) : S.open.add(key); card.classList.toggle('open'); }
  });
  $('allBtn').onclick = async () => { $('allBtn').disabled = true; await window.sb.pushAll(true); $('allBtn').disabled = false; };
  $('clearBtn').onclick = () => window.sb.clear();
  $('chips').addEventListener('click', (e) => {
    const c = e.target.closest('.chip'); if (!c) return;
    S.filter = c.dataset.f;
    for (const x of document.querySelectorAll('.chip')) x.classList.toggle('on', x === c);
    render();
  });
  $('addrForm').onsubmit = async (e) => { e.preventDefault(); const r = await window.sb.navigate($('addr').value); if (r && r.ok) { $('empty').style.visibility = 'hidden'; $('addr').value = r.url; } };
  $('back').onclick = () => window.sb.go('back');
  $('fwd').onclick = () => window.sb.go('forward');
  $('reload').onclick = () => window.sb.go($('reload').dataset.stop ? 'stop' : 'reload');
  $('panelBtn').onclick = () => { S.panel = !S.panel; document.body.classList.toggle('nopanel', !S.panel); $('panelBtn').classList.toggle('on', S.panel); layout(); };
  $('themeBtn').onclick = async () => { const r = await window.sb.setTheme(document.body.classList.contains('dark') ? 'light' : 'dark'); applyTheme(r); };

  function applyTheme(t) { document.body.classList.toggle('dark', !!t.dark); document.body.classList.toggle('light', !t.dark); }
  let tt = null;
  function toast(msg, kind) {
    const el = $('toast'); el.textContent = msg; el.className = 'on ' + (kind || '');
    clearTimeout(tt); tt = setTimeout(() => { el.className = ''; }, 3200);
  }

  window.sb.on('update', (gs) => { S.groups = gs || []; render(); });
  window.sb.on('toast', (t) => toast(t.msg, t.kind));
  window.sb.on('theme', applyTheme);
  window.sb.on('nav', (n) => {
    S.nav = n;
    if (n.url === 'about:blank') n.url = '';
    if (n.url && document.activeElement !== $('addr')) $('addr').value = n.url;
    if (n.url) $('empty').style.visibility = 'hidden';
    $('back').disabled = !n.canBack; $('fwd').disabled = !n.canFwd;
    $('reload').innerHTML = n.loading ? '&#x2715;' : '&#x21bb;';
    $('reload').dataset.stop = n.loading ? '1' : '';
    $('loadbar').classList.toggle('on', !!n.loading);
    $('lock').innerHTML = /^https:/.test(n.url || '') ? '&#x1f512;' : '&#x1f310;';
    document.title = (n.title ? n.title + ' - ' : '') + 'SniffDL 嗅探浏览器';
  });

  async function checkConn() {
    const r = await window.sb.ping();
    const el = $('conn');
    el.className = 'pill ' + (r.ok ? 'ok' : 'err');
    el.textContent = r.ok ? '内核已连接 :' + r.port : '内核未连接';
    el.title = r.ok ? 'SniffDL ' + (r.version || '') : (r.error || '') + '。请先启动 SniffDL，再点「用 SniffDL 下载」';
  }

  window.addEventListener('resize', layout);
  window.sb.state().then((s) => { S.groups = s.groups || []; applyTheme(s); render(); layout(); window.__sdlSniffReady = true; });
  checkConn(); setInterval(checkConn, 5000);
})();
