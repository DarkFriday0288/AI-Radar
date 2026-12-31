@echo off
setlocal
cd /d "%~dp0"
if defined RADAR_PY goto ready
if exist ".venv\Scripts\python.exe" set "RADAR_PY=%~dp0.venv\Scripts\python.exe"
if defined RADAR_PY goto ready
where uv.exe >nul 2>&1
if not errorlevel 1 for /f "delims=" %%P in ('uv --no-python-downloads python find 3.10 2^>nul') do set "RADAR_PY=%%P"
if defined RADAR_PY goto ready
where py.exe >nul 2>&1
if not errorlevel 1 for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "RADAR_PY=%%P"
if defined RADAR_PY goto ready
set "RADAR_PY=python"
:ready
"%RADAR_PY%" -X utf8 -B -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
if errorlevel 1 (
  echo Python 3.10 or newer is required. The saved ai-radar.html can be opened offline.
  pause
  exit /b 1
)
if /i "%~1"=="subscriptions" goto subscriptions
if /i "%~1"=="deepseek" goto deepseek
if /i "%~1"=="check" goto check
if /i "%~1"=="collect" goto collect
if /i "%~1"=="translate" goto translate
if /i "%~1"=="install" goto install
if /i "%~1"=="rescore" goto rescore
if /i "%~1"=="connect" goto connect
if /i "%~1"=="disconnect" goto disconnect
if not "%~1"=="" (
  echo Invalid command. Run run.cmd without arguments for one manual refresh.
  exit /b 2
)
"%RADAR_PY%" -X utf8 -B radar.py --open
if errorlevel 1 pause
exit /b %errorlevel%
:translate
"%RADAR_PY%" -X utf8 -B chinese_reader.py --progress
exit /b %errorlevel%
:collect
"%RADAR_PY%" -X utf8 -B radar.py --progress --chinese
exit /b %errorlevel%
:subscriptions
"%RADAR_PY%" -X utf8 -B subscriptions.py
if errorlevel 1 pause
exit /b %errorlevel%
:deepseek
"%RADAR_PY%" -X utf8 -B deepseek_qa.py
if errorlevel 1 pause
exit /b %errorlevel%
:check
"%RADAR_PY%" -X utf8 -B -m unittest discover -v
exit /b %errorlevel%
:connect
"%RADAR_PY%" -I -X utf8 -B workbench_link.py --install
if errorlevel 1 exit /b 1
if exist "ai-radar.html" start "" "%~dp0ai-radar.html"
exit /b 0
:disconnect
"%RADAR_PY%" -I -X utf8 -B workbench_link.py --remove
exit /b %errorlevel%
:install
"%RADAR_PY%" -X utf8 -B install_model.py
if errorlevel 1 (
  pause
  exit /b 1
)
if not exist "data\state.json" (
  echo Model installed. Run AI Radar to collect and score articles.
  pause
  exit /b 0
)
:rescore
"%RADAR_PY%" -X utf8 -B radar.py --build --summarize --open
if errorlevel 1 pause
exit /b %errorlevel%
