@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "VERIFY_ARGS="
call :collect_verify_args %*

echo === Building SaGa 2 patched ROM ===
python -m patcher.build %*
if errorlevel 1 (
    echo Build FAILED!
    exit /b 1
)
echo.
echo === Verifying built ROM ===
python scripts\verify_rom.py !VERIFY_ARGS!
if errorlevel 1 (
    echo Verification FAILED!
    exit /b 1
)
echo.
echo Build and verification succeeded!
endlocal
exit /b 0

:collect_verify_args
if "%~1"=="" exit /b 0
set "ARG=%~1"
if /i "!ARG!"=="--config" (
    if not "%~2"=="" (
        set "VERIFY_ARGS=!VERIFY_ARGS! --config "%~2""
        shift
    )
) else if /i "!ARG!"=="-c" (
    if not "%~2"=="" (
        set "VERIFY_ARGS=!VERIFY_ARGS! --config "%~2""
        shift
    )
) else if /i "!ARG!"=="--no-xdelta" (
    set "VERIFY_ARGS=!VERIFY_ARGS! --no-xdelta"
)
shift
goto :collect_verify_args
