@echo off
setlocal
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0Test-CanhNoiIpa.ps1" %*
set "CANH_NOI_EXIT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %CANH_NOI_EXIT%
