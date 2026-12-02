@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul 2>&1
set "PYTHONPATH="
set "PYTHONHOME="
set "PYTHONSTARTUP="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
if exist "%~dp0runtime\python\python.exe" goto launch
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\bootstrap_python.ps1"
if errorlevel 1 goto failed
:launch
"%~dp0runtime\python\python.exe" -E -s -B -X utf8 "%~dp0app\launcher.py" %*
set "CODE=%ERRORLEVEL%"
if not "%CODE%"=="0" if "%~1"=="" pause
exit /b %CODE%
:failed
echo [ERROR] Portable Python setup failed. See data\logs\python-bootstrap.log.
if "%~1"=="" pause
exit /b 1
