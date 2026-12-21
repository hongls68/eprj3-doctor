@echo off
rem eprj3-doctor 真实导出一键演示：登录预检 -> live 导出 -> 一致性校验
rem 前提：嘉立创EDA专业版客户端已登录账号（未登录时本脚本会等待并提示）
title EPRJ3-LIVE-DEMO
chcp 65001 >nul
color 0A
cd /d C:\Users\user\WorkBuddy\2026-12-18-09-53-21\eprj3-doctor

echo ============================================================
echo   eprj3-doctor live demo - real BOM/netlist/DRC export
echo ============================================================
echo.
echo === Step 1/3: login/load state precheck (waits up to 180s) ===
echo     If the editor is not logged in, log in now in the
echo     JLCEDA Pro client window - this script keeps waiting.
echo.
python -m eprj3_doctor loginstate tests/fixtures/real_project/prompt-badge-4layer.eprj3 --wait 180
if errorlevel 3 goto not_logged_in
if errorlevel 2 goto cli_missing
echo.
echo === Step 2/3: live export BOM/netlist/DRC from real project ===
echo.
python -m eprj3_doctor live tests/fixtures/real_project/prompt-badge-4layer.eprj3 -o docs/live_export
if errorlevel 1 goto export_failed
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

:not_logged_in
echo.
echo [FAILED] Editor not ready (exit 3): not logged in or project not loaded.
echo          Log in to your JLCEDA account in the client, then rerun this script.
pause
exit /b 3

:cli_missing
echo.
echo [FAILED] lceda-pro/easyeda-pro CLI not found (exit 2).
pause
exit /b 2

:export_failed
echo.
echo [FAILED] live export failed (exit 1). Check the messages above.
pause
exit /b 1