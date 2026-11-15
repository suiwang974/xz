import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import checksum as c
n=0
def ok(x,m):
    global n
    assert x,m; n+=1; print("ok",m)
h="ab"*32
ok(c.parse(h+"  file.bin")==("sha256",h),"sha256sum 输出带文件名")
ok(c.parse(h+" *file.bin")==("sha256",h),"二进制标记 *文件名")
ok(c.parse("sha256sum: "+h)==("sha256",h),"sha256sum: 前缀")
ok(c.parse("sha256:"+"a"*40)==(None,None),"算法与长度不符拒绝")
ok(c.parse("zz"*16)==(None,None),"非十六进制拒绝")
ok(c.parse("MD5="+"AB"*16)==("md5","ab"*16),"大写与等号")
print("PASS %d/%d"%(n,n))
