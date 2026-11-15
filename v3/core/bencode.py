# -*- coding: utf-8 -*-
"""最小 bencode 解码 + .torrent 文件清单（选文件下载用）。"""
import hashlib
import re
import os


def _decode(b, i, depth=0):
    if depth > 64:
        raise ValueError("nesting too deep")
    c = b[i:i + 1]
    if c == b"" :
        raise ValueError("unexpected end at %d" % i)
    if c == b"i":
        j = b.index(b"e", i)
        raw = b[i + 1:j]
        if not re.fullmatch(rb"-?(0|[1-9][0-9]*)", raw) or raw == b"-0":
            raise ValueError("bad integer at %d" % i)
        return int(raw), j + 1
    if c == b"l":
        i += 1
        out = []
        while b[i:i + 1] != b"e":
            v, i = _decode(b, i, depth + 1)
            out.append(v)
        return out, i + 1
    if c == b"d":
        i += 1
        out = {}
        while b[i:i + 1] != b"e":
            k, i = _decode(b, i, depth + 1)
            if not isinstance(k, bytes):
                raise ValueError("dict key must be string")
            v, i = _decode(b, i, depth + 1)
            out[k] = v
        return out, i + 1
    if c.isdigit():
        j = b.index(b":", i)
        raw = b[i:j]
        if not re.fullmatch(rb"(0|[1-9][0-9]*)", raw):
            raise ValueError("bad string length at %d" % i)
        n = int(raw)
        if j + 1 + n > len(b):
            raise ValueError("truncated string at %d" % i)
        return b[j + 1:j + 1 + n], j + 1 + n
    raise ValueError("bad bencode at %d" % i)


def decode(b):
    v, _ = _decode(b, 0)
    return v


def _info_span(b):
    """找 info 字典原始字节区间（算 infohash 必须用原字节）。"""
    k = b.find(b"4:info")
    if k < 0:
        return None
    start = k + 6
    _, end = _decode(b, start)
    return start, end


def _s(x):
    if isinstance(x, bytes):
        try:
            return x.decode("utf-8")
        except Exception:
            return x.decode("gbk", "replace")
    return str(x)


def torrent_info(data):
    """返回 {name, infohash, total, files:[{index(1 起), path, length}], trackers, comment}。"""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("torrent 数据必须是字节")
    d = decode(bytes(data))
    if not isinstance(d, dict):
        raise ValueError("torrent 顶层必须是字典")
    info = d.get(b"info") or {}
    if not isinstance(info, dict):
        raise ValueError("torrent info 必须是字典")
    name = _s(info.get(b"name.utf-8") or info.get(b"name") or b"")
    files = []
    if b"files" in info:
        for i, f in enumerate(info[b"files"], 1):
            parts = f.get(b"path.utf-8") or f.get(b"path") or []
            files.append({"index": i, "path": "/".join(_s(p) for p in parts),
                          "length": int(f.get(b"length") or 0)})
    else:
        files.append({"index": 1, "path": name, "length": int(info.get(b"length") or 0)})
    span = _info_span(data)
    ih = hashlib.sha1(data[span[0]:span[1]]).hexdigest() if span else ""
    trackers = []
    if d.get(b"announce"):
        trackers.append(_s(d[b"announce"]))
    for tier in d.get(b"announce-list") or []:
        for t in tier:
            t = _s(t)
            if t not in trackers:
                trackers.append(t)
    return {"name": name, "infohash": ih, "total": sum(f["length"] for f in files),
            "files": files, "trackers": trackers, "comment": _s(d.get(b"comment") or b""),
            "piece_length": int(info.get(b"piece length") or 0)}


def torrent_info_file(path):
    with open(path, "rb") as f:
        return torrent_info(f.read())


def magnet_info(uri):
    from urllib.parse import urlparse, parse_qs, unquote
    q = parse_qs(urlparse(uri).query)
    xt = (q.get("xt") or [""])[0]
    uri = (uri or "").strip() if isinstance(uri, str) else ""
    q = parse_qs(urlparse(uri).query)
    xt = (q.get("xt") or [""])[0]
    ih = xt.split(":")[-1] if xt.lower().startswith("urn:btih:") else ""
    if len(ih) == 32:  # base32 形式转 40 位 hex
        import base64
        try:
            ih = base64.b32decode(ih.upper()).hex()
        except Exception:
            pass
    ih = ih.lower()
    if len(ih) != 40 or any(c not in "0123456789abcdef" for c in ih):
        ih = ""
    trs = []
    for t in q.get("tr") or []:
        if t and t not in trs:
            trs.append(t)
    return {"name": unquote((q.get("dn") or [""])[0]), "infohash": ih, "trackers": trs}
