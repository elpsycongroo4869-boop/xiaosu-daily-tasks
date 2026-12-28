@echo off
setlocal
cd /d "%~dp0"
where pyw >nul 2>&1
if %errorlevel%==0 (
  start "" pyw -3 -B "%~dp0board.py"
) else (
  py -3 -B "%~dp0board.py"
)
