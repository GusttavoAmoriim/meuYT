@echo off
chcp 65001 >nul
title Construir MeuYT
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo [ERRO] Ambiente .venv nao encontrado. Execute iniciar.bat primeiro.
    pause
    exit /b 1
)

echo Apagando o executavel antigo ^(build e dist^)...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist build goto travado
if exist dist goto travado

"%PY%" -m pip install -r requirements-dev.txt
if errorlevel 1 goto erro
echo Gerando o executavel ^(leva alguns minutos^)...
"%PY%" -m PyInstaller --noconfirm --clean app.spec
if errorlevel 1 goto erro

echo.
echo Testando o executavel gerado...
if exist "%APPDATA%\MeuApps\MeuYT\logs\autoteste.txt" del "%APPDATA%\MeuApps\MeuYT\logs\autoteste.txt"
start "" /wait "dist\MeuYT\MeuYT.exe" --autoteste
if exist "%APPDATA%\MeuApps\MeuYT\logs\autoteste.txt" (
    type "%APPDATA%\MeuApps\MeuYT\logs\autoteste.txt"
) else (
    echo [AVISO] O executavel nao gerou o relatorio do autoteste.
)

echo.
echo Pronto: dist\MeuYT\MeuYT.exe
echo Use a pasta dist\MeuYT inteira, nao so o .exe.
explorer "dist\MeuYT"
pause
exit /b 0

:travado
echo.
echo [ERRO] Nao foi possivel apagar build/dist. Feche o MeuYT.exe e tente de novo.
pause
exit /b 1

:erro
echo.
echo [ERRO] Falha ao construir. Veja as mensagens acima.
pause
exit /b 1
