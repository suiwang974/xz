# -*- coding: utf-8 -*-
"""A3：内核没开时，扩展里的主动动作（嗅探条一键推送）经 Native Messaging 自动拉起内核再推送。
有头 Chromium + 真 native_host.py（注册到 profile/NativeMessagingHosts）。先 sh tests/host_xvfb.sh，DISPLAY=:77。
内核由 native host 按 SNIFFDL_LAUNCH_CMD 拉起（这里指向 tests/ui_smoke_core.py）。"""
import http.server, json, os, shutil, socket, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ext_e2e as E
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import native_host as NH

PAGE = b"<!doctype html><meta charset=utf-8><title>al</title><video src='/clip.mp4' preload=auto muted></video>"
# 计划11（11-15 rn）：下载接管路径（点链接 / POST 表单）在内核离线时自动拉起
DL = b"<!doctype html><meta charset=utf-8><title>dl</title><a id=go href='/f/%s.zip'>dl</a>"
FORM = (b"<!doctype html><meta charset=utf-8><form id=f method=post action='/exp/%s.zip'><input name=tok value='k 1&2'>"
        b"<button id=go type=submit>go</button></form>")
SEEN = []


def blob(name):
    import random
    return random.Random(name).randbytes(400_000)


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/a.html":
            b, ct = PAGE, "text/html"
        elif p == "/clip.mp4":
            b, ct = b"\0" * 150000, "video/mp4"
        elif p.startswith("/dl/"):
            b, ct = DL % p[4:].encode(), "text/html"
        elif p.startswith("/form/"):
            b, ct = FORM % p[6:].encode(), "text/html"
        elif p.startswith("/f/"):
            SEEN.append(("GET", p, ""))
            return self._file(blob(p[3:]), p[3:])
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(b))); self.end_headers()
        try: self.wfile.write(b)
        except Exception: pass

    def _file(self, b, name):
        self.send_response(200); self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", 'attachment; filename="%s"' % name)
        self.send_header("Content-Length", str(len(b))); self.end_headers()
        try: self.wfile.write(b)
        except Exception: pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode()
        SEEN.append(("POST", self.path, body))
        import urllib.parse as up
        if up.parse_qs(body).get("tok") != ["k 1&2"]:
            self.send_response(400); self.send_header("Content-Length", "0"); self.end_headers(); return
        self._file(blob(self.path.split("/")[-1]), self.path.split("/")[-1])


