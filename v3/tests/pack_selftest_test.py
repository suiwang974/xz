# -*- coding: utf-8 -*-
"""计划4 打包收尾：pack_selftest 清单/检查函数 + sniffdl_core --selftest + exe 入口分流 + tools/exe_ci_check 判定。
沙箱跑（不打 exe）；冻结形态用 sys.frozen/_MEIPASS 模拟。用法：python3 tests/pack_selftest_test.py → 打印 x/y，全过退出 0。"""
import ast
import glob
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import pack_selftest as PS  # noqa: E402
import exe_ci_check as XC  # noqa: E402

OK = BAD = 0
# 端到端项要一个能跑的 aria2c：沙箱约定在 speed/tools（同 core_unit 的 PATH 约定），PATH 里没有就补上
_SANDBOX_ARIA2 = "/workspace/work/sdl/speed/tools"
if not shutil.which("aria2c") and os.path.isfile(os.path.join(_SANDBOX_ARIA2, "aria2c")):
    os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + _SANDBOX_ARIA2


def chk(name, cond, detail=""):
    global OK, BAD
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  ← %s" % str(detail)[:300]), flush=True)
    OK += bool(cond)
    BAD += (not cond)


SPEC = open(os.path.join(ROOT, "SniffDL.spec"), encoding="utf-8").read()


def spec_hiddenimports():
    """把 spec 里所有 hiddenimports += [...] 的字面量收集起来。"""
    out = set()
    for m in re.finditer(r"hiddenimports\s*\+=\s*(\[[^\]]*\])", SPEC):
        try:
            out.update(ast.literal_eval(m.group(1)))
        except Exception:
            pass
    return out


# 1 清单 ⊆ spec hiddenimports（第三方包由 collect_all 带，不要求字面量）
hid = spec_hiddenimports()
own = [m for m in PS.REQUIRED_MODULES if m not in PS.THIRD_PARTY]
miss = [m for m in own if m not in hid]
chk("pack_selftest 清单里自有模块全部在 spec hiddenimports", not miss, miss)
chk("Windows 托盘后端 pystray._win32 在 spec", all(m in hid for m in PS.WIN_ONLY_MODULES), PS.WIN_ONLY_MODULES)

# 2 清单覆盖磁盘上 core/*.py、sdl_speed/*.py（新模块忘进清单就红）
disk = {"core." + os.path.basename(f)[:-3] for f in glob.glob(os.path.join(ROOT, "core", "*.py"))
        if not f.endswith("__init__.py")}
disk |= {"sdl_speed." + os.path.basename(f)[:-3] for f in glob.glob(os.path.join(ROOT, "sdl_speed", "*.py"))
         if not f.endswith("__init__.py")}
chk("清单覆盖 core/ 与 sdl_speed/ 全部模块", disk <= set(PS.REQUIRED_MODULES), sorted(disk - set(PS.REQUIRED_MODULES)))
must = ["core.hls", "core.sidecar", "sdl_speed", "netdisk_rules", "rpc_server", "sniffdl_core", "video_downloader"]
chk("关键模块（hls/sidecar/sdl_speed/netdisk_rules/rpc_server/入口）在清单", all(m in PS.REQUIRED_MODULES for m in must))

# 3 spec 数据：扩展、内核界面、托盘资源、aria2c、ffmpeg
chk("spec 打包 ui/ 与 extension/ 与 assets/", all("'%s'" % d in SPEC for d in ("ui", "extension", "assets")))
chk("spec 带 aria2c.exe 且缺失时告警", "aria2c.exe" in SPEC and "vendor/aria2c.exe 不存在" in SPEC)
chk("spec collect_all('imageio_ffmpeg')", "collect_all('imageio_ffmpeg')" in SPEC)
chk("REQUIRED_DATA 在源码树里都存在", all(PS.find_resource(r) for r, _ in PS.REQUIRED_DATA),
    [r for r, _ in PS.REQUIRED_DATA if not PS.find_resource(r)])

