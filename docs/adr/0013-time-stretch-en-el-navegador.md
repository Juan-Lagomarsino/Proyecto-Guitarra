# 0013 — Time-stretch en el navegador

- Fecha: 2026-12-03
- Estado: aceptada (2026-12-03): signalsmith-stretch
- Fase: 3

## Contexto

La Fase 3 reproduce la canción original (y la mezcla sin guitarra) a 50-100 % de velocidad sin cambiar el tono, con lazo A-B, y todo lo demás (backing, resaltado del mástil y de la tab) lee el mismo transporte en tiempo de canción. Hace falta un time-stretch que: suene bien a 50 % y 75 %, haga el lazo sin clic ni hueco, informe una posición con error menor a 20 ms, cueste poco CPU, pese poco y tenga licencia compatible. El ADR 0004 dejó abierto si entra Tone.js. Este ADR sale del spike F3-T01 (`spikes/acompanamiento/`).

Criterio del plan: si ningún método del navegador sirve a 50 %, se elige el pre-render en el worker. No hizo falta: hay dos que pasan todo lo objetivo.

## Qué se midió y cómo

Chromium 156 (Playwright) en la PC de Juan Pedro (Ryzen 7 5700X, Windows 11), `AudioContext` a 44,1 kHz. Cada candidato reproduce un buffer; un `AudioWorklet` graba la salida con el frame de contexto y se compara contra lo que informa `posicion()`. Reproducible con `node medir.mjs` (ver `spikes/acompanamiento/README.md`); los números crudos están en `spikes/acompanamiento/resultados/timestretch.json`.

- **Posición:** pista de clics cada 1 s de canción; se detecta cuándo se oye cada clic y se compara con la posición informada por el motor en ese instante. `offset` = error medio; `desvío` = desviación estándar (jitter); `máx. tras offset` = peor caso una vez compensado el offset constante.
- **Lazo sin clic ni hueco:** (a) clics con lazo A=3,5 s, B=6,5 s: todos los intervalos entre clics, también el que cruza el empalme, deben valer 1/velocidad; se informa el peor desvío. (b) seno de 440 Hz con lazo de 3 s (cantidad entera de ciclos en cada velocidad): se mide el pico de la señal de error de un seno ideal (clic) y la caída de nivel (hueco). El control es el mismo seno sin lazo: lo que importa es la diferencia con el control.
- **CPU:** CPU de todos los procesos del navegador durante 10 s con la canción en lazo (A=5 s, B=20 s), menos un contexto en silencio, en % de un núcleo (ruido de ±5 puntos; se corrió con la PC sin otra carga).
- **Calidad percibida:** no se mide con números; es la página de escucha a ciegas (`web/escucha.html`, clave en `web/clave.json`).

## Resultados

Candidatos (versiones exactas): `<audio>` nativo con `preservesPitch`; `signalsmith-stretch` 1.3.2; `@soundtouchjs/audio-worklet` 2.1.1; `rubberband-wasm` 3.3.0 con motor R2 y con R3 (fino), estirando el buffer entero en un Worker y reproduciéndolo con lazo de muestras; plan B (archivos pre-renderizados con Rubber Band, aquí con el filtro `rubberband` de ffmpeg, en modo de tiempo real); `Tone.js` 15.1.22 `GrainPlayer`.

| Candidato | Vel. | Posición: offset / desvío / máx. tras offset (ms) | Lazo con clics: peor desvío (ms) | Seno con lazo vs. control: clic (dB) / hueco (dB) | CPU (% núcleo) |
| --- | --- | --- | --- | --- | --- |
| `<audio>` nativo | 50 % | -32,3 / 3,8 / 7,5 | **67,5** | **73,8 vs 2,6** / **-20,6** | 0,5 |
| | 75 % | -19,8 / 5,0 / 7,5 | **44,0** | **80,8 vs 2,1** / **-20,4** | 1,6 |
| signalsmith-stretch | 50 % | 88,5 / 0,3 / 0,5 | 1,7 | 18,1 vs 18,1 / -0,5 | 8,7 |
| | 75 % | 103,0 / 0,4 / 0,8 | 1,8 | 18,7 vs 18,7 / -0,5 | 9,3 |
| SoundTouch (worklet) | 50 % | 49,0 / 4,2 / 6,1 | 19,8 | **71,0 vs 71,0** / -0,6 | 22,2 |
| | 75 % | 91,4 / 4,4 / 7,1 | 12,3 | **55,0 vs 55,0** / -0,8 | 4,9 |
| Rubber Band WASM R2 | 50 % | -12,8 / 0,4 / 0,7 | 2,0 | 13,3 vs 6,3 / -0,5 | 0,9 |
| | 75 % | -6,9 / 0,1 / 0,2 | 0,2 | 23,2 vs 5,9 / -0,5 | 0,2 |
| Rubber Band WASM R3 | 50 % | -3,3 / 0,4 / 0,6 | 1,8 | 23,6 vs 6,6 / -0,5 | 1,2 |
| | 75 % | -1,5 / 0,3 / 0,4 | 1,0 | 9,8 vs 5,7 / -0,5 | 0,8 |
| Plan B (pre-render) | 50 % | -17,0 / 0,3 / 0,4 | 1,5 | 5,6 vs 6,0 / -0,5 | 6,3 (*) |
| | 75 % | -8,3 / 0,3 / 0,4 | 1,0 | 5,0 vs 5,3 / -0,5 | 5,5 (*) |

