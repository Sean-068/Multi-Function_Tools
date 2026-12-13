@echo off
rem Stop the toolbox service. ASCII-only on purpose (see run.bat header).
title Stop Toolbox
cd /d "%~dp0"

set PORT=8766
if exist "data\port.txt" set /p PORT=<"data\port.txt"

echo Checking port %PORT% ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=(Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue).OwningProcess; if(-not $p){ 'Port %PORT% is free - nothing to stop.' } else { $n=(Get-Process -Id $p -ErrorAction SilentlyContinue).ProcessName; if($n -like 'python*'){ Stop-Process -Id $p -Force; 'Stopped PID ' + $p + ' (' + $n + ')' } else { 'Port %PORT% is held by ' + $n + ', not a python process - skipped.' } }"

echo.
pause
