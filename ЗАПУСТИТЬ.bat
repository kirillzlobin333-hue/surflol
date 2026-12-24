@echo off
chcp 65001 >nul 2>&1
cd /d "%~dp0"
if exist "%~dp0run.bat" goto run
echo [!] Файл run.bat не найден рядом с этим файлом.
echo     Распакуйте архив полностью, а не вытаскивайте один файл.
pause
goto :eof
:run
call "%~dp0run.bat"
