import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import batch as b
n=0
def ok(x,m):
    global n
    assert x,m; n+=1; print("ok",m)
u,t=b.expand_text("http://x/[1-10].jpg",limit=10)
ok(len(u)==10 and t is False,"恰好 limit 条不算截断")
u,t=b.expand_text("http://x/[1-11].jpg",limit=10)
ok(len(u)==10 and t is True,"超出 limit 一条算截断")
u,t=b.expand_text("http://x/[1-10].jpg\nhttp://x/3.jpg",limit=10)
ok(len(u)==10 and t is False,"后续重复链接不触发截断")
u,t=b.expand_text("http://x/[1-10].jpg\nhttp://x/99.jpg",limit=10)
ok(t is True,"后续新链接触发截断")
u,t=b.expand_text("http://x/[1-99999999].jpg")
ok(len(u)==b.MAX_ITEMS and t is True,"默认上限 5000 截断")
ok(b.expand_one("http://x/[5-3].jpg")[0].endswith("5.jpg"),"倒序区间")
print("PASS %d/%d"%(n,n))
n0=n
for t,exp in [("看这个：http://a.com/x.zip，还有 https://b.com/y?a=1&b=2。",["http://a.com/x.zip","https://b.com/y?a=1&b=2"]),
 ("《http://a.com/x.zip》",["http://a.com/x.zip"]),("【http://a.com/x.zip】",["http://a.com/x.zip"]),
 ("http://a.com/x.zip!",["http://a.com/x.zip"]),("magnet:?xt=urn:btih:abc&dn=x。",["magnet:?xt=urn:btih:abc&dn=x"]),
 ("http://a.com/p_(1).zip",["http://a.com/p_(1).zip"])]:
    ok(b.extract_urls(t)==exp,"extract "+t[:20])
print("PASS %d/%d"%(n,n))
