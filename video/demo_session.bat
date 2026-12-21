@echo off
title EPRJ3-DOCTOR-DEMO
chcp 65001 >nul
color 0A
cd /d C:\Users\user\WorkBuddy\2026-12-18-09-53-21\eprj3-doctor
if exist done.flag del done.flag

echo ============================================================
echo   eprj3-doctor - JLCEDA .eprj3 project health checker
echo   Repo: https://github.com/hongls68/eprj3-doctor
echo   Live export from a REAL running EDA client - no mock.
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
echo       (exception-handling demo: missing LCSC codes, dup refs)
echo.
python -m eprj3_doctor check tests/fixtures/bad_bom_project
echo.
echo exit code = %ERRORLEVEL%  (1 = ERROR found, as expected)
ping -n 10 127.0.0.1 >nul

cls
echo [3/6] check the REAL JLCEDA tutorial project (294 parts)
echo       (static path: parses the real 7.5MB .esch2 schematic)
echo.
python -m eprj3_doctor check tests/fixtures/real_project
ping -n 11 127.0.0.1 >nul

cls
echo [4/6] EDA editor state probe (half-offline mode, login not required)
echo.
python -m eprj3_doctor loginstate tests/fixtures/real_project/prompt-badge-4layer.eprj3
echo.
echo exit code = %ERRORLEVEL%  (0 = editor ready for LIVE export)
ping -n 7 127.0.0.1 >nul

cls
echo [5/6] LIVE export: real BOM / netlist / DRC straight from the EDA editor
echo        (294-part real project, no mock, no hand-written data)
echo.
python -m eprj3_doctor live tests/fixtures/real_project/prompt-badge-4layer.eprj3 -o docs/live_export
echo.
echo exit code = %ERRORLEVEL%  (1 = real DRC violations in the project - honest result, not a bug)
ping -n 3 127.0.0.1 >nul
echo ---- exported BOM head (real LCSC part numbers) ----
python -c "print(''.join(open(r'docs\live_export\BOM.cli.csv',encoding='utf-8-sig').readlines()[:5]))"
echo ---- exported schematic DRC report (real violations) ----
type docs\live_export\DRC.cli.json
echo.
echo ---- exported PCB DRC summary ----
python -c "import json;d=json.load(open(r'docs\live_export\PCB-DRC.cli.json',encoding='utf-8'));print('passed:',d.get('passed'),'| categories:',len(d.get('categories',[])) or d.get('categoryCount','?'))"
ping -n 14 127.0.0.1 >nul

cls
echo [6/6] full unittest suite (48 cases, CI matrix: Python 3.10 / 3.13)
echo       verbose mode - test names stream as each case finishes
echo.
python -m unittest discover -s tests -t . -v
ping -n 8 127.0.0.1 >nul

:finish
cls
echo ============================================================
echo   Demo finished.
echo   - live export artifacts : docs/live_export/
echo   - real project report   : docs/real_project_report.json
echo   - acceptance checklist  : see repo root (checklist md, CN)
echo   - repo                  : github.com/hongls68/eprj3-doctor
echo ============================================================
ping -n 10 127.0.0.1 >nul
echo done > done.flag
ping -n 4 127.0.0.1 >nul
exit