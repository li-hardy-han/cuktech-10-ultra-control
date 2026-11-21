@echo off
rem Build a single-file exe. UI needs the WebView2 runtime (bundled with Win10/11).
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
python -m PyInstaller --noconfirm --onefile --windowed --name Cuktech10U --icon "assets/cuktech.ico" --add-data "app/ui;app/ui" --add-data "assets;assets" --hidden-import winrt.windows.devices.radios --hidden-import winrt.windows.devices.bluetooth --hidden-import state --hidden-import state_protocol_v2 --hidden-import webview.platforms.edgechromium --hidden-import pystray._win32 --hidden-import PIL.Image main.py
if errorlevel 1 goto fail
echo.
echo Done: dist\Cuktech10U.exe  (put config.json next to the exe)
pause
exit /b 0

:fail
echo.
echo Build failed - see the errors above.
pause
exit /b 1
