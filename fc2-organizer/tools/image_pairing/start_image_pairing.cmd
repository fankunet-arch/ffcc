@echo off
rem FFCC tool launcher (ASCII + CRLF on purpose: cmd.exe mis-parses LF-only files). Uses the Python shipped with FFCC, else py / python.
setlocal
set "HERE=%~dp0"
set "FFCC_PY=%LOCALAPPDATA%\Programs\FFCC\current\runtime\pythonw.exe"
if exist "%FFCC_PY%" goto run_ffcc
where pyw >nul 2>nul
if not errorlevel 1 goto run_pyw
where pythonw >nul 2>nul
if not errorlevel 1 goto run_pythonw
echo Python was not found.
echo Install FFCC first (default folder %LOCALAPPDATA%\Programs\FFCC) or Python 3.10+ (with Pillow).
pause
exit /b 1
:run_ffcc
start "" "%FFCC_PY%" -X utf8 "%HERE%ffcc_image_pairing.py"
exit /b 0
:run_pyw
start "" pyw -3 -X utf8 "%HERE%ffcc_image_pairing.py"
exit /b 0
:run_pythonw
start "" pythonw -X utf8 "%HERE%ffcc_image_pairing.py"
exit /b 0
