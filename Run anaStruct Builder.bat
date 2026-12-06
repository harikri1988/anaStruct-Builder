@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Project virtual environment not found.
    echo Create it and install dependencies with:
    echo   py -3 -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -e .
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -c "from importlib.metadata import version; import sys; v=version('anastruct'); sys.exit(0 if v == '1.6.2' else 'anaStruct 1.6.2 is required; found ' + v)"
if errorlevel 1 (
    echo Install the project dependencies with: .venv\Scripts\python.exe -m pip install -e .
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m anastruct_builder
if errorlevel 1 (
    echo Application exited with an error.
    pause
    exit /b 1
)
endlocal
