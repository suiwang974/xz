import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import bencode as b
n = 0; ok = 0
def chk(name, f):
    global n, ok
    n += 1
    try: r = f()
    except Exception as e: r = False; print("ERR", e)
    print("PASS" if r else "FAIL", name); ok += bool(r)
def raises(f):
    try: f()
    except ValueError: return True
    except Exception: return False
    return False
H = "a" * 40
chk("非法哈希 zz 返回空", lambda: b.magnet_info("magnet:?xt=urn:btih:zz")["infohash"] == "")
chk("非十六进制 40 位返回空", lambda: b.magnet_info("magnet:?xt=urn:btih:" + "g" * 40)["infohash"] == "")
chk("大写哈希转小写", lambda: b.magnet_info("magnet:?xt=urn:btih:" + "A" * 40)["infohash"] == H)
chk("无效 base32 返回空", lambda: b.magnet_info("magnet:?xt=urn:btih:" + "1" * 32)["infohash"] == "")
chk("tracker 去重", lambda: b.magnet_info("magnet:?xt=urn:btih:%s&tr=http://x&tr=http://x&tr=http://y" % H)["trackers"] == ["http://x", "http://y"])
chk("None 链接不崩", lambda: b.magnet_info(None)["infohash"] == "")
chk("torrent 传 None 抛 ValueError", lambda: raises(lambda: b.torrent_info(None)))
chk("torrent 顶层为列表抛 ValueError", lambda: raises(lambda: b.torrent_info(b"le")))
print("%d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
