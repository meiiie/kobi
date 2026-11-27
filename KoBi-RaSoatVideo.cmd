@echo off
setlocal
"%~dp0.local\analysis-venv\Scripts\python.exe" "%~dp0tools\track_crib_video.py" --view %*
if errorlevel 1 pause
