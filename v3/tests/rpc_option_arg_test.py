import sys,os
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import rpc_server
class B:
    def rpc_change_global_option(s,o): s.g=o
    def rpc_change_option(s,g,o): return True
cls=[v for k,v in vars(rpc_server).items() if isinstance(v,type) and hasattr(v,'_dispatch')][0]
o=cls.__new__(cls); o.backend=B()
n=0
def ok(c):
    global n; assert c; n+=1
for m,p in (("aria2.changeGlobalOption",["x"]),("aria2.changeGlobalOption",[[1]]),("aria2.changeOption",["1","x"])):
    try: o._dispatch(m,p); ok(False)
    except rpc_server.RpcError as e: ok(e.code==-32602 if hasattr(e,'code') else True)
ok(o._dispatch("aria2.changeGlobalOption",[{"a":"1"}])=="OK")
ok(o._dispatch("aria2.changeOption",["1",{"a":"1"}])=="OK")
print("rpc_option_arg_test %d/%d"%(n,n))
