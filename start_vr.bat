@echo off
rem Road to Riches mit VR-Fenster fuer ED Overlay Board starten (ohne Konsolenfenster)
cd /d "%~dp0"
start "" pythonw app.py --vr
