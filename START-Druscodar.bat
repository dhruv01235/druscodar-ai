@echo off
setlocal
cd /d "%~dp0"
title Druscodar AI
echo.
echo  Druscodar AI start ho raha hai...
echo.

if not exist "app.py" (
  echo  ERROR: app.py nahi mila.
  echo  Zip ko pehle Extract karo, phir extract hue folder ke andar
  echo  START-Druscodar.bat par double-click karo.
  echo.
  pause
  exit /b 1
)

set "PYCMD="
where py >nul 2>nul && set "PYCMD=py -3"
if not defined PYCMD where python >nul 2>nul && set "PYCMD=python"

if not defined PYCMD (
  echo  ERROR: Python nahi mila.
  echo.
  echo  1. https://www.python.org/downloads/ se Python install karo
  echo  2. Install karte time "Add Python to PATH" par tick zaroor karo
  echo  3. Phir is file par dobara double-click karo
  echo.
  start "" "https://www.python.org/downloads/"
  pause
  exit /b 1
)

echo  Browser 2 second mein khulega: http://127.0.0.1:8765
echo  Band karne ke liye is window mein Ctrl+C dabao.
echo.
start "" powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:8765'"
%PYCMD% app.py

echo.
echo  Druscodar AI band ho gaya.
echo  Agar upar "address already in use" aaya hai, to Druscodar AI pehle se
echo  chal raha hai - browser mein http://127.0.0.1:8765 kholo.
pause
