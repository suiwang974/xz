// A17 嗅探浏览器分类/分组纯函数单测：node tests/sniff_browser_unit.js   退出码 0 = 全过
'use strict';
const C = require('../sniff_browser/lib/classify');
let pass = 0, fail = 0;
function ok(name, cond, detail) {
  if (cond) { pass++; console.log('PASS ' + name); } else { fail++; console.log('FAIL ' + name + '  ← ' + JSON.stringify(detail || '').slice(0, 300)); }
}
const P = 'http://site.test/watch/1';
let ts = 0;
const rec = (url, o) => Object.assign({ url, origUrl: url, method: 'GET', page: P, status: 200, ts: ++ts, hits: 1,
  reqHeaders: { Referer: P }, resHeaders: {}, resourceType: 'xhr' }, o || {});
const ct = (t, extra) => Object.assign({ 'Content-Type': [t] }, extra || {});

// 分类
ok('mp4 by 类型', C.classify(rec('http://cdn.test/a', { resHeaders: ct('video/mp4') })) === 'video');
ok('m3u8 by 类型（无后缀）', C.classify(rec('http://cdn.test/play?id=1', { resHeaders: ct('application/x-mpegURL') })) === 'm3u8');
ok('mpd by 后缀', C.classify(rec('http://cdn.test/v/manifest.mpd', { resHeaders: ct('text/plain') })) === 'mpd');
ok('.ts 分段', C.classify(rec('http://cdn.test/v/seg-3.ts', { resHeaders: ct('video/mp2t') })) === 'segment');
ok('m4s 分段', C.classify(rec('http://cdn.test/v/chunk-12.m4s', { resHeaders: ct('video/iso.segment') })) === 'segment');
ok('音频', C.classify(rec('http://cdn.test/x.mp3', { resHeaders: ct('audio/mpeg') })) === 'audio');
ok('附件（Content-Disposition）', C.classify(rec('http://dl.test/get?id=9', { resHeaders: ct('text/html', { 'Content-Disposition': ['attachment; filename="a.pdf"'] }) })) === 'file');
ok('小 octet-stream（密钥之类）不列', C.classify(rec('http://cdn.test/key.bin', { resHeaders: ct('application/octet-stream', { 'Content-Length': ['16'] }) })) === null);
ok('大 octet-stream 列为附件', C.classify(rec('http://cdn.test/blob', { resHeaders: ct('application/octet-stream', { 'Content-Length': ['5000000'] }) })) === 'file');
ok('图片/脚本/html 不列', [ct('image/png'), ct('application/javascript'), ct('text/html')].every((h) => C.classify(rec('http://x.test/y', { resHeaders: h })) === null));
ok('blob:/data: 不列', C.classify(rec('blob:http://x/1', { resHeaders: ct('video/mp4') })) === null);
ok('403 不列', C.classify(rec('http://x.test/v.mp4', { status: 403, resHeaders: ct('video/mp4') })) === null);
ok('filename* 解码', C.dispositionName("attachment; filename*=UTF-8''%E6%8A%A5%E8%A1%A8.zip") === '报表.zip');

// 分组 / 去重 / 折叠
ts = 0;
const master = 'http://cdn.test/h/master.m3u8', variant = 'http://cdn.test/h/720/index.m3u8';
const segs = [0, 1, 2, 10].map((i) => 'http://cdn.test/h/720/s' + i + '.ts');
const records = [
  rec(master, { resHeaders: ct('application/vnd.apple.mpegurl') }),
  rec(variant, { resHeaders: ct('application/vnd.apple.mpegurl') }),
  ...segs.map((u) => rec(u, { resHeaders: ct('video/mp2t', { 'Content-Length': ['1000'] }) })),
  rec(segs[0], { resHeaders: ct('video/mp2t', { 'Content-Length': ['1000'] }) }),           // 回拉
  rec('http://cdn.test/v.mp4?range=0-1000', { resHeaders: ct('video/mp4', { 'Content-Range': ['bytes 0-1000/9000'] }) }),
  rec('http://cdn.test/v.mp4?range=1001-2000', { resHeaders: ct('video/mp4', { 'Content-Range': ['bytes 1001-2000/9000'] }) }),
  ...[2, 0, 1, 10].map((i) => rec('http://mse.test/f/frag' + i + '.m4s', { resHeaders: ct('video/iso.segment') })),
  rec('http://other.test/x.zip', { page: 'http://other.test/', resHeaders: ct('application/zip') }),
];
const manifests = {
  [master]: C.parseM3u8('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n720/index.m3u8\n', master),
  [variant]: C.parseM3u8('#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="k.bin"\n#EXTINF:4,\ns0.ts\n#EXTINF:4,\ns1.ts\n#EXTINF:4,\ns2.ts\n#EXTINF:4,\ns10.ts\n#EXT-X-ENDLIST', variant),
};
ok('parseM3u8：主列表子码率、子列表密钥/分段转绝对', manifests[master].variants.has(variant) && manifests[variant].keys.has('http://cdn.test/h/720/k.bin')
  && manifests[variant].children.size === 4 && manifests[variant].ended);
