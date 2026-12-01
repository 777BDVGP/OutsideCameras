@echo off
rem Builds OutsideCameras.exe into the "dist" folder.
cd /d "%~dp0"
python -m PyInstaller --noconfirm --onefile --windowed --name OutsideCameras --hidden-import pystray._win32 --distpath dist --workpath build --specpath build --icon ..\src\camera.ico src\camviewer.py
pause
