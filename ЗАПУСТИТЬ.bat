@echo off
cd /d "%~dp0"
if exist "%~dp0surflol.exe" goto exe
if not exist "%~dp0launch.py" goto nofiles
py -3 launch.py
if errorlevel 9009 python launch.py
if errorlevel 9009 python3 launch.py
if errorlevel 9009 echo Python 3.9+ not found. Install it from https://python.org
pause
goto :eof
:exe
"%~dp0surflol.exe"
goto :eof
:nofiles
echo Program files not found. Please EXTRACT the archive fully first.
pause
