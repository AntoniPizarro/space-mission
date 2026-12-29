@echo off
setlocal
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo Ejecuta primero install_requirements.cmd. 1>&2
    exit /b 1
)
"%PYTHON%" "%~dp0server.py"
exit /b %errorlevel%