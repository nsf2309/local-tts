@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Qwen3-TTS Studio

if not exist "logs" mkdir "logs"

set "PYEXE="
if exist ".venv\Scripts\python.exe" set "PYEXE=.venv\Scripts\python.exe"
if defined PYEXE goto launch

py -3.12 -c "import sys" 1>nul 2>nul
if not errorlevel 1 set "PYEXE=py -3.12"
if defined PYEXE goto launch

py -3.11 -c "import sys" 1>nul 2>nul
if not errorlevel 1 set "PYEXE=py -3.11"
if defined PYEXE goto launch

py -3.10 -c "import sys" 1>nul 2>nul
if not errorlevel 1 set "PYEXE=py -3.10"
if defined PYEXE goto launch

python -c "import sys" 1>nul 2>nul
if not errorlevel 1 set "PYEXE=python"
if defined PYEXE goto launch

echo.
echo  [X] Python not found.
echo      1. Install Python 3.10 - 3.12 from https://www.python.org/downloads/
echo      2. Tick "Add python.exe to PATH" during setup
echo      3. Run this file again
echo.
echo      Optional (faster): winget install astral-sh.uv
echo.
pause
exit /b 1

:launch
%PYEXE% bootstrap.py %*
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" exit /b 0
echo.
echo  [X] exit code %RC%  --  see logs\start.log
pause
exit /b %RC%
