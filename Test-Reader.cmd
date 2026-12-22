@echo off
setlocal
call "%~dp0Start-Reader.cmd" --test %*
if errorlevel 1 exit /b %errorlevel%
echo Reader command completed. Screenshots from test runs are in client\apps\desktop\out\reader.
pause
exit /b 0
