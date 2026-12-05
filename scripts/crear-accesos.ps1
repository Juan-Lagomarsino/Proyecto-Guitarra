# Crea los accesos directos "Guitarra" y "Cerrar Guitarra" en el escritorio y el menú Inicio del usuario.
# Idempotente (los pisa, no los duplica). Con -Remove los borra.
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lanzador-lib.ps1')

$root = Split-Path -Parent $PSScriptRoot
$icono = Join-Path $PSScriptRoot 'assets\guitarra.ico'
$carpetas = @(
    [Environment]::GetFolderPath('Desktop'),
    (Join-Path ([Environment]::GetFolderPath('StartMenu')) 'Programs')
)
$accesos = Get-AccesosDefinicion -ScriptsDir $PSScriptRoot

if ($Remove) {
    foreach ($carpeta in $carpetas) {
        foreach ($acceso in $accesos) {
            $lnk = Join-Path $carpeta "$($acceso.Nombre).lnk"
            if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force; Write-Host "Borrado: $lnk" }
        }
    }
    exit 0
}

if (-not (Test-Path $icono)) { Write-Host "Falta el ícono $icono (python scripts\generar-icono.py)"; exit 1 }
$shell = New-Object -ComObject WScript.Shell
foreach ($carpeta in $carpetas) {
    foreach ($acceso in $accesos) {
        $lnk = Join-Path $carpeta "$($acceso.Nombre).lnk"
        $atajo = $shell.CreateShortcut($lnk)
        $atajo.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $atajo.Arguments = New-ShortcutArguments $acceso.Script
        $atajo.WorkingDirectory = $root
        $atajo.IconLocation = "$icono,0"
        $atajo.Description = $acceso.Descripcion
        $atajo.WindowStyle = 7   # minimizada: evita el parpadeo de la consola
        $atajo.Save()
        Write-Host "Acceso listo: $lnk"
    }
}
[void][Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
exit 0
