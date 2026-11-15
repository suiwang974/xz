#!/bin/sh
# SniffDL 嗅探浏览器（A17）独立启动（Linux/macOS 开发态）。先启动 SniffDL 内核。
HERE=$(cd "$(dirname "$0")" && pwd)
# 程序目录：源码/便携包 = 上一级；打包后本目录在 SniffDL/_internal/sniff_browser → 再上一级
APP=$(cd "$HERE/.." && pwd)
[ "$(basename "$APP")" = "_internal" ] && APP=$(dirname "$APP")
E=${SNIFFDL_ELECTRON:-}
[ -z "$E" ] && [ -x "$APP/pet_electron/electron" ] && E="$APP/pet_electron/electron"
[ -z "$E" ] && [ -x "$APP/pet_electron/node_modules/electron/dist/electron" ] && E="$APP/pet_electron/node_modules/electron/dist/electron"
[ -z "$E" ] && E=electron
exec "$E" "$HERE" --runtime "$APP/runtime.json" "$@"
