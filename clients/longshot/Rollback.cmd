@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (echo Run Setup.cmd first. & pause & exit /b 1)
"%PY%" -I "%~dp0launcher.py" rollback %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
