@echo off
setlocal
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    py -3 -m venv "%~dp0.venv"
    if errorlevel 1 exit /b 1
)
"%PYTHON%" -m pip install -r "%~dp0requirements.txt"
exit /b %errorlevel%