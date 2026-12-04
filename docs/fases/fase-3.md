# Fase 3 — Acompañamiento

Estado: **cerrada, demo aprobada por Juan Pedro el 2026-12-04** (plan aprobado el 2026-12-03)
Referencia: `docs/PLAN.md` § Explorar (acompañamiento), § Pipeline (paso 3, Demucs), § Contratos de API (`GET /songs/{id}/audio/{tipo}`), § Rig › Acompañamiento por el Rig (solo como contexto: en esta fase todo suena por el navegador), ADR 0004 (audio en el navegador) y ADR 0007 (Demucs en Fase 3).

## Criterios de aceptación de la fase (del plan)

1. Selector con las 4 opciones: metrónomo/batería, original, sin guitarra (experimental), backing generado.
2. Velocidad de 50 % a 100 % sin cambio de tono; loop A-B por sección.
3. El mástil y la tab avanzan sincronizados con el audio.

## Punto de partida (relevado en el código)

- El worker deja `original.wav` (48 kHz) en su caché, pero **no sube audio**: el `result` es solo JSON. La API corre en Docker y el worker es nativo, así que no comparten disco.
- `AudioAsset` existe como tabla (kinds `original`, `no_guitar`, `stem`), pero sin repositorio, servicio ni endpoint. No hay `GET /songs/{id}/audio/{tipo}` ni volumen de audio en el compose.
- El chart ya tiene lo necesario para sincronizar: `beat_grid` (beats y downbeats en segundos), secciones con `start_s`/`end_s` y acordes con `t_s`.
- La UI tiene un motor de reproducción con reloj inyectable (`ui/src/playback/`), pero anclado en beats de una `Notation` de ejercicio, no en el tiempo de una canción. No hay reproductor de audio ni Tone.js.
- Demucs no está instalado.

## Decisiones de partida (se registran como ADR en la tarea indicada)

- **Todo en "tiempo de canción".** Un transporte único en segundos de la canción original (posición, velocidad, loop A-B). Las 4 fuentes de sonido y el resaltado del mástil y la tab leen ese mismo transporte. La velocidad escala el reloj; nadie convierte tiempos por su cuenta.
- **El audio viaja por la API, no por disco compartido.** El worker sube el original (comprimido) y la mezcla sin guitarra con su token; la API los guarda en un volumen (`GUITAR_AUDIO_DIR`) y los sirve con Range. Sirve igual cuando la API se mude a Naxxon. La UI baja el audio con `fetch` y su Bearer, y lo decodifica (hace falta el buffer para el time-stretch). — ADR en T02.
- **Time-stretch: se elige midiendo.** Candidatos: signalsmith-stretch (WASM, MIT), Rubber Band (WASM), SoundTouchJS, `preservesPitch` del `<audio>` nativo y, como plan B, pre-render en el worker a velocidades fijas (50, 60… 100 %) con Rubber Band. Se mide calidad a 50 % y 75 %, loop sin cortes, precisión de la posición y peso. Ahí también se decide si entra Tone.js (lo deja abierto el ADR 0004). — ADR 0013 en T01.
- **Demucs no frena el análisis.** La separación es un trabajo aparte que el worker toma después del análisis: el chart aparece en segundos como hoy y "sin guitarra" se habilita cuando termina. Modelo `htdemucs_6s` (da guitarra, y también batería, bajo y voz); se mide si además vale el de 4 pistas. CPU por defecto; GPU solo si el spike muestra que anda en Windows con la RX 6600. — ADR 0014 en T01.
- **Backing generado en el navegador**, como función pura chart → eventos (batería según compás y rasgueo, bajo en la fundamental de cada acorde, acordes rasgueados con el patrón de la sección) sobre la grilla real de beats, así queda alineado con el original. Sonidos: síntesis o samples chicos con licencia libre, guardados en el repo.
- **Metrónomo/batería** sigue la grilla de beats detectada (no un BPM fijo): suena junto con el original si se quiere y respeta los cambios de tempo de la canción.
- **"Sin guitarra" es experimental**: etiqueta visible; si no hay pista, la opción aparece deshabilitada con el motivo ("separando…", "no disponible"). Las otras 3 siempre funcionan.
- **Qué significa "mástil y tab sincronizados"** en esta fase (no hay riffs hasta la Fase 5): durante la reproducción se resaltan la sección y el acorde que suenan en la línea de tiempo; el mástil muestra la forma del acorde actual; y la tab de la sección (los ciclos de acordes con rasgueo que ya generan los ejercicios de canción) avanza nota a nota con el audio. El resaltado compensa `outputLatency`.
- **Sin Rig.** El plan quiere que el backing salga por el Rig cuando exista (Fase 4b). Acá todo suena por el navegador, que es el mismo camino que usará la UI cuando no haya Rig.
- **Canciones ya analizadas:** un comando del worker sube el audio de las canciones que ya tiene en caché y encola su separación, sin re-analizar.

