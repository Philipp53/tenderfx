@echo off
rem ============================================================
rem  Tender FX Hedge Optimizer - desktop app launcher
rem  Double-click this file to open the optimizer GUI.
rem  Requires a Python 3 install with tkinter (standard).
rem ============================================================
cd /d "%~dp0"
python scripts\optimizer_app.py
if errorlevel 1 (
  echo.
  echo The app failed to start. Make sure Python is installed
  echo and on PATH, then try again. See docs\optimizer_plan.md.
  pause
)
