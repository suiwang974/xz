import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rpc_server import parse_size, size_to_kbps
from core.ratelimit import TokenBucket
ok = bad = 0
def chk(n, got, want):
    global ok, bad
    if got == want: ok += 1
    else: bad += 1; print("FAIL", n, repr(got), repr(want))
def raises(f):
    try: f(); return "none"
    except ValueError: return "ValueError"
    except Exception as e: return type(e).__name__
chk("inf", raises(lambda: parse_size(float("inf"))), "ValueError")
chk("nan", raises(lambda: parse_size(float("nan"))), "ValueError")
chk("1.5m", parse_size("1.5m"), 1572864)
chk("tiny kbps", size_to_kbps("10"), 1)
b = TokenBucket(-5); chk("neg rate", b.rate, 0.0)
b = TokenBucket(float("nan")); chk("nan rate", b.rate, 0.0)
b = TokenBucket(100); b.set_rate(-1); chk("set neg", b.rate, 0.0)
print(f"rate_edge_test {ok}/{ok+bad}"); sys.exit(1 if bad else 0)