## Tareas

Leyenda: **Ola** = tareas independientes entre sí, en paralelo (worktree propio); cada ola arranca cuando sus dependencias están mergeadas.

| Id | Ola | Objetivo | Depende de | Estado |
| --- | --- | --- | --- | --- |
| F3-T01 | 0 | Spike: time-stretch en el navegador y Demucs en Windows, medidos con las 5 canciones | — | hecha |
| F3-T02 | 0 | API de audio: almacenamiento, subida del worker, descarga con Range | — | hecha |
| F3-T03 | 0 | UI: transporte en tiempo de canción (velocidad, loop A-B, posición) | — | hecha |
| F3-T04 | 1 | Worker: subir el original y comando para canciones ya analizadas | T02 | hecha (corrida real en T11) |
| F3-T05 | 1 | Worker: separación con Demucs como trabajo aparte y subida de "sin guitarra" | T01, T02 | hecha (corrida contra la API en T11) |
| F3-T06 | 1 | UI: fuente de audio (original y sin guitarra) con time-stretch y loop | T01, T03 | hecha (loop real en T11) |
| F3-T07 | 1 | UI: metrónomo/batería sobre la grilla de beats | T03 | hecha |
| F3-T08 | 1 | UI: backing generado (batería + bajo + acordes) desde el chart | T03 | hecha (falta escucha de alineación en T11) |
| F3-T09 | 2 | UI: panel de acompañamiento en la vista de canción (selector, velocidad, loop) | T04, T06–T08 | hecha |
| F3-T10 | 3 | UI: mástil, tab y línea de tiempo siguen al audio | T09 | hecha |
| F3-T11 | 4 | Validación con las 5 canciones, E2E, README y cierre | todas | hecha |
| F3-T12 | 5 | Arreglo: la separación reusa el audio del análisis (no vuelve a buscar en YouTube) | T05, T11 | hecha |

### F3-T01 — Spike de time-stretch y Demucs

- **Archivos:** `spikes/acompanamiento/` (páginas de prueba y scripts, no producción), `docs/adr/0013-time-stretch-en-el-navegador.md`, `docs/adr/0014-separacion-con-demucs.md`.
- **Time-stretch:** página de prueba con los candidatos sobre 30 s de cada canción. Medir: calidad a 50 % y 75 % (escucha de Juan Pedro: el spike deja una página para comparar a ciegas), loop A-B sin clic ni hueco, error de la posición informada contra la real (< 20 ms), CPU, peso del bundle y licencia. Decide también Tone.js sí o no.
- **Demucs:** instalar en el venv del worker (torch CPU ya está), correr `htdemucs_6s` (y `htdemucs` para comparar) sobre las 5 canciones. Medir tiempo por canción, RAM y calidad de la mezcla sin guitarra (restos audibles, escucha). Probar GPU (DirectML u otra) solo si instala limpio. Repetir la medición de acordes con la mezcla sin voz, como pide el ADR 0007.
- **Criterio:** los dos ADR con tablas de mediciones, elección y descartes. Si ningún time-stretch en el navegador sirve a 50 %, el ADR elige el pre-render en el worker y se ajustan T04 y T06 antes de seguir.