# 3b spec excludes 不能误伤：清单里的包不在 excludes；程序代码里没有 import 被排除的包
m = re.search(r"excludes=(\[[^\]]*\])", SPEC)
exc = ast.literal_eval(m.group(1)) if m else []
chk("excludes 不含清单里的任何包", not [x for x in exc if any(r == x or r.startswith(x + ".") for r in PS.REQUIRED_MODULES)], exc)
src = [os.path.join(ROOT, f) for f in ("video_downloader.py", "sniffdl_core.py", "rpc_server.py", "netdisk_rules.py",
                                       "pet_bridge.py", "native_host.py", "component_updates.py", "pack_selftest.py")]
src += glob.glob(os.path.join(ROOT, "core", "*.py")) + glob.glob(os.path.join(ROOT, "sdl_speed", "*.py"))
hits = []
for f in src:
    t = open(f, encoding="utf-8").read()
    for x in exc:
        if re.search(r"^\s*(import|from)\s+%s\b" % re.escape(x), t, re.M):
            hits.append("%s:%s" % (os.path.basename(f), x))
chk("程序代码不 import 被 excludes 的包（%s）" % ",".join(exc), exc and not hits, hits)

# 4 check_modules：真模块过，假模块报名字
it = PS.check_modules(["json", "core.hls"], win=False)
chk("check_modules 真模块 → OK", it[0]["ok"] and len(it) == 1, it)
it = PS.check_modules(["json", "sdl_no_such_mod_xyz"], win=False)
chk("check_modules 缺模块 → FAIL 且点名", (not it[0]["ok"]) and "sdl_no_such_mod_xyz" in it[0]["detail"], it)

# 5 中文路径
tmp = tempfile.mkdtemp(prefix="p4t_")
try:
    base = os.path.join(tmp, "数据 目录")
    os.makedirs(base)
    i = PS.check_cn_dir(base)
    chk("中文路径可写 → OK 且不留垃圾", i["ok"] and os.listdir(base) == [], (i, os.listdir(base)))
    blocker = os.path.join(tmp, "是文件")
    open(blocker, "w").close()
    i = PS.check_cn_dir(blocker)                 # 父路径是文件 → 建目录必失败
    chk("中文路径不可写 → FAIL", not i["ok"], i)

    # 6 资源与 aria2c：冻结形态模拟（_MEIPASS 优先）
    i = PS.check_resources([("no/such/资源.png", "假资源")])
    chk("缺资源 → FAIL", not i[0]["ok"], i)
    chk("aria2c 找不到 → FAIL", not PS.check_aria2c(None)["ok"])
    mp = os.path.join(tmp, "_internal")
    os.makedirs(mp)
    old = (getattr(sys, "frozen", None), getattr(sys, "_MEIPASS", None))
    sys.frozen, sys._MEIPASS = True, mp
    try:
        chk("冻结形态 resource_dirs 首位是 _MEIPASS", PS.resource_dirs()[0] == mp, PS.resource_dirs())
        fake = os.path.join(tmp, "外部aria2c")
        open(fake, "w").close()
        chk("冻结形态 aria2c 不在包里 → FAIL（不许拿外部的蒙混）", not PS.check_aria2c(fake)["ok"])
        an = "aria2c.exe" if sys.platform == "win32" else "aria2c"
        bp = os.path.join(mp, an)
        open(bp, "w").close()                      # 文件在、跑不起来
        chk("冻结形态 aria2c 在包里但跑不起来 → FAIL", not PS.check_aria2c(bp)["ok"], PS.check_aria2c(bp))
        real = shutil.which("aria2c")
        if real and sys.platform != "win32":
            shutil.copy(real, bp)
        elif sys.platform != "win32":
            with open(bp, "w") as f:
                f.write("#!/bin/sh\necho 'aria2 version 1.37.0'\n")
        os.chmod(bp, 0o755)
        i = PS.check_aria2c(bp)
        chk("冻结形态 aria2c 在 _MEIPASS 且 --version 能跑 → OK", i["ok"] and "aria2 version" in i["detail"], i)
    finally:
        if old[0] is None:
            del sys.frozen
        else:
            sys.frozen = old[0]
        if old[1] is None:
            del sys._MEIPASS
        else:
            sys._MEIPASS = old[1]
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# 7 RPC 停止判定：端口还在听 → FAIL
s = socket.socket()
s.bind(("127.0.0.1", 0))
s.listen(64)
lp = s.getsockname()[1]


