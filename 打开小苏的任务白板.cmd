@echo off
setlocal
cd /d "%~dp0"
where pyw >nul 2>&1
if %errorlevel%==0 (
  start "" pyw -3 -B -X utf8 "%~dp0board.py"
  exit /b 0
)
where py >nul 2>&1
if %errorlevel%==0 (
  py -3 -B -X utf8 "%~dp0board.py"
  exit /b %errorlevel%
)
where python >nul 2>&1
if %errorlevel%==0 (
  python -B -X utf8 "%~dp0board.py"
  exit /b %errorlevel%
)
echo 未找到 Python 3.11+，请先安装官方 Python（勾选 Add to PATH / py launcher）。
pause
