@echo off
chcp 936 >nul
setlocal
cd /d "%~dp0"
title GH 雷达

echo.
echo   GH 雷达 · 正在启动
echo   --------------------------------------------------
echo.

rem 已经开着一个的话，直接把界面叫出来，不再开第二个
netstat -ano | findstr /c:":8899" | findstr /i "LISTENING" >nul 2>nul
if not errorlevel 1 (
  echo   检测到已经在运行，直接打开界面……
  start "" "http://127.0.0.1:8899/index.html"
  exit /b 0
)

if not exist "app.py" (
  echo   找不到 app.py，改为打开网页版。
  start "" "index.html"
  exit /b 0
)

where pythonw >nul 2>nul
if not errorlevel 1 (
  echo   启动独立窗口……（首次打开约 10-60 秒，界面会自己弹出来）
  start "" pythonw "app.py"
  exit /b 0
)

where python >nul 2>nul
if not errorlevel 1 (
  echo   启动中……（会留一个日志窗口，关掉它就等于退出）
  start "" python "app.py"
  exit /b 0
)

where py >nul 2>nul
if not errorlevel 1 (
  echo   启动中……（py 启动器）
  start "" py -3 "app.py"
  exit /b 0
)

echo   这台机器没装 Python，改为打开网页版。
echo   网页版能看约 700 个项目、能在线翻译，但没有本地缓存和定时刷新。
echo   想要完整功能，装 Python 3.9+ 后再双击本文件：https://www.python.org/downloads/
echo.
start "" "index.html"
exit /b 0
