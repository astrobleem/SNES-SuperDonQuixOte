@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
set "SOURCE_DISC=%~f1"
if not defined SOURCE_DISC if exist "sdq.daphne\sdq.m2v" set "SOURCE_DISC=%~dp0sdq.daphne"
if not defined SOURCE_DISC if exist "Super Don Quix-Ote.zip" set "SOURCE_DISC=%~dp0Super Don Quix-Ote.zip"
if not defined SOURCE_DISC set "SOURCE_DISC=%~dp0Super Don Quix-Ote_2.zip.001"
if not exist "%SOURCE_DISC%" (
    echo Drag your matching capture folder or archive onto ConvertGame.cmd.
    goto fail
)
python -c "import sys, numpy, PIL; raise SystemExit(sys.version_info < (3,10))" >nul 2>&1
if errorlevel 1 (
    echo Install Python 3.10+ and run python -m pip install -r requirements.txt
    goto fail
)
python tools\build_game.py "%SOURCE_DISC%" --rom SuperDonQuixOte.sfc %2 %3 %4 %5 %6 %7 %8 %9
if errorlevel 1 goto fail
echo Copy the complete distribution folder to your SD card.
pause
exit /b 0
:fail
echo Conversion failed. See START-HERE.txt.
pause
exit /b 1
