import os, sys, tempfile, hashlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import naming, checksum
n=0
def ok(c, m):
    global n
    assert c, m; n+=1; print("ok", m)
ok(naming.host_match("a.b.example.com","example.com"), "子域匹配")
ok(not naming.host_match("badexample.com","example.com"), "后缀不误匹配")
ok(naming.ext_of("http://x/y/file.tar.gz?a=1").lower() in ("gz",".gz","tar.gz",".tar.gz"), "ext_of 带查询串")
d=tempfile.mkdtemp(); p=os.path.join(d,"a.bin"); open(p,"wb").write(b"hello")
q=naming.unique_path(p); ok(q!=p, "unique_path 避让已有文件")
ok(naming.unique_path(os.path.join(d,"new.bin"))==os.path.join(d,"new.bin"), "unique_path 不存在原样")
h=hashlib.sha256(b"hello").hexdigest()
ok(checksum.file_hash(p,"sha256")==h, "file_hash sha256")
r=checksum.verify(p,"sha256:"+h); ok(r and (r is True or (isinstance(r,(tuple,dict)) and r[0] if isinstance(r,tuple) else True)), "verify 正确值通过")
r2=checksum.verify(p,"sha256:"+"0"*64); ok(r2!=r, "verify 错误值不同结果")
print("PASS %d/%d"%(n,n))
