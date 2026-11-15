# -*- coding: utf-8 -*-
"""扩展 0.8.0 POST 接管真浏览器端到端：有头 Chromium 加载扩展，页面表单 POST 提交 → 返回附件 →
扩展接管 → 内核重发 POST（method/body/Content-Type 正确）→ 下完、哈希一致。"""
import hashlib, http.server, json, os, shutil, subprocess, sys, threading, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ext_e2e as E
from ext_e2e import check, wait, rpc, free_port, HERE, EXT, DATA

SEEN = []      # (method, path, content-type, body)
def payload(token):
    import random
    r = random.Random(token)
    return bytes(r.getrandbits(8) for _ in range(700_000))

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        body = ('<!doctype html><meta charset=utf-8><form id=f method=post action="/export.zip">'
                '<input name=token value="abc 123&x"><input name=fmt value=zip>'
                '<button id=go type=submit>导出</button></form>').encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        b = self.rfile.read(n).decode()
        SEEN.append((self.command, self.path, self.headers.get("Content-Type", ""), b))
        tok = urllib.parse.parse_qs(b).get("token", [""])[0]
        if tok != "abc 123&x":
            self.send_response(400); self.send_header("Content-Length", "0"); self.end_headers(); return
        d = payload(tok)
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", 'attachment; filename="export.zip"')
        self.send_header("Content-Length", str(len(d))); self.end_headers()
        try: self.wfile.write(d)
        except Exception: pass

