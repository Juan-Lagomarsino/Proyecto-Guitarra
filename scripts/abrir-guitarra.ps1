# Abre la app de práctica con un clic: levanta Docker Desktop, la API + Postgres + UI y el worker si hace falta,
# y abre la app en una ventana propia (Edge --app). Idempotente: cada paso solo si falta. Sin consola visible
# (lo lanza el acceso directo con -WindowStyle Hidden). Log: %USERPROFILE%\GuitarApp\logs\lanzador.log.
# Configuración (variables de entorno o .env): GUITAR_APP_URL, GUITAR_DOCKER_DESKTOP, GUITAR_EDGE_EXE,
# GUITAR_BROWSER_PROFILE, GUITAR_LANZADOR_DOCKER_TIMEOUT_S, GUITAR_LANZADOR_HEALTH_TIMEOUT_S.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lanzador-lib.ps1')
Add-Type -AssemblyName System.Windows.Forms, System.Drawing

$root = Split-Path -Parent $PSScriptRoot
$config = $null   # se arma dentro del try principal, para que cualquier error muestre el cuadro
$script:ventana = $null
$script:etiqueta = $null

function Get-LogPath { if ($config) { $config.LauncherLog } else { Join-Path $HOME 'GuitarApp\logs\lanzador.log' } }
function Write-Log { param([string]$Mensaje, [string]$Nivel = 'INFO') Write-LanzadorLog -LogFile (Get-LogPath) -Message $Mensaje -Level $Nivel }

function Show-Progreso {
    $form = New-Object System.Windows.Forms.Form
    $form.Text = 'Guitarra'
    $form.StartPosition = 'CenterScreen'
    $form.FormBorderStyle = 'FixedDialog'
    $form.MaximizeBox = $false; $form.MinimizeBox = $false; $form.ControlBox = $false
    $form.ClientSize = New-Object System.Drawing.Size(360, 90)
    $form.TopMost = $true
    # Colores de los tokens de ui/src/theme/tokens.css: fondo = --bg (#14121f), texto = --text (#f3efe4).
    $form.BackColor = [System.Drawing.ColorTranslator]::FromHtml('#14121f')
    $icono = Join-Path $PSScriptRoot 'assets\guitarra.ico'
    if (Test-Path $icono) { $form.Icon = New-Object System.Drawing.Icon($icono) }
    $etiqueta = New-Object System.Windows.Forms.Label
    $etiqueta.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#f3efe4')
    $etiqueta.Font = New-Object System.Drawing.Font('Segoe UI', 11)
    $etiqueta.AutoSize = $false
    $etiqueta.Location = New-Object System.Drawing.Point(20, 14)
    $etiqueta.Size = New-Object System.Drawing.Size(320, 28)
    $barra = New-Object System.Windows.Forms.ProgressBar
    $barra.Style = 'Marquee'
    $barra.MarqueeAnimationSpeed = 30
    $barra.Location = New-Object System.Drawing.Point(20, 52)
    $barra.Size = New-Object System.Drawing.Size(320, 16)
    $form.Controls.AddRange(@($etiqueta, $barra))
    $form.Show()
    $script:ventana = $form
    $script:etiqueta = $etiqueta
}

function Set-Estado {
    param([string]$Texto)
    Write-Log $Texto
    if ($script:etiqueta) { $script:etiqueta.Text = $Texto }
    [System.Windows.Forms.Application]::DoEvents()
}

function Wait-UI {
    # Duerme sin congelar la ventanita de progreso.
    param([int]$Milisegundos)
    $fin = (Get-Date).AddMilliseconds($Milisegundos)
    while ((Get-Date) -lt $fin) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 50 }
}

