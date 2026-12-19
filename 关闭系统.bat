@echo off
chcp 65001 >nul
title 关闭系统

echo 正在关闭 ERP+WMS 系统...
taskkill /F /IM python.exe /T >nul 2>&1
taskkill /F /IM node.exe /T >nul 2>&1
echo 已关闭。
timeout /t 2 /nobreak >nul
