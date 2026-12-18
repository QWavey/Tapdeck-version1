@echo off
rem Try Tapdeck on Windows with sample data (changes nothing on this PC).
cd /d "%~dp0"
python -m tapdeck --preview --windowed
