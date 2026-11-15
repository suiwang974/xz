# -*- coding: utf-8 -*-
"""aria2 RPC 客户端方法清单对照（计划7）：AriaNg / Motrix / LinkSwift 常用方法必须可用、返回形状正确。
起真内核，经 HTTP /jsonrpc 调用。退出码 0 = 全过。"""
import os, sys, threading, subprocess, shutil
os.environ.setdefault("SDL_E2E_DATA", "/tmp/sdlv3_rpccompat")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core_e2e as E
from core_e2e import check, wait

# AriaNg 与 Motrix 实际调用的方法（来自两者公开源码的方法清单）
CLIENT_METHODS = """aria2.addUri aria2.addTorrent aria2.addMetalink aria2.remove aria2.forceRemove aria2.pause aria2.pauseAll
aria2.forcePause aria2.forcePauseAll aria2.unpause aria2.unpauseAll aria2.tellStatus aria2.getUris aria2.getFiles
aria2.getPeers aria2.getServers aria2.tellActive aria2.tellWaiting aria2.tellStopped aria2.changePosition
aria2.changeOption aria2.getOption aria2.changeGlobalOption aria2.getGlobalOption aria2.getGlobalStat
aria2.purgeDownloadResult aria2.removeDownloadResult aria2.getVersion aria2.getSessionInfo aria2.shutdown
aria2.forceShutdown aria2.saveSession system.listMethods system.listNotifications""".split()

