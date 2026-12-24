@echo off
title EPRJ3-DOCTOR-DEMO
chcp 65001 >nul
color 0A
mode con cols=120 lines=45 >nul
cd /d "%~dp0.."
if exist done.flag del done.flag
if exist video\stage_times.txt del video\stage_times.txt

call :mark 0
echo ================================================================================
echo   eprj3-doctor  /  JLCEDA .eprj3 project health checker
echo   #嘉立创EDA AI生态热身赛  ^|  Tool Ecosystem Track
echo   Repo: https://github.com/hongls68/eprj3-doctor
echo   REAL CLI export from a running EDA editor - no mock, no preset results
echo ================================================================================
echo.
python -m eprj3_doctor --version
ping -n 3 127.0.0.1 >nul

call :mark 1
cls
echo [1/6] SELFTEST - built-in fixtures sanity check
echo       good project must PASS, broken project must FAIL
echo --------------------------------------------------------------------------------
python -m eprj3_doctor selftest
ping -n 4 127.0.0.1 >nul

call :mark 2
cls
echo [2/6] EXCEPTION HANDLING - check a BROKEN BOM project
echo       expect: missing LCSC codes + duplicate refs + single-pin net
echo --------------------------------------------------------------------------------
python -m eprj3_doctor check tests/fixtures/bad_bom_project
echo.
echo exit code = %ERRORLEVEL%   (1 = ERROR found, as expected)
ping -n 6 127.0.0.1 >nul

call :mark 3
cls
echo [3/6] AI EXPLAINER - DeepSeek turns the findings into repair steps
echo       real OpenAI-compatible API call, report facts only, no key on disk
echo --------------------------------------------------------------------------------
python -m eprj3_doctor ai tests/fixtures/bad_bom_project --timeout 60
echo.
echo exit code = %ERRORLEVEL%   (0 = AI explanation delivered)
ping -n 6 127.0.0.1 >nul

call :mark 4
cls
echo [4/6] REAL PROJECT - official JLCEDA 4-layer tutorial board (294 parts)
echo       4a) static parse of the real 7.5MB .esch2 schematic
echo --------------------------------------------------------------------------------
python -m eprj3_doctor check tests/fixtures/real_project
echo.
echo 4b) EDA editor state probe (half-offline mode, no login required)
python -m eprj3_doctor loginstate tests/fixtures/real_project/prompt-badge-4layer.eprj3
echo.
echo exit code = %ERRORLEVEL%   (0 = editor ready for LIVE export)
ping -n 5 127.0.0.1 >nul

call :mark 5
cls
echo [5/6] LIVE EXPORT - real BOM / netlist / SCH DRC / PCB DRC via lceda-pro CLI
echo       same 294-part board, straight from the running EDA editor
echo --------------------------------------------------------------------------------
python -m eprj3_doctor live tests/fixtures/real_project/prompt-badge-4layer.eprj3 -o docs/live_export
echo.
echo exit code = %ERRORLEVEL%   (1 = real DRC violations found - honest result)
echo ---- exported BOM head (real LCSC part numbers) ----
python -c "print(''.join(open(r'docs\live_export\BOM.cli.csv',encoding='utf-8-sig').readlines()[:6]))"
echo ---- exported schematic DRC (real violations) ----
type docs\live_export\DRC.cli.json
echo.
echo ---- exported netlist size + PCB DRC summary ----
python -c "import json,os;print('netlist bytes:', os.path.getsize(r'docs\live_export\netlist.cli.net'));d=json.load(open(r'docs\live_export\PCB-DRC.cli.json',encoding='utf-8'));print('PCB DRC passed:',d.get('passed'),'| categories:',d.get('categoryCount',len(d.get('categories',[]))))"
ping -n 10 127.0.0.1 >nul

call :mark 6
cls
echo [6/6] FULL TEST SUITE - 89 cases, CI matrix Python 3.9 / 3.11 / 3.13
echo       verbose mode: every test name streams as it completes
echo --------------------------------------------------------------------------------
python -m unittest discover -s tests -t . -v
ping -n 4 127.0.0.1 >nul

call :mark 7
cls
echo ================================================================================
echo   DEMO FINISHED - eprj3-doctor v0.2.1
echo   - static / live checker : eprj3_doctor/
echo   - real CLI artifacts    : docs/live_export/  (BOM XLSX+CSV, 1MB netlist, DRC)
echo   - AI verification log   : docs/ai_validation.json  (DeepSeek deepseek-chat)
echo   - acceptance checklist  : 验收表.md
echo   - GitHub                : github.com/hongls68/eprj3-doctor
echo   - Topic                 : #嘉立创EDA AI生态热身赛
echo ================================================================================
ping -n 12 127.0.0.1 >nul
echo done > done.flag
ping -n 3 127.0.0.1 >nul
exit

:mark
python -c "import time;print(%1, int(time.time()), flush=True)" >> video\stage_times.txt
exit /b
