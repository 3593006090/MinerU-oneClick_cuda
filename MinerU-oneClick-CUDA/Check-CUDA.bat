@echo off
rem ===========================================================================
rem  MinerU GPU - CUDA diagnostic (pure ASCII on purpose, see Start-MinerU_gpu.bat)
rem
rem  Prints: deployment profile, GPU name / VRAM / driver, driver CUDA ceiling,
rem  PyTorch build, torch.cuda availability, LMDeploy / ONNX providers, and a
rem  real 2048x2048 GPU matmul that proves the CUDA path actually computes.
rem
rem  Read-only: it never installs, downloads or changes any configuration.
rem ===========================================================================

chcp 65001 >nul 2>&1
setlocal
cd /d "%~dp0"

set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONPATH="
set "PYTHONHOME="

if not exist "%~dp0runtime\python\python.exe" (
  echo.
  echo   [ERROR] Bundled Python runtime is missing.
  echo           Run Start-MinerU_gpu.bat once; it downloads the runtime first.
  echo.
  pause
  endlocal
  exit /b 1
)

"%~dp0runtime\python\python.exe" "%~dp0app\gpu.py" --report --bench
set "CODE=%ERRORLEVEL%"
echo.
pause
endlocal
exit /b %CODE%