def _acc():
    while True:
        try:
            c, _ = s.accept()
            c.close()
        except OSError:
            return


import threading  # noqa: E402
threading.Thread(target=_acc, daemon=True).start()
chk("RPC 停止：端口仍监听 → FAIL", not PS.check_rpc_down(lp, "/nonexistent/rt.json", wait=0.3)["ok"])
s.close()
chk("RPC 停止：端口关 + runtime 无 → OK", PS.check_rpc_down(lp, "/nonexistent/rt.json", wait=0.3)["ok"])

# 8 建议项/致命项 + 汇总格式 + CI 解析往返
items = PS.merge_api_items([{"name": "ffmpeg", "ok": False}, {"name": "aria2 兼容端口 6800", "ok": False},
                            {"name": "aria2c", "ok": True}, {"name": "yt-dlp", "ok": True}])
sm = PS.summarize(items)
chk("ffmpeg/6800 只警告不判失败", sm["ok"] and sm["warn"] == 2 and sm["total"] == 2, sm)
chk("--strict 下 ffmpeg 变致命", not PS.summarize(PS.merge_api_items([{"name": "ffmpeg", "ok": False}], strict=True))["ok"])
lines = PS.format_lines(items, sm, {"ready_s": 1.2})
txt = "\n".join(lines)
p = XC.parse_selftest(txt)
chk("SELFTEST x/y 行可被 CI 解析", p["verdict"] == "PASS" and (p["x"], p["y"]) == (2, 2) and p["json"]["ready_s"] == 1.2, p)
chk("CI 判定：条目太少 → 不过", not XC.judge_selftest(0, p)[0], XC.judge_selftest(0, p))

# 9 emit：stdout=None（窗口版 exe）也不炸，文件照写
tf = os.path.join(tempfile.gettempdir(), "p4_emit_测试.txt")
so = sys.stdout
sys.stdout = None
try:
    PS.emit(["SELFTEST PASS 1/1"], tf)
finally:
    sys.stdout = so
chk("stdout=None 时 emit 写文件", open(tf, encoding="utf-8").read().strip() == "SELFTEST PASS 1/1")
os.remove(tf)

# 10 exe 入口分流在单实例锁/Tk 之前
vd = open(os.path.join(ROOT, "video_downloader.py"), encoding="utf-8").read()
mi = vd.index("\ndef main():")
body = vd[mi:mi + 3000]
chk("video_downloader.main 先分流 --core/--selftest 再上单实例锁",
    '("--core", "--selftest")' in body and body.index('"--selftest")') < body.index("ensure_single_instance()"))

# 11 端到端：经 exe 入口（video_downloader.py --selftest）真跑，PASS x/y 全过，且关键条目齐
env = dict(os.environ)
of = os.path.join(tempfile.gettempdir(), "p4_selftest_vd.txt")
r = subprocess.run([sys.executable, os.path.join(ROOT, "video_downloader.py"), "--selftest", "--selftest-out", of],
                   capture_output=True, timeout=120, cwd=ROOT, env=env)
out = open(of, encoding="utf-8").read() if os.path.isfile(of) else ""
ok, why = XC.judge_selftest(r.returncode, XC.parse_selftest(out))
chk("video_downloader.py --selftest 退出 0 且 CI 判定通过（%s）" % why, ok, out[-800:] + r.stderr.decode("utf-8", "replace")[-400:])

# 12 失败要真红：PATH 里拿掉 aria2c → 退出码 1 + SELFTEST FAIL
dirs = [d for d in env.get("PATH", "").split(os.pathsep) if d and not os.path.exists(os.path.join(d, "aria2c"))]
env2 = dict(env, PATH=os.pathsep.join(dirs))
env2.pop("SNIFFDL_ARIA2C", None)
r = subprocess.run([sys.executable, os.path.join(ROOT, "sniffdl_core.py"), "--selftest", "--selftest-out", of],
                   capture_output=True, timeout=120, cwd=ROOT, env=env2)
