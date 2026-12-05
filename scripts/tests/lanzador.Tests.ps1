# Tests (Pester 3.4, el que trae PowerShell 5.1) de las funciones puras del lanzador.
#   Invoke-Pester .\scripts\tests
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $aqui '..\lanzador-lib.ps1')

function New-TempDir {
    $d = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $d | Out-Null
    return $d
}

Describe 'Read-DotEnv' {
    It 'devuelve vacío si no hay archivo' {
        (Read-DotEnv 'C:\no\existe\.env').Count | Should Be 0
    }
    It 'lee claves, ignora comentarios y saca comillas' {
        $d = New-TempDir
        Set-Content (Join-Path $d '.env') "# comentario`nA=1`nB = `"dos palabras`"`n  # otra`nC=x # nota`n#D=4`nVACIA=" -Encoding UTF8
        $v = Read-DotEnv (Join-Path $d '.env')
        $v['A'] | Should Be '1'
        $v['B'] | Should Be 'dos palabras'
        $v['C'] | Should Be 'x'
        $v.ContainsKey('D') | Should Be $false
        $v['VACIA'] | Should Be ''
        Remove-Item $d -Recurse -Force
    }
}

Describe 'Get-LanzadorConfig' {
    $d = New-TempDir
    It 'usa los defaults sin env ni .env' {
        $c = Get-LanzadorConfig -Root $d -Process @{} -UserHome 'C:\Users\x'
        $c.AppUrl | Should Be 'http://127.0.0.1:8000'
        $c.HealthUrl | Should Be 'http://127.0.0.1:8000/api/v1/health'
        $c.LauncherLog | Should Be 'C:\Users\x\GuitarApp\logs\lanzador.log'
        $c.BrowserProfileDir | Should Be 'C:\Users\x\GuitarApp\navegador'
        $c.DockerTimeoutSec | Should Be 300
        $c.WorkerPython | Should Be (Join-Path $d 'worker\.venv\Scripts\pythonw.exe')
    }
    It 'deriva la URL de API_PORT del .env' {
        Set-Content (Join-Path $d '.env') 'API_PORT=8123' -Encoding UTF8
        (Get-LanzadorConfig -Root $d -Process @{} -UserHome 'C:\Users\x').AppUrl | Should Be 'http://127.0.0.1:8123'
    }
    It 'la variable de entorno gana al .env, y GUITAR_APP_URL gana a API_PORT' {
        Set-Content (Join-Path $d '.env') "GUITAR_APP_URL=http://a:1/`nGUITAR_LANZADOR_DOCKER_TIMEOUT_S=10" -Encoding UTF8
        $c = Get-LanzadorConfig -Root $d -Process @{ GUITAR_APP_URL = 'http://b:2'; API_PORT = '9' } -UserHome 'C:\Users\x'
        $c.AppUrl | Should Be 'http://b:2'
        $c.DockerTimeoutSec | Should Be 10
    }
    It 'respeta GUITAR_EDGE_EXE y GUITAR_BROWSER_PROFILE' {
        $c = Get-LanzadorConfig -Root $d -Process @{ GUITAR_EDGE_EXE = 'D:\e.exe'; GUITAR_BROWSER_PROFILE = 'D:\p' } -UserHome 'C:\Users\x'
        $c.EdgeExe | Should Be 'D:\e.exe'
        $c.BrowserProfileDir | Should Be 'D:\p'
    }
    Remove-Item $d -Recurse -Force
}

Describe 'timeouts no numéricos' {
    It 'usan el default y quedan avisados' {
        $c = Get-LanzadorConfig -Root 'C:\r' -Process @{ GUITAR_LANZADOR_DOCKER_TIMEOUT_S = 'abc'; GUITAR_LANZADOR_HEALTH_TIMEOUT_S = '-5' } -UserHome 'C:\Users\x'
        $c.DockerTimeoutSec | Should Be 300
        $c.HealthTimeoutSec | Should Be 180
        $c.Avisos.Count | Should Be 2
    }
    It 'sin problemas no hay avisos' {
        (Get-LanzadorConfig -Root 'C:\r' -Process @{} -UserHome 'C:\Users\x').Avisos.Count | Should Be 0
    }
}

