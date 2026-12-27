@echo off
set PYTHONDONTWRITEBYTECODE=1
setlocal
cd /d "%~dp0"
title Druscodar AI
echo.
echo  ============================================
echo   Druscodar AI - Desktop Version
echo  ============================================
echo.

rem Desktop package ke andar apna Python hai (runtime folder).
rem Laptop par Python alag se install karne ki zaroorat nahi hai.
set "PYCMD="
set "APPFILE="
if exist "runtime\python.exe" if exist "app\app.py" (
  set "PYCMD=runtime\python.exe"
  set "APPFILE=app\app.py"
)
if not defined PYCMD if exist "app\app.py" (
  where py >nul 2>nul && set "PYCMD=py -3"
  if not defined PYCMD where python >nul 2>nul && set "PYCMD=python"
  set "APPFILE=app\app.py"
)
if not defined PYCMD if exist "app.py" (
  where py >nul 2>nul && set "PYCMD=py -3"
  if not defined PYCMD where python >nul 2>nul && set "PYCMD=python"
  set "APPFILE=app.py"
)

if not defined APPFILE (
  echo  ERROR: App ki files nahi mili.
  echo  Zip ko pehle "Extract All" karo, phir extract hue folder ke
  echo  andar START-Druscodar.bat par double-click karo.
  echo  Zip ke andar se seedha chalane par kaam nahi karega.
  echo.
  pause
  exit /b 1
)
if not defined PYCMD (
  echo  ERROR: Python nahi mila.
  echo  Desktop package mein runtime folder hona chahiye tha -
  echo  zip dobara download karke poora extract karo.
  echo.
  pause
  exit /b 1
)

rem Ek hi account: login website se verify hota hai, plan/credits
rem website se aate hain. Local model/terminal yahi laptop par chalte hain.
set "DRUSCODAR_DESKTOP=1"

echo  Druscodar AI start ho raha hai...
echo  Browser 2 second mein khulega: http://127.0.0.1:8765
echo  Website wala hi email-password yahan chalega (ek hi account).
echo  Account nahi hai to Register karo - website par bhi wahi chalega.
echo  Phir Model Setup mein Ollama ke
echo  models khud dikhenge ya API key laga sakte ho.
echo.
echo  Band karne ke liye is window mein Ctrl+C dabao.
echo  Ye kaali window band mat karo jab tak app use kar rahe ho.
echo.
rem Browser khud khulega (koi hidden script nahi chalti)
start "" "http://127.0.0.1:8765"
%PYCMD% "%APPFILE%"

echo.
echo  Druscodar AI band ho gaya.
echo  Agar upar "port pehle se use ho raha hai" aaya hai, to app
echo  pehle se chal raha hai - browser mein http://127.0.0.1:8765 kholo.
pause
