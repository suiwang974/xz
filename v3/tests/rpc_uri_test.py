import sys,os
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import rpc_server
class B:
    def rpc_add_uri(s,u,o): s.u=u; return 1
S=rpc_server.RpcServer if hasattr(rpc_server,'RpcServer') else None
cls=[v for k,v in vars(rpc_server).items() if isinstance(v,type) and hasattr(v,'_dispatch')][0]
o=cls.__new__(cls); o.backend=B()
n=0
def ok(c,m):
    global n; assert c,m; n+=1
ok(o._dispatch("aria2.addUri",[["  http://a/x \n"]])=="1","strip")
ok(o.backend.u=="http://a/x","stripped value")
for bad in ([[123]],[[None]],[[" "]]):
    try: o._dispatch("aria2.addUri",bad); ok(False,"no raise %r"%bad)
    except rpc_server.RpcError: ok(True,"")
print("rpc_uri_test %d/%d"%(n,n))
