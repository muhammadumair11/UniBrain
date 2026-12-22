@echo off
cd /d "%~dp0"
if exist ".brain-runtime\Scripts\unibrain.exe" (
  ".brain-runtime\Scripts\unibrain.exe" dashboard open --city
) else (
  uv run unibrain dashboard open --city
)
if errorlevel 1 pause