(*) Es el mismo `AudioBufferSourceNode` que los otros dos de Rubber Band; la diferencia con ellos (0-1 %) es ruido de la medición, no costo del método. Se lo anota por transparencia.

Lectura:

- **Posición.** El jitter (desvío) es menor a 1 ms en signalsmith y Rubber Band y de 4-5 ms en nativo y SoundTouch. El offset es lo que decide la lectura contra los 20 ms. Rubber Band y el plan B cumplen en crudo (≤ 17 ms). Signalsmith informa la posición 88-103 ms adelantada del sonido, pero es un offset determinista y sin ruido: varias velocidades dan 93,9 ms (60 %) y 116,7 ms (100 %), que encajan con `offset ≈ 59,5 + 58·velocidad` ms (la mitad del bloque de 120 ms por (1 + velocidad)); se corrige restando esa constante, y queda con error menor a 1 ms. El nativo tiene -20/-32 ms y SoundTouch +49/+91 ms con 4-7 ms de jitter: no se corrige tan limpio.
- **Lazo.** El `<audio>` nativo no tiene lazo A-B: hay que vigilar `currentTime` y saltar; cada vuelta tarda 44-67 ms de más y se oye un hueco de 20 dB (clic de 74-81 dB sobre el control). Descartado. SoundTouch tiene un empalme aceptable en los clics (12-20 ms de desvío) pero **ensucia un seno puro aun sin lazo** (pico de 55-71 dB sobre su propio nivel de error, el control da lo mismo): son glitches del algoritmo en tiempo real con bloques de 128 muestras, no del lazo.
- **Empalme en Rubber Band y plan B.** El lazo es sobre el buffer ya estirado y sin hueco (-0,5 dB igual que el control); el residuo de 13-24 dB (R2/R3 a 50 %, R2 a 75 %) contra 6 dB del control es el empalme de fase de cualquier lazo cortado en un punto cualquiera; es del orden de lo que tiene un lazo A-B sobre el audio original. Signalsmith lo hace dentro del algoritmo (lazo en el dominio de la entrada) y no suma nada sobre su piso.
- **CPU.** Nativo y los estiradores por buffer, 0-2 %. Signalsmith, ~9 % de un núcleo (cualquier velocidad). SoundTouch, 5-22 %. Los de buffer cuestan al cambiar de velocidad (tabla siguiente).

Costo de re-renderizar al cambiar de velocidad (Rubber Band WASM, buffer de 30 s estéreo, en un Worker):

| Motor | 50 % | 75 % | Extrapolado a una canción de 3 min |
| --- | --- | --- | --- |
| R2 | 0,82 s | 0,53 s | 3-5 s |
| R3 (fino) | 3,7 s | 3,1 s | 19-22 s |

Se podría renderizar solo el tramo del lazo más un margen, pero mientras el usuario mueve A-B el render se repite. Cada velocidad renderizada ocupa memoria (4 min estéreo float32 = 85 MB; a 50 %, 170 MB).

Peso (lo que baja el navegador, minificado / gzip):

| Candidato | Archivos | Peso | Licencia |
| --- | --- | --- | --- |
| signalsmith-stretch | un `.mjs` con el WASM embebido | 114 kB / 47 kB | MIT |
| SoundTouch worklet | `soundtouch-processor.js` + nodo | 79 kB / 19 kB | MPL-2.0 (SoundTouch: LGPL-2.1) |
| rubberband-wasm | UMD + `.wasm` + worker propio | ~274 kB / ~121 kB | GPL-2.0 |
| Tone.js | `Tone.js` | 346 kB / 79 kB | MIT |
| Plan B | nada en el navegador; una copia estirada por velocidad en el servidor | WAV: 10,6 MB (50 %) y 7,1 MB (75 %) por cada 30 s (sin comprimir) | GPL (corre en el worker) |
| Nativo | nada | 0 | sin librería |

## Decisión

**Aceptada el 2026-12-03: `signalsmith-stretch`.** Juan Pedro delegó la elección al orquestador sin hacer la escucha a ciegas, y se tomó la primera opción por las mediciones objetivas. Si en el uso real la calidad a 50 % no convence, se reabre con la opción 2 (Rubber Band R2), que queda medida.

Opciones evaluadas:

