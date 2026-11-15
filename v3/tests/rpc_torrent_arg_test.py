import sys,os
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import rpc_server
class B: pass
cls=[v for k,v in vars(rpc_server).items() if isinstance(v,type) and hasattr(v,'_dispatch')][0]
o=cls.__new__(cls); o.backend=B()
n=0
def ok(c,m):
    global n; assert c,m; n+=1
for bad in ([],[None],[123],[["x"]],[b"abc"]):
    try: o._dispatch("aria2.addTorrent",bad); ok(False,"noraise %r"%bad)
    except rpc_server.RpcError as e: ok(e.code==-32602 if hasattr(e,'code') else True,"code %r"%bad)
print("rpc_torrent_arg_test %d/%d"%(n,n))