def main():
    shutil.rmtree(E.DATA, ignore_errors=True)
    os.makedirs(os.path.join(E.DATA, "out"), exist_ok=True)
    fport = E.free_port(); cport = E.free_port()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", fport), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % fport
    prof = os.path.join(E.DATA, "profile")
    os.makedirs(os.path.join(prof, "NativeMessagingHosts"), exist_ok=True)
    os.chmod(os.path.join(E.HERE, "native_host.py"), 0o755)
    core_cmd = "%s %s --data-dir %s --port %d --runtime %s --ui-token %s" % (
        sys.executable, os.path.join(E.HERE, "tests", "ui_smoke_core.py"), E.DATA, cport, os.path.join(E.DATA, "runtime.json"), E.TOKEN)
    # 拉起命令包一层脚本：模式文件 ok=真拉内核 / hang=卡住不开端口（测拉起超时）/ fail=立即退出
    mode_f = os.path.join(E.DATA, "launch_mode")
    open(mode_f, "w").write("ok")
    sh = os.path.join(E.DATA, "launch.sh")
    open(sh, "w").write('#!/bin/sh\nm=$(cat %s)\n[ "$m" = hang ] && exec sleep 60\n[ "$m" = fail ] && exit 1\nexec %s\n' % (mode_f, core_cmd))
    os.chmod(sh, 0o755)
    launch_cmd = "/bin/sh " + sh
    bdir = os.path.join(E.DATA, "browser_dl"); os.makedirs(bdir, exist_ok=True)
    env = dict(os.environ, SNIFFDL_LAUNCH_CMD=launch_cmd, SNIFFDL_DRYRUN_OS="1")
    env.pop("HTTP_PROXY", None); env.pop("HTTPS_PROXY", None)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(prof, headless=False, bypass_csp=True, env=env,
                accept_downloads=True, downloads_path=bdir,
                args=["--no-sandbox", "--disable-extensions-except=" + E.EXT, "--load-extension=" + E.EXT, "--no-first-run"])
            sw = E.wait(lambda: ctx.service_workers and ctx.service_workers[0], 15)
            ext_id = sw.url.split("/")[2]
            NH.install([ext_id], [os.path.join(prof, "NativeMessagingHosts")])
            sw.evaluate("(port) => chrome.storage.local.set({ port, token: '' })", cport)
            E.check("起点：内核端口未开", not NH.port_open(cport))
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            pg.goto(base + "/a.html"); time.sleep(2.5)
            tid = sw.evaluate("chrome.tabs.query({active:true,currentWindow:true}).then(t=>t[0].id)")
            pop = ctx.new_page(); pop.goto("chrome-extension://%s/popup.html" % ext_id); time.sleep(0.5)
            call = lambda msg: pop.evaluate("(m)=>new Promise(r=>chrome.runtime.sendMessage(m,r))", msg)
            items = E.wait(lambda: (lambda x: x if x and x["items"] else None)(call({"type": "sniff_list", "tabId": tid})), 8)
            E.check("内核没开也能嗅探到 mp4", bool(items), items)
            url = items["items"][0]["url"]
            # 1) 内核没开 → 推送触发自动拉起
            t0 = time.time()
            r = call({"type": "sniff_push", "tabId": tid, "url": url})
            E.check("内核没开时点推送：自动拉起后推送成功（用时 %.1fs）" % (time.time() - t0), r and r.get("ok"), r)
            E.check("内核端口已被 native host 拉起", NH.port_open(cport))
            pend = E.wait(lambda: [x for x in E.rpc(cport, "sniffdl.snapshot")["pending"] if "clip.mp4" in (x.get("url") or "")], 8)
            E.check("拉起后的内核待确认区收到该条且带页面 Referer", bool(pend) and "/a.html" in pend[0].get("referer", ""), pend)
            # 2) 关掉内核 + autoLaunch=false → 不拉起、报离线
            try: E.rpc(cport, "sniffdl.core.shutdown")
            except Exception: pass
            E.check("手动关掉内核", E.wait(lambda: not NH.port_open(cport), 15))
            sw.evaluate("() => chrome.storage.local.set({ autoLaunch: false })")
            r = call({"type": "sniff_push", "tabId": tid, "url": url})
            E.check("autoLaunch=关：返回离线、不推送", r and not r.get("ok") and r.get("offline"), r)
            time.sleep(1.5)
            E.check("autoLaunch=关：内核没被拉起", not NH.port_open(cport))
            # 3) 后台探活不触发拉起：popup 打开状态检查（ping）后端口仍关；再开 autoLaunch 也一样
            sw.evaluate("() => chrome.storage.local.set({ autoLaunch: true })")
            call({"type": "ping"}); time.sleep(1.5)
            E.check("探活/读规则这类后台调用不拉起内核", not NH.port_open(cport))

            # ===== 计划11：下载接管路径（A3 缺口）=====
            js_dl = "chrome.downloads.search({}).then(a => a.map(d => ({u: (d.finalUrl||'') + ' ' + (d.url||''), s: d.state, f: d.filename, b: d.bytesReceived})))"
            bdone = lambda tok: any(tok in x["u"] and x["s"] == "complete" for x in sw.evaluate(js_dl))
            def ktask(tok):
                try:
                    snap = E.rpc(cport, "sniffdl.snapshot")
                except Exception:
                    return None
                for x in (snap.get("pending") or []) + (snap.get("tasks") or []):
                    if tok in (x.get("url") or x.get("uri") or "") or tok in (x.get("name") or ""):
                        return x
                try:
                    for x in E.rpc(cport, "sniffdl.tasks"):
                        if tok in (x.get("uri") or "") or tok in (x.get("name") or ""):
                            return x
                except Exception:
                    pass
                return None
            def reset_launch():
                sw.evaluate("() => { launchFailAt = 0; self.__sdlLaunchLog = []; self.__sdlLaunchTimeoutMs = 0; rulesCache.t = 0; bypassUrls.clear(); return chrome.storage.session.clear(); }")
            # 4) 内核离线 + 点下载链接 → 接管路径自动拉起内核，下载进内核、浏览器不自己存
            reset_launch(); open(mode_f, "w").write("ok")
            E.check("场景4起点：内核离线", not NH.port_open(cport))
            pg.goto(base + "/dl/t4"); time.sleep(0.8)
            t0 = time.time(); pg.click("#go")
            up = E.wait(lambda: NH.port_open(cport), 20)
            E.check("接管路径：内核离线时点下载自动拉起内核（%.1fs）" % (time.time() - t0), bool(up))
            got = E.wait(lambda: ktask("t4.zip"), 20)
            E.check("拉起后该下载交给了内核（待确认区或任务列表有 t4.zip）", bool(got), sw.evaluate("self.__sdlLastDecision.slice(-2)"))
            time.sleep(1.5)
            E.check("拉起成功时浏览器没有自己保存 t4.zip", not bdone("t4.zip"), sw.evaluate(js_dl))
            E.check("拉起日志记 ok", any(x.get("ok") for x in sw.evaluate("self.__sdlLaunchLog")), sw.evaluate("self.__sdlLaunchLog"))
            # 4b) POST 表单 + 内核离线 → 拉起后内核按 POST 重发（体一致）
            E.rpc(cport, "sniffdl.settings.set", {"outdir": os.path.join(E.DATA, "out"), "rpc_confirm_dialog": False,
                                                 "takeover_enable": True, "notify": False, "clip_watch": False})
            try: E.rpc(cport, "sniffdl.core.shutdown")
            except Exception: pass
            E.wait(lambda: not NH.port_open(cport), 15)
            reset_launch(); del SEEN[:]
            pg.goto(base + "/form/p4"); time.sleep(0.8); pg.click("#go")
            E.wait(lambda: NH.port_open(cport), 20)
            pt = E.wait(lambda: ktask("p4.zip"), 25)
            posts = [x for x in SEEN if x[0] == "POST" and "p4.zip" in x[1]]
            E.check("POST 表单 + 内核离线：拉起后内核拿到 POST 任务", bool(pt), (pt, SEEN))
            E.wait(lambda: len([x for x in SEEN if x[0] == "POST" and "p4.zip" in x[1]]) >= 2, 20)
            posts = [x for x in SEEN if x[0] == "POST" and "p4.zip" in x[1]]
            E.check("内核重发的 POST 体与表单一致（≥2 次 POST 且都通过校验）", len(posts) >= 2 and all("tok=k+1%262" in x[2] for x in posts), posts)
            # 5) 拉起超时（扩展侧 2 秒上限）→ 交回浏览器自己下
            try: E.rpc(cport, "sniffdl.core.shutdown")
            except Exception: pass
            E.wait(lambda: not NH.port_open(cport), 15)
            reset_launch(); open(mode_f, "w").write("hang")
            sw.evaluate("() => { self.__sdlLaunchTimeoutMs = 2000; }")
            pg.goto(base + "/dl/t5"); time.sleep(0.8)
            t0 = time.time(); pg.click("#go")
            ok5 = E.wait(lambda: bdone("t5.zip"), 20)
            lg = sw.evaluate("self.__sdlLaunchLog")
            E.check("拉起超时：扩展 2 秒放手后交回浏览器下完（%.1fs）" % (time.time() - t0), bool(ok5) and time.time() - t0 < 12, (lg, sw.evaluate(js_dl)))
            E.check("拉起超时：日志记「拉起超时」", any("拉起超时" in (x.get("error") or "") for x in lg), lg)
            E.check("拉起超时：判定记「自动拉起失败」", any("自动拉起失败" in (d.get("why") or "") for d in sw.evaluate("self.__sdlLastDecision")), sw.evaluate("self.__sdlLastDecision.slice(-2)"))
            # 5b) 60 秒冷却：紧接着再点一次不再拉起，直接交回浏览器
            pg.goto(base + "/dl/t5b"); time.sleep(0.8); pg.click("#go")
            ok5b = E.wait(lambda: bdone("t5b.zip"), 10)
            E.check("拉起失败后 60 秒内不重复拉起（冷却）、直接交回浏览器", bool(ok5b) and any(x.get("skip") == "cooldown" for x in sw.evaluate("self.__sdlLaunchLog")), sw.evaluate("self.__sdlLaunchLog"))
            # 5c) native host 自己的超时（内核 10 秒没开端口）→ 回 ok:false「内核启动超时」，扩展交回浏览器
            reset_launch()
            pg.goto(base + "/dl/t5c"); time.sleep(0.8)
            t0 = time.time(); pg.click("#go")
            ok5c = E.wait(lambda: bdone("t5c.zip"), 30)
            lg = sw.evaluate("self.__sdlLaunchLog")
            E.check("native host 10 秒拉不起 → 报「内核启动超时」并交回浏览器（%.1fs）" % (time.time() - t0), bool(ok5c) and any("内核启动超时" in (x.get("error") or "") for x in lg), lg)
            subprocess.run(["pkill", "-f", "sleep 60"])
            # 6) 内核中途退出：规则已判定为在线（缓存），交接前内核被杀 → 拉起也失败 → POST 下载按 POST 交回浏览器
            reset_launch(); open(mode_f, "w").write("ok")
            sw.evaluate("() => launchSniffDL(%d)" % cport)
            E.check("场景6：内核在线", E.wait(lambda: NH.port_open(cport), 20))
            E.check("场景6：扩展识别 v3", sw.evaluate("getRules(true).then(r => r.mode)") == "v3")
            pg.goto(base + "/form/p6"); time.sleep(0.8)
            open(mode_f, "w").write("fail")
            subprocess.run(["pkill", "-9", "-f", "ui_smoke_core.py --data-dir " + E.DATA])
            E.wait(lambda: not NH.port_open(cport), 10)
            sw.evaluate("() => { launchFailAt = 0; rulesCache.t = Date.now() + 60000; self.__sdlLaunchTimeoutMs = 3000; bypassUrls.clear(); return chrome.storage.session.clear(); }")   # 规则仍当在线：模拟判定后内核退出
            del SEEN[:]
            t0 = time.time(); pg.click("#go")
            ok6 = E.wait(lambda: bdone("p6.zip"), 30)
            items6 = [x for x in sw.evaluate(js_dl) if "p6.zip" in x["u"] and x["s"] == "complete"]
            E.check("内核中途退出：交回浏览器重下 POST 下载并下完（%.1fs）" % (time.time() - t0), bool(ok6), (sw.evaluate("self.__sdlLastDecision.slice(-2)"), sw.evaluate(js_dl)))
            fp6 = items6[0]["f"] if items6 else ""
            E.check("交回浏览器的那次仍是 POST 且体一致（文件内容=服务器原文，不是 400 空文件）",
                    bool(fp6) and os.path.isfile(fp6) and open(fp6, "rb").read() == blob("p6.zip")
                    and any(x[0] == "POST" and "p6.zip" in x[1] for x in SEEN) and not any(x[0] == "GET" and "p6" in x[1] for x in SEEN), (fp6, SEEN))
            E.check("判定记「内核中途离线，已交回浏览器重下」", any("中途离线" in (d.get("why") or "") for d in sw.evaluate("self.__sdlLastDecision")), [(d.get("url"), d.get("why")) for d in sw.evaluate("self.__sdlLastDecision")])
            open(mode_f, "w").write("ok")
            ctx.close()
    finally:
        try: E.rpc(cport, "sniffdl.core.shutdown")
        except Exception: pass
        subprocess.run(["pkill", "-f", "ui_smoke_core.py --data-dir " + E.DATA])
    bad = [r for r in E.RESULTS if not r[1]]
    print("%d/%d 通过" % (len(E.RESULTS) - len(bad), len(E.RESULTS)))
    sys.exit(1 if bad else 0)


main()
