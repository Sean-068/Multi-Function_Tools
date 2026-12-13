@echo off
rem ---------------------------------------------------------------
rem  Toolbox launcher.
rem  IMPORTANT: this file is intentionally ASCII-only.
rem  cmd.exe parses a .bat using the *console* codepage; UTF-8 Chinese
rem  text here gets mis-split (e.g. "echo" becomes "ho") and the whole
rem  script breaks. All Chinese guidance is printed by run.py instead,
rem  which uses the Windows Unicode console API and is safe.
rem ---------------------------------------------------------------
title Toolbox
cd /d "%~dp0"

echo ============================================
echo   Toolbox - video parser + footprint maker
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 goto nopython

python run.py
set RC=%ERRORLEVEL%
echo.
if not "%RC%"=="0" goto failed
echo [ok] Service stopped.
goto end

:failed
echo [error] Startup failed, exit code %RC%.
echo    Common cause: port 8766 is used by another program.
echo    Fix: run stop.bat, or: set TOOLBOX_PORT=8770 ^&^& python run.py
goto end

:nopython
echo [error] Python not found in PATH.
echo    Install Python 3.11+ or add it to PATH.

:end
echo.
pause
