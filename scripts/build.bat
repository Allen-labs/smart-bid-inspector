@echo off
rem Windows 便捷入口：真正的逻辑在同名的 Python 脚本里，Linux 与 macOS 直接运行 python scripts/build.py
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY if exist "%LOCALAPPDATA%\smart-bid-inspector\venv\Scripts\python.exe" set "PY=%LOCALAPPDATA%\smart-bid-inspector\venv\Scripts\python.exe"
if not defined PY (
    echo 未找到 Python。请安装 Python 3.12 后重试。
    exit /b 1
)
%PY% "build.py" %*
endlocal
