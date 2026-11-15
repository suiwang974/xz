import os, sys, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import naming
n=0;bad=0
def ok(c,m):
    global n,bad
    n+=1
    if not c: bad+=1
    print(("ok " if c else "FAIL ")+m)
T=datetime.datetime(2026,1,2,3,4,5)
ok(naming.apply_template("{name}_x","CON.txt",now=T).split(".")[0].upper()!="CON","保留名 CON 不作为 stem 原样输出")
ok(naming.apply_template("{date}","nul.mp4",now=T)=="20260102.mp4","日期模板正常")
ok(naming.apply_template("{name}","a/b:c.zip")=="a_b_c.zip","默认模板也清洗非法字符")
ok(naming.apply_template("{name}","../../etc.zip")!="../../etc.zip","默认模板不放行路径穿越")
ok(naming.apply_template("{name}","")=="download","空名回落 download")
ok(naming.apply_template("{name}","con.txt").upper().split(".")[0]!="CON","默认模板下保留名也避让")
print("%d/%d"%(n-bad,n)); sys.exit(1 if bad else 0)
