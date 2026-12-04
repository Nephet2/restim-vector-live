@echo off
setlocal
cd /d "%~dp0"
python -I "%~dp0tools\pawprints_probe.py"
pause
