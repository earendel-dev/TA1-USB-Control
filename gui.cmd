@echo off
if exist "%~dp0runtime\windows\pythonw.exe" goto portable
call "%~dp0ta1.cmd" %* gui
exit /b %errorlevel%

:portable
start "" "%~dp0runtime\windows\pythonw.exe" "%~dp0main.py" %* gui
exit /b %errorlevel%
