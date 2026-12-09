@echo off
cd /d "%~dp0"
if not exist "requirements.txt" goto fail
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 goto fail
)
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo Open http://127.0.0.1:8000 in your browser.
.venv\Scripts\python.exe start_server.py
pause
exit /b
:fail
echo Setup failed. Please check Python and network access.
pause
