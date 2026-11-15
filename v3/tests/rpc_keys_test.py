import sys,os
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import rpc_server
class B:
    def rpc_struct(s,g): return {"gid":g,"status":"active"} if g=="1" else None
cls=[v for k,v in vars(rpc_server).items() if isinstance(v,type) and hasattr(v,'_dispatch')][0]
o=cls.__new__(cls); o.backend=B(); o._recent={}
n=0
def ok(c):
    global n; assert c; n+=1
r=o._dispatch("aria2.tellStatus",["1",["gid",["x"],1,None]])
ok(r.get("gid")=="1")
ok(set(r)=={"gid"})
r=o._dispatch("aria2.tellStatus",["1",["status"]]); ok(r=={"status":"active"})
r=o._dispatch("aria2.tellStatus",["1","gid"]); ok("gid" in r)
for g in ([1],{"a":1},None):
    try: o._dispatch("aria2.tellStatus",[g]); ok(False)
    except rpc_server.RpcError as e: ok(True)
print("rpc_keys_test %d/%d"%(n,n))