Describe 'Get-PendingSteps' {
    It 'con todo arriba no falta nada' {
        (Get-PendingSteps -DockerUp $true -AppHealthy $true -WorkerRunning $true -WorkerVenvExists $true).Count | Should Be 0
    }
    It 'con Docker caído falta todo, en orden' {
        (Get-PendingSteps -DockerUp $false -AppHealthy $false -WorkerRunning $false -WorkerVenvExists $true) -join ',' | Should Be 'Docker,Compose,Worker'
    }
    It 'Docker arriba pero app caída: solo compose' {
        (Get-PendingSteps -DockerUp $true -AppHealthy $false -WorkerRunning $true -WorkerVenvExists $true) -join ',' | Should Be 'Compose'
    }
    It 'Docker caído nunca cuenta la app como sana' {
        (Get-PendingSteps -DockerUp $false -AppHealthy $true -WorkerRunning $true -WorkerVenvExists $true) -join ',' | Should Be 'Docker,Compose'
    }
    It 'sin venv avisa SinWorker en vez de lanzar' {
        (Get-PendingSteps -DockerUp $true -AppHealthy $true -WorkerRunning $false -WorkerVenvExists $false) -join ',' | Should Be 'SinWorker'
    }
    It 'worker ya corriendo no se duplica aunque falte el venv' {
        (Get-PendingSteps -DockerUp $true -AppHealthy $true -WorkerRunning $true -WorkerVenvExists $false).Count | Should Be 0
    }
}

Describe 'New-EdgeArguments' {
    It 'arma modo app con perfil propio' {
        New-EdgeArguments -Url 'http://127.0.0.1:8000' -ProfileDir 'C:\Users\x\GuitarApp\navegador' |
            Should Be '--app=http://127.0.0.1:8000 --user-data-dir=C:\Users\x\GuitarApp\navegador --no-first-run --no-default-browser-check'
    }
    It 'entrecomilla el perfil si tiene espacios' {
        New-EdgeArguments -Url 'http://127.0.0.1:8000' -ProfileDir 'C:\Users\Juan Pedro\n' |
            Should Match '"--user-data-dir=C:\\Users\\Juan Pedro\\n"'
    }
}

Describe 'accesos directos' {
    It 'New-ShortcutArguments no muestra consola y entrecomilla la ruta' {
        New-ShortcutArguments 'C:\a b\abrir.ps1' | Should Be '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\a b\abrir.ps1"'
    }
    It 'define Guitarra y Cerrar Guitarra' {
        $defs = Get-AccesosDefinicion -ScriptsDir 'C:\s'
        ($defs | ForEach-Object Nombre) -join ',' | Should Be 'Guitarra,Cerrar Guitarra'
        $defs[0].Script | Should Be 'C:\s\abrir-guitarra.ps1'
    }
}

Describe 'Invoke-Oculto' {
    $cmd = Join-Path $env:SystemRoot 'System32\cmd.exe'
    It 'devuelve 0 si el comando sale bien' {
        (Invoke-Oculto -Exe $cmd -Argumentos '/c exit 0' -Carpeta $env:TEMP -TimeoutSec 20).Codigo | Should Be 0
    }
    It 'devuelve el código de salida real (3)' {
        (Invoke-Oculto -Exe $cmd -Argumentos '/c exit 3' -Carpeta $env:TEMP -TimeoutSec 20).Codigo | Should Be 3
    }
    It 'captura la salida' {
        (Invoke-Oculto -Exe $cmd -Argumentos '/c echo hola' -Carpeta $env:TEMP -TimeoutSec 20).Salida | Should Be 'hola'
    }
    It 'devuelve -1 si vence el timeout' {
        (Invoke-Oculto -Exe $cmd -Argumentos '/c ping -n 10 127.0.0.1' -Carpeta $env:TEMP -TimeoutSec 1).Codigo | Should Be -1
    }
}