const gs = C.buildGroups(records, manifests);
ok('两个页面两组', gs.length === 2 && gs[0].page === P, gs.map((g) => g.page));
const items = gs[0].items;
const m = items.find((x) => x.kind === 'm3u8');
ok('子列表 + 4 分段折进主列表（回拉不重复计）', items.filter((x) => x.kind === 'm3u8').length === 1 && m.url === master && m.segs === 4 && m.variants === 1, items.map((x) => [x.kind, x.url, x.segs]));
const v = items.filter((x) => x.kind === 'video');
ok('同一 mp4 不同 range 参数 → 1 条，大小取 Content-Range 总长', v.length === 1 && v[0].hits === 2 && v[0].size === 9000, v);
const s = items.find((x) => x.kind === 'segments');
ok('无清单分段 → 1 条分段流，按序号排序（2,0,1,10 → 0,1,2,10）', s && s.segs === 4 && s.segUrls.map((u) => /frag(\d+)/.exec(u)[1]).join(',') === '0,1,2,10', s);
ok('无单独分段条目', !items.some((x) => x.kind === 'segment'));
const syn = C.synthM3u8(s.segUrls);
ok('合成 m3u8 带 ENDLIST、4 个 EXTINF', /#EXT-X-ENDLIST/.test(syn) && (syn.match(/#EXTINF/g) || []).length === 4);
ok('绝对化：相对地址与 URI="" 都改成绝对', C.absolutizeM3u8('#EXT-X-KEY:METHOD=AES-128,URI="k.bin"\na.ts', 'http://h.test/p/x?y=1') ===
  '#EXT-X-KEY:METHOD=AES-128,URI="http://h.test/p/k.bin"\nhttp://h.test/p/a.ts');
const post1 = rec('http://dl.test/export', { method: 'POST', postData: 'a=1', resHeaders: ct('application/zip') });
const post2 = rec('http://dl.test/export', { method: 'POST', postData: 'a=2', resHeaders: ct('application/zip') });
ok('POST 同址不同请求体 → 两条（不误合并）', C.buildGroups([post1, post2], {})[0].items.length === 2);

// DASH：SegmentTemplate 的 init + $Number$ 分段折进 mpd
ts = 100;
const mpd = 'http://d.test/v/m.mpd';
const mrec = [rec(mpd, { resHeaders: ct('application/dash+xml') }), rec('http://d.test/v/init.mp4', { resHeaders: ct('video/mp4') }),
  ...[1, 2, 3].map((i) => rec('http://d.test/v/' + i + '.m4s', { resHeaders: ct('video/iso.segment') })),
  rec('http://d.test/other/movie.mp4', { resHeaders: ct('video/mp4') })];
const mm = { [mpd]: C.parseMpd('<MPD><Period><AdaptationSet><Representation id="1"><SegmentTemplate initialization="init.mp4" media="$Number$.m4s"/></Representation></AdaptationSet></Period></MPD>', mpd) };
const dg = C.buildGroups(mrec, mm)[0].items;
ok('DASH：init.mp4 + 3 个 m4s 折进 mpd（segs=4），别处的 mp4 仍单列', dg.length === 2 && dg[0].kind === 'mpd' && dg[0].segs === 4 && dg[1].name === 'movie.mp4', dg.map((x) => [x.kind, x.name, x.segs]));
ok('parseMpd：BaseURL 生效', C.parseMpd('<MPD><BaseURL>cdn/</BaseURL><SegmentURL media="a1.m4s"/></MPD>', 'http://d.test/v/m.mpd').children.has('http://d.test/v/cdn/a1.m4s'));

console.log('\n' + pass + '/' + (pass + fail) + ' 通过');
process.exit(fail ? 1 : 0);
