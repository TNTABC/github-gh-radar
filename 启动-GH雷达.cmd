@echo off
setlocal
cd /d "%~dp0"

rem ------------------------------------------------------------------
rem  GH Radar launcher
rem  1) pythonw  -> native window, no console
rem  2) python   -> same, with console (so you can see errors)
rem  3) no python-> open index.html in your browser (online mode)
rem ------------------------------------------------------------------

where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw "app.py"
  exit /b 0
)

where python >nul 2>nul
if %errorlevel%==0 (
  python "app.py"
  exit /b 0
)

where py >nul 2>nul
if %errorlevel%==0 (
  py -3 "app.py"
  exit /b 0
)

echo.
echo  [GH Radar] Python was not found on this machine.
echo  [GH Radar] Opening the static page in your browser instead.
echo  [GH Radar] Online translation still works; the local data server does not.
echo.
start "" "index.html"
