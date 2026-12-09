@echo off
rem build.cmd - compile argv_echo.c on Windows. Run from a Developer Command Prompt (MSVC)
rem or any shell that has x86_64-w64-mingw32-gcc (MinGW-w64) on PATH.
rem Produces argv_echo.exe next to this script. Read-only program; no network.
setlocal
cd /d "%~dp0"

where cl >nul 2>&1
if %ERRORLEVEL%==0 (
    echo [build] using MSVC cl.exe
    cl /nologo /utf-8 /W4 argv_echo.c shell32.lib
    if exist argv_echo.obj del argv_echo.obj
    goto :done
)

where x86_64-w64-mingw32-gcc >nul 2>&1
if %ERRORLEVEL%==0 (
    echo [build] using MinGW-w64
    x86_64-w64-mingw32-gcc -municode -O2 -o argv_echo.exe argv_echo.c -lshell32
    goto :done
)

echo [build] ERROR: neither cl.exe nor x86_64-w64-mingw32-gcc found on PATH.
echo         Open a "Developer Command Prompt for VS" or install MinGW-w64.
exit /b 1

:done
if exist argv_echo.exe (echo [build] OK: argv_echo.exe) else (echo [build] FAILED & exit /b 1)
endlocal
