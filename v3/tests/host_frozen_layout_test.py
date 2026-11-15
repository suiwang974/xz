# -*- coding: utf-8 -*-
"""计划 3：打包后的目录布局下，宿主能找到并拉起嗅探浏览器（不跑 PyInstaller，按 onedir 产物摆出同样的目录）。

    source /workspace/work/env/setup.sh && source /workspace/work/env/v3env.sh && DISPLAY=:79 python3 tests/host_frozen_layout_test.py

布局（与 Windows 便携包一致，见 pack_selftest.py 注释）：
    <tmp>/SniffDL/_internal/ui/…                ← spec datas
    <tmp>/SniffDL/_internal/sniff_browser/…     ← spec datas
    <tmp>/SniffDL/pet_electron/app/…            ← 宿主（复制 pet_electron/app）
宿主用真 Electron 33 跑 <tmp>/SniffDL/pet_electron/app（V3 = SniffDL/，程序目录旁没有 ui/、sniff_browser/）。
真产物：SDL_FROZEN_DIST=<PyInstaller dist/SniffDL> → 直接用该目录（往里放 pet_electron/app），内核用产物自己（SniffDL --core）。
检查：界面从 _internal/ui 加载 → 主进程 openSniffBrowser() 找到 _internal/sniff_browser → 嗅探浏览器窗口出现并连上内核；
     另外直接起 _internal/sniff_browser（不带 --runtime）→ 默认 runtime.json 取程序目录（SniffDL/）而不是 _internal/；
     start_sniff_browser.sh 在 _internal 下同样取程序目录；单实例：再开一次带 --url → 新进程退出、已开窗口打开该网址。
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("SDLHOST_T", "/tmp/sdlhost_frozen")
os.environ.setdefault("SDLHOST_CDP", "9533")
import host_electron_test as H  # noqa: E402

DIST = os.environ.get("SDL_FROZEN_DIST")
LAY = os.path.abspath(DIST) if DIST else os.path.join(H.T, "layout", "SniffDL")
INTERNAL = os.path.join(LAY, "_internal")
if DIST:
    exe = os.path.join(LAY, "SniffDL.exe" if os.name == "nt" else "SniffDL")
    os.environ["SDLHOST_CORE_CMD"] = json.dumps([exe, "--core"])


def build_layout():
    if DIST:
        shutil.rmtree(os.path.join(LAY, "pet_electron", "app"), ignore_errors=True)
        shutil.copytree(H.APP, os.path.join(LAY, "pet_electron", "app"))
        return
    shutil.rmtree(os.path.join(H.T, "layout"), ignore_errors=True)
    os.makedirs(INTERNAL)
    for d in ("ui", "sniff_browser"):
        shutil.copytree(os.path.join(H.V3, d), os.path.join(INTERNAL, d))
    shutil.copytree(H.APP, os.path.join(LAY, "pet_electron", "app"))


def hello_server():
    import http.server
    import threading

    class P(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            b = b"<!doctype html><title>hello-page</title><h1>hello</h1>"
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(b)))
            self.end_headers(); self.wfile.write(b)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), P)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d/hello.html" % srv.server_address[1]


def check_launch_script():
    """F9：_internal 里的 start_sniff_browser.sh（与 .bat 同逻辑）把 runtime.json 指到程序目录。"""
    sh = os.path.join(INTERNAL, "sniff_browser", "start_sniff_browser.sh")
    shutil.copy(os.path.join(H.V3, "sniff_browser", "start_sniff_browser.sh"), sh)    # 真产物里可能是旧版：用当前源码
    ud = os.path.join(H.T, "sbud_sh")
    env = dict(os.environ)
    env.pop("ELECTRON_RUN_AS_NODE", None)
    d = subprocess.Popen(["sh", sh, "--no-sandbox", "--user-data", ud], cwd=H.T, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, start_new_session=True)
    sl = os.path.join(ud, "sniff_browser.log")
    got = H.wait(lambda: os.path.isfile(sl) and "start runtime=" in open(sl, encoding="utf-8").read()
                 and open(sl, encoding="utf-8").read(), 20)
    H.ok("F9 _internal 里的 start_sniff_browser.sh：--runtime 指向程序目录/runtime.json", got and
         ("start runtime=" + os.path.join(LAY, "runtime.json") + " ") in got, (got or "")[:300])
    try:
        os.killpg(d.pid, signal.SIGTERM)
    except Exception:
        pass


def check_second_instance():
    """F10–F12：不带 --user-data 时单实例；再点一次（带 --url）→ 新进程立即退出，已开窗口打开该网址。"""
    srv, url = hello_server()
    home = os.path.join(H.T, "home_si")
    os.makedirs(home, exist_ok=True)
    env = dict(os.environ, HOME=home, XDG_CONFIG_HOME=os.path.join(home, ".config"))
    env.pop("ELECTRON_RUN_AS_NODE", None)
    port = H.SB_CDP + 5
    base = [H.ELECTRON, os.path.join(INTERNAL, "sniff_browser"), "--no-sandbox", "--runtime", os.path.join(H.T, "runtime.json")]
    a = subprocess.Popen(base + ["--remote-debugging-port=%d" % port], cwd=H.T, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, start_new_session=True)
    b = None
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = H.wait(lambda: p.chromium.connect_over_cdp("http://127.0.0.1:%d" % port), 30, 0.5)
            ui = br and H.wait(lambda: next((x for c in br.contexts for x in c.pages
                                             if "sniff_browser/ui/index.html" in x.evaluate("location.href")), None), 20)
            if not H.ok("F10 第一个实例（无 --user-data，单实例锁生效）窗口起来", ui):
                return
            H.wait(lambda: ui.evaluate("window.__sdlSniffReady === true"), 20, 0.2)
            b = subprocess.Popen(base + ["--url", url], cwd=H.T, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                                 start_new_session=True)
            try:
                rc = b.wait(15)
            except subprocess.TimeoutExpired:
                rc = None
            H.ok("F11 再开一次（带 --url）→ 新进程自己退出（rc=0），不出第二个窗口", rc == 0, "rc=%s" % rc)
            got = H.wait(lambda: url in (ui.evaluate("window.sb.state()").get("page") or {}).get("url", ""), 15)
            H.ok("F12 已开的窗口转去打开该网址", got, ui.evaluate("window.sb.state()").get("page"))
            try:
                br.close()
            except Exception:
                pass
    finally:
        for pr in (a, b):
            if pr:
                try:
                    os.killpg(pr.pid, signal.SIGKILL)
                except Exception:
                    pass
        srv.shutdown()


def main():
    shutil.rmtree(H.T, ignore_errors=True)
    for d in ("data/out", "home", "pet"):
        os.makedirs(os.path.join(H.T, d), exist_ok=True)
    json.dump({"outdir": os.path.join(H.T, "data", "out"), "clip_watch": False, "pet_live": False},
              open(os.path.join(H.T, "data", "config.json"), "w"))
    build_layout()
    H.APP = os.path.join(LAY, "pet_electron", "app")          # launch() 用 H.APP
    el = H.launch(["--no-pet", "1"])
    try:
        info = H.wait(lambda: (lambda r: r if r and H.rpc(r, "sniffdl.ping").get("result") else None)(H.read_rt()), 60)
        H.ok("F1 冻结布局下宿主起来、内核握手", info)
        if not info:
            return
        log = os.path.join(H.T, "pet", "pet_electron.log")
        lg = open(log, encoding="utf-8").read()
        H.ok("F2 宿主 V3 = 布局根（SniffDL/），内核 --ui-dir 指向 _internal/ui",
             "v3=" + LAY in lg and '"--ui-dir","%s"' % os.path.join(INTERNAL, "ui") in lg, lg[:400])
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = H.wait(lambda: p.chromium.connect_over_cdp("http://127.0.0.1:%d" % H.CDP), 30, 0.5)
            ui = br and H.wait(lambda: next((pg for c in br.contexts for pg in c.pages if "ui/index.html" in pg.url), None), 30)
            H.ok("F3 主窗从 _internal/ui/index.html 加载并就绪", ui and os.path.join(INTERNAL, "ui", "index.html") in ui.url
                 and H.wait(lambda: ui.evaluate("window.__sdlReady === true"), 30, 0.3), ui and ui.url)
            hsrv, hurl = hello_server()
            r = H.main_eval("__sdlOpenSniffBrowser(%s)" % json.dumps(hurl))
            H.ok("F4 openSniffBrowser() 在冻结布局里找到 _internal/sniff_browser", r and r.get("ok")
                 and r.get("dir") == os.path.join(INTERNAL, "sniff_browser"), r)
            sb_br, sb = H.sniff_window(p)
            H.ok("F5 嗅探浏览器窗口出现（从 _internal 起）", sb and os.path.join(INTERNAL, "sniff_browser") in sb.url, sb and sb.url)
            conn = sb and H.wait(lambda: (lambda t: t if "内核已连接" in t else None)(sb.inner_text("#conn")), 15)
            H.ok("F6 连上布局里宿主的内核（:%d）" % info["port"], conn and str(info["port"]) in conn, conn)
            pgurl = sb and H.wait(lambda: (sb.evaluate("window.sb.state()").get("page") or {}).get("url"), 15)
            H.ok("F6b openSniffBrowser(url) → 嗅探浏览器直接打开该网址", pgurl == hurl, pgurl)
            hsrv.shutdown()
            try:
                sb_br and sb_br.close()
                ui.evaluate("window.sniffdlHost.quit()")
            except Exception:
                pass
            try:
                br.close()
            except Exception:
                pass
        H.ok("F7 宿主退出、嗅探浏览器一起关", H.wait(lambda: el.poll() is not None, 20) and H.wait(lambda: not H.sb_pids(), 10),
             H.sb_pids())
        # 直接起 _internal/sniff_browser，不带 --runtime：默认 runtime.json 应在程序目录（SniffDL/），不在 _internal/
        ud = os.path.join(H.T, "sbud_direct")
        env = dict(os.environ)
        for k in ("SNIFFDL_RUNTIME", "ELECTRON_RUN_AS_NODE"):
            env.pop(k, None)
        d = subprocess.Popen([H.ELECTRON, os.path.join(INTERNAL, "sniff_browser"), "--no-sandbox", "--user-data", ud],
                             cwd=LAY, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, start_new_session=True)
        sl = os.path.join(ud, "sniff_browser.log")
        got = H.wait(lambda: os.path.isfile(sl) and "start runtime=" in open(sl, encoding="utf-8").read()
                     and open(sl, encoding="utf-8").read(), 20)
        H.ok("F8 _internal 下的嗅探浏览器默认 runtime.json = 程序目录/runtime.json", got and
             ("start runtime=" + os.path.join(LAY, "runtime.json") + " ") in got, (got or "")[:300])
        try:
            os.killpg(d.pid, signal.SIGTERM)
        except Exception:
            pass
        check_launch_script()
        check_second_instance()
    finally:
        try:
            os.killpg(el.pid, signal.SIGKILL)
        except Exception:
            pass
        for sp in H.sb_pids() + H.pids(os.path.join(H.T, "sbud_direct")):
            try:
                os.kill(sp, signal.SIGKILL)
            except Exception:
                pass
        time.sleep(0.3)


if __name__ == "__main__":
    main()
    bad = [r for r in H.RES if not r[1]]
    print("\n%d/%d 通过" % (len(H.RES) - len(bad), len(H.RES)))
    sys.exit(1 if bad else 0)