### F3-T02 — API de audio

- **Archivos:** `api/` (dominio, repositorio y servicio de `AudioAsset`, router `songs.py` o uno nuevo `audio.py`), migración `0005` si cambian los kinds, `docker-compose.yml` (volumen `audio`), `.env.example` (`GUITAR_AUDIO_DIR`), compose de E2E.
- **Endpoints:** `PUT /songs/{id}/audio/{kind}` (token del worker; reemplaza el anterior; valida tipo y tamaño máximo), `GET /songs/{id}/audio/{kind}` (token de la UI; Range con 206, 416 y `Accept-Ranges`), y `GET /songs/{id}` informa qué kinds hay y si la separación está pendiente, corriendo o falló.
- **Kinds:** `original` y `no_guitar` (se mantienen los nombres del modelo, en inglés como el resto del esquema; el plan dice `sin_guitarra` y se corrige el plan).
- **Criterio:** tests de subida, reemplazo, 401 con el token equivocado, 404, Range (inicio, medio, final, inválido), y que el archivo sobrevive a reiniciar el contenedor (volumen). La API no sabe nada de Demucs ni de ffmpeg.

### F3-T03 — Transporte en tiempo de canción

- **Archivos:** `ui/src/playback/songTransport.ts` (+ tests), reutiliza `Clock` y `FakeClock`. No toca `engine.ts` ni la vista de canción.
- **Qué:** play, pausa, seek, velocidad 0,5–1,0 en vivo, loop A-B (por sección o con dos puntos libres), posición actual en segundos de la canción, eventos de "vuelta del loop" para que las fuentes re-sincronicen, y búsqueda del beat, acorde y sección actuales en el chart.
- **Criterio:** tests con reloj falso: cambio de velocidad a mitad de camino sin saltos de posición, loop exacto en sus bordes, seek fuera de rango, y canción sin `beat_grid`.

### F3-T04 — Subida del original

- **Archivos:** `worker/` (cliente de API con subida de archivo, paso o etapa posterior al resultado que codifica con ffmpeg al formato del ADR de T02 y sube), comando `python -m guitarra_worker --subir-audio` para las canciones en caché.
- **Criterio:** tests con la API falsa (sube una vez; no re-sube si no cambió; un fallo de subida no rompe el análisis, se reintenta). Corrida real: las 5 canciones quedan con `original` en la API.

### F3-T05 — Separación con Demucs

- **Archivos:** `worker/` (paso de separación con caché, armado de "sin guitarra" = suma de pistas menos guitarra, subida), tipo de trabajo `separation` en la cola de la API (encolado al terminar el análisis y por el comando de T04), `scripts/install.ps1` (Demucs y su modelo, idempotente).
- **Criterio:** tests del armado de la mezcla con señales sintéticas, de la caché y del encolado. Corrida real con una canción: `no_guitar` disponible en la API y tiempo registrado. El análisis no espera a la separación.

### F3-T06 — Fuente de audio con time-stretch

- **Archivos:** `ui/src/playback/audioSource.ts` (+ tests), integración del motor elegido en T01. Baja el audio con `fetch` y Bearer, lo decodifica, lo reproduce atado al transporte.
- **Criterio:** tests con reloj falso y motor falso (arranca en la posición del transporte, sigue la velocidad, re-sincroniza en el loop y en el seek, corrige deriva > 30 ms). Prueba manual: 50 % sin cambio de tono y loop de una sección sin cortes.

### F3-T07 — Metrónomo/batería

- **Archivos:** `ui/src/playback/beatClick.ts` (+ tests), reusa el `ClickSink` de la Fase 1.
- **Qué:** clic con acento en cada downbeat, o batería simple (bombo, redoblante, hi-hat según el compás), sobre los beats del chart y escalado por la velocidad. Sin `beat_grid`, cae al BPM del chart.
- **Criterio:** tests de los eventos generados (acentos en downbeats, 3/4 y 4/4, velocidad 50 %, ventana de loop).

### F3-T08 — Backing generado

