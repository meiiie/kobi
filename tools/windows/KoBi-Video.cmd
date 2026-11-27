@echo off
setlocal
title KoBi Video
set "KOBI_ROOT=%~dp0"
if not exist "%KOBI_ROOT%server.mjs" set "KOBI_ROOT=%~dp0..\..\"
set "KOBI_NODE=%KOBI_ROOT%runtime\node.exe"
if not exist "%KOBI_NODE%" set "KOBI_NODE=node.exe"
"%KOBI_NODE%" "%KOBI_ROOT%server.mjs" --open-video
if errorlevel 1 pause
