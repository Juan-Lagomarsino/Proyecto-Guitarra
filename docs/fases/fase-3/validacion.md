# Fase 3: validación real con las 5 canciones (F3-T11b)

Fecha: 2026-12-04. PC de Juan Pedro (Windows 11, Ryzen 7 5700X, Python 3.12 nativo, CPU sin GPU para Demucs).
API en Docker Desktop reconstruida con `docker compose up -d --build` (migración 0006 aplicada, `/api/v1/health`
devuelve `{"status":"ok","db":"ok"}`). Base local vacía al empezar; las 5 canciones se dieron de alta con
`POST /api/v1/songs` (Flaca por link, las otras 4 por título y artista) y el worker nativo corrió en modo loop
(`python -m guitarra_worker`), que es el flujo normal de la app. No se tocó código de producción.

Qué NO cubre este documento y queda para la demo con Juan Pedro (necesita oído): ver "Pendiente para la demo".

## Resultado en una mirada

| Chequeo | Resultado |
| --- | --- |
| Análisis + subida del `original` + separación de las 5 | Las 5 terminan sin errores. **Pero la separación de "De música ligera" se hizo sobre otro video** (bug B1) |
| Alineación del `original.ogg` de la API contra el `original.wav` de la caché | Desfase 0,00 ms en las 5 (inicio, medio y final), duración idéntica; Range responde 206 con `Content-Range` |
| Alineación `no_guitar` contra `original` | 4 de 5 alineadas (0 ms, correlación 0,71-0,98); **canción 3 desalineada** (otra grabación de 350,6 s contra 210,0 s) |
| Loop A-B 8-15 s con el motor real y audio real de Flaca, 5 vueltas, 100 % y 50 % | Sin deriva entre vueltas, sin huecos; 1 re-sincronización por deriva en 1 de 3 corridas a 50 %; 1 salto sospechoso en un borde en 30 (para oído) |
| Metrónomo, batería y backing sobre el chart real (2 canciones pedidas, hechas las 5) | Error 0,000 ms contra los beats crudos de la grilla en las 5 |

## Reproducir

Desde la raíz del repo, en PowerShell.

```powershell
docker compose up -d --build
Invoke-RestMethod http://localhost:8000/api/v1/health

# Alta de las canciones (el token sale del .env; no lo imprimas)
$env:GUITAR_API_TOKEN = (Get-Content .env | Where-Object { $_ -like 'GUITAR_API_TOKEN=*' }).Split('=', 2)[1]
$h = @{ Authorization = "Bearer $env:GUITAR_API_TOKEN" }
$canciones = @(
  @{ url = 'https://www.youtube.com/watch?v=UCF9oHXhDMU' },
  @{ title = 'De música ligera'; artist = 'Soda Stereo' },
  @{ title = "Boys Don't Cry"; artist = 'The Cure' },
  @{ title = 'Cerca del fuego'; artist = 'La Barranca' },
  @{ title = 'No voy en tren'; artist = 'Charly García' }
)
foreach ($c in $canciones) {
  Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/songs -Headers $h `
    -ContentType 'application/json; charset=utf-8' `
    -Body ([Text.Encoding]::UTF8.GetBytes(($c | ConvertTo-Json)))
}

# Worker en loop (Ctrl+C al terminar); procesa análisis, subida y separación
cd worker
.\.venv\Scripts\python -m guitarra_worker

# Estado de cada canción: audio con original y no_guitar, separation = done
foreach ($id in 2..6) { Invoke-RestMethod http://localhost:8000/api/v1/songs/$id -Headers $h | Select-Object id, audio, separation }
```

Los ids de la API son 2 a 6 (el primer id libre de la base fue el 2). Las altas se hicieron con un script de Python
equivalente; el bloque de PowerShell de arriba no se ejecutó tal cual. Carpetas de la caché del
worker (`$HOME\GuitarApp\cache`): Flaca `UCF9oHXhDMU`; las otras 4 `song-3` a `song-6` (el análisis de una búsqueda
no conoce todavía el video, ver el docstring de `steps/source.py`).

Paso 4, alineación del audio que sirve la API (desde `worker/`):

