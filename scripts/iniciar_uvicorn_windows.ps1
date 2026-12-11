$ErrorActionPreference = "Stop"

$raiz = Split-Path -Parent $PSScriptRoot
$python = Join-Path $raiz "venv\Scripts\python.exe"
$directorioRegistro = Join-Path $env:LOCALAPPDATA "FIPCA\logs"
$archivoRegistro = Join-Path $directorioRegistro "uvicorn-windows.log"

New-Item -ItemType Directory -Path $directorioRegistro -Force | Out-Null

function Escribir-Registro {
  param([string]$Mensaje)

  Add-Content -Path $archivoRegistro -Encoding UTF8 -Value (
    "{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $Mensaje
  )
}

try {
  if (-not (Test-Path $python)) {
    throw "No existe el entorno virtual del proyecto: $python"
  }

  $dockerCommand = Get-Command docker -ErrorAction Stop
  $docker = $dockerCommand.Source
  Push-Location $raiz
  try {
    $dockerDisponible = $false
    for ($intento = 0; $intento -lt 36; $intento++) {
      & $docker info *> $null
      if ($LASTEXITCODE -eq 0) {
        $dockerDisponible = $true
        break
      }
      Start-Sleep -Seconds 5
    }
    if (-not $dockerDisponible) {
      throw "Docker Desktop no respondio despues de 3 minutos."
    }

    $contenedorDb = & $docker compose ps --all --quiet db 2>> $archivoRegistro |
      Select-Object -First 1
    if ($LASTEXITCODE -ne 0) {
      throw "No se pudo consultar el contenedor PostgreSQL de Compose."
    }
    $contenedorDb = ([string]$contenedorDb).Trim()
    if (-not $contenedorDb) {
      throw "No existe el contenedor db. Inicie primero los servicios de Docker."
    }

    $baseLista = $false
    for ($intento = 0; $intento -lt 60; $intento++) {
      $salud = & $docker inspect --format '{{.State.Health.Status}}' $contenedorDb 2>> $archivoRegistro
      if ($LASTEXITCODE -eq 0 -and ([string]$salud).Trim() -eq "healthy") {
        $baseLista = $true
        break
      }
      Start-Sleep -Seconds 5
    }
    if (-not $baseLista) {
      throw "PostgreSQL no alcanzo el estado healthy en 5 minutos."
    }

    $contenedorApi = & $docker compose ps --all --quiet api 2>> $archivoRegistro |
      Select-Object -First 1
    if ($LASTEXITCODE -ne 0) {
      throw "No se pudo consultar el contenedor API de Compose."
    }
    $contenedorApi = ([string]$contenedorApi).Trim()
    if ($contenedorApi) {
      & $docker update --restart=no $contenedorApi *>> $archivoRegistro
      if ($LASTEXITCODE -ne 0) {
        throw "No se pudo desactivar el reinicio automatico de la API Docker."
      }

      $apiEnEjecucion = & $docker inspect --format '{{.State.Running}}' $contenedorApi 2>> $archivoRegistro
      if ($LASTEXITCODE -ne 0) {
        throw "No se pudo consultar el estado de la API Docker."
      }
      if (([string]$apiEnEjecucion).Trim() -eq "true") {
        & $docker stop $contenedorApi *>> $archivoRegistro
        if ($LASTEXITCODE -ne 0) {
          throw "No se pudo detener la API Docker para liberar el puerto 8000."
        }
      }
    }
  }
  finally {
    Pop-Location
  }

  Escribir-Registro "Iniciando Uvicorn en 0.0.0.0:8000."
  & $python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 *>> $archivoRegistro
  $codigoSalida = $LASTEXITCODE
  Escribir-Registro "Uvicorn finalizo con codigo $codigoSalida."
  exit $codigoSalida
}
catch {
  Escribir-Registro ("ERROR: " + $_.Exception.Message)
  exit 1
}
