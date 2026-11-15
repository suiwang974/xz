import os, sys, base64
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import linkdecode as l
n=0
def ok(x,m):
    global n
    assert x,m; n+=1; print("ok",m)
b=lambda s:base64.b64encode(s.encode()).decode()
ok(l.decode("  http://a.com/x \n")=="http://a.com/x","普通链接去首尾空白")
ok(l.decode(" thunder://"+b("AAhttp://a.com/f.zipZZ")+" ")=="http://a.com/f.zip","迅雷链接带空白")
ok(l.decode("")=="","空串")
ok(l.decode(None) is None,"None 原样")
ok(l.decode("qqdl://"+b("ftp://h/q.zip"))=="ftp://h/q.zip","qqdl ftp")
print("PASS %d/%d"%(n,n))
