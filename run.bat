@echo off
rem Start the app from source (Python 3.12 + bleak pywebview pystray pillow).
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
python main.py
if errorlevel 1 pause
