import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from video_downloader import fmt_size, fmt_duration
ok = 0; bad = 0
def chk(name, got, want):
    global ok, bad
    if got == want: ok += 1
    else: bad += 1; print("FAIL", name, repr(got), repr(want))
chk("neg size", fmt_size(-5), "-")
chk("nan size", fmt_size(float("nan")), "-")
chk("str size", fmt_size("abc"), "-")
chk("round 1023.96", fmt_size(1023.96), "1.0 KB")
chk("1MB", fmt_size(1048576), "1.0 MB")
chk("pb", fmt_size(1024**5), "1.0 PB")
chk("neg dur", fmt_duration(-3), "-")
chk("nan dur", fmt_duration(float("nan")), "-")
chk("str dur", fmt_duration("x"), "-")
chk("dur 3661", fmt_duration(3661), "1:01:01")
chk("dur 59", fmt_duration(59), "0:59")
print(f"fmt_edge_test {ok}/{ok+bad}"); sys.exit(1 if bad else 0)