```powershell
.\.venv\Scripts\python ..\spikes\acompanamiento\alineacion_audio.py 2=UCF9oHXhDMU 3=song-3 4=song-4 5=song-5 6=song-6
```

Paso 5, loop con el motor real (baja el original de la API a un archivo y lo mide en Chromium):

```powershell
Invoke-WebRequest http://localhost:8000/api/v1/songs/2/audio/original -Headers $h -OutFile $env:TEMP\flaca.ogg
$env:AUDIO_FILE = "$env:TEMP\flaca.ogg"; $env:PLAYWRIGHT_DIR = "e2e"
node spikes\acompanamiento\medir-loop.mjs 1 0.5      # LOOP="8,15" VUELTAS=5 por defecto
```

Paso 6, eventos del metrónomo, batería y backing contra los beats del chart:

```powershell
$env:SONG_IDS = "2,3,4,5,6"
ui\node_modules\.bin\vitest run --root ui --config ../spikes/acompanamiento/alineacion-eventos.vitest.config.ts --silent=false
```

## Paso 3: análisis, subida y separación por canción

Tiempos tomados del log del worker (`worker.log`) y de los timestamps de las llamadas a la API. "Análisis" va de
que el worker reclama el trabajo hasta `POST /jobs/{id}/result`; "subida" es del resultado hasta el `PUT` 201 del
`original` (incluye codificar el WAV a Opus con ffmpeg); "Demucs" es lo que informa el paso `no_guitar`
(`htdemucs_6s`, CPU); "separación total" va de que el worker reclama el trabajo `separation` hasta el `PUT` 201 de
`no_guitar` (suma bajar el audio de nuevo, ver B1, codificar y subir).

| Id | Canción | Duración | Análisis | Subida original | Demucs | Separación total | original.wav | original.ogg | no_guitar.ogg |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | Flaca | 272,1 s | 18,0 s (con pasos en caché) | 2,0 s | 93,3 s | 98,2 s | 52,2 MB | 5,41 MB | 5,53 MB |
| 3 | De música ligera | 210,0 s | 20,5 s | 1,5 s | 122,5 s (sobre 350,6 s, B1) | 130,1 s | 40,3 MB | 4,21 MB | 6,82 MB (otro video) |
| 4 | Boys Don't Cry | 174,2 s | 11,6 s | 1,2 s | 59,8 s | 64,5 s | 33,4 MB | 3,15 MB | 3,04 MB |
| 5 | Cerca del fuego | 145,4 s | 10,9 s | 1,1 s | 48,2 s | 55,2 s | 27,9 MB | 2,97 MB | 2,87 MB |
| 6 | No voy en tren | 183,2 s | 12,7 s | 1,4 s | 66,0 s | 73,8 s | 35,2 MB | 3,67 MB | 3,73 MB |

- Demucs en CPU anda cerca de 0,3-0,45x del tiempo real (48-93 s para canciones de 2,4-4,5 min). Aceptable, como
  decidió la fase: corre aparte y no frena el chart. El análisis (10-20 s) aparece mucho antes.
- El `.ogg` es Opus 48 kHz estéreo: 3-5,4 MB por canción, sin errores de subida ni reintentos en el log.
- Flaca tenía casi todos los pasos en caché de la Fase 2 (reusa), por eso su "análisis" mide solo cifraclub, rasgueo
  (Ollama, 18 s) y armado. Las otras 4 bajaron el audio con yt-dlp (1-2 s), midieron beats, estructura y acordes reales.
- Todos los estados finales por la API: `audio = ['original', 'no_guitar']`, `separation = "done"`.
- Ningún error ni traza en el log (solo warnings de librosa por señales cortas en la estructura y el aviso de
  HF Hub por falta de `HF_TOKEN`).

## Paso 4: alineación del audio que sirve la API

`spikes/acompanamiento/alineacion_audio.py`: GET del `.ogg` (200 completo y `Range: bytes=0-1023` -> 206 con
`Content-Range: bytes 0-1023/<total>`), decodifica con ffmpeg a mono 48 kHz y correlaciona en 3 tramos de 20 s
(inicio, medio, final).

**`original.ogg` de la API contra `original.wav` de la caché** (criterio: desfase < 10 ms):

