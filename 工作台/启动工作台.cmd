@echo off
chcp 65001 >nul
cd /d "%~dp0..\"
python "工作台\studio\main.py"
if errorlevel 1 pause
