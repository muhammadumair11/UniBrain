@echo off
setlocal
cd /d "%~dp0"
set "UNIBRAIN_UV=uv"
where uv >nul 2>nul
if errorlevel 1 (
  set "UV_UNMANAGED_INSTALL=%CD%\.brain-uv"
  powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/0.13.11/install.ps1 | iex"
  if errorlevel 1 exit /b 1
  set "UNIBRAIN_UV=%CD%\.brain-uv\uv.exe"
)
set "UV_PROJECT_ENVIRONMENT=%CD%\.brain-runtime"
"%UNIBRAIN_UV%" sync --no-dev --extra mcp --extra meaning
if errorlevel 1 exit /b 1
if "%~1"=="" (
  echo UniBrain is installed. Open your AI client in this folder and ask it to set up UniBrain.
  echo It runs UniBrain as: %CD%\.brain-runtime\Scripts\unibrain.exe setup_status
) else (
  "%UNIBRAIN_UV%" run --no-sync unibrain setup %*
)
exit /b %ERRORLEVEL%