| Id | Duración wav / ogg | Desfase inicio / medio / fin | Correlación | Range |
| --- | --- | --- | --- | --- |
| 2 | 272,09 / 272,09 s | 0,00 / 0,00 / 0,00 ms | 0,999 | 206, 1024 B, `bytes 0-1023/5414066` |
| 3 | 210,05 / 210,05 s | 0,00 / 0,00 / 0,00 ms | 0,997 | 206, `bytes 0-1023/4205079` |
| 4 | 174,16 / 174,16 s | 0,00 / 0,00 / 0,00 ms | 0,998 | 206, `bytes 0-1023/3152034` |
| 5 | 145,44 / 145,44 s | 0,00 / 0,00 / 0,00 ms | 0,997 | 206, `bytes 0-1023/2965882` |
| 6 | 183,17 / 183,17 s | 0,00 / 0,00 / 0,00 ms | 0,997 | 206, `bytes 0-1023/3669840` |

Cumple con holgura: desfase 0 (resolución de una muestra, 0,02 ms), mismas duraciones y sin deriva entre inicio y
final. La correlación de 0,997-0,999 es el costo de la compresión Opus.

**`no_guitar.ogg` contra `original.ogg`** (misma grabación: desfase 0 y correlación alta; baja porque se sacó la
guitarra):

| Id | Duración no_guitar | Desfase inicio / medio / fin | Correlación |
| --- | --- | --- | --- |
| 2 | 272,09 s | 0,00 / 0,00 / 0,00 ms | 0,958 / 0,926 / 0,921 |
| **3** | **350,59 s (el original dura 210,05 s)** | **+6176 / -7513 / +1899 ms** | **0,020 / 0,064 / 0,037** |
| 4 | 174,16 s | 0,00 / 0,00 / -0,21 ms | 0,706 / 0,785 / 0,916 |
| 5 | 145,44 s | 0,00 / 0,00 / 0,00 ms | 0,717 / 0,882 / 0,929 |
| 6 | 183,17 s | 0,00 / 0,00 / 0,00 ms | 0,977 / 0,964 / 0,945 |

La canción 3 es el bug B1 (abajo). Las otras 4 están alineadas a la muestra (el -0,21 ms del tramo final de la 4 son 10 muestras
de 48 kHz; despreciable). Una correlación de 0,71 en el inicio de la 4 y la 5 indica que ahí la
guitarra pesa mucho en la mezcla (intro de guitarra sola); es esperable y es justo lo que hay que escuchar.

## Paso 5: loop A-B con el motor real

`spikes/acompanamiento/medir-loop.mjs` (usa `web/fuente.ts`, ahora con parámetro `url` para audio real):
`signalsmithStretcher` + `audioSource` + `songTransport` reales en Chromium (Playwright, `AudioContext` 44,1 kHz,
`outputLatency` 40 ms), con el `original.ogg` de Flaca que sirvió la API. Lazo 8-15 s (7 s, una sección), 5 vueltas, a
100 % y a 50 %. Un `AudioWorklet` graba la salida antes del dispositivo. Se midió:

- **Error de posición** (oído contra transporte): desfase entre la envolvente grabada y la del original leído a la
  posición del transporte (resolución 5 ms), en los 2 s siguientes al inicio de cada vuelta y los 2 s previos a su
  final. Un tramo es 'oído adelantado' si el valor es negativo. A 100 % se verificó además a nivel de muestra.
- **Clic o hueco en el borde:** energía de ventanas de 20 ms a +-150 ms de cada vuelta contra el primer percentil del
  resto de la grabación (hueco si cae muy por debajo), y salto máximo muestra a muestra a +-30 ms contra el p99,9
  del resto (clic si supera 1).
- **Re-sincronizaciones:** cantidad de `schedule()` al stretcher (1 = solo el play; el motor repite el lazo solo).

Tres corridas completas (cada una: 100 % y 50 %). Desfase en el punto de grabación en ms (las columnas son las 5
vueltas, promedio de inicio y final); a sumar `outputLatency` = 40 ms para pasar a lo que oyen los auriculares:

