@echo off
chcp 65001 >nul
title 零食标签数据与查询系统 - 一键启动
cd /d "%~dp0"

echo ============================================
echo   零食标签数据与查询系统  -  阶段八完整版
echo ============================================
echo.
echo [1/3] 检查 MySQL (127.0.0.1:3307) ...
netstat -ano | findstr ":3307" | findstr LISTENING >nul
if errorlevel 1 (
  echo   [警告] 3307 未监听，请先启动 MySQL 8.0：
  echo   "D:\MySQL\mysql-8.0.29-winx64\bin\mysqld.exe" --defaults-file="D:\MySQL\mysql-8.0.29-winx64\my.ini" --console
  echo.
)

rem 定位 Python（优先 WorkBuddy 托管 Python，回落系统 python）
set "PY=C:\Users\Beaver\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

echo [2/3] 启动后端 API (http://127.0.0.1:8080) ...
start "SnackBackend" /MIN cmd /c ""%PY%" -m backend.server --port 8080"
timeout /t 3 /nobreak >nul

echo [3/3] 启动前端 (http://127.0.0.1:5173) ...
start "SnackFrontend" /MIN cmd /c "node node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173"
timeout /t 3 /nobreak >nul

echo.
echo ============================================
echo   已启动：
echo   访客查询页  http://127.0.0.1:5173/
echo   后端接口    http://127.0.0.1:8080/api/health
echo.
echo   演示账号（密码 PBKDF2 存库，后端校验）：
echo     analyst  / 123456     只读分析员
echo     admin    / admin123   管理员（可写）
echo     data_ops / ops123     数据维护员（可写）
echo.
echo   关闭：在任务管理器结束 SnackBackend / SnackFrontend，
echo        或直接关闭两个最小化的命令行窗口。
echo ============================================
start "" http://127.0.0.1:5173/
pause
