import sys, os, base64
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import linkdecode as L
b = lambda t: base64.b64encode(t.encode()).decode()
u = "http://a.com/x.zip"
n = 0
def ok(c, m):
    global n
    assert c, m; n += 1
ok(L.decode("thunder://" + b("AA" + u + "ZZ")) == u, "thunder")
ok(L.decode("\u200bthunder://" + b("AA" + u + "ZZ")) == u, "zwsp")
ok(L.decode("\ufeffqqdl://" + b(u)) == u, "bom qqdl")
ok(L.decode("flashget://" + b("[FLASHGET]" + u + "[FLASHGET]") + "&x") == u, "flashget")
ok(L.decode("thunder://" + b("junk")) .startswith("thunder://"), "bad")
print("linkdecode3 %d/%d" % (n, n))
