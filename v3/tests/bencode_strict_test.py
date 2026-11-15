import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import bencode
n = 0; ok = 0
def chk(name, f):
    global n, ok
    n += 1
    try: r = f()
    except Exception as e: r = False; print("ERR", e)
    print("PASS" if r else "FAIL", name); ok += bool(r)
def raises(b):
    try: bencode.decode(b)
    except ValueError: return True
    except Exception: return False
    return False
chk("i-0e 拒绝", lambda: raises(b"i-0e"))
chk("i03e 前导零拒绝", lambda: raises(b"i03e"))
chk("空整数 ie 拒绝", lambda: raises(b"ie"))
chk("字符串长度前导零拒绝", lambda: raises(b"01:a"))
chk("字典键非字符串拒绝", lambda: raises(b"di1ei2ee"))
chk("负整数与零正常", lambda: bencode.decode(b"li-5ei0ee") == [-5, 0])
chk("空串正常", lambda: bencode.decode(b"0:") == b"")
print("%d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
