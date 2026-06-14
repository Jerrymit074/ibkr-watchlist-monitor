@echo off
chcp 65001 >nul
cd /d "D:\X\OneDrive - Ormesby Primary\??\Fiancal_Analyze"
.venv\Scripts\python.exe test_gateway.py
pause
