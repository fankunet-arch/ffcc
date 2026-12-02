@echo off
rem FFCC 脏数据修复工具：优先用 FFCC 安装目录自带的 Python（带 Pillow，能识别图片内容），其次用系统的 py / python。
chcp 65001 >nul
set "HERE=%~dp0"
set "FFCC_PY=%LOCALAPPDATA%\Programs\FFCC\current\runtime\pythonw.exe"
if exist "%FFCC_PY%" (
  start "" "%FFCC_PY%" -X utf8 "%HERE%ffcc_dirty_repair.py"
  exit /b 0
)
where pyw >nul 2>nul && (start "" pyw -3 -X utf8 "%HERE%ffcc_dirty_repair.py" & exit /b 0)
where pythonw >nul 2>nul && (start "" pythonw -X utf8 "%HERE%ffcc_dirty_repair.py" & exit /b 0)
echo 没有找到 Python。请先安装 FFCC（默认安装在 %LOCALAPPDATA%\Programs\FFCC），或安装 Python 3.10+（识别图片内容还需要 Pillow）。
pause
