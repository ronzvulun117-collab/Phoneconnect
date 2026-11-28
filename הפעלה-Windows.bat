@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul && (py phonecast.py) || (python phonecast.py)
if errorlevel 1 (
  echo.
  echo Python is not installed. Get it from https://www.python.org/downloads/  (check "Add to PATH"^)
  pause
)
