@echo off
chcp 65001 >nul
cd /d "%~dp0"
python gerenciador_lycantoons.py
if errorlevel 1 (
  echo.
  echo O programa terminou com erro. Confira a mensagem acima.
)
pause
