# Funciones compartidas por abrir-guitarra.ps1, cerrar-guitarra.ps1 y sus tests (se cargan con ". lanzador-lib.ps1").
# Las funciones puras (config, decisión de qué falta, argumentos de Edge) no tocan el sistema: son las que testea
# scripts\tests\lanzador.Tests.ps1.

function Read-DotEnv {
    # Lee un .env simple (CLAVE=VALOR, # comentarios, comillas opcionales) como hashtable. Sin archivo: vacío.
    param([string]$Path)
    $valores = @{}
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return $valores }
    foreach ($linea in Get-Content -LiteralPath $Path -Encoding UTF8) {
        if ($linea -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
            $clave = $Matches[1]
            $valor = $Matches[2]
            if ($valor -match '^"(.*)"$' -or $valor -match "^'(.*)'$") { $valor = $Matches[1] }
            elseif ($valor -match '^(.*?)\s+#') { $valor = $Matches[1] }
            $valores[$clave] = $valor
        }
    }
    return $valores
}

function Get-ConfigValue {
    # Precedencia: variable de entorno del proceso > .env > valor por defecto (vacío cuenta como no definido).
    param([hashtable]$Env, [hashtable]$Process, [string]$Name, [string]$Default)
    if ($Process.ContainsKey($Name) -and $Process[$Name]) { return [string]$Process[$Name] }
    if ($Env.ContainsKey($Name) -and $Env[$Name]) { return [string]$Env[$Name] }
    return $Default
}

function ConvertTo-TimeoutSeconds {
    # Entero positivo; si el valor no sirve, usa el default y lo deja avisado en $script:AvisosConfig.
    param([string]$Valor, [int]$Default, [string]$Nombre)
    $n = 0
    if ([int]::TryParse($Valor, [ref]$n) -and $n -gt 0) { return $n }
    $script:AvisosConfig += "$Nombre='$Valor' no es un número de segundos válido; uso $Default."
    return $Default
}

function Get-LanzadorConfig {
    # Arma la configuración del lanzador. $Process y $UserHome se inyectan para poder testearla.
    param([string]$Root, [hashtable]$Process = $null, [string]$UserHome = $HOME)
    $script:AvisosConfig = @()
    if ($null -eq $Process) {
        $Process = @{}
        Get-ChildItem Env: | ForEach-Object { $Process[$_.Name] = $_.Value }
    }
    $dotenv = Read-DotEnv (Join-Path $Root '.env')
    $get = { param($nombre, $defecto) Get-ConfigValue -Env $dotenv -Process $Process -Name $nombre -Default $defecto }

    $puerto = & $get 'API_PORT' '8000'
    $url = (& $get 'GUITAR_APP_URL' "http://127.0.0.1:$puerto").TrimEnd('/')
    $datos = Join-Path $UserHome 'GuitarApp'
    $logs = Join-Path $datos 'logs'
    $programFiles = if ($Process['ProgramFiles']) { $Process['ProgramFiles'] } else { 'C:\Program Files' }
    $programFilesX86 = if ($Process['ProgramFiles(x86)']) { $Process['ProgramFiles(x86)'] } else { 'C:\Program Files (x86)' }

    $config = [pscustomobject]@{
        Root                 = $Root
        Avisos               = $null
        AppUrl               = $url
        HealthUrl            = "$url/api/v1/health"
        DockerDesktopExe     = & $get 'GUITAR_DOCKER_DESKTOP' (Join-Path $programFiles 'Docker\Docker\Docker Desktop.exe')
        EdgeExe              = & $get 'GUITAR_EDGE_EXE' (Join-Path $programFilesX86 'Microsoft\Edge\Application\msedge.exe')
        BrowserProfileDir    = & $get 'GUITAR_BROWSER_PROFILE' (Join-Path $datos 'navegador')
        LogsDir              = $logs
        LauncherLog          = Join-Path $logs 'lanzador.log'
        WorkerPidFile        = Join-Path $datos 'lanzador-worker.pid'
        WorkerPython         = Join-Path $Root 'worker\.venv\Scripts\pythonw.exe'
        DockerTimeoutSec     = ConvertTo-TimeoutSeconds (& $get 'GUITAR_LANZADOR_DOCKER_TIMEOUT_S' '300') 300 'GUITAR_LANZADOR_DOCKER_TIMEOUT_S'
        HealthTimeoutSec     = ConvertTo-TimeoutSeconds (& $get 'GUITAR_LANZADOR_HEALTH_TIMEOUT_S' '180') 180 'GUITAR_LANZADOR_HEALTH_TIMEOUT_S'
    }
    $config.Avisos = @($script:AvisosConfig)
    return $config
}

