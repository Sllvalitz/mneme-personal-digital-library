@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo Organizando os dados locais do Mneme...
python organizar_mneme.py
if errorlevel 1 (
  echo.
  echo Falha ao organizar os dados. O gerenciador nao sera iniciado.
  pause
  exit /b 1
)

python interface_web.py
if errorlevel 1 (
  echo.
  echo O programa terminou com erro. Confira a mensagem acima.
  pause
)
