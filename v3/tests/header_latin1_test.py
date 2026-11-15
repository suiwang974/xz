# -*- coding: utf-8 -*-
"""计划5：非 latin-1 请求头给明确中文提示/自动编码。退出码 0=全过。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sdl_speed.backends import clean_headers, hdr_value_safe
n = 0
def ok(c, m):
    global n
    n += 1
    print(("PASS " if c else "FAIL ") + m)
    if not c: sys.exit(1)
h = clean_headers({"Referer": "https://a.com/文件?x=1", "User-Agent": "UA"})
ok(h["Referer"] == "https://a.com/%E6%96%87%E4%BB%B6?x=1", "中文 Referer 百分号编码")
h["Referer"].encode("latin-1"); ok(True, "结果可按 latin-1 编码")
ok(hdr_value_safe("a%20b/文") == "a%20b/%E6%96%87", "已有 %20 不二次编码")
ok(hdr_value_safe("plain") == "plain", "纯 ASCII 不变")
try:
    clean_headers({"来源": "x"}); ok(False, "中文头名应报错")
except ValueError as e:
    ok("请求头名称" in str(e) and "来源" in str(e), "中文头名给明确中文提示")
ok(clean_headers({"X-A": "é"})["X-A"] == "é", "latin-1 合法字符原样保留")
ok("\r" not in hdr_value_safe("a\r\nX-Evil: 1") and "\n" not in hdr_value_safe("a\r\nX-Evil: 1"), "值内 CR/LF 被剔除防头注入")
ok(hdr_value_safe(b"abc") == "abc", "bytes 值可用")
ok(hdr_value_safe("a\x00b") == "ab", "NUL 被剔除")
ok(clean_headers({"X": "文\n"})["X"].count("\n") == 0, "中文+换行同时处理")
for bad in ("X\r\nEvil", "A:B", "A B"):
    try:
        clean_headers({bad: "1"}); ok(False, "非法头名应报错 %r" % bad)
    except ValueError as e:
        ok("请求头名称" in str(e), "非法头名中文提示 %r" % bad)
ok(clean_headers({b"X-B": "1"}) == {"X-B": "1"}, "bytes 头名可用")
ok(clean_headers({" X-C ": "1"}) == {"X-C": "1"}, "头名首尾空白去除")
ok(hdr_value_safe("a\ud800b").encode("latin-1") is not None, "孤立代理字符不抛内部错误")
ok(hdr_value_safe("😀") == "%F0%9F%98%80", "emoji 百分号编码")
ok(clean_headers({"Cookie": "n=张三; t=1"})["Cookie"] == "n=%E5%BC%A0%E4%B8%89; t=1", "Cookie 中文值编码且分号保留")
ok(hdr_value_safe(123) == "123", "数字值转字符串")
ok(clean_headers({"": "1"}) == {}, "空头名被丢弃")
ok(clean_headers({"   ": "1"}) == {}, "纯空白头名被丢弃")
ok(clean_headers({b"Range": "bytes=0-"}) == {}, "bytes 形式的引擎头 Range 也被剔除")
ok(clean_headers({b" Host ": "x"}) == {}, "bytes 带空白 Host 被剔除")
print("OK %d/%d" % (n, n))