out = open(of, encoding="utf-8").read() if os.path.isfile(of) else ""
if "aria2c 可找到  /" in out:
    chk("缺 aria2c 判红（本机常见位置仍扫到 aria2c，跳过）", True)
else:
    chk("缺 aria2c → 退出码 1 且 SELFTEST FAIL", r.returncode == 1 and "SELFTEST FAIL" in out, (r.returncode, out[-500:]))
try:
    os.remove(of)
except OSError:
    pass

# 13 CI 验收脚本源码代跑：selftest + --core 冷启动 READY + 真下载 sha256 + 正常退出 + summary 有体积/耗时
co = tempfile.mkdtemp(prefix="p4_ci_")
sumf = os.path.join(co, "step_summary.md")
r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "exe_ci_check.py"), "--exe",
                    os.path.join(ROOT, "video_downloader.py"), "--dist", os.path.join(ROOT, "core"),
                    "--out", os.path.join(co, "out"), "--summary", sumf],
                   capture_output=True, timeout=180, cwd=ROOT, env=env)
md = open(sumf, encoding="utf-8").read() if os.path.isfile(sumf) else ""
chk("exe_ci_check 源码代跑全过（退出 0）", r.returncode == 0, r.stdout.decode("utf-8", "replace")[-800:])
chk("step summary 含目录大小 + 冷启动 READY 耗时 + sha256 结果",
    "目录大小" in md and re.search(r"冷启动到 READY.*\| [\d.]+s \|", md) and "真实下载 + sha256 | 通过" in md, md[:600])
shutil.rmtree(co, ignore_errors=True)

# 14 嗅探浏览器随包检查（A3）
import pack_selftest as _ps
_rel = [r for r, _w in _ps.REQUIRED_DATA]
chk("REQUIRED_DATA 含 sniff_browser/main.js", "sniff_browser/main.js" in _rel)
chk("REQUIRED_DATA 含 sniff_browser/preload.js 与 package.json", "sniff_browser/preload.js" in _rel and "sniff_browser/package.json" in _rel)
_its = _ps.check_resources()
_in = [i for i in _its if "嗅探浏览器" in i["name"] and i["name"].endswith("在包内")]
chk("源码目录下嗅探浏览器 3 项资源检查全通过", len(_in) == 3 and all(i["ok"] for i in _in), _its)
chk("spec 把 sniff_browser 列入 datas 目录", "'sniff_browser'" in open(os.path.join(ROOT, "SniffDL.spec"), encoding="utf-8").read())

# 15 计划 3：冻结布局下宿主能找到并启动嗅探浏览器（模拟 PyInstaller onedir：SniffDL/_internal/sniff_browser + pet_electron/）
import json as _json  # noqa: E402
_tmp = tempfile.mkdtemp(prefix="sdl_sbpack_")
_app = os.path.join(_tmp, "SniffDL")
_sb = os.path.join(_app, "_internal", "sniff_browser")
shutil.copytree(os.path.join(ROOT, "sniff_browser"), _sb)
_old = (getattr(sys, "frozen", None), sys.executable, os.environ.pop("SNIFFDL_SNIFF_BROWSER_DIR", None))
sys.frozen, sys.executable = True, os.path.join(_app, "SniffDL.exe")
try:
    chk("冻结形态 app_dir = exe 所在目录", _ps.app_dir() == _app, _ps.app_dir())
    _its = _ps.check_sniff_browser()
    chk("冻结布局：在 _internal/sniff_browser 找到且 8 个文件齐（宿主同序查找）", _its[0]["ok"] and _its[0]["detail"] == _sb, _its[0])
    chk("没有 pet_electron/electron → 只警告（fatal=False），不让 exe --selftest 判失败",
        not _its[1]["ok"] and not _its[1]["fatal"] and _ps.summarize(_its)["ok"], _its[1])
    os.makedirs(os.path.join(_app, "pet_electron"))
    _rt = os.path.join(_app, "pet_electron", "electron.exe" if sys.platform == "win32" else "electron")
    open(_rt, "w").close()
    chk("有 pet_electron/electron → 运行时项 OK", _ps.check_sniff_browser()[1]["ok"], _ps.check_sniff_browser()[1])
    os.remove(os.path.join(_sb, "lib", "classify.js"))
    _i = _ps.check_sniff_browser()[0]
    chk("缺 lib/classify.js → FAIL 且点名缺件", not _i["ok"] and "lib/classify.js" in _i["detail"], _i)
    shutil.copy(os.path.join(ROOT, "sniff_browser", "lib", "classify.js"), os.path.join(_sb, "lib", "classify.js"))
    _pj = os.path.join(_sb, "package.json")
    _orig = open(_pj, encoding="utf-8").read()
    open(_pj, "w", encoding="utf-8").write(_json.dumps({"name": "x", "main": "index.js"}))
    _i = _ps.check_sniff_browser()[0]
    chk("package.json main 不是 main.js → FAIL", not _i["ok"] and "index.js" in _i["detail"], _i)
    open(_pj, "w", encoding="utf-8").write(_orig)
    shutil.move(_sb, _sb + "_x")
    _i = _ps.check_sniff_browser()[0]
    chk("整个 sniff_browser 不在 → FAIL，列出查过的位置（含 _internal）", not _i["ok"] and "_internal" in _i["detail"], _i)
    shutil.move(_sb + "_x", os.path.join(_app, "sniff_browser"))
    _i = _ps.check_sniff_browser()[0]
    chk("便携包形态（程序目录旁 sniff_browser/）也认", _i["ok"] and _i["detail"] == os.path.join(_app, "sniff_browser"), _i)