| Corrida | Vel. | Desfase por vuelta (ms) | Medio | Máx abs | Re-sincronizaciones | Salto máx en borde / ref (5 bordes) | Energía mín 20 ms / p1 del resto |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 100 % | -35, -35, -35, -35, -35 | -35,0 | 35 | 1 | 0,03-0,07 | 0,45-0,62 |
| 1 | 50 % | -33, -30, -38, -40, -43 | -36,5 | 45 | **2** | 0,04-0,06 | 0,42-0,59 |
| 2 | 100 % | -40, -45, -48, -50, -50 | -46,5 | 50 | 1 | 0,03-0,07, **1,37** (vuelta 5) | 0,51-0,66 |
| 2 | 50 % | -30, -30, -40, -45, -45 | -38,0 | 45 | 1 | 0,04-0,06 | 0,42-0,59 |
| 3 | 100 % | -43, -45, -43, -43, -43 | -43,0 | 45 | 1 | 0,03-0,08 | 0,51-0,65 |
| 3 | 50 % | -28, -33, -33, -35, -33 | -32,0 | 35 | 1 | 0,04-0,06 | 0,43-0,59 |

Lectura:

- **Sin deriva entre vueltas.** El desfase se mantiene entre -25 y -50 ms durante las 5 vueltas, a ambas
  velocidades; no se acumula (un primer intento mostró -35 a -110 ms creciente, pero era un defecto de la propia
  medición: el paso de la envolvente se redondeaba a 221 muestras en vez de 220,5 y acumulaba 0,23 % de deriva; ya
  corregido en `medir-loop.mjs`). A 100 %, la medición a nivel de muestra coincide (-36 a -46 ms).
- **Magnitud del error contra el criterio (< 20 ms):** el desfase del punto de grabación (-35...-50 ms) incluye el
  corrimiento por la latencia de salida que compensa la UI (`outputLatency` = 40 ms): neto en los auriculares
  de unos 10 ms o menos (-50 + 40 = -10 ms en el peor caso, -35 + 40 = +5 ms en el mejor), suponiendo que la UI resta
  `outputLatency` al leer la posición, como dice el ADR 0013. Cumple, pero el cálculo es indirecto (no se midió el
  camino hasta el parlante). La variación entre corridas (-35, -46, -43 ms) es la del arranque.
- **Hueco: no hay.** La energía mínima en la ventana de 20 ms de cada borde nunca baja del 42 % del p1 del resto de
  la grabación; es decir, no cae por debajo de lo que ya pasa en los pasajes callados de la canción. Ningún borde
  tiene silencio.
- **Clic: 1 caso en 30 bordes con salto 1,37x el p99,9 del resto** (corrida 2, 100 %, vuelta 5). Los otros 29 están
  por debajo de 0,08x. Un salto sobre el p99,9 no es por sí solo un clic audible (puede ser un transitorio de
  la música al empalmar), y no se reprodujo en las otras 2 corridas a 100 %. En dos corridas de prueba anteriores
  (con la medición del desfase todavía mal, mismo motor y mismo audio) aparecieron 1,00, 0,70, 1,03 y 1,37 en
  bordes sueltos, siempre de a uno o dos por corrida. Es esporádico: **se deja para el oído** (ver pendiente).
- **Re-sincronizaciones: 1 (solo el play)** en 5 de 6 corridas: el lazo lo hace el propio motor (como decía el ADR 0013) y
  `audioSource` no tiene que corregir. En la corrida 1 a 50 % hubo **2** (una corrección por deriva > 30 ms); no se
  vio un salto asociado en sus bordes (0,04-0,06x) ni deriva del desfase. Esto es compatible con el diseño
  (corrige si el motor se aleja del transporte más de 30 ms) y se informa porque las demás corridas no lo necesitaron.

## Paso 6: metrónomo, batería y backing contra los beats del chart

`spikes/acompanamiento/alineacion-eventos.vitest.ts` (corre con vitest sobre `ui`, sin CI): baja el chart eléctrico
de la API y compara los tiempos de `generateBeatEvents` (clic y batería, `ui/src/playback/beatClick.ts`) y de
`generateBacking` (`ui/src/backing/generate.ts`) contra los `beats_s` y `downbeats_s` **crudos** de `beat_grid`, no
contra la `BeatTimeline` del generador (para no medir con la misma vara). Tolerancia 5 ms.

