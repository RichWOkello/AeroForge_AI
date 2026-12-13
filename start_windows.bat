@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    if exist "%USERPROFILE%\.local\bin\python3.12.exe" (
        "%USERPROFILE%\.local\bin\python3.12.exe" -m venv .venv
    ) else (
        where py >nul 2>nul
        if errorlevel 1 (python -m venv .venv) else (py -3.12 -m venv .venv)
    )
)
if not exist .venv\Scripts\python.exe exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
.venv\Scripts\python.exe -m streamlit run app.py
