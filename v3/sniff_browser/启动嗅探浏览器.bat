@echo off
chcp 65001 >nul
rem SniffDL 嗅探浏览器（A17）独立启动。先启动 SniffDL（内核写 runtime.json），再双击本文件。
setlocal
set "HERE=%~dp0"
set "E=%SNIFFDL_ELECTRON%"
if "%E%"=="" if exist "%HERE%..\pet_electron\electron.exe" set "E=%HERE%..\pet_electron\electron.exe"
if "%E%"=="" if exist "%HERE%..\pet_electron\node_modules\electron\dist\electron.exe" set "E=%HERE%..\pet_electron\node_modules\electron\dist\electron.exe"
if "%E%"=="" (
  echo 没找到 Electron 运行环境（pet_electron\electron.exe）。请设置 SNIFFDL_ELECTRON 指向 electron.exe。
  pause
  exit /b 1
)
start "" "%E%" "%HERE%." --runtime "%HERE%..\runtime.json" %*
