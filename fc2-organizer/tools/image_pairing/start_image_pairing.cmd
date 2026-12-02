@echo off
rem FFCC 图片配对小工具：优先用 FFCC 安装目录自带的 Python（不需要另外装 Python），其次用系统的 py / python。
chcp 65001 >nul
set "HERE=%~dp0"
set "FFCC_PY=%LOCALAPPDATA%\Programs\FFCC\current\runtime\pythonw.exe"
if exist "%FFCC_PY%" (
  start "" "%FFCC_PY%" -X utf8 "%HERE%ffcc_image_pairing.py"
  exit /b 0
)
where pyw >nul 2>nul && (start "" pyw -3 -X utf8 "%HERE%ffcc_image_pairing.py" & exit /b 0)
where pythonw >nul 2>nul && (start "" pythonw -X utf8 "%HERE%ffcc_image_pairing.py" & exit /b 0)
echo 没有找到 Python。请先安装 FFCC（默认安装在 %LOCALAPPDATA%\Programs\FFCC），或安装 Python 3.10+。
pause
