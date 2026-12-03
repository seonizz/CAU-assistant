@echo off
chcp 65001 > nul
cd /d %~dp0
call conda activate cau 2> nul
python -m cau_assistant run %*
pause
