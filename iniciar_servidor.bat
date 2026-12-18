@echo off
setlocal EnableExtensions

rem === Ubicacion del proyecto ===
set "PROYECTO=%~dp0"
if "%PROYECTO:~-1%"=="\" set "PROYECTO=%PROYECTO:~0,-1%"
if not exist "%PROYECTO%\venv\Scripts\python.exe" (
    set "PROYECTO=C:\Users\Usuario\Documents\GitHub\Sistema-RAG-Ferreteria-FIPCA"
)

cd /d "%PROYECTO%" || (
    echo [ERROR] No se pudo acceder a la carpeta del proyecto: "%PROYECTO%"
    pause
    exit /b 1
)

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] No se encontro venv\Scripts\python.exe en "%PROYECTO%".
    pause
    exit /b 1
)

set "PUERTO=8000"
set "DETENIDO=0"

rem === Si ya hay una instancia escuchando en el puerto 8000, la detiene ===
for /f "tokens=5" %%P in ('netstat -ano -p TCP ^| findstr /R ":%PUERTO% .*LISTENING"') do (
    if not "%%P"=="0" (
        for /f "tokens=1" %%N in ('tasklist /FI "PID eq %%P" /NH ^| findstr /I "python"') do (
            echo Deteniendo instancia previa en puerto %PUERTO% ^(PID %%P^)...
            taskkill /PID %%P /T /F >nul 2>&1
            set "DETENIDO=1"
        )
    )
)

if "%DETENIDO%"=="1" (
    timeout /t 2 /nobreak >nul
)

echo Iniciando servidor FIPCA en http://0.0.0.0:%PUERTO% ...
echo ^(No cierre esta ventana mientras el sistema este en uso.^)
echo.

.\venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port %PUERTO%
set "CODIGO=%ERRORLEVEL%"

if not "%CODIGO%"=="0" (
    echo.
    echo [ERROR] El servidor se detuvo con codigo %CODIGO%.
    pause
)

exit /b %CODIGO%
