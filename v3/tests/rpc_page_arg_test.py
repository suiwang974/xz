import sys,os
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import rpc_server
class B:
    def rpc_list(s,st): return [{"gid":str(i),"status":"waiting"} for i in range(5)]
cls=[v for k,v in vars(rpc_server).items() if isinstance(v,type) and hasattr(v,'_dispatch')][0]
o=cls.__new__(cls); o.backend=B()
n=0
def ok(c):
    global n; assert c; n+=1
for m in ("aria2.tellWaiting","aria2.tellStopped"):
    for p in (["x",1],[0,"y"],[0,-1],[None,1],[[1],1]):
        try: o._dispatch(m,p); ok(False)
        except rpc_server.RpcError as e: ok(e.code==-32602)
    ok(len(o._dispatch(m,[0,2]))==2)
ok(len(o._dispatch("aria2.tellWaiting",[-2,10]))==2)
print("rpc_page_arg_test %d/%d"%(n,n))