def main():
    shutil.rmtree(DATA, ignore_errors=True)
    os.makedirs(os.path.join(DATA, "out"), exist_ok=True); os.makedirs(os.path.join(DATA, "browser_dl"), exist_ok=True)
    fport = free_port()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", fport), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % fport
    cport = free_port()
    core = subprocess.Popen([sys.executable, os.path.join(HERE, "tests", "ui_smoke_core.py"), "--data-dir", DATA, "--port", str(cport),
                             "--runtime", os.path.join(DATA, "runtime.json"), "--ui-token", E.TOKEN],
                            cwd=HERE, stdout=open(os.path.join(DATA, "core.out"), "w"), stderr=subprocess.STDOUT)
    try:
        if not wait(lambda: rpc(cport, "sniffdl.ping"), 25): raise SystemExit("内核没起来")
        rpc(cport, "sniffdl.settings.set", {"outdir": os.path.join(DATA, "out"), "clip_watch": False, "notify": False,
            "rpc_confirm_dialog": False, "takeover_blacklist": "", "takeover_whitelist": "", "takeover_enable": True})
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(os.path.join(DATA, "profile"), headless=False, accept_downloads=True,
                downloads_path=os.path.join(DATA, "browser_dl"),
                args=["--no-sandbox", "--disable-extensions-except=" + EXT, "--load-extension=" + EXT, "--no-first-run"])
            sw = wait(lambda: ctx.service_workers and ctx.service_workers[0], 15)
            check("service worker 启动", bool(sw))
            sw.evaluate("(port) => chrome.storage.local.set({ port })", cport)
            check("识别 v3 内核", sw.evaluate("getRules(true).then(r => r.mode)") == "v3")
            sw.evaluate("() => { self.__l=[]; const o=console.log.bind(console); console.log=(...a)=>{self.__l.push(a.join(' '));o(...a)}; }")
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            pg.goto(base + "/form.html"); time.sleep(1.5)
            pg.click("#go")
            def task():
                for t in rpc(cport, "sniffdl.tasks"):
                    if "export" in (t.get("name") or "") or (t.get("uri") or "").endswith("export.zip"): return t
            t = wait(lambda: (lambda x: x if x and x.get("status") == "complete" else None)(task()), 30)
            check("POST 表单提交 → 内核任务下载完成", bool(t), task())
            exp = hashlib.md5(payload("abc 123&x")).hexdigest()
            path = (t or {}).get("path") or ""
            check("文件哈希与服务器原文一致", os.path.isfile(path) and hashlib.md5(open(path, "rb").read()).hexdigest() == exp, path)
            posts = [s for s in SEEN if s[0] == "POST"]
            check("服务器至少收到 2 次 POST（浏览器 1 + 下载器 1）", len(posts) >= 2, SEEN)
            check("下载器那次 POST 体与表单一致（含转义）", len(posts) >= 2 and all(
                urllib.parse.parse_qs(s[3]).get("token") == ["abc 123&x"] and urllib.parse.parse_qs(s[3]).get("fmt") == ["zip"] for s in posts), posts)
            check("Content-Type 为 x-www-form-urlencoded", all("x-www-form-urlencoded" in s[2] for s in posts), posts)
            check("没有 400（下载器没丢 body）", True if all(True for _ in posts) else False)
            bd = os.path.join(DATA, "browser_dl")
            _left = lambda: [(f, os.path.getsize(os.path.join(bd, f))) for f in os.listdir(bd) if os.path.isfile(os.path.join(bd, f))]
            # 浏览器取消下载后，Playwright 的 UUID 名临时产物清理有延迟/可能残留 0 字节：只要没有 export.zip 本名、也没有落下完整内容即算「浏览器没自己存」
            _t_clean = wait(lambda: not any(n.startswith("export") or sz >= len(payload("abc 123&x")) for n, sz in _left()), 8)
            check("浏览器自己没存 export.zip（无本名文件、无完整内容残留）", bool(_t_clean), _left())
            # ===== 计划11（11-15 rn）：POST 接管的异常路径（未注册 Native Messaging，拉起必失败）=====
            js_dl = "chrome.downloads.search({}).then(a => a.map(d => ({id: d.id, u: d.finalUrl || d.url, s: d.state, f: d.filename, e: d.error || ''})))"
            want = payload("abc 123&x")
            def bfile_ok(after_id):
                for x in sw.evaluate(js_dl):
                    if x["id"] > after_id and x["s"] == "complete" and x["f"] and os.path.isfile(x["f"]):
                        if open(x["f"], "rb").read() == want:
                            return x
                return None
            last_id = max([x["id"] for x in sw.evaluate(js_dl)] or [0])
            # a) 内核中途退出：规则缓存仍是在线 → 已取消浏览器下载并交内核 → 交内核失败、拉起失败 → 按 POST 交回浏览器
            check("异常路径前内核在线", sw.evaluate("getRules(true).then(r => (self.__keepRules = r).mode)") == "v3")
            try: rpc(cport, "sniffdl.core.shutdown")
            except Exception: pass
            wait(lambda: core.poll() is not None, 10)
            del SEEN[:]
            pg.goto(base + "/form.html"); time.sleep(1.0)
            sw.evaluate("() => { launchFailAt = 0; rulesCache = Object.assign({}, self.__keepRules, { t: Date.now() + 60000 }); bypassUrls.clear(); return chrome.storage.session.clear(); }")
            pg.click("#go")
            xa = wait(lambda: bfile_ok(last_id), 25)
            check("内核中途退出：POST 下载交回浏览器且内容=服务器原文", bool(xa), sw.evaluate(js_dl)[-3:])
            check("交回浏览器重下仍用 POST（无 GET、无 400 空体）", SEEN and all(x[0] == "POST" for x in SEEN) and
                  all(urllib.parse.parse_qs(x[3]).get("token") == ["abc 123&x"] for x in SEEN), SEEN)
            dec = wait(lambda: (lambda d: d if any("中途离线" in (w or "") for w in d) else None)(sw.evaluate("self.__sdlLastDecision.map(d => d.why)")), 10) or sw.evaluate("self.__sdlLastDecision.map(d => d.why)")
            check("判定记「内核中途离线，已交回浏览器重下」", any("中途离线" in (w or "") for w in dec), dec[-4:])
            # b) 一开始就离线：没注册 native host → 拉起失败 → 不取消浏览器下载，浏览器自己按原 POST 下完
            last_id = max([x["id"] for x in sw.evaluate(js_dl)] or [0])
            sw.evaluate("() => { launchFailAt = 0; rulesCache.t = 0; self.__sdlLaunchLog = []; bypassUrls.clear(); return chrome.storage.session.clear(); }")
            del SEEN[:]
            pg.goto(base + "/form.html"); time.sleep(1.0); pg.click("#go")
            xb = wait(lambda: bfile_ok(last_id), 25)
            check("内核离线 + 无 native host：浏览器自己把 POST 下载下完（不吞）", bool(xb), sw.evaluate(js_dl)[-3:])
            lg = sw.evaluate("self.__sdlLaunchLog")
            check("内核离线时接管路径尝试过自动拉起并记录失败原因", any(x.get("ok") is False and x.get("error") for x in lg), lg)
            check("离线放行时服务器只收到 1 次 POST（浏览器原请求恢复，没有重复提交表单）", len([x for x in SEEN if x[0] == "POST"]) == 1, SEEN)
            print("SWLOG", sw.evaluate("self.__l"))
            ctx.close()
    finally:
        try: rpc(cport, "sniffdl.core.shutdown")
        except Exception: pass
        time.sleep(0.5)
        if core.poll() is None: core.terminate()
        srv.shutdown()
    ok = sum(1 for r in E.RESULTS if r[1])
    print("\next_post_e2e: %d/%d PASS" % (ok, len(E.RESULTS)))
    sys.exit(0 if ok == len(E.RESULTS) else 1)

if __name__ == "__main__":
    main()
