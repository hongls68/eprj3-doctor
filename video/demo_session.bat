@echo off
title EPRJ3-DOCTOR-DEMO
chcp 65001 >nul
color 0A
cd /d C:\Users\user\WorkBuddy\2026-12-18-09-53-21\eprj3-doctor
if exist done.flag del done.flag

echo ============================================================
echo   eprj3-doctor - JLCEDA .eprj3 project health checker
echo   Repo: https://github.com/hongls68/eprj3-doctor
echo ============================================================
echo.
python -m eprj3_doctor --version
ping -n 4 127.0.0.1 >nul

cls
echo [1/5] selftest - built-in fixtures sanity check
echo.
python -m eprj3_doctor selftest
ping -n 7 127.0.0.1 >nul

cls
echo [2/5] check a BROKEN BOM project - expect ERROR findings
echo.
python -m eprj3_doctor check tests/fixtures/bad_bom_project
echo.
echo exit code = %ERRORLEVEL%  (1 = ERROR found, as expected)
ping -n 10 127.0.0.1 >nul

cls
echo [3/5] check the REAL JLCEDA tutorial project (294 parts)
echo.
python -m eprj3_doctor check tests/fixtures/real_project
ping -n 12 127.0.0.1 >nul

cls
echo [4/5] EDA login/load state probe - graceful diagnosis when not logged in
echo.
python -m eprj3_doctor loginstate tests/fixtures/real_project/prompt-badge-4layer.eprj3
echo.
echo exit code = %ERRORLEVEL%  (3 = editor not logged in; tool gives guidance instead of exporting empty files)
ping -n 10 127.0.0.1 >nul

cls
echo [5/5] full unittest suite (44 cases)
echo.
python -m unittest discover -s tests -t .
ping -n 8 127.0.0.1 >nul

cls
echo ============================================================
echo   Demo finished.
echo   - real project report : docs/real_project_report.json
echo   - acceptance checklist: jianceshou-biao.md (see repo)
echo   - repo                : github.com/hongls68/eprj3-doctor
echo ============================================================
echo done > done.flag
ping -n 8 127.0.0.1 >nul
exit