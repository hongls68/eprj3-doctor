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
echo [1/6] selftest - built-in fixtures sanity check
echo.
python -m eprj3_doctor selftest
ping -n 6 127.0.0.1 >nul

cls
echo [2/6] check a BROKEN BOM project - expect ERROR findings
echo.
python -m eprj3_doctor check tests/fixtures/bad_bom_project
echo.
echo exit code = %ERRORLEVEL%  (1 = ERROR found, as expected)
ping -n 9 127.0.0.1 >nul

cls
echo [3/6] check the REAL JLCEDA tutorial project (294 parts)
echo.
python -m eprj3_doctor check tests/fixtures/real_project
ping -n 11 127.0.0.1 >nul

cls
echo [4/6] EDA editor state probe (half-offline mode, login not required)
echo.
python -m eprj3_doctor loginstate tests/fixtures/real_project/prompt-badge-4layer.eprj3
echo.
echo exit code = %ERRORLEVEL%  (0 = editor ready for LIVE export)
ping -n 8 127.0.0.1 >nul

cls
echo [5/6] LIVE export: real BOM / netlist / DRC straight from the EDA editor
echo        (294-part real project, no mock, no hand-written data)
echo.
python -m eprj3_doctor live tests/fixtures/real_project/prompt-badge-4layer.eprj3 -o docs/live_export
echo.
echo exit code = %ERRORLEVEL%  (1 = real DRC violations in the project - honest result, not a bug)
echo.
echo ---- exported BOM head (real LCSC part numbers) ----
python -c "print(''.join(open(r'docs\live_export\BOM.cli.csv',encoding='utf-8-sig').readlines()[:5]))"
echo ---- exported schematic DRC report ----
type docs\live_export\DRC.cli.json
echo.
ping -n 12 127.0.0.1 >nul

cls
echo [6/6] full unittest suite (48 cases, CI matrix: Python 3.10 / 3.13)
echo.
python -m unittest discover -s tests -t .
ping -n 6 127.0.0.1 >nul

cls
echo ============================================================
echo   Demo finished.
echo   - live export artifacts : docs/live_export/
echo   - real project report   : docs/real_project_report.json
echo   - acceptance checklist  : see repo root (checklist md, CN)
echo   - repo                  : github.com/hongls68/eprj3-doctor
echo ============================================================
echo done > done.flag
ping -n 8 127.0.0.1 >nul
exit