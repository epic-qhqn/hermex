@echo off
REM Khoi chay nhanh HERMEX Studio v7 tren Windows
setlocal
where py >nul 2>nul
if %errorlevel%==0 (
    py -3.14 main.py %*
) else (
    python main.py %*
)
if %errorlevel% neq 0 pause
