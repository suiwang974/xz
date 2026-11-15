@echo off
chcp 65001 >nul
rem SniffDL 嗅探浏览器（A17）独立启动。先启动 SniffDL（内核写 runtime.json），再双击本文件。
setlocal
set "HERE=%~dp0"
rem 程序目录：源码/便携包 = 上一级；打包后本目录在 SniffDL\_internal\sniff_browser → 再上一级
set "APP=%HERE%.."
for %%I in ("%HERE%..") do if /i "%%~nxI"=="_internal" set "APP=%HERE%..\.."
set "E=%SNIFFDL_ELECTRON%"
if "%E%"=="" if exist "%APP%\pet_electron\electron.exe" set "E=%APP%\pet_electron\electron.exe"
if "%E%"=="" if exist "%APP%\pet_electron\node_modules\electron\dist\electron.exe" set "E=%APP%\pet_electron\node_modules\electron\dist\electron.exe"
if "%E%"=="" (
  echo 没找到 Electron 运行环境（pet_electron\electron.exe）。请设置 SNIFFDL_ELECTRON 指向 electron.exe。
  pause
  exit /b 1
)
start "" "%E%" "%HERE%." --runtime "%APP%\runtime.json" %*
