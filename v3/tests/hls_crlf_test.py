import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import hls
n=0
def ok(x,m):
    global n
    assert x,m; n+=1; print("ok",m)
r=hls.parse_media("#EXTM3U\n#EXTINF:4.0,\r\nseg1.ts\r\n#EXTINF:4,\n\n  seg2.ts  \n#EXT-X-ENDLIST\n","http://h/a/b.m3u8")
ok([s["url"] for s in r["segments"]]==["http://h/a/seg1.ts","http://h/a/seg2.ts"],"CRLF/空行/空白分片")
ok(r["ended"] is True,"ENDLIST")
ok(hls.is_master("#EXTM3U\r\n#EXT-X-STREAM-INF:BANDWIDTH=1\r\na.m3u8"),"CRLF master")
m=hls.parse_master("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100,RESOLUTION=640x360\nlow/a.m3u8?x=1\n#EXT-X-STREAM-INF:BANDWIDTH=900,RESOLUTION=1280x720\nhi.m3u8\n","http://h/m/m.m3u8")
ok(hls.pick_variant(m,"best")["height"]==720,"best=720")
ok(hls.pick_variant(m,"best",max_height=400)["height"]==360,"限高 360")
print("PASS %d/%d"%(n,n))
