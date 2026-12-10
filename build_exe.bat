@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   PeekRead 打包脚本
echo ============================================
echo.

echo [1/3] 检查 Python
set "PY=python"
where python >nul 2>nul
if errorlevel 1 goto :nopython

echo [2/3] 检查依赖
%PY% -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :fail

echo [3/3] 打包单文件 EXE
%PY% -m PyInstaller --noconfirm --clean --onefile --noconsole --name PeekRead --icon peekread.ico --add-data "peekread.ico;." peekread.py
if errorlevel 1 goto :fail

echo.
echo 打包完成: dist\PeekRead.exe
echo 把 exe 复制到任意目录双击即可运行，配置会生成在 exe 同目录。
echo.
pause
exit /b 0

:nopython
echo.
echo [错误] 没找到 python，请先安装 Python 3.9+ 并勾选 "Add to PATH"
echo.
pause
exit /b 1

:fail
echo.
echo [错误] 上一步执行失败，请查看上方输出
echo.
pause
exit /b 1
