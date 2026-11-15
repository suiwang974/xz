# -*- coding: utf-8 -*-
"""计划2（2026-11-14）sdl_speed 单元测试：服务器并发上限学习、首包并行、窃取门槛、小文件直读、同步 run、预取。

不依赖 Tk 内核；小用例起本地 HTTP 服务器（回环），其余直接驱动 DownloadTask 内部方法。
用法（v3 目录）：python3 tests/sdl_speed_p2_test.py
"""
import hashlib
import os
import random
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost,::1"

from sdl_speed import engine as SE, backends as SB, profiles as PR   # noqa: E402

KB, MB = 1024, 1024 * 1024
PASS, FAIL = [0], []


def check(cond, what):
    if cond:
        PASS[0] += 1
        print("  ✓", what)
    else:
        FAIL.append(what)
        print("  ✗", what)


class _W:
    """假 worker：只带 _on_throttle/_acquire 用到的字段。"""

    def __init__(self, seg=None, streaming=False, throttled=False):
        self.seg = seg
        self.streaming = streaming
        self.throttled = throttled
        self.resp = object() if streaming else None
        self.demoted = False
        self.speed = 0.0
        self.open_ended = False


def _task(**kw):
    t = SE.DownloadTask("http://127.0.0.1:9/x", {}, os.path.join(tempfile.mkdtemp(), "x.bin"), **kw)
    t.min_split = t.profile.min_split
    t.total = 64 * MB
    return t


# ------------------------------------------------------------------ 并发上限
def test_ceiling():
    print("[ceiling] 503 后学到的上限 = 同时被接受的峰值，目标直接设满，不打七折")
    t = _task(profile={"start_conn": 16, "max_conn": 64})
    now = time.monotonic()
    t._workers = [_W(SE._Segment(i * MB, (i + 1) * MB), streaming=True) for i in range(4)] + \
                 [_W(SE._Segment(8 * MB + i * MB, 9 * MB + i * MB)) for i in range(12)]
    t._ok_active = 4
    t._ok_hist.append((now, 4))
    t.target = 16
    t._on_throttle(503)
    check(t._ceiling == 4 and t.stats["ceiling"] == 4, "峰值 4 条在传 → 学到上限 4（实际 %s）" % t._ceiling)
    check(t.target == 4, "目标直接 = 上限 4（旧逻辑 round(16×0.7)=11 再夹到在传数）")
    check(t._frozen_until <= now + 0.01, "不冻结 10 秒（上限附近保持满并发）")
    # 刚建立的第 3 条在第一个 503 回来时还没算进去：峰值窗口记住它
    t2 = _task(profile={"start_conn": 16, "max_conn": 64})
    now = time.monotonic()
    t2._ok_hist.extend([(now - 0.5, 3), (now - 0.2, 4)])
    t2._ok_active = 2           # 此刻两条正好在两个分片之间
    t2._workers = [_W(streaming=True), _W(streaming=True), _W(), _W()]
    t2._on_throttle(503)
    check(t2._ceiling == 4, "在传数瞬时只有 2，但 3 秒内峰值 4 → 上限 4（不再「学到 19 降到 14」）")
    # 503 之后又有请求被接受、在传数超过上限：说明服务器肯给更多 → 上限跟着涨
    w = _W()
    t2._ok_active = 4
    t2._note_accept(w)
    check(t2._ceiling == 5 and t2.target >= 5, "撞墙后在传数到 5 → 上限自动升到 5")
    check(w.streaming and not w.throttled, "被接受的连接清掉 throttled 标记")


