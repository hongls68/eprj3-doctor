@echo off
title EPRJ3-DOCTOR-93
chcp 65001 >nul
color 0A
mode con cols=120 lines=45 >nul
cd /d "%~dp0.."
if exist flag_93.done del flag_93.done

echo ================================================================================
echo   eprj3-doctor  /  JLCEDA .eprj3 project health checker
echo   Repo: https://github.com/hongls68/eprj3-doctor
echo ================================================================================
echo.
cls
echo [6/6] FULL TEST SUITE - 93 cases, CI matrix Python 3.9 / 3.11 / 3.13
echo       verbose mode: every test name streams as it completes
echo --------------------------------------------------------------------------------
python -m unittest discover -s tests -t . -v
echo.
echo exit code = %ERRORLEVEL%   (0 = all tests passed)
ping -n 5 127.0.0.1 >nul
echo done > flag_93.done
ping -n 3 127.0.0.1 >nul
exit
