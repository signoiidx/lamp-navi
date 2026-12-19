@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist config.json (
  copy config.example.json config.json >nul
  echo config.json を作りました。beatoraja_dir などを確認してから、もう一度起動してください。
  notepad config.json
  pause
  exit /b
)
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m lamp_navi
) else (
  python -m lamp_navi
)
pause
