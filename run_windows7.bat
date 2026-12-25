@echo off
title Flipkart ^& Amazon PDF Label / Invoice Cropper
echo Starting PDF Label ^& Invoice Cropper...
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python 3.8.10 was not found in PATH.
    echo Please install Python 3.8.10 for Windows 7 and check "Add Python 3.8 to PATH".
    echo Download: https://www.python.org/downloads/release/python-3810/
    pause
    exit /b 1
)

python -c "import fitz, PyQt5.QtWidgets" >nul 2>nul
if %errorlevel% neq 0 (
    for /f %%i in ('python -c "import struct; print(struct.calcsize('P')*8)"') do set PYBITS=%%i
    echo Installing PyMuPDF ^& PyQt5 ^(first-time setup^)...
    if "%PYBITS%"=="32" (
        python -m pip install PyMuPDF==1.24.11 PyQt5==5.15.2
    ) else (
        python -m pip install PyMuPDF==1.24.11 PyQt5==5.15.10
    )
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to install dependencies.
        pause
        exit /b 1
    )
)

start "" pythonw main.py
exit /b 0
