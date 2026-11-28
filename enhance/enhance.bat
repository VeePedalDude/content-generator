@echo off
rem enhance.bat PACK.zip OUTDIR [options]   (run setup_windows.bat once first)
cd /d %~dp0
.venv\Scripts\python enhance.py %*
