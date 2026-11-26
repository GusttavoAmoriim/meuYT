@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "LOGS=%APPDATA%\MeuApps\MeuYT\logs"

if exist "dist\MeuYT\MeuYT.exe" goto exe
set "PYW=.venv\Scripts\pythonw.exe"
if not exist "%PYW%" (
    echo [ERRO] Ambiente .venv nao encontrado. Execute iniciar.bat primeiro.
    pause
    exit /b 1
)
start "" /wait "%PYW%" executar.py
goto fim

:exe
start "" /wait "dist\MeuYT\MeuYT.exe"

:fim
set "COD=%errorlevel%"
if "%COD%"=="0" exit /b 0
echo.
echo O MeuYT fechou com erro ^(codigo %COD%^). Abrindo a pasta de logs...
if not exist "%LOGS%" mkdir "%LOGS%"
explorer "%LOGS%"
pause
exit /b %COD%
