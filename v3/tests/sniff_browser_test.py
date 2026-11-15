# -*- coding: utf-8 -*-
"""A17 内置嗅探浏览器（sniff_browser/）端到端：真 Electron 33 + 真内核 + 本地造页服务器。

    source /workspace/work/env/setup.sh && source /workspace/work/env/v3env.sh && sh tests/host_xvfb.sh
    PATH=/workspace/work/sdl/speed/tools:$PATH python3 tests/sniff_browser_test.py      退出码 0 = 全过

造页（全部要「浏览器里才有」的条件，直接 curl 拿不到）：
  /p/cookie.html  页面 Set-Cookie，<video> 拉 /media/cookie_video.mp4（无 Cookie → 403）
  /p/hls.html     JS fetch 主列表 → 子列表 → AES-128 密钥 + 6 个加密分段（无 Referer → 403），重复拉 2 片
  /p/mse.html     JS 逐个 fetch 8 个 .ts 分段拼成 blob 给 <video>（无清单；要 Cookie + Referer），重复拉 1 片
  /p/post.html    表单 POST /dl/export → 附件（GET → 405，请求体不对 → 400）
  /p/redir.html   点链接 /go/7（要 Cookie）→ 302 → /files/real_7.bin?sig=…（附件）
HTTPS 复测（计划 8）：加 --https → 同一批页面改由本机自签证书 TLS 服务器提供（Cookie 带 Secure），
  先验「不在测试模式」时自签证书页面被拒（只带参数不带环境变量也不行），再以测试模式（SNIFFDL_SNIFF_TEST=1 + --test-insecure-localhost，
  仅放行 127.x/localhost）跑全套，内核下完 sha256 全对；截图名带 _https。断言名前缀 [https]。
验证：面板分组/分类/去重/折叠；单条「用 SniffDL 下载」+「全部下载」经内核 RPC 推送；内核下完 sha256 全对；
      推送后内核的请求 0 次被拒；深浅色两张截图（docs/host_shots/sniff_browser_dark.png / _light.png）。
"""
import hashlib
import http.server
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import ssl
import urllib.parse

TLS = "--https" in sys.argv
os.environ.setdefault("SDL_E2E_DATA", "/tmp/sdlv3_sniffbr_tls" if TLS else "/tmp/sdlv3_sniffbr")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core_e2e as E   # noqa: E402
from core_e2e import wait  # noqa: E402

PFX = "[https] " if TLS else ""


def check(name, ok, detail=""):
    return E.check(PFX + name, ok, detail)

V3 = E.HERE
APP = os.path.join(V3, "sniff_browser")
SHOTS = os.path.join(V3, "docs", "host_shots")
ELECTRON = os.environ.get("SNIFFDL_ELECTRON") or "electron"
CDP = 9342 if TLS else 9341
T = os.path.join(E.DATA, "eltmp")

R = random.Random(17)
CK_VIDEO = "sbsess=v-" + "%08x" % R.getrandbits(32)
CK_MSE = "msesess=m-" + "%08x" % R.getrandbits(32)
CK_RD = "rdsess=r-" + "%08x" % R.getrandbits(32)
VIDEO = R.randbytes(700_000)
ZIP = R.randbytes(300_000)
EXE = R.randbytes(900_000)
HLS_PLAIN = [R.randbytes(20_000) for _ in range(6)]
HLS_KEY = R.randbytes(16)
HLS_IV = R.randbytes(16)
MSE = [R.randbytes(30_000 + i * 1000) for i in range(8)]
API = [R.randbytes(25_000) for _ in range(4)]
DINIT = b"DASHINIT" + R.randbytes(800)
DSEG = [R.randbytes(40_000) for _ in range(4)]
LOG = []        # (path, code, ua_is_browser)
BASE = [""]


def _openssl():
    c = shutil.which("openssl")
    if c or os.name != "nt":
        return c or "openssl"
    for d in (r"C:\Program Files\OpenSSL\bin", r"C:\Program Files\Git\usr\bin", r"C:\Program Files\Git\mingw64\bin"):
        if os.path.isfile(os.path.join(d, "openssl.exe")):
            return os.path.join(d, "openssl.exe")
    return "openssl"


def enc(b):
    return subprocess.run([_openssl(), "enc", "-aes-128-cbc", "-K", HLS_KEY.hex(), "-iv", HLS_IV.hex()], input=b,
                          capture_output=True, check=True).stdout


