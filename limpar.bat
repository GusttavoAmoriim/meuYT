@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
title Limpar dados do MeuYT
cd /d "%~dp0"
set "ORG=MeuApps"
set "APP=MeuYT"
set "DADOS=%APPDATA%\%ORG%\%APP%"
set "LOGS=%DADOS%\logs"
set "REG=HKCU\Software\%ORG%\%APP%"
rem locais usados nas versoes antigas (1.x a 2.2)
set "ANT_DADOS=%LOCALAPPDATA%\MeuYT"
set "ANT_REG=HKCU\Software\MeuYT"

:menu
cls
call :tamanho "%LOGS%" T_LOGS
call :tamanho "%DADOS%" T_DADOS
echo ==================================================
echo   Limpar dados do MeuYT
echo ==================================================
echo Feche o MeuYT antes de limpar.
echo Seus videos baixados/convertidos e o programa NAO sao apagados.
echo.
echo   [1] Apagar so os logs ........ !T_LOGS!
echo   [2] Apagar tudo (logs, preferencias e historico de downloads) ... !T_DADOS!
echo   [0] Sair
echo.
choice /c 120 /n /m "Escolha: "
if errorlevel 3 exit /b 0
if errorlevel 2 goto tudo
goto logs

:logs
choice /c SN /n /m "Apagar os logs? (S/N) "
if errorlevel 2 goto menu
if exist "%LOGS%" rmdir /s /q "%LOGS%"
if exist "%LOGS%" (
    echo Nao foi possivel apagar. O MeuYT esta aberto?
) else (
    echo Logs apagados.
)
pause
goto menu

:tudo
choice /c SN /n /m "Apagar TODOS os dados, preferencias e o historico de downloads? (S/N) "
if errorlevel 2 goto menu
if exist "%DADOS%" rmdir /s /q "%DADOS%"
reg delete "%REG%" /f >nul 2>&1
rmdir "%APPDATA%\%ORG%" >nul 2>&1
if exist "%ANT_DADOS%" rmdir /s /q "%ANT_DADOS%"
reg delete "%ANT_REG%" /f >nul 2>&1
if exist "%DADOS%" (
    echo Nao foi possivel apagar tudo. O MeuYT esta aberto?
) else (
    echo Dados e preferencias apagados.
)
pause
goto menu

:tamanho
set "%~2=nao existe"
if not exist "%~1" goto :eof
for /f %%A in ('powershell -NoProfile -Command "[math]::Round(((Get-ChildItem -LiteralPath '%~1' -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum)/1MB,2)"') do set "%~2=%%A MB"
goto :eof