function Get-PendingSteps {
    # Decide qué falta levantar, en orden. Cada paso solo aparece si hace falta (idempotencia).
    #   Docker        el motor de Docker no responde
    #   Compose       la app no responde (hay que correr docker compose up -d)
    #   Worker        no hay worker corriendo y existe su venv
    #   SinWorker     no hay worker corriendo y no hay venv: se sigue sin él (aviso)
    param([bool]$DockerUp, [bool]$AppHealthy, [bool]$WorkerRunning, [bool]$WorkerVenvExists)
    $pasos = @()
    if (-not $DockerUp) { $pasos += 'Docker' }
    if (-not ($DockerUp -and $AppHealthy)) { $pasos += 'Compose' }
    if (-not $WorkerRunning) { $pasos += $(if ($WorkerVenvExists) { 'Worker' } else { 'SinWorker' }) }
    return , $pasos
}

function ConvertTo-QuotedArg {
    param([string]$Value)
    if ($Value -match '[\s"]') { return '"' + ($Value -replace '"', '\"') + '"' }
    return $Value
}

function New-EdgeArguments {
    # Argumentos de Edge para abrir la app como ventana propia, con perfil aparte (ícono propio en la barra de tareas).
    param([string]$Url, [string]$ProfileDir)
    $partes = @(
        "--app=$Url",
        "--user-data-dir=$ProfileDir",
        '--no-first-run',
        '--no-default-browser-check'
    )
    return ($partes | ForEach-Object { ConvertTo-QuotedArg $_ }) -join ' '
}

function Write-LanzadorLog {
    param([string]$LogFile, [string]$Message, [string]$Level = 'INFO')
    try {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $LogFile) | Out-Null
        $linea = '{0} {1} {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $Message
        Add-Content -LiteralPath $LogFile -Value $linea -Encoding UTF8
    } catch { }
}

function Get-WorkerProcesses {
    # Procesos del worker de ESTE repo: python(w) del venv con "-m guitarra_worker", más el hijo que el
    # lanzador de venv de Windows crea con el Python base (mismo CommandLine, su padre es el del venv).
    param([string]$Root)
    $venvScripts = (Join-Path $Root 'worker\.venv\Scripts') + '\'
    $todos = @(Get-CimInstance Win32_Process -Filter "CommandLine LIKE '%guitarra_worker%'" -ErrorAction SilentlyContinue)
    $delVenv = @($todos | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($venvScripts, [StringComparison]::OrdinalIgnoreCase) })
    $ids = @($delVenv | ForEach-Object { $_.ProcessId })
    $hijos = @($todos | Where-Object { $ids -contains $_.ParentProcessId })
    return @($delVenv) + @($hijos)
}

function New-ShortcutArguments {
    # Argumentos de powershell.exe para que un acceso directo corra un script sin consola visible.
    param([string]$ScriptPath)
    return '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ' + (ConvertTo-QuotedArg $ScriptPath)
}

function Get-AccesosDefinicion {
    # Los accesos que se crean: nombre del .lnk y script que ejecutan.
    param([string]$ScriptsDir)
    return @(
        [pscustomobject]@{ Nombre = 'Guitarra'; Script = Join-Path $ScriptsDir 'abrir-guitarra.ps1'; Descripcion = 'Abre la app de practica de guitarra' },
        [pscustomobject]@{ Nombre = 'Cerrar Guitarra'; Script = Join-Path $ScriptsDir 'cerrar-guitarra.ps1'; Descripcion = 'Para la app de guitarra y el worker' }
    )
}

function Invoke-Oculto {
    # Corre un ejecutable sin ventana, sin congelar la UI; devuelve @{ Codigo; Salida }.
    # Codigo -1 si venció el timeout; -2 si Windows no informó el código de salida.
    param([string]$Exe, [string]$Argumentos, [string]$Carpeta, [int]$TimeoutSec)
    Add-Type -AssemblyName System.Windows.Forms
    $salida = [System.IO.Path]::GetTempFileName()
    try {
        $p = Start-Process -FilePath $Exe -ArgumentList $Argumentos -WorkingDirectory $Carpeta -WindowStyle Hidden `
            -RedirectStandardOutput $salida -RedirectStandardError "$salida.err" -PassThru
        $null = $p.Handle   # PowerShell 5.1: sin tomar el handle ahora, ExitCode queda en $null
        $fin = (Get-Date).AddSeconds($TimeoutSec)
        while (-not $p.HasExited -and (Get-Date) -lt $fin) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 100 }
        if (-not $p.HasExited) { try { Stop-Process -Id $p.Id -Force } catch { }; return @{ Codigo = -1; Salida = 'timeout' } }
        $p.WaitForExit()
        $texto = (Get-Content $salida -Raw -Encoding UTF8 -ErrorAction SilentlyContinue) + (Get-Content "$salida.err" -Raw -Encoding UTF8 -ErrorAction SilentlyContinue)
        if ($null -eq $p.ExitCode) { return @{ Codigo = -2; Salida = "sin código de salida. $texto".Trim() } }
        return @{ Codigo = [int]$p.ExitCode; Salida = "$texto".Trim() }
    } finally {
        Remove-Item $salida, "$salida.err" -Force -ErrorAction SilentlyContinue
    }
}
