@echo off
if exist "%~dp0runtime\windows\python.exe" goto portable
python "%~dp0main.py" %*
exit /b %errorlevel%

:portable
"%~dp0runtime\windows\python.exe" "%~dp0main.py" %*
exit /b %errorlevel%
