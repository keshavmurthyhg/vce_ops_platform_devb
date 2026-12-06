@echo off
:: =====================================================
::  Start OPS Platform - DEVB environment
::  http://localhost:6100
:: =====================================================
cd /d "%~dp0"
call venv\Scripts\activate.bat
python app.py
