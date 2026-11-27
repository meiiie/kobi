@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-CanhNoiLan.ps1" %*
set "CANH_NOI_EXIT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %CANH_NOI_EXIT%
