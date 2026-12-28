@echo off
chcp 65001 >nul
title SGHIR BOT
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo   Python is not installed.
  echo   Install it from https://www.python.org/downloads/
  echo   IMPORTANT: tick "Add python.exe to PATH" during setup.
  echo.
  echo   ماكاينش Python. سطّبو من https://www.python.org/downloads/ و عيّر على
  echo   "Add python.exe to PATH" قبل ما تكمل التسطيب، من بعد عاود ضغط على هاد الملف.
  echo.
  pause
  exit /b 1
)

echo.
echo   Checking yt-dlp ...
python -m pip install --quiet --upgrade yt-dlp

echo.
echo   Starting SGHIR BOT ...
echo   The page opens by itself. To stop it, close this window.
echo.
python "%~dp0sghir_bot.py"

pause
