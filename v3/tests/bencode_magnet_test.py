# -*- coding: utf-8 -*-
import sys, os, base64
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import bencode, linkdecode
n = [0, 0]
def ok(c, m):
    n[1] += 1; n[0] += bool(c); print(("PASS " if c else "FAIL ") + m)
h = "0123456789abcdef0123456789abcdef01234567"
b32 = base64.b32encode(bytes.fromhex(h)).decode()
ok(bencode.magnet_info("magnet:?xt=urn:btih:" + h.upper())["infohash"] == h, "hex 大写转小写")
ok(bencode.magnet_info("magnet:?xt=urn:btih:" + b32)["infohash"] == h, "base32 infohash 转 hex")
ok(bencode.magnet_info("magnet:?xt=urn:btih:" + b32.lower())["infohash"] == h, "base32 小写也转")
ok(bencode.magnet_info("magnet:?dn=x")["infohash"] == "", "无 xt 空 infohash")
ok(bencode.magnet_info("magnet:?xt=urn:btih:%s&dn=%%E4%%B8%%AD%%E6%%96%%87" % h)["name"] == "中文", "中文 dn")
for bad in (b"d3:fooi1e", b"l", b"i12", b"5:ab"):
    try:
        bencode.decode(bad); r = "no-error"
    except ValueError:
        r = "ValueError"
    except Exception as e:
        r = type(e).__name__
    ok(r == "ValueError", "截断输入 %r 抛 ValueError(实际 %s)" % (bad, r))
u = "thunder://" + base64.b64encode(b"AAhttp://a.com/x.zipZZ").decode()
ok(linkdecode.decode(u) == "http://a.com/x.zip", "thunder 解码")
ok(linkdecode.decode("THUNDER://" + base64.b64encode(b"AAhttp://a.com/x.zipZZ").decode()) == "http://a.com/x.zip", "THUNDER 大写协议")
ok(linkdecode.decode("thunder://!!!") == "thunder://!!!", "坏 base64 原样返回")
print("%d/%d" % tuple(n)); sys.exit(0 if n[0] == n[1] else 1)
