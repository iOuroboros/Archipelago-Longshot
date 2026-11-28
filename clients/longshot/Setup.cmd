@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
where git >nul 2>nul || (echo Install Git for Windows first. & pause & exit /b 1)
if not exist "%PY%" py -3.12 -m venv "%~dp0.venv"
if not exist "%PY%" (echo Install desktop Python 3.12 x64 with the py launcher. & pause & exit /b 1)
"%PY%" -m pip install --disable-pip-version-check -r "%~dp0requirements.txt"
if errorlevel 1 (pause & exit /b 1)
if not exist "%PY%" (echo Run Setup.cmd first. & pause & exit /b 1)
"%PY%" -I "%~dp0launcher.py" setup %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
