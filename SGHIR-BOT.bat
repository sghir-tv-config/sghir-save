@echo off
chcp 65001 >nul
title SGHIR BOT
cd /d "%~dp0"

if not exist "%~dp0sghir_bot.py" (
  echo.
  echo   sghir_bot.py is missing from this folder.
  echo   ملف sghir_bot.py ما كاينش فهاد المجلد. حط الملفين (SGHIR-BOT.bat و sghir_bot.py) فنفس المجلد.
  echo.
  pause
  exit /b 1
)

set "PY="
py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY python3 -c "import sys" >nul 2>nul && set "PY=python3"

if not defined PY (
  echo.
  echo   Python is not installed.
  echo   1^) Open https://www.python.org/downloads/  and install it.
  echo   2^) IMPORTANT: tick "Add python.exe to PATH" in the installer.
  echo   3^) Then double-click SGHIR-BOT.bat again.
  echo.
  echo   ماكاينش Python. سطّبو من https://www.python.org/downloads/
  echo   و عيّر على "Add python.exe to PATH" قبل ما تكمل، من بعد عاود ضغط على هاد الملف.
  echo.
  pause
  exit /b 1
)

echo.
echo   SGHIR BOT starts with: %PY%
echo   (the first time it may install yt-dlp by itself, give it a minute)
echo.

%PY% "%~dp0sghir_bot.py"

echo.
echo   The bot stopped. If there is a message above, send a photo of this window.
echo   إلا وقف و كاين شي رسالة فوق، صوّر هاد الشاشة و صيفطها.
echo.
pause
