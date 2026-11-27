@echo off
setlocal
title KoBi Camera
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\windows\Start-CanhNoiLan.ps1" -OpenViewer -ShowKeys %*
pause