def test_probe_and_acquire():
    print("[probe/acquire] 定期试探 +1；吃 503 等重试的连接不挤掉在传的好连接")
    t = _task(profile={"start_conn": 16, "max_conn": 64})
    t._pending = [(40 * MB, 64 * MB)]
    t._ceiling = t._cap = t.target = 4
    t._workers = [_W(SE._Segment(i * MB, (i + 1) * MB), streaming=True) for i in range(4)]
    t._last_wall = time.monotonic() - SE.PROBE_EVERY - 0.1
    t._probe_ceiling(time.monotonic())
    check(t._cap == 5 and t.target == 5 and t.stats["probe_up"] == 1, "学到上限 %ss 后试探 +1 路（cap=%s）" % (
        SE.PROBE_EVERY, t._cap))
    t._probe_ceiling(time.monotonic())
    check(t.stats["probe_up"] == 1, "试探间隔内不重复加")
    # _acquire：target 4，4 条在传 + 2 条 throttled；在传的那条干完一片还能继续领活
    t.target = 4
    live = t._workers[0]
    live.seg = None
    t._workers += [_W(throttled=True), _W(throttled=True)]
    seg = t._acquire(live)
    check(seg is not None, "在传连接干完一片继续领活（不被等重试的 503 连接挤下去）")
    rej = t._workers[-1]
    check(t._acquire(rej) is None, "等重试的 503 连接在上限已满时领不到活（退役）")


def test_steal_ttfb():
    print("[steal] 高延迟下不做得不偿失的窃取")
    t = _task(profile={"start_conn": 2, "max_conn": 8, "min_split": 256 * KB})
    v = _W(SE._Segment(0, 2 * MB))
    v.speed = 4 * MB              # 剩 2MB / 4MB/s = 0.5s
    t._workers = [v]
    t._ttfb = None
    check(t._pick_victim() is not None, "首包延迟未知：照常可切")
    t._ttfb = 0.4                 # 新请求要等 0.4s 首包，切了反而慢
    check(t._pick_victim() is None, "首包 400ms、受害段只剩 0.5s：不切")
    t._ttfb = 0.05
    check(t._pick_victim() is not None, "首包 50ms：照常切")


# ------------------------------------------------------------------ 本地服务器用例
class _Srv:
    def __init__(self, size, delay=0.0):
        self.data = random.Random(size).randbytes(size)
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.n = 0
        self.lk = threading.Lock()
        srv = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                with srv.lk:
                    srv.n += 1
                d = srv.data
                a, b = 0, len(d) - 1
                rg = self.headers.get("Range")
                if rg:
                    x, _, y = rg[6:].partition("-")
                    a = int(x or 0)
                    b = min(b, int(y)) if y else b
                    self.send_response(206)
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, len(d)))
                else:
                    self.send_response(200)
                self.send_header("Content-Length", str(b - a + 1))
                self.end_headers()
                try:
                    pos = a
                    while pos <= b:
                        self.wfile.write(d[pos:min(b + 1, pos + 64 * KB)])
                        pos += 64 * KB
                        if srv_delay[0]:
                            time.sleep(srv_delay[0])
                except OSError:
                    pass

        srv_delay = [delay]
        self.delay = srv_delay
        class Q(ThreadingHTTPServer):
            def handle_error(self, *a):
                pass             # 取消/踢连接时的 reset 是预期的
        self.h = Q(("127.0.0.1", 0), H)
        self.h.daemon_threads = True
        self.url = "http://127.0.0.1:%d/f" % self.h.server_address[1]
        threading.Thread(target=self.h.serve_forever, daemon=True).start()

    def stop(self):
        self.h.shutdown()
        self.h.server_close()


