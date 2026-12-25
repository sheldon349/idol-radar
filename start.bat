@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
where py >nul 2>nul
if errorlevel 1 (python -m radar --host 0.0.0.0) else (py -3 -m radar --host 0.0.0.0)
pause
