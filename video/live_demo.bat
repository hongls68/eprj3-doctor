@echo off
rem eprj3-doctor real-export one-click demo: state probe -> live export -> consistency check
rem Half-offline mode: local BOM/netlist/DRC export works WITHOUT logging in.
title EPRJ3-LIVE-DEMO
chcp 65001 >nul
color 0A
cd /d C:\Users\user\WorkBuddy\2026-12-18-09-53-21\eprj3-doctor

echo ============================================================
echo   eprj3-doctor live demo - real BOM/netlist/DRC export
echo ============================================================
echo.
echo === Step 1/3: editor state probe (waits up to 180s for the project to load) ===
echo.
python -m eprj3_doctor loginstate tests/fixtures/real_project/prompt-badge-4layer.eprj3 --wait 180
if errorlevel 3 goto not_ready
if errorlevel 2 goto cli_missing
echo.
echo === Step 2/3: live export BOM/netlist/DRC from real project ===
echo.
python -m eprj3_doctor live tests/fixtures/real_project/prompt-badge-4layer.eprj3 -o docs/live_export
set LIVE_RC=%ERRORLEVEL%
if %LIVE_RC% EQU 2 goto cli_missing
if %LIVE_RC% EQU 3 goto not_ready
echo live export finished (rc=%LIVE_RC%; 1 = real DRC violations found - honest result).
echo.
echo === Step 3/3: consistency check (static files vs live export) ===
echo.
python -m eprj3_doctor check tests/fixtures/real_project --cli-export-dir docs/live_export
echo.
echo ============================================================
echo   Done. Real export artifacts are in docs/live_export/
echo ============================================================
pause
exit /b 0

:not_ready
echo.
echo [FAILED] Editor not ready (exit 3): CLI missing or project failed to load.
pause
exit /b 3

:cli_missing
echo.
echo [FAILED] lceda-pro/easyeda-pro CLI not found (exit 2).
pause
exit /b 2