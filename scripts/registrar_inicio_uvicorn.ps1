param(
  [switch]$IniciarAhora
)

$ErrorActionPreference = "Stop"

$raiz = Split-Path -Parent $PSScriptRoot
$python = Join-Path $raiz "venv\Scripts\python.exe"
$arranque = Join-Path $PSScriptRoot "iniciar_uvicorn_windows.ps1"
$nombreTarea = "FIPCA Uvicorn"
$usuario = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

if (-not (Test-Path $python)) {
  throw "No existe el entorno virtual del proyecto: $python"
}
if (-not (Test-Path $arranque)) {
  throw "No existe el script de arranque: $arranque"
}

$powershell = Join-Path $PSHOME "powershell.exe"
$argumentos = '-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}"' -f $arranque
$accion = New-ScheduledTaskAction `
  -Execute $powershell `
  -Argument $argumentos `
  -WorkingDirectory $raiz
$disparador = New-ScheduledTaskTrigger -AtLogOn -User $usuario
$principal = New-ScheduledTaskPrincipal `
  -UserId $usuario `
  -LogonType Interactive `
  -RunLevel Limited
$ajustes = New-ScheduledTaskSettingsSet `
  -ExecutionTimeLimit ([TimeSpan]::Zero) `
  -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 1) `
  -StartWhenAvailable `
  -MultipleInstances IgnoreNew

Register-ScheduledTask `
  -TaskName $nombreTarea `
  -Action $accion `
  -Trigger $disparador `
  -Settings $ajustes `
  -Principal $principal `
  -Description "Inicia la API FIPCA con Uvicorn al iniciar sesion en Windows." `
  -Force | Out-Null

Write-Host "Tarea '$nombreTarea' registrada para iniciar con la cuenta $usuario."
if ($IniciarAhora) {
  Start-ScheduledTask -TaskName $nombreTarea
  Write-Host "Se solicito el inicio inmediato. Registro: $env:LOCALAPPDATA\FIPCA\logs\uvicorn-windows.log"
}
