# -*- coding: utf-8 -*-
"""parse_cdisp 边界：filename* 路径穿越、中文、引号。退出码 0=全过。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.speed import parse_cdisp
n = 0
def ok(c, m):
    global n
    n += 1
    print(("PASS " if c else "FAIL ") + m)
    if not c: sys.exit(1)
ok(parse_cdisp("attachment; filename*=UTF-8''%E6%96%87%E4%BB%B6.zip") == "文件.zip", "filename* 中文")
ok(parse_cdisp("attachment; filename*=UTF-8''..%2F..%2Fevil.sh") == "evil.sh", "filename* 路径穿越被去目录")
ok(parse_cdisp("attachment; filename*=UTF-8''a%5Cb%5Cc.txt") == "c.txt", "filename* 反斜杠被去目录")
ok(parse_cdisp('attachment; filename="../x.bin"') == "x.bin", "filename= 穿越被去目录")
ok(parse_cdisp("inline") == "" and parse_cdisp(None) == "", "无文件名返回空串")
print("OK %d/%d" % (n, n))
