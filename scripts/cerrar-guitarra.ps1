# Cierra lo que levantó abrir-guitarra.ps1: corta el worker que lanzó el lanzador y hace "docker compose stop"
# (no "down": los contenedores y los volúmenes quedan). No cierra Docker Desktop. Log: lanzador.log.
$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot 'lanzador-lib.ps1')
Add-Type -AssemblyName System.Windows.Forms

$root = Split-Path -Parent $PSScriptRoot
$config = Get-LanzadorConfig -Root $root
foreach ($aviso in $config.Avisos) { Write-LanzadorLog -LogFile $config.LauncherLog -Message $aviso -Level 'WARN' }
function Write-Log { param([string]$Mensaje, [string]$Nivel = 'INFO') Write-LanzadorLog -LogFile $config.LauncherLog -Message $Mensaje -Level $Nivel }

function Stop-LauncherWorker {
    if (-not (Test-Path $config.WorkerPidFile)) { Write-Log 'No hay worker lanzado por el lanzador.'; return }
    $id = 0
    $contenido = Get-Content $config.WorkerPidFile -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not [int]::TryParse("$contenido".Trim(), [ref]$id) -or $id -le 0) {
        Write-Log "El archivo de PID tiene basura ('$contenido'); lo ignoro."
        Remove-Item $config.WorkerPidFile -Force -ErrorAction SilentlyContinue
        return
    }
    $propio = Get-WorkerProcesses -Root $root | Where-Object { $_.ProcessId -eq $id }
    if ($propio) {
        & taskkill.exe /PID $id /T /F *> $null   # /T: también el hijo del lanzador de venv
        Write-Log "Worker cortado (PID $id)."
    } else {
        Write-Log "El PID $id del archivo ya no es el worker de este repo; no toco nada."
    }
    Remove-Item $config.WorkerPidFile -Force -ErrorAction SilentlyContinue
}

Write-Log '--- Cierre ---'
Stop-LauncherWorker
$cmd = Get-Command docker -ErrorAction SilentlyContinue
$motorArriba = $false
if ($cmd) {
    & $cmd.Source info *> $null
    $motorArriba = ($LASTEXITCODE -eq 0)
}
if ($cmd -and -not $motorArriba) {
    Write-Log 'Docker no está corriendo, no hay nada que parar.'
} elseif ($cmd) {
    $salida = & $cmd.Source compose --project-directory $root stop 2>&1 | ForEach-Object { "$_" } | Out-String
    Write-Log "docker compose stop -> $LASTEXITCODE`n$($salida.Trim())"
    if ($LASTEXITCODE -ne 0) {
        [System.Windows.Forms.MessageBox]::Show("No pude parar los contenedores (código $LASTEXITCODE).`nDetalle en: $($config.LauncherLog)", 'Guitarra',
            [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Warning) | Out-Null
        exit 1
    }
} else {
    Write-Log "No encuentro 'docker'; solo corté el worker." 'WARN'
}
exit 0
