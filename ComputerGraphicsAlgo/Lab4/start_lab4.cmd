@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if exist "..\runtime\python.exe" (
    "..\runtime\python.exe" "spectral_lab4\__main__.py" %*
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m spectral_lab4 %*
) else (
    python -m spectral_lab4 %*
)
set "LAB4_EXIT_CODE=%ERRORLEVEL%"
if not "%LAB4_EXIT_CODE%"=="0" pause
exit /b %LAB4_EXIT_CODE%
