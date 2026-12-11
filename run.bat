@echo off
REM myAISky - start the FastAPI backend (backend/main.py)
REM Usage: run.bat          -> http://127.0.0.1:8000
REM        run.bat sandbox  -> listen on 0.0.0.0:8000 (external access)
setlocal
cd /d "%~dp0"

set HOST=127.0.0.1
set RELOAD=--reload
if /i "%~1"=="sandbox" (
    set HOST=0.0.0.0
    set RELOAD=
)

REM Prefer the Python launcher (py); fall back to python
where py >nul 2>nul && (set PY=py) || (set PY=python)

echo ============================================================
echo  myAISky server
echo  Dashboard : http://127.0.0.1:8000
echo  API docs  : http://127.0.0.1:8000/docs
echo  Stop      : Ctrl+C
echo ============================================================

%PY% -m uvicorn backend.main:app %RELOAD% --host %HOST% --port 8000

endlocal