1. **Primera opción: `signalsmith-stretch`.** Es lo único en tiempo real que pasa todo: lazo limpio hecho por el propio algoritmo, posición con jitter menor a 1 ms y offset predecible (se compensa con la fórmula de arriba), MIT, 47 kB gzip, y permite cambiar la velocidad o saltar de posición al instante, sin renders ni memoria extra. Eso importa para lo que viene (velocidad con rampa, mover A-B mientras suena, seek del transporte). Cuesta ~9 % de un núcleo y hay que calibrar el offset.
2. **Segunda opción, si en la escucha Rubber Band suena claramente mejor: `rubberband-wasm` R2 con render en un Worker.** Posición y lazo exactos por construcción (reloj del `AudioBufferSourceNode`), CPU casi nula mientras suena, pero hay que esperar el render al cambiar de velocidad (3-5 s por canción entera; se mitiga renderizando solo el lazo) y la licencia es GPL-2.0. Para una app personal con repo privado la GPL no obliga a nada mientras no se distribuya; si alguna vez se distribuye, hay que revisarlo (ver Consecuencias). R3 solo si la escucha lo justifica: el render de 20 s por canción lo vuelve poco práctico.
3. **Plan B (pre-render en el worker a velocidades fijas) queda como último recurso**: funciona y mide igual de bien, pero fija las velocidades (50, 60, 70, 75…), multiplica el almacenamiento por canción y obligaría a ajustar T04 y T06. Solo si los dos anteriores fallan en la escucha.
4. **Descartados:** `<audio>` nativo (lazo roto: hueco de 20 dB y 44-67 ms de error por vuelta) y SoundTouch (ensucia el sonido aun sin lazo; 22 % de CPU a 50 %).

### Tone.js: no

- Su time-stretch es `GrainPlayer` (granular); está en la página de escucha como candidato a ciegas pero no se pudo medir con el mismo arnés: Tone envuelve su propio contexto (`standardized-audio-context`) y no se deja enganchar con nodos nativos. No tiene lazo en el dominio de la entrada ni posición informada, así que el lazo y la posición habría que armarlos igual que en el nativo.
- Su `Transport` duplicaría el transporte único en tiempo de canción que decidió la fase; el motor propio (ADR 0004) ya tiene `Clock`/`ClickSink` inyectables justo para no depender de él.
- El backing es una función pura chart → eventos que se agenda directo con Web Audio; no necesita sintetizadores de Tone.
- Pesa 79 kB gzip (el doble que signalsmith) por usar una fracción.

Se revisa solo si aparece una necesidad que Web Audio pelado no cubra, no por adelantado.

## Alternativas consideradas

- `<audio>` nativo con `preservesPitch`: sin dependencias, pero no tiene lazo A-B y el que se arma a mano falla (ver tabla).
- SoundTouch (`@soundtouchjs/audio-worklet`): liviano, pero glitches en tonos sostenidos y CPU alto a 50 %. Además su receta (tempo por `playbackRate` de la fuente más corrección de tono) hace que la posición dependa del reloj del contexto y no del proceso.
- Rubber Band R3: la calidad que prometa se paga con 19-22 s por canción.
- Pre-render en el worker: ver punto 3 de la decisión.

## Consecuencias

- Cerrado sin escucha (ver Decisión). Referencia original: la escucha a ciegas de Juan Pedro (`spikes/acompanamiento/web/escucha.html`, 7 candidatos a 50 % y 75 % con lazo A-B, puntaje de 1 a 5 por letra). Si signalsmith saca un puntaje parecido o mejor que Rubber Band, queda aceptado signalsmith. Si Rubber Band gana por claridad, se pasa a la opción 2. El orquestador cambia el Estado a "aceptada" o "reemplazada" con el resultado.
- T04 (transporte) y T06 (reproductor) trabajan sobre una interfaz `Stretcher` (cargar buffer, `schedule({posición, velocidad, lazo})`, `posición()` en tiempo de canción) para poder cambiar de motor sin tocar el transporte. La posición que lee la UI compensa el offset del motor (fórmula de signalsmith o el del plan elegido) además de `outputLatency`.
- Signalsmith: a verificar en T04 que el offset sigue la fórmula también con otro `blockMs`; fijar la versión (1.3.2) y copiar el `.mjs` al bundle, nada de CDN.
- F3-T06: la fuente de audio usa el bloque de fábrica de signalsmith (120 ms, sin `configure`), el mismo con el que se midió la fórmula; el offset se resta tal cual en `signalsmithStretcher.ts` (`signalsmithOffsetSeconds`). No se probó con otro `blockMs`: si alguna vez se cambia, hay que volver a medirlo. Verificación pendiente en la prueba manual de la UI (50 %, lazo sin cortes).
- Licencias: signalsmith es MIT (sin restricciones). Si se termina usando Rubber Band: GPL-2.0 (solo la versión 2: la librería `rubberband-wasm` declara `GPLv2`); vale mientras la app sea personal. Si alguna vez se publica o se reparte, hay que ofrecer el código o comprar la licencia comercial de Rubber Band.
- Limitaciones del spike: un solo navegador (Chromium 156), un solo equipo, sin Firefox ni Safari; la calidad percibida queda por escucha; el plan B se generó con el filtro de ffmpeg (Rubber Band en modo de tiempo real), el worker de producción usaría el modo offline, que suena igual o mejor. Los recortes de 30 s salen del segundo 60 de cada canción.
