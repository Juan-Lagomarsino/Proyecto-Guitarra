# Genera el audio de prueba del E2E: clics al BPM del resultado grabado (96 bpm, 4/4, 60 s).
# Sin música con derechos. Reproducible: el compás empieza con un tono más agudo (acento).
# Uso: .\scripts\generar-audio-e2e.ps1   (requiere ffmpeg en el PATH)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$salida = Join-Path $root 'e2e\fixtures\audio-prueba.ogg'
$beat = 60 / 96
$expr = "0.6*sin(2*PI*if(lt(mod(t,4*$beat),$beat),1320,880)*t)*exp(-40*mod(t,$beat))"
& ffmpeg -y -loglevel error -f lavfi -i "aevalsrc='${expr}':s=24000:d=60" -ac 1 -c:a libopus -b:a 16k $salida
if ($LASTEXITCODE -ne 0) { throw 'ffmpeg falló' }
Write-Host "Generado: $salida"
