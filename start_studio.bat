@echo off
rem GolpoGraph Voice Studio launcher. Extra arguments are passed through:
rem   start_studio.bat --demo     try the UI offline with a fake engine (no GPU)
rem   start_studio.bat --lan      let a phone on the same Wi-Fi open the studio
cd /d "%~dp0"
python -m golpograph %*
if errorlevel 1 pause