| Id | Canción | Compás, BPM | Beats / downbeats | Clic (eventos, error máx) | Acentos vs downbeats | Batería (eventos, error máx) | Backing (eventos) | Bombo y bajo error máx | Todo el backing en subdivisión, error máx |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | Flaca | 4/4, 109,4 | 490 / 124 | 490, 0,000 ms | 124/124, 0 de más | 980, 0,000 ms | 2371 | 0,000 ms | 0,000 ms |
| 3 | De música ligera | 4/4, 124,0 | 402 / 102 | 402, 0,000 ms | 102/102, 1 de más | 804, 0,000 ms | 2063 | 0,000 ms | 0,000 ms |
| 4 | Boys Don't Cry | 4/4, 166,6 | 419 / 106 | 419, 0,000 ms | 106/106, 1 de más | 838, 0,000 ms | 2131 | 0,000 ms | 0,000 ms |
| 5 | Cerca del fuego | 4/4, 115,1 | 236 / 61 | 236, 0,000 ms | 61/61, 0 de más | 472, 0,000 ms | 1205 | 0,000 ms | 0,000 ms |
| 6 | No voy en tren | 4/4, 123,6 | 373 / 94 | 373, 0,000 ms | 94/94, 0 de más | 746, 0,000 ms | 1756 | 0,000 ms | 0,000 ms |

- Cumple (< 5 ms): un evento por beat, todos los downbeats con acento y ningún evento desplazado. Bombo y bajo caen
  en beats; las subdivisiones (rasgueo, hi-hat de corchea) caen en 1/12 de beat entre beats consecutivos de la grilla
  real, así que acompañan los cambios de tempo.
- El 0,000 ms es esperable, ya que el generador interpola sobre los mismos `beats_s`: este chequeo valida
  que no se pierde ni se corre ningún beat, que el compás se cuenta bien y que se usan los tiempos reales, no un BPM
  fijo. **No valida que la grilla detectada coincida con lo que se oye**: eso es lo que hay que escuchar.
- Los acentos "de más" (canciones 3 y 4, 1 cada una) son compases contados después del último downbeat detectado:
  caen igual sobre un beat de la grilla.
- Eventos fuera de la grilla (antes del primer beat o después del último, donde el generador extrapola con el
  intervalo del borde): 23, 145, 241, 61 y 17 eventos (1-11 % del backing). No tienen beat crudo contra el que medir; son
  las intros y colas largas (en la canción 4, 241 eventos ~ 14 s de cola). Detalle menor, no es un error.

## Problemas encontrados

### B1 (bloqueante para "sin guitarra"): el trabajo de separación vuelve a resolver el video y puede elegir otro

**Qué pasa.** Para una canción dada de alta por título y artista, el trabajo de separación no reusa la caché ni la
resolución del análisis: vuelve a buscar en YouTube y vuelve a bajar el audio. En "De música ligera" la búsqueda
devolvió otro video la segunda vez, así que **el `no_guitar` de la canción 3 es otra grabación** (350,6 s,
`JaEJgQ2aUJE`) y el `original` es el de 210,0 s (`T_FkEw27XJ0`). Al activar "sin guitarra" en la UI, sonaría otra
versión, con otra duración, sin relación con el chart ni con la posición del transporte.

**Evidencia.**

- `$HOME\GuitarApp\cache\T_FkEw27XJ0\steps\source.json` (carpeta del trabajo de separación, nombre = `youtube_id`
  que le llegó): `youtube_id: "JaEJgQ2aUJE"`, `duration_s: 351`, `resolved_from: "search"`.
  `song-3\steps\source.json` (análisis): `youtube_id: "T_FkEw27XJ0"`, `duration_s: 211`.
- `T_FkEw27XJ0\original.wav` pesa 67,3 MB (350,6 s) y `song-3\original.wav` 40,3 MB (210,0 s).
- `alineacion_audio.py`: `no_guitar` de 350,59 s contra `original` de 210,05 s, correlación 0,02-0,06 y desfases de
  segundos (tabla del paso 4).
