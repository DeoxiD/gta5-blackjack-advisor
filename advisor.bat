@echo off
cd /d "%~dp0"
if exist venv\Scripts\python.exe (venv\Scripts\python.exe advisor.py) else (python advisor.py)
pause