function Show-Error {
    param([string]$Mensaje)
    Write-Log $Mensaje 'ERROR'
    if ($script:ventana) { $script:ventana.Close() }
    [System.Windows.Forms.MessageBox]::Show($Mensaje + "`n`nDetalle en: " + (Get-LogPath), 'Guitarra',
        [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Error) | Out-Null
}

function Get-DockerCli {
    $cmd = Get-Command docker -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $porDefecto = Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe'
    if (Test-Path $porDefecto) { return $porDefecto }
    return $null
}

function Test-DockerEngine {
    param([string]$Cli)
    $r = Invoke-Oculto -Exe $Cli -Argumentos 'info' -Carpeta $root -TimeoutSec 20
    if ($r.Codigo -ne 0) { Write-Log "docker info -> $($r.Codigo): $(($r.Salida -split "`n" | Select-Object -Last 1))" 'DEBUG' }
    return $r.Codigo -eq 0
}

function Test-AppHealthy {
    try { return (Invoke-WebRequest -Uri $config.HealthUrl -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200 } catch { return $false }
}

function Start-DockerDesktop {
    param([string]$Cli)
    if (-not (Test-Path $config.DockerDesktopExe)) {
        throw "No encuentro Docker Desktop en $($config.DockerDesktopExe).`nInstalalo, o indicá la ruta en GUITAR_DOCKER_DESKTOP (variable de entorno o .env)."
    }
    if (-not (Get-Process 'Docker Desktop' -ErrorAction SilentlyContinue)) {
        Set-Estado 'Abriendo Docker...'
        Start-Process -FilePath $config.DockerDesktopExe -WindowStyle Hidden
    }
    $fin = (Get-Date).AddSeconds($config.DockerTimeoutSec)
    Set-Estado 'Esperando que Docker arranque...'
    while ((Get-Date) -lt $fin) {
        if (Test-DockerEngine $Cli) { return }
        Wait-UI 2000
    }
    throw "Docker Desktop no respondió en $($config.DockerTimeoutSec) segundos.`nAbrilo a mano, esperá a que diga 'Engine running' y volvé a tocar Guitarra."
}

function Start-App {
    param([string]$Cli)
    Set-Estado 'Levantando la app...'
    $r = Invoke-Oculto -Exe $Cli -Argumentos 'compose up -d' -Carpeta $root -TimeoutSec 1800
    Write-Log "docker compose up -d -> $($r.Codigo)`n$($r.Salida)"
    if ($r.Codigo -ne 0) { throw "docker compose up -d falló (código $($r.Codigo)).`nRevisá el detalle en el log; probá 'docker compose up -d' a mano en la carpeta del proyecto." }
    $fin = (Get-Date).AddSeconds($config.HealthTimeoutSec)
    while ((Get-Date) -lt $fin) {
        if (Test-AppHealthy) { return }
        Wait-UI 1000
    }
    throw "La app no respondió en $($config.HealthUrl) tras $($config.HealthTimeoutSec) segundos.`nMirá los logs con 'docker compose logs api'."
}

function Start-Worker {
    Set-Estado 'Arrancando el worker de análisis...'
    $p = Start-Process -FilePath $config.WorkerPython -ArgumentList '-m guitarra_worker' -WorkingDirectory $root `
        -WindowStyle Hidden -PassThru
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $config.WorkerPidFile) | Out-Null
    Set-Content -LiteralPath $config.WorkerPidFile -Value $p.Id
    Write-Log "Worker lanzado (PID $($p.Id)); su log está en $($config.LogsDir)\worker.log"
}

function Open-App {
    Set-Estado 'Listo'
    if (Test-Path $config.EdgeExe) {
        New-Item -ItemType Directory -Force -Path $config.BrowserProfileDir | Out-Null
        Start-Process -FilePath $config.EdgeExe -ArgumentList (New-EdgeArguments -Url $config.AppUrl -ProfileDir $config.BrowserProfileDir)
        Write-Log "App abierta en Edge ($($config.AppUrl))"
    } else {
        Write-Log "No hay Edge en $($config.EdgeExe): abro el navegador por defecto" 'WARN'
        Start-Process $config.AppUrl
    }
}

# --- Flujo principal ---
$mutex = New-Object System.Threading.Mutex($false, 'Local\GuitarraLanzador')
if (-not $mutex.WaitOne(0)) { Write-Log 'Ya hay un lanzador en curso; salgo.'; exit 0 }
try {
    $config = Get-LanzadorConfig -Root $root
    foreach ($aviso in $config.Avisos) { Write-Log $aviso 'WARN' }
    Write-Log '--- Inicio del lanzador ---'
    Show-Progreso
    $cli = Get-DockerCli
    if (-not $cli) { throw "No encuentro el comando 'docker'.`nInstalá Docker Desktop (https://www.docker.com/products/docker-desktop)." }

    Set-Estado 'Revisando qué falta...'
    $dockerUp = Test-DockerEngine $cli
    $sano = $dockerUp -and (Test-AppHealthy)
    $workerRunning = @(Get-WorkerProcesses -Root $root).Count -gt 0
    $venvExiste = Test-Path $config.WorkerPython
    $pasos = Get-PendingSteps -DockerUp $dockerUp -AppHealthy $sano -WorkerRunning $workerRunning -WorkerVenvExists $venvExiste
    Write-Log "Pasos pendientes: $(if ($pasos.Count) { $pasos -join ', ' } else { 'ninguno' })"

    if ($pasos -contains 'Docker') { Start-DockerDesktop -Cli $cli }
    if ($pasos -contains 'Compose') { Start-App -Cli $cli }
    if ($pasos -contains 'Worker') { Start-Worker }
    if ($pasos -contains 'SinWorker') {
        Write-Log 'No existe worker\.venv: sigo sin worker (corré scripts\install.ps1 para analizar canciones nuevas).' 'WARN'
    }
    Open-App
    Wait-UI 700
    $script:ventana.Close()
    Write-Log '--- Listo ---'
} catch {
    Show-Error $_.Exception.Message
    exit 1
} finally {
    $mutex.ReleaseMutex()
    $mutex.Dispose()
}
exit 0
