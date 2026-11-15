#!/bin/sh
# SniffDL 嗅探浏览器（A17）独立启动（Linux/macOS 开发态）。先启动 SniffDL 内核。
HERE=$(cd "$(dirname "$0")" && pwd)
E=${SNIFFDL_ELECTRON:-}
[ -z "$E" ] && [ -x "$HERE/../pet_electron/electron" ] && E="$HERE/../pet_electron/electron"
[ -z "$E" ] && [ -x "$HERE/../pet_electron/node_modules/electron/dist/electron" ] && E="$HERE/../pet_electron/node_modules/electron/dist/electron"
[ -z "$E" ] && E=electron
exec "$E" "$HERE" --runtime "$HERE/../runtime.json" "$@"
