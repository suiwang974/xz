# SniffDL 嗅探浏览器（A17，对标安卓 1DM 内置浏览器）

为什么要它：IDM/扩展只能看到浏览器肯交出来的那部分请求；1DM 能下「IDM 下不了」的页面，是因为它自己就是浏览器——
**看得到页面发出的每一个请求、每一个 Cookie，还能把 m3u8/DASH 分段合起来**。本程序就是 SniffDL 的这一块。

## 功能
- 独立 Electron 窗口：地址栏（回车打开 / 非网址走搜索）+ 页面视图 + 右侧「嗅探到的资源」面板；中文界面，大肥鱼蓝，深浅色（右上 ◐，记住选择）。
- 页面运行在独立会话分区 `persist:sniffdl-browser`（登录状态保留在本程序里，不影响主程序）。`session.webRequest` 记录页面视图的全部请求：
  URL、方法、请求头（含 Cookie/Referer/UA）、响应头、Content-Type、大小（Content-Range 总长优先）、POST 请求体、302 跳转链。
- 识别：视频 / 音频 / M3U8 / DASH(mpd) / 分段流 / 附件（Content-Disposition、压缩包/安装包/文档后缀或类型、≥2MB 的未知二进制）。
- 去重：按页面分组；同址不同 `range/bytes/_/t` 参数视为一条；m3u8 自动拉清单正文解析，**子码率列表、密钥、分段全部折进主列表**；
  没有清单的分段（MSE 播放器用 JS 逐段 fetch、`<video src=blob:>`）按「同目录同后缀」合成一条「分段流」，按序号排序。
- 页面自己触发的下载（附件、POST 表单、302 跳到文件）被拦下（不让 Chromium 存盘），列进面板。
- 「用 SniffDL 下载」/「全部下载」：经内核 RPC `sniffdl.task.add` 推送，带 Cookie（会话 Cookie 罐优先，其次抓到的请求头）、Referer、UA、
  Authorization/Origin（若有）、POST 体与 Content-Type；跳转类推跳转链起点，由内核自己跟。
  - m3u8/mpd → 内核内置 hls 模块分段下载合并（含 AES-128）；清单地址不以 `.m3u8` 结尾时经本机 127.0.0.1 转发（把相对地址改成绝对）。
  - 分段流 → 合成点播 m3u8（本机转发）→ 同样交内核合并。
- 界面里 Cookie/Authorization 只显示长度，不明文回显。UA 去掉了 Electron 默认带的程序名（中文会让内核按 latin-1 发头时报错）和 `Electron/` 标记。

## 启动
- Windows：先启动 SniffDL，再双击 `启动嗅探浏览器.bat`（找 `..\pet_electron\electron.exe`，或环境变量 `SNIFFDL_ELECTRON`）。
- 开发态：`sh sniff_browser/start_sniff_browser.sh`
- 参数：`--runtime <runtime.json>`（默认 程序目录/runtime.json）`--core-port N --core-token T`（直接指定内核）`--outdir 目录`
  `--theme dark|light|system` `--partition 名` `--user-data 目录`（测试隔离）`--url 起始网址`。

## 入口（已接线，11-15）
- 托盘菜单「打开嗅探浏览器」（在「从剪贴板导入」之后；主窗缩托盘时也能用）。
- 设置 → 工具与诊断 → 第一行「打开嗅探浏览器」：经 `sniffdlHost.openSniffBrowser(url?)`（preload 暴露，返回 `{ok, pid, dir}`）。
  网页界面 / pywebview 形态没有这个能力 → 按钮禁用，说明「只在桌面版里可用」。
- 宿主 `pet_electron/app/main.js` 的 `openSniffBrowser()`：`spawn(process.execPath, [dir, '--runtime', RUNTIME, (--no-sandbox), (--url U)], {detached:true})`。
  用宿主自己的 Electron（打包后 = `SniffDL/pet_electron/electron.exe`，带 default_app，能跑目录参数），不另找 Electron。
  重复点击：本程序的单实例锁把已开窗口拉到前台（带 `--url` 时在已开窗口里打开）。宿主退出时一并关掉它拉起的嗅探浏览器。
  `SNIFFDL_SNIFF_ARGS='["--user-data","…"]'` 追加参数（测试隔离用）；`SNIFFDL_SNIFF_BROWSER_DIR` 覆盖目录。

## 打包后的位置（PyInstaller 6 onedir）
```
SniffDL/SniffDL.exe
SniffDL/_internal/sniff_browser/…     ← SniffDL.spec datas（整目录，~80 KB 纯脚本）
SniffDL/_internal/ui/…
SniffDL/pet_electron/electron.exe      ← 便携包另放（不归 PyInstaller）
SniffDL/pet_electron/app/main.js       ← 宿主，V3 = app/../.. = SniffDL/
```
宿主 `findSniffBrowser()` 依次找：`$SNIFFDL_SNIFF_BROWSER_DIR` → `V3/sniff_browser`（源码/便携）→ `V3/_internal/sniff_browser`（冻结）
→ `resources/../../_internal/sniff_browser`；界面 `ui/` 同样先程序目录再 `_internal`。本程序在 `_internal` 下时把上一级当程序目录
（默认 `runtime.json`、托盘图标）。`SniffDL.exe --selftest` 有两项：「嗅探浏览器可被宿主找到（8 个文件）」（必过）、
「嗅探浏览器运行时 pet_electron/electron」（建议项，exe 单独构建时还没放 pet_electron，只警告）。

## 证书
正常使用照常校验证书（自签/过期证书的站打不开，面板不记任何东西）。只有**同时**有环境变量 `SNIFFDL_SNIFF_TEST=1` 和参数
`--test-insecure-localhost` 时才放行自签证书，且只对 127.x / localhost / ::1（`setCertificateVerifyProc` + 清单拉取的 https 模块）。托盘/设置页/bat 都不带。

## 测试
- `python3 tests/sniff_browser_test.py --https`：同一批页面改由本机自签 TLS 服务器提供（Cookie 带 Secure），先验非测试模式被拒、
  测试模式也不放行非本机域名（`--host-resolver-rules` 把 sniff-fake.test 映射到本机），再跑全套 + sha256（33 断言，截图 `sniff_browser_https_*.png`）
- 宿主入口：`tests/host_electron_test.py`（S1–S15：托盘真点击/设置页按钮/关窗即退/宿主退出一起关/深浅色入口截图）、`tests/host_tray_test.py`
- 打包布局：`tests/host_frozen_layout_test.py`（摆 onedir 目录跑真宿主；`SDL_FROZEN_DIST=<dist/SniffDL>` 用真 PyInstaller 产物 + 产物内核）、
  `tests/pack_selftest_test.py` 第 15 节
- `node tests/sniff_browser_unit.js`（分类/去重/折叠/合成清单，22 断言）
- `sh tests/host_xvfb.sh && PATH=/workspace/work/sdl/speed/tools:$PATH python3 tests/sniff_browser_test.py`
  （真 Electron + 真内核 + 本地造页：Cookie 视频、Referer+AES-128 的 HLS、MSE 分段、POST 附件、302 下载；22 断言，含 sha256 与深浅色截图
  `docs/host_shots/sniff_browser_dark.png` / `sniff_browser_light.png`）