finally:
    if _old[0] is None:
        del sys.frozen
    else:
        sys.frozen = _old[0]
    sys.executable = _old[1]
    if _old[2] is not None:
        os.environ["SNIFFDL_SNIFF_BROWSER_DIR"] = _old[2]
    shutil.rmtree(_tmp, ignore_errors=True)
_host = open(os.path.join(ROOT, "pet_electron", "app", "main.js"), encoding="utf-8").read()
_m = re.search(r"function findSniffBrowser\(\) \{(.*?)\n\}", _host, re.S)
_body = _m.group(1) if _m else ""
chk("宿主 findSniffBrowser 与 pack_selftest 同序（V3/sniff_browser → V3/_internal/sniff_browser）、用 process.execPath 拉起",
    _body.find("path.join(V3, 'sniff_browser')") < _body.find("path.join(V3, '_internal', 'sniff_browser')") and _body.find("path.join(V3, 'sniff_browser')") >= 0
    and "spawn(process.execPath" in _host, _body[:200])
_sbmain = open(os.path.join(ROOT, "sniff_browser", "main.js"), encoding="utf-8").read()
chk("嗅探浏览器在 _internal 下时程序目录取上一级（runtime.json/图标）", "'_internal' ? path.dirname(V3) : V3" in _sbmain)
_sz = sum(os.path.getsize(os.path.join(dp, f)) for dp, _dn, fs in os.walk(os.path.join(ROOT, "sniff_browser")) for f in fs)
chk("sniff_browser 目录纯脚本、无 node_modules（< 1 MB，打进 _internal 不占地方）",
    _sz < 1024 * 1024 and not os.path.exists(os.path.join(ROOT, "sniff_browser", "node_modules")), _sz)

_bat = open(os.path.join(ROOT, "sniff_browser", "启动嗅探浏览器.bat"), encoding="utf-8").read()
chk("启动嗅探浏览器.bat 在 _internal 下取上一级程序目录（pet_electron、runtime.json 跟着走）",
    '"_internal" set "APP=%HERE%..\\.."' in _bat and '"%APP%\\runtime.json"' in _bat and "%APP%\\pet_electron\\electron.exe" in _bat, _bat[-400:])
_sh = open(os.path.join(ROOT, "sniff_browser", "start_sniff_browser.sh"), encoding="utf-8").read()
chk("start_sniff_browser.sh 同样处理 _internal", '= "_internal" ] && APP=' in _sh and '"$APP/runtime.json"' in _sh, _sh[-300:])

print("%d/%d" % (OK, OK + BAD))
sys.exit(1 if BAD else 0)
