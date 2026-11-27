@echo off
setlocal
title KoBi Setup
:menu
echo.
echo KOBI SETUP
echo 1. Phan tich video tren PC
echo 2. Chay may chu trong mang nha
echo 3. Tao ho so iPhone va xem khoa truy cap
echo 4. Kiem tra IPA truoc khi ky va cai
echo 5. Mo huong dan cai dat
echo Q. Thoat
choice /C 12345Q /N /M "Chon: "
if errorlevel 6 exit /b 0
if errorlevel 5 (
  start "" "%~dp0docs\windows-install.md"
  goto menu
)
if errorlevel 4 (
  call "%~dp0tools\windows\Kiem-tra-IPA.cmd"
  goto menu
)
if errorlevel 3 (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\windows\Start-CanhNoiLan.ps1" -PrepareOnly -ShowKeys
  goto menu
)
if errorlevel 2 (
  call "%~dp0tools\windows\CanhNoi-LAN.cmd"
  goto menu
)
if errorlevel 1 (
  call "%~dp0tools\windows\KoBi-Video.cmd"
  goto menu
)
exit /b 1
