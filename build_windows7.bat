@echo off
title Build Standalone Windows 7 EXE
echo ==========================================================
echo  Building Standalone LabelInvoiceCropper.exe (Windows 7+)
echo ==========================================================
echo.
echo NOTE: For Windows 7 compatibility, run this script using
echo       Python 3.8.10 (32-bit x86 works on ALL Windows 7 PCs;
echo       64-bit x64 works on 64-bit Windows 7/8/10/11).
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python 3.8.10 was not found in PATH.
    echo Download: https://www.python.org/downloads/release/python-3810/
    echo Check "Add Python 3.8 to PATH" during installation.
    pause
    exit /b 1
)

python --version
for /f %%i in ('python -c "import struct; print(struct.calcsize('P')*8)"') do set PYBITS=%%i
echo Detected Python architecture: %PYBITS%-bit
echo.

python -m pip install --upgrade pip==24.0
if "%PYBITS%"=="32" (
    echo Installing 32-bit Windows 7 compatible dependencies...
    python -m pip install PyMuPDF==1.24.11 PyQt5==5.15.2 pyinstaller==5.13.2
) else (
    echo Installing 64-bit Windows 7 compatible dependencies...
    python -m pip install -r requirements-win7.txt
)
if %errorlevel% neq 0 (
    echo [ERROR] Dependency installation failed.
    pause
    exit /b 1
)

echo.
echo Running automated PDF ^& Image Generator tests...
python test_engine.py
if %errorlevel% neq 0 (
    echo [ERROR] PDF engine tests failed.
    pause
    exit /b 1
)
python test_image_gen.py
if %errorlevel% neq 0 (
    echo [ERROR] Image generator tests failed.
    pause
    exit /b 1
)

echo.
echo Cleaning old build folders...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo.
echo Compiling single-file GUI executable with PyInstaller...
python -m PyInstaller --clean --noconfirm LabelInvoiceCropper.spec
if %errorlevel% neq 0 (
    echo [ERROR] PyInstaller build failed.
    pause
    exit /b 1
)

if not exist dist\LabelInvoiceCropper.exe (
    echo [ERROR] dist\LabelInvoiceCropper.exe was not created.
    pause
    exit /b 1
)

echo.
echo ==========================================================
echo  BUILD SUCCESS!
echo  Your portable EXE is ready at:
echo    dist\LabelInvoiceCropper.exe
echo ==========================================================
pause
