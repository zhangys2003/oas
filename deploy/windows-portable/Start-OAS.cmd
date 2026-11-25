@echo off
setlocal
set "backend=%~dp0OnmyojiAutoScript"
set "frontend=%~dp0OASX"
set "python=%backend%\toolkit\python.exe"
set "PATH=%backend%\toolkit\Git\cmd;%backend%\toolkit;%backend%\toolkit\Lib\site-packages\adbutils\binaries;%PATH%"
set "probe=http://127.0.0.1:22288/home/test"

if not exist "%backend%\toolkit\.dependencies-ready" (
    echo Installing bundled Python dependencies...
    "%python%" -m pip --disable-pip-version-check install --no-index --find-links "%~dp0wheels" --force-reinstall pip==23.1.2 wheel==0.40.0
    if errorlevel 1 goto setup_failed
    "%python%" -m pip --disable-pip-version-check install --no-index --find-links "%~dp0wheels" -r "%backend%\requirements.txt"
    if errorlevel 1 goto setup_failed
    "%python%" -m pip --disable-pip-version-check check
    if errorlevel 1 goto setup_failed
    type nul > "%backend%\toolkit\.dependencies-ready"
)
if /i "%~1"=="--setup-only" exit /b 0

curl.exe --noproxy "*" --silent --fail --max-time 2 "%probe%" >nul 2>&1
if not errorlevel 1 goto open_frontend
start "" /D "%backend%" "%backend%\toolkit\pythonw.exe" server.py
for /l %%I in (1,1,45) do (
    curl.exe --noproxy "*" --silent --fail --max-time 2 "%probe%" >nul 2>&1
    if not errorlevel 1 goto open_frontend
    ping.exe -n 2 127.0.0.1 >nul
)
echo OAS did not start. Check "%backend%\log".
goto failed

:setup_failed
echo OAS dependency setup failed.
:failed
if /i not "%~1"=="--setup-only" pause
exit /b 1

:open_frontend
start "" /D "%frontend%" "%frontend%\oasx.exe"
exit /b 0
