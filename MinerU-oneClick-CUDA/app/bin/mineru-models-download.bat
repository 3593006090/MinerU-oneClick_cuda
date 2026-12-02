@echo off
setlocal DisableDelayedExpansion
"%~dp0..\..\Start-MinerU-CUDA.bat" --run mineru-models-download %*
