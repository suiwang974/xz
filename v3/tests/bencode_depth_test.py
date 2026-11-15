import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import bencode
n = 0; ok = 0
def chk(name, f):
    global n, ok
    n += 1
    try:
        r = f()
    except Exception as e:
        r = False; print("ERR", e)
    print("PASS" if r else "FAIL", name); ok += bool(r)
def raises(b):
    try: bencode.decode(b)
    except ValueError: return True
    except Exception: return False
    return False
chk("深嵌套 5000 层抛 ValueError", lambda: raises(b"l" * 5000 + b"e" * 5000))
chk("未闭合列表抛 ValueError", lambda: raises(b"li1e"))
chk("未闭合字典抛 ValueError", lambda: raises(b"d3:abci1e"))
chk("正常嵌套 10 层", lambda: bencode.decode(b"l" * 10 + b"e" * 10) == [[[[[[[[[[]]]]]]]]]])
chk("正常字典", lambda: bencode.decode(b"d1:ai1ee") == {b"a": 1})
print("%d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