- **Archivos:** `ui/src/backing/` (función pura chart → eventos, y su reproducción), samples en `ui/public/backing/` con su licencia anotada.
- **Qué:** batería según compás y densidad del rasgueo, bajo en la fundamental (y la quinta) de cada acorde, acordes con el patrón de rasgueo o arpegio de la sección. Usa la versión del chart que se ve (la del usuario si la editó).
- **Criterio:** tests de la generación (cambio de acorde a mitad de compás, sección sin acordes, compás 3/4, acorde con bajo `A/C#`). Prueba manual de que suena alineado con el original.

### F3-T09 — Panel de acompañamiento

- **Archivos:** `ui/src/features/song/` (panel nuevo y su lugar en `SongScreen`), tokens de tema si hacen falta.
- **Qué:** selector de las 4 opciones (sin guitarra con etiqueta "experimental" y deshabilitada con motivo si no está), play/pausa, control de velocidad 50–100 %, "loopear esta sección" desde la línea de tiempo y loop A-B libre, posición con cursor sobre la línea de tiempo.
- **Criterio:** tests con Testing Library (estados de cada opción, velocidad, loop por sección); vista sin scroll horizontal a 375 px.

### F3-T10 — Mástil y tab siguen al audio

- **Archivos:** `ui/src/features/song/` y adaptadores hacia `Fretboard` y `Tab` (sin cambiarles la interfaz salvo lo mínimo).
- **Qué:** con cualquier fuente sonando, la línea de tiempo marca sección y acorde actuales, el mástil muestra la forma del acorde actual y la tab de la sección avanza nota a nota. Compensa `outputLatency`.
- **Criterio:** tests con reloj falso (el índice activo cambia en el `t_s` correcto, también a 50 % y al dar la vuelta el loop). Prueba manual con el original.

### F3-T11 — Validación y cierre

- **Qué:** las 5 canciones con las 4 opciones a 100 %, 75 % y 50 %, más loop de una sección. Tiempos de Demucs por canción. E2E con un audio corto de prueba generado (no música con derechos) en el fixture: selector, velocidad, loop y avance del resaltado. README (instalar Demucs y el comando de subida), capturas en `docs/fases/fase-3/capturas/`, resumen de cierre con evidencia por criterio.


### F3-T12 — La separación reusa el audio del análisis

- **Origen:** validación T11 (`docs/fases/fase-3/validacion.md`, B1). El trabajo de separación de una canción dada de alta por nombre + artista vuelve a buscar en YouTube (`SourceStep` mira `source == "search"` antes que `youtube_id`) y, como la caché del análisis quedó en `song-<id>` (el `youtube_id` no se conocía al encolar), no encuentra el WAV y baja otro audio. En "De música ligera" bajó otro video y la mezcla sin guitarra no corresponde al original.
- **Archivos:** `worker/` (paso de fuente, clave de caché o búsqueda del WAV del análisis, trabajo de separación); UI: el motivo "separando…" de "Sin guitarra" no se ve a 375 px.
- **Criterio:** test de regresión: un trabajo con `source="search"` y `youtube_id` completo se resuelve por el `youtube_id` sin buscar; la separación de una canción analizada por búsqueda usa el mismo WAV del análisis, sin descargar; las cachés existentes (`song-<id>` y `<youtube_id>`) siguen sirviendo. Corrida real: re-separar "De música ligera" y verificar correlación alta entre `no_guitar` y `original` (como en la validación). Motivo visible a 375 px.

## Decisiones de Juan Pedro al aprobar (2026-12-03)

Aprobó las tres propuestas:

1. **Tab sincronizada:** sin riffs hasta la Fase 5, propongo que la tab que avanza sea la de los ciclos de acordes con rasgueo de cada sección (lo que ya generan los ejercicios de canción). Aprobado.
2. **Calidad del time-stretch:** el spike deja una página para comparar los candidatos a 50 %. Necesito tu oído ahí (10 minutos) antes de cerrar el ADR 0013. Aprobado: el spike frena ahí hasta que escuche.
3. **Tiempo de Demucs:** en CPU puede tardar varios minutos por canción. Como corre aparte y no frena el chart, propongo aceptarlo y solo probar GPU si instala limpio. Aprobado.

