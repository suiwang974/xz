import os, sys, tempfile, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import naming
n=0
def ok(c,m):
    global n
    assert c,m; n+=1; print("ok",m)
d=tempfile.mkdtemp()
p=os.path.join(d,"a.zip"); open(p+".part","wb").write(b"x")
ok(naming.unique_path(p)!=p, "原名仅有 .part 残留时也要避让")
open(os.path.join(d,"b.zip.aria2"),"wb").write(b"x")
ok(naming.unique_path(os.path.join(d,"b.zip"))!=os.path.join(d,"b.zip"), "原名仅有 .aria2 残留时避让")
ok(naming.unique_path(os.path.join(d,"c.zip"))==os.path.join(d,"c.zip"), "无占用原样")
long=("长"*300)+".mp4"
o=naming.apply_template("{date}_{name}",long,now=datetime.datetime(2026,1,2,3,4,5))
ok(o.endswith(".mp4") and len(o)<=200, "超长文件名截断后仍保留扩展名")
ok(naming.apply_template("{name}-{host}","v.mp4","http://x.com/a",now=None)=="v-x.com.mp4","host 与补扩展名")
print("PASS %d/%d"%(n,n))
