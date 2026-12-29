@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>nul && set "PY=python"
if not defined PY goto nopy
%PY% -m radar --host 0.0.0.0 --open %*
if %errorlevel%==3 goto twice
pause
exit /b

:twice
ping -n 6 127.0.0.1 >nul
exit /b

:nopy
type radar\nopy.txt
pause
