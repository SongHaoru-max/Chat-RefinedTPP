@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" tools\bootstrap.py backup %*
  goto done
)
where py >nul 2>&1
if not errorlevel 1 (
  py -3 tools\bootstrap.py backup %*
  goto done
)
where python >nul 2>&1
if not errorlevel 1 (
  python tools\bootstrap.py backup %*
  goto done
)
echo Python was not found. Install Python 3.12 or newer, then run setup.bat.
exit /b 1
:done
set "RTP_RESULT=%errorlevel%"
pause
exit /b %RTP_RESULT%
