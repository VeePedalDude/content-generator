@echo off
rem One-time setup for enhance.py on Windows. Needs Python 3.11, 3.12 or 3.13 (python.org; tick "Add to PATH").
cd /d %~dp0
py -3.12 -m venv .venv 2>nul || py -3.13 -m venv .venv 2>nul || py -3.11 -m venv .venv 2>nul || python -m venv .venv
if not exist .venv\Scripts\python.exe (echo Could not make a Python environment. Install Python 3.12 from python.org and run this again. & pause & exit /b 1)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements.txt
echo.
echo Done. Run:  enhance.bat path\to\enhance_pack.zip enhanced
pause