def main():
    E.Files.add("f16.bin", 1 << 20)
    shutil.rmtree(E.DATA, ignore_errors=True); os.makedirs(E.OUT, exist_ok=True)
    srv = E.QuietServer(("127.0.0.1", 0), E.Handler); E.FPORT[0] = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    # LinkSwift / 网盘直链助手出厂推 127.0.0.1:6800：6800 空闲就直接让内核监听 6800 复跑 v3 流程
    import socket as _so
    _s = _so.socket()
    E.PORT[0] = 6800 if _s.connect_ex(("127.0.0.1", 6800)) != 0 else E.free_port()
    _s.close()
    env = dict(os.environ, SNIFFDL_DRYRUN_OS="1", NO_PROXY="127.0.0.1,localhost,::1")
    for k in ("HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","http_proxy","https_proxy","all_proxy","DISPLAY"): env.pop(k, None)
    core = subprocess.Popen([sys.executable, os.path.join(E.HERE,"tests","ui_smoke_core.py"),"--data-dir",E.DATA,
        "--port",str(E.PORT[0]),"--runtime",os.path.join(E.DATA,"runtime.json"),"--ui-token",E.TOKEN],
        cwd=E.HERE, env=env, stdout=open(os.path.join(E.DATA,"core.out"),"w"), stderr=subprocess.STDOUT)
    try:
        if not wait(lambda: E.raw_rpc("sniffdl.ping", [], token=None).get("result"), 30):
            check("内核启动", False); return 1
        E.setv(outdir=E.OUT, clip_watch=False, notify=False, conflict="重命名", bt_tracker_auto=False,
               bt_dht=False, bt_lpd=False, bt_pex=False, max_concurrent=3)
        R = E.raw_rpc
        lm = R("system.listMethods", []).get("result") or []
        miss = [m for m in CLIENT_METHODS if m not in lm]
        check("listMethods 覆盖 AriaNg/Motrix 全部 %d 个方法" % len(CLIENT_METHODS), not miss, miss)
        v = (R("aria2.getVersion", []).get("result") or {})
        check("getVersion 含 version 与 enabledFeatures 列表", bool(v.get("version")) and isinstance(v.get("enabledFeatures"), list), v)
        g = (R("aria2.getGlobalStat", []).get("result") or {})
        need = ["downloadSpeed","uploadSpeed","numActive","numWaiting","numStopped","numStoppedTotal"]
        check("getGlobalStat 六字段齐全且为字符串", all(isinstance(g.get(k), str) for k in need), g)
        gid = (R("aria2.addUri", [["http://127.0.0.1:%d/f16.bin" % E.FPORT[0]], {"dir": E.OUT}]).get("result"))
        check("addUri 返回 16 位十六进制 gid", isinstance(gid, str) and len(gid) == 16 and int(gid, 16) >= 0, gid)
        st = {}
        ok = wait(lambda: (R("aria2.tellStatus", [gid]).get("result") or {}).get("status") in ("complete","active","error"), 20)
        st = R("aria2.tellStatus", [gid]).get("result") or {}
        check("tellStatus 含 gid/status/totalLength/completedLength/files", all(k in st for k in ("gid","status","totalLength","completedLength","files")), list(st))
        check("tellStatus 数值字段为字符串", isinstance(st.get("totalLength"), str) and isinstance(st.get("completedLength"), str), st.get("totalLength"))
        st2 = R("aria2.tellStatus", [gid, ["gid","status"]]).get("result") or {}
        check("tellStatus 支持 keys 过滤", set(st2.keys()) == {"gid","status"}, st2)
        wait(lambda: (R("aria2.tellStatus", [gid]).get("result") or {}).get("status") == "complete", 30)
        ts = R("aria2.tellStopped", [0, 10]).get("result")
        check("tellStopped(0,10) 返回列表且含该 gid", isinstance(ts, list) and any(x.get("gid") == gid for x in ts), ts)
        ta = R("aria2.tellActive", []).get("result"); tw = R("aria2.tellWaiting", [0, 10]).get("result")
        check("tellActive/tellWaiting 返回列表", isinstance(ta, list) and isinstance(tw, list), (ta, tw))
        bad = R("aria2.tellStatus", ["ffffffffffffffff"])
        check("不存在的 gid 返回 error 对象(code 1)", "error" in bad and bad["error"].get("code") == 1 and "result" not in bad, bad)
        un = R("aria2.noSuchMethod", [])
        check("未知方法返回 -32601", (un.get("error") or {}).get("code") == -32601, un)
        gf = R("aria2.getFiles", [gid]).get("result")
        check("getFiles 返回含 path/length/selected 的列表", isinstance(gf, list) and gf and all(k in gf[0] for k in ("path","length","selected")), gf)
        go = R("aria2.getGlobalOption", []).get("result")
        check("getGlobalOption 为字典", isinstance(go, dict), type(go))
        cg = R("aria2.changeGlobalOption", [{"max-overall-download-limit": "0"}])
        check("changeGlobalOption 返回 OK", cg.get("result") == "OK", cg)
        pr = R("aria2.removeDownloadResult", [gid])
        check("removeDownloadResult 返回 OK", pr.get("result") == "OK", pr)
        pd = R("aria2.purgeDownloadResult", [])
        check("purgeDownloadResult 返回 OK", pd.get("result") == "OK", pd)
        si = R("aria2.getSessionInfo", []).get("result") or {}
        check("getSessionInfo 含 sessionId", bool(si.get("sessionId")), si)
        nt = R("system.listNotifications", []).get("result") or []
        check("listNotifications 含 6 个 onDownload* 通知", sum(1 for n in nt if n.startswith("aria2.on")) >= 6, nt)
        # 批量 system.multicall
        mc = R("system.multicall", [[{"methodName":"aria2.getVersion","params":[]},{"methodName":"aria2.getGlobalStat","params":[]}]])
        r = mc.get("result")
        check("system.multicall 返回两个结果", isinstance(r, list) and len(r) == 2, mc)
        # 边界：并发推送、大 header、坏参数
        uri = ["http://127.0.0.1:%d/f16.bin" % E.FPORT[0]]
        res = []
        def push(i):
            res.append(R("aria2.addUri", [[uri[0] + "?i=%d" % i], {"dir": E.OUT, "out": "conc%d.bin" % i}]))
        ths = [threading.Thread(target=push, args=(i,)) for i in range(8)]
        [t.start() for t in ths]; [t.join(30) for t in ths]
        gids = [x.get("result") for x in res]
        check("并发 8 路 addUri 全部返回 gid", len(res) == 8 and all(isinstance(g, str) and len(g) == 16 for g in gids), res[:2])
        check("并发 addUri 的 gid 互不重复", len(set(gids)) == 8, gids)
        big = R("aria2.addUri", [uri, {"dir": E.OUT, "out": "bighdr.bin", "header": ["X-Big: " + "a" * 16000]}])
        check("16KB 大 header 不让内核崩溃(返回 result 或 error 对象)", ("result" in big) or ("error" in big), str(big)[:100])
        check("大 header 之后内核仍响应", bool(R("aria2.getVersion", []).get("result")))
        bp = R("aria2.addUri", [])
        check("addUri 缺参数返回 error 对象", "error" in bp, bp)
        bp2 = R("aria2.addUri", [12345])
        check("addUri 参数类型错返回 error 对象", "error" in bp2, bp2)
        cnt = R("aria2.tellWaiting", [0, 1000]).get("result")
        check("tellWaiting 大 num 不报错", isinstance(cnt, list), cnt)

        # ===== 计划10（11-15 rn）：按 aria2 文档逐方法对照的严格参数 =====
        def ecode(j):
            return (j.get("error") or {}).get("code")
        s1 = R("aria2.addUri", [uri[0], {"dir": E.OUT}])
        check("addUri 传纯字符串(非数组)报 -32602（与真 aria2 一致，不再宽松接受）", ecode(s1) == -32602 and "result" not in s1, s1)
        s2 = R("aria2.addUri", [uri, "not-a-dict"])
        check("addUri options 非对象报 -32602", ecode(s2) == -32602, s2)
        s3 = R("aria2.addUri", [uri, {"dir": E.OUT, "out": "pos.bin"}, -1])
        check("addUri position 为负报 -32602", ecode(s3) == -32602, s3)
        s4 = R("aria2.addUri", [[]])
        check("addUri 空数组报 -32602", ecode(s4) == -32602, s4)
        s5 = R("aria2.addUri", [["", "  " + uri[0] + "?m=1"], {"dir": E.OUT, "out": "mirror.bin"}, 0])
        check("addUri 多镜像跳过空串取首个有效 URI 且接受 position=0", isinstance(s5.get("result"), str) and len(s5["result"]) == 16, s5)
        pz = R("aria2.pause", ["0123456789abcdef"])
        check("pause 不存在的 gid 报 error code 1（aria2 同款）", ecode(pz) == 1, pz)
        uz = R("aria2.unpause", ["0123456789abcdef"])
        check("unpause 不存在的 gid 报 error code 1", ecode(uz) == 1, uz)
        gz = R("aria2.tellStatus", [12345])
        check("tellStatus gid 非字符串报 -32602", ecode(gz) == -32602, gz)
        gk = R("aria2.tellStopped", [0, 50, ["gid", "status"]]).get("result") or []
        check("tellStopped 第三参 keys 过滤字段", gk and all(set(x) <= {"gid", "status"} for x in gk), gk[:2])
        ak = R("aria2.tellActive", [["gid"]])
        check("tellActive keys 参数被接受且只回 gid", isinstance(ak.get("result"), list) and all(set(x) <= {"gid"} for x in ak["result"]), ak)
        ab = R("aria2.tellActive", ["gid"])
        check("tellActive keys 非数组报 -32602", ecode(ab) == -32602, ab)
        lm2 = R("system.listMethods", []).get("result") or []
        check("listMethods 无重复项", len(lm2) == len(set(lm2)), [m for m in lm2 if lm2.count(m) > 1][:5])
        vv = R("aria2.getVersion", []).get("result") or {}
        check("getVersion enabledFeatures 不宣称不支持的 Metalink、含 BitTorrent", "Metalink" not in vv.get("enabledFeatures", []) and "BitTorrent" in vv.get("enabledFeatures", []), vv)
        mm = R("system.multicall", [[{"methodName": "system.multicall", "params": [[]]}, "junk", {"params": []},
                                     {"methodName": "aria2.getVersion"}]]).get("result")
        check("multicall：嵌套 multicall/非对象/缺 methodName 各回错误结构，不拖垮整批",
              isinstance(mm, list) and len(mm) == 4 and all(isinstance(x, dict) and x.get("code") == 1 for x in mm[:3])
              and isinstance(mm[3], list) and "version" in mm[3][0], mm)
        mb = R("system.multicall", ["x"])
        check("multicall 参数非数组报 -32602", ecode(mb) == -32602, mb)
        rr = R("aria2.removeDownloadResult", ["0123456789abcdef"])
        check("removeDownloadResult 不存在的 gid 报 error code 1", ecode(rr) == 1, rr)
        # purge 后已完成的结果从 tellStopped 消失（aria2 语义）
        wait(lambda: all((R("aria2.tellStatus", [g]).get("result") or {}).get("status") in ("complete", "error") for g in gids), 40)
        R("aria2.purgeDownloadResult", [])
        left = [x for x in (R("aria2.tellStopped", [0, 1000, ["gid", "status"]]).get("result") or []) if x.get("status") in ("complete", "error")]
        check("purgeDownloadResult 后 tellStopped 不再含 complete/error 结果", left == [], left[:3])
        # WebSocket 通知：aria2 官方格式
        import rpc_ws_e2e as W
        ws = W.WS(E.PORT[0])
        check("WebSocket 握手 101", ws.status == 101, ws.status)
        wr = ws.call("aria2.addUri", [[uri[0] + "?ws=1"], {"dir": E.OUT, "out": "ws1.bin"}], rid="w1")
        wg = (wr or {}).get("result") if isinstance(wr, dict) else None
        ns = []
        _end = __import__("time").time() + 30
        while __import__("time").time() < _end:       # 其它任务的通知也会混进来：收到本 gid 的 Start+Complete 为止
            ns += ws.notes(1, max(0.5, _end - __import__("time").time()))
            mine = {m for m, g, _ in ns if g == wg}
            if {"aria2.onDownloadStart", "aria2.onDownloadComplete"} <= mine:
                break
        check("WS 推送 onDownloadStart 与 onDownloadComplete（params=[{gid}]）",
              wg and any(m == "aria2.onDownloadStart" and g == wg for m, g, _ in ns) and
              any(m == "aria2.onDownloadComplete" and g == wg for m, g, _ in ns) and
              all(j.get("jsonrpc") == "2.0" and isinstance(j.get("params"), list) for _, _, j in ns), ns)
        ws.close()
        # ===== LinkSwift v3 流程（127.0.0.1:6800、无 token、油猴 GM_xmlhttpRequest 形状）=====
        import json as _j, urllib.request as _u
        def ls_post(body, origin="https://pan.baidu.com"):
            rq = _u.Request("http://127.0.0.1:%d/jsonrpc" % E.PORT[0], data=_j.dumps(body).encode(),
                            headers={"Content-Type": "application/json;charset=UTF-8", "Origin": origin})
            with _u.urlopen(rq, timeout=15) as r:
                return _j.loads(r.read())
        check("LinkSwift 默认端口：内核监听 127.0.0.1:6800（本次端口 %d）" % E.PORT[0], E.PORT[0] == 6800, E.PORT[0])
        E.Files.add("ls6800.bin", 3 << 20)
        ua = "netdisk;7.42.0;PC;PC-Windows;10.0.19045;WindowsBaiduYunGuanJia"
        hdr = ["User-Agent: " + ua, "Referer: https://pan.baidu.com/", "Cookie: BDUSS=abc; STOKEN=x"]
        a = ls_post({"jsonrpc": "2.0", "id": "1700000000000", "method": "aria2.addUri",
                     "params": ["token:", ["http://127.0.0.1:%d/ls6800.bin" % E.FPORT[0]],
                                {"out": "ls6800.bin", "dir": E.OUT, "header": hdr}]})
        lg = a.get("result")
        check("LinkSwift addUri（空 token: 前缀 + 网盘 Origin）返回 gid", isinstance(lg, str) and len(lg) == 16, a)
        okd = wait(lambda: (ls_post({"jsonrpc": "2.0", "id": "2", "method": "aria2.tellStatus",
                                     "params": ["token:", lg, ["status"]]}).get("result") or {}).get("status") == "complete", 40)
        hs = E.Files.stat["ls6800.bin"].get("hdrs", [])
        check("LinkSwift 任务下完且每个请求都带推送的 UA/Referer/Cookie",
              okd and hs and all(h.get("user-agent") == ua and h.get("referer") == "https://pan.baidu.com/"
                                 and h.get("cookie") == "BDUSS=abc; STOKEN=x" for h in hs), (okd, hs[:1]))
        import hashlib as _h
        fp = os.path.join(E.OUT, "ls6800.bin")
        check("LinkSwift 成品 sha256 与源一致", os.path.exists(fp) and _h.sha256(open(fp, "rb").read()).hexdigest() == E.Files.sha["ls6800.bin"], fp)
        bad_ls = ls_post({"jsonrpc": "2.0", "id": "3", "method": "aria2.addUri",
                          "params": ["token:", "http://127.0.0.1:%d/ls6800.bin" % E.FPORT[0], {"dir": E.OUT}]})
        check("LinkSwift 若误传纯字符串 uri 得到 -32602（提示脚本侧修正，而非静默接受）", ecode(bad_ls) == -32602, bad_ls)
    finally:
        core.terminate()
    return 0

if __name__ == "__main__":
    rc = main()
    bad = [n for n, ok in E.RESULTS if not ok]
    print("%d/%d 通过" % (len(E.RESULTS) - len(bad), len(E.RESULTS)))
    sys.exit(rc or (1 if bad else 0))