HLS_ENC = [enc(b) for b in HLS_PLAIN]


def page(title, body, script=""):
    return ("<!doctype html><html><head><meta charset=utf-8><title>%s</title></head><body><h2>%s</h2>%s"
            "<script>%s</script></body></html>" % (title, title, body, script)).encode()


PAGES = {
    "/p/cookie.html": (page("Cookie 视频页", '<video id=v src="/media/cookie_video.mp4" muted autoplay preload=auto width=320></video>'),
                       CK_VIDEO),
    "/p/hls.html": (page("加密 HLS 页", "<p id=st>loading</p>", """
(async () => {
  const get = async (u) => (await fetch(u)).text();
  const master = await get('/hls/master.m3u8');
  const vurl = new URL(master.split('\\n').find(l => l && !l.startsWith('#')), location.origin + '/hls/master.m3u8').href;
  const pl = await get(vurl);
  const lines = pl.split('\\n');
  const key = /URI="([^"]+)"/.exec(pl)[1];
  await fetch(new URL(key, vurl));
  const segs = lines.filter(l => l && !l.startsWith('#'));
  for (const s of segs) await (await fetch(new URL(s, vurl))).arrayBuffer();
  for (const s of segs.slice(0, 2)) await (await fetch(new URL(s, vurl))).arrayBuffer();   // 播放器回拉
  await get(vurl);
  document.getElementById('st').textContent = 'done ' + segs.length;
})();"""), None),
    "/p/mse.html": (page("MSE 分段页", "<video id=v muted width=320></video><p id=st>loading</p>", """
(async () => {
  const parts = [];
  for (let i = 0; i < 8; i++) parts.push(await (await fetch('/mse/api/frag-' + i + '.ts')).arrayBuffer());
  await (await fetch('/mse/api/frag-0.ts')).arrayBuffer();
  document.getElementById('v').src = URL.createObjectURL(new Blob(parts, {type: 'video/mp2t'}));
  document.getElementById('st').textContent = 'done';
})();"""), CK_MSE),
    "/p/post.html": (page("POST 附件页", '<form method=POST action="/dl/export"><input type=hidden name=report value=q3>'
                                      '<input name=fmt value=csv><button id=go type=submit>导出报表</button></form>'), None),
    "/p/redir.html": (page("跳转下载页", '<a id=go href="/go/7">下载安装包</a>'), CK_RD),
    "/p/api.html": (page("接口清单页", "<p id=st>loading</p>", """
(async () => {
  const pl = await (await fetch('/api/play?vid=5')).text();
  for (const l of pl.split('\\n').filter(l => l && !l.startsWith('#'))) await (await fetch(l)).arrayBuffer();
  document.getElementById('st').textContent = 'done';
})();"""), None),
    "/p/dash.html": (page("DASH 页", "<p id=st>loading</p>", """
(async () => {
  await (await fetch('/dash/m.mpd')).text();
  await (await fetch('/dash/init.mp4')).arrayBuffer();
  for (let i = 1; i <= 4; i++) await (await fetch('/dash/' + i + '.m4s')).arrayBuffer();
  document.getElementById('st').textContent = 'done';
})();"""), None),
}


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = os.environ.get("SB_HTTP_VER", "HTTP/1.1")

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", ct="application/octet-stream", extra=None, head=False):
        hdrs = dict(extra or {})
        start, end = 0, len(body) - 1
        rg = self.headers.get("Range")
        if code == 200 and rg and rg.startswith("bytes=") and body:
            a, b = rg[6:].split(",")[0].split("-")
            start = int(a or 0)
            end = min(int(b), len(body) - 1) if b else len(body) - 1
            code = 206
            hdrs["Content-Range"] = "bytes %d-%d/%d" % (start, end, len(body))
        part = body[start:end + 1] if body else b""
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(part)))
        if body and code in (200, 206):
            self.send_header("Accept-Ranges", "bytes")
        for k, v in hdrs.items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            try:
                self.wfile.write(part)
            except Exception:
                pass

    def _ref_ok(self, page_path):
        return (self.headers.get("Referer") or "").startswith(BASE[0] + page_path)

    def _ck(self):
        return self.headers.get("Cookie") or ""

    def route(self, method, head=False):
        u = urllib.parse.urlsplit(self.path)
        p = u.path
        ua_browser = "Electron" in (self.headers.get("User-Agent") or "") or "Chrome" in (self.headers.get("User-Agent") or "")
        code = [200]

        def send(c, *a, **k):
            code[0] = c
            LOG.append((p, c, method, ua_browser))
            self._send(c, *a, head=head, **k)

        if p in PAGES:
            body, ck = PAGES[p]
            return send(200, body, "text/html; charset=utf-8",
                        {"Set-Cookie": ck + "; Path=/" + ("; Secure; SameSite=Lax" if TLS else "")} if ck else None)
        if p == "/media/cookie_video.mp4":
            return send(200, VIDEO, "video/mp4") if CK_VIDEO in self._ck() else send(403, b"need cookie", "text/plain")
        if p.startswith("/hls/"):
            if not self._ref_ok("/p/hls.html"):
                return send(403, b"need referer", "text/plain")
            if p == "/hls/master.m3u8":
                return send(200, b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360\nenc/index.m3u8\n",
                            "application/vnd.apple.mpegurl")
            if p == "/hls/enc/index.m3u8":
                t = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:4", "#EXT-X-MEDIA-SEQUENCE:0",
                     '#EXT-X-KEY:METHOD=AES-128,URI="key.bin",IV=0x%s' % HLS_IV.hex()]
                for i in range(6):
                    t += ["#EXTINF:4.0,", "seg%d.ts" % i]
                t.append("#EXT-X-ENDLIST")
                return send(200, "\n".join(t).encode(), "application/vnd.apple.mpegurl")
            if p == "/hls/enc/key.bin":
                return send(200, HLS_KEY, "application/octet-stream")
            if p.startswith("/hls/enc/seg"):
                i = int(p[len("/hls/enc/seg"):-3])
                return send(200, HLS_ENC[i], "video/mp2t")
        if p.startswith("/mse/api/frag-"):
            if CK_MSE not in self._ck() or not self._ref_ok("/p/mse.html"):
                return send(403, b"need cookie+referer", "text/plain")
            return send(200, MSE[int(p[len("/mse/api/frag-"):-3])], "video/mp2t")
        if p.startswith("/api/"):
            if not self._ref_ok("/p/api.html"):
                return send(403, b"need referer", "text/plain")
            q = urllib.parse.parse_qs(u.query)
            if p == "/api/play":
                t = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:4", "#EXT-X-MEDIA-SEQUENCE:0"]
                for i in range(4):
                    t += ["#EXTINF:4.0,", "/api/seg?vid=5&n=%d" % i]
                t.append("#EXT-X-ENDLIST")
                return send(200, "\n".join(t).encode(), "application/x-mpegURL")
            if p == "/api/seg":
                return send(200, API[int(q["n"][0])], "video/mp2t")
        if p.startswith("/dash/"):
            if not self._ref_ok("/p/dash.html"):
                return send(403, b"need referer", "text/plain")
            if p == "/dash/m.mpd":
                return send(200, b"""<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT16S">
<Period><AdaptationSet contentType="video" mimeType="video/mp4"><Representation id="1" bandwidth="900000" width="640" height="360">
<SegmentTemplate timescale="1" duration="4" startNumber="1" initialization="init.mp4" media="$Number$.m4s"/></Representation></AdaptationSet></Period></MPD>""",
                            "application/dash+xml")
            if p == "/dash/init.mp4":
                return send(200, DINIT, "video/mp4")
            if p.endswith(".m4s"):
                return send(200, DSEG[int(p[len("/dash/"):-4]) - 1], "video/iso.segment")
        if p == "/dl/export":
            if method != "POST":
                return send(405, b"POST only", "text/plain")
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n).decode() if n else ""
            if "report=q3" not in body:
                return send(400, b"bad body", "text/plain")
            return send(200, ZIP, "application/zip",
                        {"Content-Disposition": "attachment; filename*=UTF-8''%s" % urllib.parse.quote("报表_q3.zip")})
        if p == "/go/7":
            if CK_RD not in self._ck():
                return send(403, b"need cookie", "text/plain")
            return send(302, b"", "text/plain", {"Location": "/files/real_7.bin?sig=abc123"})
        if p == "/files/real_7.bin":
            if "sig=abc123" not in (u.query or ""):
                return send(403, b"bad sig", "text/plain")
            return send(200, EXE, "application/octet-stream", {"Content-Disposition": 'attachment; filename="setup_v7.exe"'})
        return send(404, b"nf", "text/plain")

    def do_GET(self):
        self.route("GET")

    def do_HEAD(self):
        self.route("HEAD", head=True)

    def do_POST(self):
        self.route("POST")