- En el log del worker, el trabajo 10 (separación de la canción 3) muestra `Paso source: ejecutando`,
  `Paso download: ejecutando` y `Demucs ... (351 s de audio)`; el análisis (trabajo 5) dio 210 s.
- Las canciones 4, 5 y 6 tienen la misma duplicación de carpetas (`song-N` y `<youtube_id>`, WAV duplicado), pero la
  búsqueda eligió el mismo video por suerte (mismo tamaño de WAV, correlación del paso 4 alta).

**Causa probable** (de la lectura de `worker/src/guitarra_worker/steps/source.py` y `pipeline/registry.py`, sin
modificar nada): el trabajo `separation` llega con `source = "search"` y `youtube_id` ya completo (la API lo
guardó al terminar el análisis), así que el runner usa `<cache>/<youtube_id>` como carpeta (vacía), pero
`SourceStep.run` mira primero `job.source` y, al ser `"search"`, vuelve a buscar por título y artista en vez de usar el
`youtube_id` que ya trae. Después `DownloadStep` baja el audio de lo que haya resuelto. La búsqueda no es estable entre
corridas.

**Arreglo sugerido (fuera de alcance de esta tarea):** en `SourceStep` (o en el armado del trabajo), si el trabajo ya
trae `youtube_id`, resolver por ese id (`_from_youtube`) sin importar `source`; idealmente, que el paso `separation`
reuse el WAV del análisis (misma carpeta de caché que el análisis, que es `song-<id>` cuando el análisis no conocía el
video). Test de regresión: un trabajo `separation` con `source="search"` y `youtube_id` poblado no debe llamar a
`search`. Mientras no se arregle, el `no_guitar` de la canción 3 es inservible y reencolarla repetiría el problema.

### B2 (menor): salto esporádico en un borde del lazo a 100 %

Ver paso 5: 1 borde de 30 con salto 1,37x del p99,9 del resto; no reproducible. No se atribuye a nada del código sin
oído. Si Juan Pedro oye un clic al dar la vuelta, este es el dato para reabrirlo.

### Observaciones sin bug

- El `original` de Flaca ya existía en la caché de la Fase 2 y se subió sin descargar; `original.upload.json` queda
  anotado para que `--subir-audio` no vuelva a subir lo que no cambió.
- Cerca del fuego tiene artista La Barranca (de `spikes/analisis/songs.py`, lo que el worker usó en la búsqueda).

## Pendiente para la demo con Juan Pedro (necesita oído)

No se puede medir con instrumentos; hay que escuchar en la UI (y se reportan acá solo como verificaciones por hacer):

1. **Calidad del time-stretch a 50 % y 75 %** con signalsmith sobre las 5 canciones (artefactos de fase, "reverb" en
   voces y guitarras, golpes de batería borrosos).
2. **Restos de guitarra en "sin guitarra"** (etiqueta experimental): especialmente la intro de Boys Don't Cry y Cerca
   del fuego (correlación más baja con el original). **Canción 3 no se puede evaluar hasta arreglar B1.**
3. **Timbre y mezcla del backing generado**, y que suene alineado con el original en 2-3 canciones distintas (el
   chequeo de datos del paso 6 asegura que los eventos caen en los beats de la grilla, no que la grilla coincida
   con lo que se oye en las partes con cambios de tempo).
4. **El empalme del lazo:** dar 5-10 vueltas de una sección a 100 % y 50 %, con atención a algún clic (B2).
5. **Resaltado de mástil y tab** contra el audio, con las 4 fuentes y a 50 %.
6. Metrónomo/batería junto con el original (acento en el 1, que se sienta sobre el golpe de la canción).

## Archivos de esta tarea (todo en `spikes/acompanamiento/` y `docs/`)

- `spikes/acompanamiento/alineacion_audio.py` (paso 4).
- `spikes/acompanamiento/medir-loop.mjs` y `spikes/acompanamiento/web/fuente.ts` (parámetro `url`; paso 5).
- `spikes/acompanamiento/alineacion-eventos.vitest.ts` y `alineacion-eventos.vitest.config.ts` (paso 6).
- Este documento.
