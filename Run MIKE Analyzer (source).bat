@echo off
rem Runs the app straight from this source folder with the pinned build venv
rem (..\MIKE_Analyzer_build\venv) - no exe rebuild needed to try an edit.
cd /d "%~dp0"
"..\MIKE_Analyzer_build\venv\Scripts\python.exe" -W ignore app.py
if errorlevel 1 pause