def private_display():
    """独占一个 Xvfb（默认 :78），整屏截图不会截到别的代理同时在 :77 上开的窗口。Windows 真桌面不需要。"""
    if os.name == "nt":
        return None
    d = os.environ.get("SB_DISPLAY", ":78")
    X = "/workspace/work/env/xvfb"
    if subprocess.run(["pgrep", "-f", "Xvfb.p %s " % d], capture_output=True).returncode != 0:
        os.makedirs("/tmp/xkb", exist_ok=True)
        if not os.path.exists("/tmp/xkb/xkbcomp"):
            os.symlink(X + "/usr/bin/xkbcomp", "/tmp/xkb/xkbcomp")
        env = dict(os.environ, LD_LIBRARY_PATH=X + "/usr/lib/aarch64-linux-gnu:" + os.environ.get("LD_LIBRARY_PATH", ""))
        subprocess.Popen([X + "/usr/bin/Xvfb.p", d, "-screen", "0", "1600x1000x24", "-nolisten", "tcp"], env=env,
                         stdout=open("/tmp/xvfb%s.log" % d.strip(":"), "w"), stderr=subprocess.STDOUT, start_new_session=True)
        time.sleep(2)
    os.environ["DISPLAY"] = d
    return d


def launch(theme, cdp=None, ud="ud", insecure_arg=TLS, test_env=TLS):
    env = dict(os.environ)
    env.pop("ELECTRON_RUN_AS_NODE", None)
    env.pop("SNIFFDL_SNIFF_TEST", None)
    for k in ("NO_PROXY", "no_proxy"):   # 沙箱有出网代理：映射到本机的假域名别走代理
        env[k] = ",".join(x for x in (env.get(k), "sniff-fake.test", "127.0.0.1", "localhost") if x)
    if test_env:
        env["SNIFFDL_SNIFF_TEST"] = "1"
    args = [ELECTRON, APP, "--no-sandbox", "--remote-debugging-port=%d" % (cdp or CDP), "--user-data", os.path.join(T, ud),
            "--runtime", os.path.join(E.DATA, "runtime.json"), "--outdir", E.OUT, "--theme", theme,
            "--partition", "sniffbr-test"]
    if insecure_arg:
        args.append("--test-insecure-localhost")
    if TLS:   # 非本机域名映射到本机：验证测试模式也只放行 127.x/localhost
        args.append("--host-resolver-rules=MAP sniff-fake.test 127.0.0.1")
    return subprocess.Popen(args, cwd=V3, env=env, stdout=open(os.path.join(T, "electron_%s.out" % ud), "w"),
                            stderr=subprocess.STDOUT, start_new_session=True)


