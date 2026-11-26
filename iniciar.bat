@echo off
chcp 65001 >nul
title MeuYT
cd /d "%~dp0"
set "VPY=.venv\Scripts\python.exe"

if not exist "%VPY%" (
    echo Criando ambiente virtual ^(so na primeira vez^)...
    where py >nul 2>&1 && (py -3 -m venv .venv) || (python -m venv .venv)
    if errorlevel 1 goto sem_python
)

"%VPY%" -c "import sys; raise SystemExit(sys.version_info < (3, 11))"
if errorlevel 1 goto versao

fc /b requirements.txt .venv\requirements.instalado >nul 2>&1
if errorlevel 1 (
    echo Instalando dependencias ^(PyQt6, yt-dlp, psutil^)...
    "%VPY%" -m pip install --upgrade pip
    "%VPY%" -m pip install -r requirements.txt
    if errorlevel 1 goto erro
    copy /y requirements.txt .venv\requirements.instalado >nul
)

start "" ".venv\Scripts\pythonw.exe" executar.py
exit /b 0

:versao
echo.
echo [ERRO] O .venv precisa de Python 3.11 ou mais novo.
echo Instale a versao nova, apague a pasta .venv e execute novamente.
pause
exit /b 1

:sem_python
echo.
echo [ERRO] Python nao encontrado. Instale em https://www.python.org/downloads/
echo e marque "Add python.exe to PATH" ^(Python 3.11 ou mais novo^).
pause
exit /b 1

:erro
echo.
echo [ERRO] Falha ao instalar as dependencias. Veja as mensagens acima.
pause
exit /b 1