def _sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def test_inline_and_sync(d):
    print("[inline/sync] 小文件直读、不 fsync；run() 同步跑在调用线程，cancel 保留进度")
    s = _Srv(300 * KB)
    syncs = [0]
    orig = SB.Storage.sync

    def cnt(self):
        syncs[0] += 1
        return orig(self)
    SB.Storage.sync = cnt
    try:
        names = []
        t = SE.DownloadTask(s.url, {}, os.path.join(d, "small.bin"), trust_env=False,
                            on_progress=lambda p: names.append(threading.current_thread().name))
        t.run()
        check(t.state == "done" and _sha(os.path.join(d, "small.bin")) == s.sha, "300K 小文件 run() 完成且 sha 一致")
        check(t.stats.get("inline") == 1 and t.stats["requests"] == 1 and s.n == 1, "直读快路径：只发 1 个请求、不起 worker")
        check(syncs[0] == 0, "小于 %d MB 不 fsync（实际 fsync %d 次）" % (SE.FSYNC_MIN // MB, syncs[0]))
        check(set(names) == {threading.current_thread().name}, "同步模式：进度回调都在调用线程（没另起控制线程）")
    finally:
        SB.Storage.sync = orig
        s.stop()
    s = _Srv(24 * MB, delay=0.05)          # 每连接约 1.3 MB/s
    try:
        t0 = time.monotonic()
        seen = {"b": 0, "t": None}

        def cancel():
            if seen["b"] >= 3 * MB and seen["t"] is None:
                seen["t"] = time.monotonic()
            return seen["t"] is not None

        def prog(p):
            seen["b"] = p["bytes"]
        t = SE.DownloadTask(s.url, {}, os.path.join(d, "big.bin"), prog, trust_env=False)
        t.run(cancel=cancel)
        el = time.monotonic() - (seen["t"] or t0)
        check(t.state == "cancelled", "run(cancel=…)：外部取消 → cancelled（实际 %s）" % t.state)
        check(el < 1.0, "取消在 %.2fs 内生效（引擎自己每 ≤50ms 轮询）" % el)
        check(os.path.exists(os.path.join(d, "big.bin.sdlpart")), "取消后侧车保留（可续传）")
        s.delay[0] = 0
        t2 = SE.DownloadTask(s.url, {}, os.path.join(d, "big.bin"), trust_env=False)
        t2.run()
        check(t2.state == "done" and t2.stats["resumed_from"] > 0 and _sha(os.path.join(d, "big.bin")) == s.sha,
              "再 run() 从断点续完（续自 %d 字节）且 sha 一致" % t2.stats["resumed_from"])
    finally:
        s.stop()


def test_prefetch(d):
    print("[prefetch] 预取的第 0 片被下一个任务接过；参数不同不误用")
    s = _Srv(200 * KB)
    try:
        ok = SE.prefetch(s.url, {"User-Agent": "a"}, trust_env=False)
        check(ok and not SE.prefetch(s.url, {"User-Agent": "a"}, trust_env=False), "同一 URL+头 只预取一次")
        time.sleep(0.2)
        t = SE.DownloadTask(s.url, {"User-Agent": "a"}, os.path.join(d, "pf.bin"), trust_env=False)
        t.run()
        check(t.state == "done" and t.stats.get("prefetched") == 1 and s.n == 1 and t.stats["requests"] == 0,
              "任务接过预取响应：服务器总共只收到 1 个请求")
        check(_sha(os.path.join(d, "pf.bin")) == s.sha, "预取接力下载 sha 一致")
        SE.prefetch(s.url, {"User-Agent": "a"}, trust_env=False)
        time.sleep(0.2)
        t = SE.DownloadTask(s.url, {"User-Agent": "b"}, os.path.join(d, "pf2.bin"), trust_env=False)
        t.run()
        check(t.state == "done" and not t.stats.get("prefetched"), "请求头不同（UA a≠b）：不接别人的预取")
        check(SE.prefetch_stats()["pending"] == 1, "没被接走的预取仍挂着等 TTL 回收")
    finally:
        s.stop()


def main():
    test_ceiling()
    test_probe_and_acquire()
    test_steal_ttfb()
    d = tempfile.mkdtemp(prefix="sdlp2_")
    test_inline_and_sync(d)
    test_prefetch(d)
    print("\nsdl_speed_p2_test: %d 通过, %d 失败" % (PASS[0], len(FAIL)))
    for f in FAIL:
        print("  FAIL:", f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