def kill_el(el):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(el.pid)], capture_output=True)
        else:
            os.killpg(el.pid, 15)
    except Exception:
        pass
    try:
        el.wait(10)
    except Exception:
        pass


def make_cert(d):
    """本机自签证书（CN/SAN = 127.0.0.1、localhost），只给本测试的 TLS 服务器用。"""
    crt, key = os.path.join(d, "selfsigned.crt"), os.path.join(d, "selfsigned.key")
    subprocess.run([_openssl(), "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", crt, "-days", "2",
                    "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost"],
                   check=True, capture_output=True)
    return crt, key


def poll_js(pg, expr, timeout):
    """代替 wait_for_function：界面页 CSP 不许 eval，Playwright 的字符串谓词偶发被拒；evaluate 走 CDP 不受 CSP 限制。"""
    return wait(lambda: pg.evaluate(expr), timeout, 0.2)


def tls_refuse_check(sync_playwright):
    """非测试模式（只带 --test-insecure-localhost、不带 SNIFFDL_SNIFF_TEST=1）：自签证书页面必须打不开、什么都不记。"""
    el = launch("dark", cdp=CDP + 3, ud="ud_noflag", insecure_arg=True, test_env=False)
    try:
        with sync_playwright() as pw:
            br = wait(lambda: pw.chromium.connect_over_cdp("http://127.0.0.1:%d" % (CDP + 3)), 40, 0.5)
            ui = br and wait(lambda: next((pg for c in br.contexts for pg in c.pages
                                           if "sniff_browser/ui/index.html" in pg.evaluate("location.href")), None), 30)
            if not check("H0 非测试模式窗口起来", ui):
                return
            poll_js(ui, "window.__sdlSniffReady === true", 20)
            st = ui.evaluate("window.sb.state()")
            check("H1 只带参数不带环境变量 → 不进测试模式（insecureLocal=false）", st.get("insecureLocal") is False, st.get("insecureLocal"))
            n0 = len(LOG)
            ui.fill("#addr", BASE[0] + "/p/cookie.html")
            ui.press("#addr", "Enter")
            msg = wait(lambda: (lambda t: t if "打不开" in t else None)(ui.inner_text("#toast")), 15)
            time.sleep(0.3)
            ui.screenshot(path=os.path.join(SHOTS, "sniff_browser_cert_refused.png"))
            tw = ui.evaluate("(() => { const t = document.getElementById('toast'); const r = t.getBoundingClientRect();"
                             " return {sw: t.scrollWidth, cw: t.clientWidth, right: r.right, vw: innerWidth}; })()")
            check("H2b 证书提示整句显示（不溢出、不出窗口），截图 sniff_browser_cert_refused.png",
                  tw["sw"] <= tw["cw"] + 1 and tw["right"] <= tw["vw"], tw)
            time.sleep(0.7)
            st = ui.evaluate("window.sb.state()")
            check("H2 自签证书页面被拒：提示「打不开…证书错误」，面板 0 组，服务器没收到 HTTP 请求",
                  msg and "证书不受信任" in msg and "CERT" in msg and not st["groups"] and len(LOG) == n0,
                  {"toast": msg, "groups": len(st["groups"]), "reqs": LOG[n0:][:3]})
            try:
                br.close()
            except Exception:
                pass
    finally:
        kill_el(el)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def main():
    shutil.rmtree(E.DATA, ignore_errors=True)
    os.makedirs(E.OUT, exist_ok=True)
    os.makedirs(T, exist_ok=True)
    os.makedirs(SHOTS, exist_ok=True)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    if TLS:
        crt, key = make_cert(T)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(crt, key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    BASE[0] = "%s://127.0.0.1:%d" % ("https" if TLS else "http", srv.server_address[1])
    E.PORT[0] = E.free_port()
    env = dict(os.environ, SNIFFDL_DRYRUN_OS="1", NO_PROXY="127.0.0.1,localhost,::1")
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy", "DISPLAY"):
        env.pop(k, None)
    core = subprocess.Popen([sys.executable, os.environ.get("SB_CORE") or os.path.join(V3, "tests", "ui_smoke_core.py"), "--data-dir", E.DATA,
                             "--port", str(E.PORT[0]), "--runtime", os.path.join(E.DATA, "runtime.json"),
                             "--ui-token", E.TOKEN], cwd=V3, env=env,
                            stdout=open(os.path.join(E.DATA, "core.out"), "w"), stderr=subprocess.STDOUT)
    el = None
    try:
        if not wait(lambda: E.raw_rpc("sniffdl.ping", [], token=None).get("result"), 30):
            check("内核启动", False, "见 %s/core.out" % E.DATA)
            return 1
        E.setv(outdir=E.OUT, clip_watch=False, notify=False, conflict="重命名", retry_count=0, max_concurrent=6,
               speed_limit_kbps=0, hls_native=True, sidecar_m3u8=False)
        private_display()
        from playwright.sync_api import sync_playwright
        if TLS:
            tls_refuse_check(sync_playwright)
        el = launch("dark")
        with sync_playwright() as pw:
            br = wait(lambda: pw.chromium.connect_over_cdp("http://127.0.0.1:%d" % CDP), 40, 0.5)
            if not check("1 嗅探浏览器窗口起来（CDP 连上）", br):
                return 1

            def find(sub):
                # sync playwright 只在 API 调用时处理事件，pg.url 会滞后 → 直接问页面
                for c in br.contexts:
                    for pg in c.pages:
                        try:
                            u = pg.evaluate("location.href")
                        except Exception:
                            u = pg.url
                        if sub in u:
                            return pg
                return None
            ui = wait(lambda: find("sniff_browser/ui/index.html"), 30)
            errs = []
            ui.on("pageerror", lambda e: errs.append(str(e)))
            poll_js(ui, "window.__sdlSniffReady === true", 20)
            conn = wait(lambda: "内核已连接" in ui.inner_text("#conn") and ui.inner_text("#conn"), 15)
            check("2 界面中文 + 读 runtime.json 连上内核（状态：%s）" % conn,
                  bool(conn) and "嗅探到的资源" in ui.inner_text("#panel") and ui.title().endswith("SniffDL 嗅探浏览器"), conn)

            def state():
                return ui.evaluate("window.sb.state()")

            def group(path):
                for g in state()["groups"]:
                    if g["page"].startswith(BASE[0] + path):
                        return g
                return None

            def open_page(path):
                ui.fill("#addr", BASE[0] + path)
                ui.press("#addr", "Enter")
                r = wait(lambda: find(path), 15)
                if not r:
                    print("  (找不到页面视图 %s；现有：%s)" % (path, [pg.url for c in br.contexts for pg in c.pages]), flush=True)
                return r

            if TLS:
                n0 = len(LOG)
                ui.evaluate("document.getElementById('toast').textContent = ''")
                ui.fill("#addr", BASE[0].replace("127.0.0.1", "sniff-fake.test") + "/p/cookie.html")
                ui.press("#addr", "Enter")
                msg = wait(lambda: (lambda t: t if "打不开" in t else None)(ui.inner_text("#toast")), 15)
                time.sleep(0.5)
                check("H5 测试模式也只放行本机：解析到 127.0.0.1 的非本机域名（sniff-fake.test）自签证书仍被拒",
                      msg and "CERT" in msg and not state()["groups"] and len(LOG) == n0, {"toast": msg, "reqs": LOG[n0:][:3]})
            # 打开五个页面
            open_page("/p/cookie.html")
            wait(lambda: group("/p/cookie.html"), 15)
            pg = open_page("/p/hls.html")
            wait(lambda: pg.inner_text("#st").startswith("done"), 20)
            pg = open_page("/p/mse.html")
            wait(lambda: pg.inner_text("#st").startswith("done"), 20)
            pg = open_page("/p/post.html")
            pg.click("#go")
            wait(lambda: group("/p/post.html"), 15)
            pg = open_page("/p/redir.html")
            pg.click("#go")
            wait(lambda: group("/p/redir.html"), 15)
            for pth in ("/p/api.html", "/p/dash.html"):
                pg = open_page(pth)
                wait(lambda: pg.inner_text("#st").startswith("done"), 20)
            time.sleep(1.0)
            st = state()
            json.dump(st, open(os.path.join(T, "state.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            pages = [g["page"] for g in st["groups"]]
            check("3 按页面分组：7 个页面各一组", len(pages) == 7 and all(any(p.startswith(BASE[0] + x) for p in pages) for x in PAGES), pages)

            g = group("/p/cookie.html") or {"items": []}
            it = g["items"][0] if len(g["items"]) == 1 else {}
            check("4 Cookie 视频：1 条「视频」，记到 Cookie/Referer，大小 700000（Content-Range）",
                  it.get("kind") == "video" and it.get("cookie") and it.get("referer", "").startswith(BASE[0])
                  and it.get("size") == len(VIDEO), g["items"])
            g = group("/p/hls.html") or {"items": []}
            it = g["items"][0] if len(g["items"]) == 1 else {}
            check("5 加密 HLS：主列表 1 条，子列表/密钥/6 个分段全折叠（重复拉的 2 片不重复计）",
                  it.get("kind") == "m3u8" and it.get("segs") == 6 and it.get("variants") == 1
                  and it.get("name") == "master.m3u8", [(x["kind"], x["name"], x["segs"], x["variants"]) for x in g["items"]])
            check("5b 同一 m3u8 被拉 2 次 → 仍 1 条（hits≥1），面板无单独分段条目",
                  not any(x["kind"] == "segment" for gg in st["groups"] for x in gg["items"]), g["items"])
            g = group("/p/mse.html") or {"items": []}
            it = g["items"][0] if len(g["items"]) == 1 else {}
            check("6 MSE/blob 源：8 个 fetch 分段合成 1 条「分段流」（重复的 frag-0 去重，hits=9），带 Cookie",
                  it.get("kind") == "segments" and it.get("segs") == 8 and it.get("hits") == 9 and it.get("cookie"),
                  [(x["kind"], x["segs"], x["hits"], x["cookie"]) for x in g["items"]])
            g = group("/p/post.html") or {"items": []}
            it = g["items"][0] if len(g["items"]) == 1 else {}
            check("7 POST 附件：1 条，方法 POST、记到请求体、文件名取 filename*（报表_q3.zip），未被 Chromium 自己存盘",
                  it.get("kind") == "file" and it.get("method") == "POST" and "report=q3" in it.get("postData", "")
                  and it.get("name") == "报表_q3.zip" and not os.listdir(os.path.join(T, "ud")).count("Downloads"), g["items"])
            g = group("/p/redir.html") or {"items": []}
            it = g["items"][0] if len(g["items"]) == 1 else {}
            check("8 302 下载：1 条，原址 /go/7、跳转链 1 次、最终地址带签名、文件名 setup_v7.exe",
                  it.get("kind") == "file" and it.get("origUrl", "").endswith("/go/7") and len(it.get("chain") or []) == 1
                  and "sig=abc123" in it.get("url", "") and it.get("name") == "setup_v7.exe", g["items"])
            g = group("/p/api.html") or {"items": []}
            it = g["items"][0] if len(g["items"]) == 1 else {}
            check("8c 无 .m3u8 后缀的接口清单（/api/play，按 Content-Type 认）：1 条 M3U8，4 个带查询串的分段折叠",
                  it.get("kind") == "m3u8" and it.get("segs") == 4, [(x["kind"], x["name"], x["segs"]) for x in g["items"]])
            g = group("/p/dash.html") or {"items": []}
            it = g["items"][0] if len(g["items"]) == 1 else {}
            check("8d DASH：1 条 mpd，init.mp4 + 4 个 $Number$ 分段按模板折叠（init 不被当成独立视频）",
                  it.get("kind") == "mpd" and it.get("segs") == 5, [(x["kind"], x["name"], x["segs"]) for x in g["items"]])
            if TLS:
                check("H3 测试模式开着（insecureLocal=true），7 组页面全是 https://127.0.0.1", st.get("insecureLocal") is True
                      and pages and all(p.startswith("https://127.0.0.1:") for p in pages), pages)
            check("8b Cookie/Authorization 头在界面里被打码（不明文回界面）",
                  "v-" not in json.dumps([x.get("reqHeaders") for gg in st["groups"] for x in gg["items"]]), "")

            # 截图（深色）：整屏抓 X，再按窗口内容区裁
            def shot(name):
                b = state().get("bounds") or {}
                out = os.path.join(SHOTS, name)
                if os.name == "nt":
                    # Windows 真桌面：按窗口内容区（屏幕坐标）直接抓屏；抓不到就退回 CDP 截界面页
                    try:
                        from PIL import ImageGrab
                        box = (b["x"], b["y"], b["x"] + b["width"], b["y"] + b["height"]) if b.get("width") else None
                        ImageGrab.grab(bbox=box, all_screens=True).save(out)
                    except Exception as e:
                        print("  (ImageGrab 失败，改用 CDP 截图: %s)" % e, flush=True)
                        ui.screenshot(path=out)
                    return out
                full = os.path.join(T, "root.png")
                subprocess.run(["import", "-display", os.environ.get("DISPLAY", ":77"), "-window", "root", full], check=True)
                out = os.path.join(SHOTS, name)
                if b.get("width"):
                    subprocess.run(["convert", full, "-crop", "%dx%d+%d+%d" % (b["width"], b["height"], b["x"], b["y"]),
                                    "+repage", out], check=True)
                else:
                    shutil.copy(full, out)
                return out
            ui.evaluate("document.querySelector('[data-kind=m3u8] .dt') && document.querySelector('[data-kind=m3u8] .dt').click()")
            time.sleep(0.6)
            p1 = shot("sniff_browser%s_dark.png" % ("_https" if TLS else ""))

            # 推送：先单条（真点按钮），再「全部下载」
            LOG_MARK = len(LOG)
            ui.click("[data-kind=video] .dl")
            okv = wait(lambda: (group("/p/cookie.html")["items"][0].get("pushed") or {}).get("ok")
                       and "已交给" in ui.inner_text("[data-kind=video]"), 15)
            check("9 单条「用 SniffDL 下载」→ 内核 task.add 返回 gid，卡片显示已交给 SniffDL",
                  okv and "已交给" in ui.inner_text("[data-kind=video]"), group("/p/cookie.html")["items"][0].get("pushed"))
            ui.click("#allBtn")
            allok = wait(lambda: all((x.get("pushed") or {}).get("ok") for gg in state()["groups"] for x in gg["items"]), 20)
            st = state()
            gids = [x["pushed"]["gid"] for gg in st["groups"] for x in gg["items"] if x.get("pushed")]
            check("10 「全部下载」→ 其余 6 条全部推送成功，不重复推已推的（共 7 个不同 gid）",
                  allok and len(set(gids)) == 7, [(x["kind"], x.get("pushed")) for gg in st["groups"] for x in gg["items"]])

            def done_all():
                vs = [E.view(gid) for gid in gids]
                return vs if all(v and v["status"] in ("complete", "error") for v in vs) else None
            vs = wait(done_all, 90) or [E.view(gid) for gid in gids]
            check("11 内核 7 个任务全部完成", vs and all(v and v["status"] == "complete" for v in vs),
                  [(v or {}).get("name") and (v["name"], v["status"], v.get("msg") or v.get("error")) for v in vs])
            files = {}
            for n in os.listdir(E.OUT):
                fp = os.path.join(E.OUT, n)
                if os.path.isfile(fp):
                    files[sha(open(fp, "rb").read())] = n
            want = {"Cookie 视频": sha(VIDEO), "HLS AES-128 解密合并": sha(b"".join(HLS_PLAIN)), "MSE 分段拼接": sha(b"".join(MSE)),
                    "POST 附件": sha(ZIP), "302 附件": sha(EXE), "接口清单（本机转发）": sha(b"".join(API)),
                    "DASH init+分段": sha(DINIT + b"".join(DSEG))}
            for k, h in want.items():
                check("12 %s 成品 sha256 正确（%s）" % (k, files.get(h)), h in files, sorted(files.values()))
            check("12b 文件名：报表_q3.zip、setup_v7.exe 原名落盘；HLS/分段流成品为 .ts",
                  files.get(sha(ZIP)) == "报表_q3.zip" and files.get(sha(EXE)) == "setup_v7.exe"
                  and str(files.get(sha(b"".join(HLS_PLAIN)))).endswith(".ts") and str(files.get(sha(b"".join(MSE)))).endswith(".ts"),
                  files)
            fin = wait(lambda: ui.locator(".st", has_text="已下载完成").count() == 7, 10)
            check("13b 面板跟踪内核进度：7 张卡片都显示「已下载完成」", fin, ui.inner_text("#list")[:300])
            core_reqs = [x for x in LOG[LOG_MARK:]]
            check("13 推送后内核发出的请求 0 次被拒（Cookie/Referer/POST 体都带对了），且确实拉了受保护资源",
                  core_reqs and not [x for x in core_reqs if x[1] in (400, 403, 405)]
                  and any(x[0] == "/media/cookie_video.mp4" for x in core_reqs) and any(x[0] == "/dl/export" and x[2] == "POST" for x in core_reqs),
                  [x for x in core_reqs if x[1] >= 400][:8])

            if TLS:
                vid = [x for x in core_reqs if x[0] == "/media/cookie_video.mp4"]
                check("H4 内核经 TLS 拉 Secure Cookie 保护的视频：全部 200/206", vid and all(x[1] in (200, 206) for x in vid), vid[:4])
            ui.click("#themeBtn")
            wait(lambda: ui.evaluate("document.body.classList.contains('light')"), 5)
            time.sleep(0.8)
            p2 = shot("sniff_browser%s_light.png" % ("_https" if TLS else ""))
            check("14 深浅色截图各一张（%s / %s）" % (os.path.basename(p1), os.path.basename(p2)),
                  os.path.getsize(p1) > 30000 and os.path.getsize(p2) > 30000)
            check("15 界面无 JS 报错", not errs, errs)
    finally:
        if el:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(el.pid)], capture_output=True)
                else:
                    os.killpg(el.pid, 15)
            except Exception:
                pass
        try:
            E.raw_rpc("sniffdl.core.shutdown", [])
        except Exception:
            pass
        time.sleep(0.5)
        core.kill()
        srv.shutdown()
    bad = [n for n, o in E.RESULTS if not o]
    print("\n%d/%d 通过" % (len(E.RESULTS) - len(bad), len(E.RESULTS)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