## Resumen de cierre

Cierre el 2026-12-04. Tareas F3-T01 a F3-T12 hechas; F3-T12 (la separación reusa el audio del análisis) surgió de la validación.

### Criterios, uno por uno

| # | Criterio | Estado | Evidencia |
| --- | --- | --- | --- |
| 1 | Selector con las 4 opciones: metrónomo/batería, original, sin guitarra (experimental), backing generado | Cumple | Panel en la vista de canción (F3-T09). E2E `e2e/tests/z2-acompanamiento.spec.ts`: las 4 opciones con sus estados ("sin guitarra" deshabilitada con "separando…" y habilitada con "experimental" cuando hay pista). Corrida real: las 5 canciones con `original` y `no_guitar` en la API, `separation: done` (`fase-3/validacion.md`, paso 3; "De música ligera" re-separada tras F3-T12, correlación 0,87-0,96 y 0 ms de desfase). Capturas en `fase-3/capturas/`. |
| 2 | Velocidad de 50 % a 100 % sin cambio de tono; loop A-B por sección | Cumple (calidad sonora a confirmar de oído) | signalsmith-stretch (ADR 0013). Motor real: lo que se oye contra el transporte, error máx. 6,4 ms a 100 % y 1,4 ms a 60 %, sin re-sincronizaciones (F3-T06). Loop de 8-15 s, 5 vueltas, a 100 % y 50 % con audio real: sin deriva ni huecos (validación, paso 5). E2E: a 50 % la posición avanza a la mitad y el loop vuelve al inicio de la sección. |
| 3 | El mástil y la tab avanzan sincronizados con el audio | Cumple | F3-T10: sección y acorde activos en la línea de tiempo, forma del acorde en el mástil y tab de la sección (ciclos de acordes con rasgueo, decisión de Juan Pedro) nota a nota; compensa `outputLatency`. Tests con reloj falso a 100 %, 50 % y en la vuelta del loop; E2E: el resaltado cambia con el audio. Metrónomo y backing caen sobre los beats del chart con error 0,000 ms (validación, paso 6). |

### Suites al cierre

Core 350, API 815, worker 413 (+1 salteado: integración con Demucs real, se activa con `GUITAR_TEST_DEMUCS=1`), UI 647, E2E 20 de 20 (`scripts/e2e.ps1`). ruff, eslint, prettier y tsc limpios.

### Decisiones registradas

ADR 0013 (time-stretch: signalsmith; elegido por el orquestador a pedido de Juan Pedro, sin la escucha a ciegas), 0014 (Demucs `htdemucs_6s` en CPU, como trabajo aparte), 0015 (audio por la API), 0016 (backing con síntesis Web Audio).

### Desvíos y pendientes

- **Metrónomo junto con el original:** las decisiones de partida decían que el metrónomo podía sonar junto con el original; F3-T09 dejó las fuentes excluyentes (el criterio del plan habla de un selector). Se puede sumar como capa opcional si Juan Pedro lo quiere.
- **Para la demo, de oído:** calidad del time-stretch a 50 % y 75 %, restos de guitarra en "sin guitarra", timbre del backing, empalme del loop (validación B2: un salto en 30 bordes y una re-sincronización de más en 1 de 6 corridas), y el motivo "separando…" visible a 375 px (la captura de 375 px se toma con la pista ya disponible).
- **Menores aceptados:** el resaltado puede mostrar el final del loop durante ~100 ms al arrancar justo en A con metrónomo o backing; el mástil no dibuja la cejilla (Fretboard no la soporta con eventos); subida de audio con escritura bloqueante en la API (un usuario); la tab de sección se arma en la UI porque la Notation de los ejercicios de canción no trae eventos.
- Las cachés de `song-4` a `song-6` perdieron el paso `no_guitar` al borrar los duplicados del bug B1; en la API siguen con su pista. Una re-separación vuelve a correr Demucs sin descargar.

