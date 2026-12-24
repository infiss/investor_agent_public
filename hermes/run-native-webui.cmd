@echo off
chcp 65001 >nul
"%~dp0..\.venv-demo\Scripts\python.exe" "%~dp0run_native_webui.py"
pause
