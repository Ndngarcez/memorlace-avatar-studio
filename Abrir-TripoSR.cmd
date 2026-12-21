@echo off
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0Start-TripoSR.ps1" -OpenBrowser
if errorlevel 1 pause
