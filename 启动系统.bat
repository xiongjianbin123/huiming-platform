@echo off
chcp 65001 >nul
title ERP+WMS 系统启动

echo ==============================
echo   正在启动 ERP+WMS 系统...
echo ==============================

:: 关闭已有进程
echo [1/4] 清理旧进程...
taskkill /F /IM python.exe /T >nul 2>&1
taskkill /F /IM node.exe /T >nul 2>&1
timeout /t 2 /nobreak >nul

:: 启动后端
echo [2/4] 启动后端服务 (端口 8000)...
cd /d "%~dp0backend"
start "ERP后端" /min cmd /c "python run.py"
timeout /t 5 /nobreak >nul

:: 启动前端
echo [3/4] 启动前端服务 (端口 5173)...
cd /d "%~dp0frontend"
start "ERP前端" /min cmd /c "npm run dev"
timeout /t 8 /nobreak >nul

:: 打开浏览器
echo [4/4] 打开浏览器...
start http://localhost:5173

echo.
echo ==============================
echo   系统已启动！
echo   浏览器地址: http://localhost:5173
echo   关闭系统请运行: 关闭系统.bat
echo ==============================
pause
