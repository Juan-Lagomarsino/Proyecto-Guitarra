# Spike de acompañamiento (F3-T01)

Páginas y scripts descartables para elegir el time-stretch del navegador y medir Demucs.
Las decisiones y las tablas están en `docs/adr/0013-time-stretch-en-el-navegador.md` y `docs/adr/0014-separacion-con-demucs.md`. No es código de producción.

## Reglas

- El audio nunca va al repo. Todo (recortes de 30 s, stems, mezclas, render de Rubber Band) vive en `<GUITAR_CACHE_DIR>/f3-spike` (por defecto `~/GuitarApp/cache/f3-spike`).
- Las canciones salen de `<GUITAR_CACHE_DIR>/spike/*.wav` (las mismas 5 del spike de análisis; Flaca es idéntica a `<cache>/UCF9oHXhDMU/original.wav`).
- `node_modules` no se commitea (ya está en el `.gitignore`); `package-lock.json` sí.
- Los JSON de `resultados/` son las mediciones que citan los ADR.

## Escuchar (PowerShell)

```powershell
cd spikes\acompanamiento
npm install                      # una sola vez
node servidor.mjs                # sirve http://127.0.0.1:8765/ (Ctrl+C para cerrar)
Start-Process http://127.0.0.1:8765/   # en otra ventana de PowerShell
```

- `escucha.html`: comparación a ciegas de 7 métodos de time-stretch a 50 % y 75 % con lazo A-B. Cada letra es un método; "Revelar" muestra cuál era cuál. La clave está en `web/clave.json` (no abrir hasta escuchar).
- `separacion.html`: original, sin guitarra, solo guitarra, sin voz (6 y 4 pistas), sincronizados.

## Reproducir las mediciones

Python: el venv del worker con `demucs` instalado (`python -m pip install demucs`). Node: 24. Playwright sale de `e2e/node_modules` (`PLAYWRIGHT_DIR`, por defecto `..\..\e2e`).

```powershell
$py = "..\..\worker\.venv\Scripts\python.exe"
# Demucs: un proceso por canción y modelo (tarda ~1,5-3 min por canción en CPU)
foreach ($m in "htdemucs_6s", "htdemucs") { foreach ($c in "flaca","de-musica-ligera","boys-dont-cry","no-voy-en-tren","cerca-del-fuego") { & $py demucs_separar.py $m $c } }
& $py preparar_audio.py clips    # recortes de 30 s + señales de prueba + plan B (ffmpeg con rubberband)
& $py preparar_audio.py stems    # mezclas sin guitarra / sin voz
& $py resumen_demucs.py          # resultados\demucs.json
& $py acordes_sin_voz.py         # resultados\acordes_sin_voz.json (BTC sobre cada mezcla)
$env:PLAYWRIGHT_DIR = "..\..\e2e"
node medir.mjs                   # resultados\timestretch.json (unos 15 min; no usar la PC mientras mide)
node verificar_paginas.mjs       # humo de las páginas de escucha
```

`medir.mjs` acepta candidatos como argumentos y `VELOCIDADES=0.6,1` / `ARCHIVO_RESULTADO=x.json` por entorno.
