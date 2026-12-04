# Fase 4a — Prueba de audio en Windows

Estado: **en curso** (plan aprobado por Juan Pedro el 2026-12-04)
Referencia: `docs/PLAN.md` § Rig de audio (stack, cadena, grabación), § Protocolo UI ↔ Agente Rig (solo como contexto: el WebSocket es de la 4b), § Riesgos (latencia con ASIO4ALL, NAM sin interfaz gráfica).

## Criterios de aceptación de la fase (del plan)

1. `install.ps1` idempotente: driver ASIO, plugins VST3 gratuitos (NAM, cargador de IR, gate, chorus, delay, reverb, limitador) y los dos hosts candidatos.
2. Latencia de ida y vuelta medida primero con el driver solo y después con cada host (cable de loopback salida → entrada y un script que mide el retardo de un impulso). Objetivo ≤ 12 ms, aceptable hasta 15 ms.
3. Guitarra por la UM2 → cadena completa → auriculares, sin clics ni cortes durante 10 minutos, con cada candidato.
4. Modelo NAM cargado sin interfaz gráfica; cambio de preset y bypass por script en menos de 1 s.
5. Grabación de prueba: voz + guitarra con efectos + guitarra limpia, en tres WAV sincronizados.
6. Todo sobrevive a un reinicio de la PC. ADR con el host ganador y las mediciones de los dos.
7. Si ningún host baja de 15 ms por culpa del driver, se documenta con números y se decide con Juan Pedro antes de seguir.

## Punto de partida

- No hay nada del Rig en el repo. `scripts/install.ps1` solo prepara el worker, aunque ya dice "y, más adelante, el Rig".
- Hardware: Behringer UM2. Entrada 1 es XLR con phantom (BM-800), entrada 2 es instrumento (guitarra). Behringer deriva a ASIO4ALL.
- El acompañamiento de la Fase 3 suena por el navegador. En la 4a no se toca la UI ni la API.

## Decisiones de partida

- **Un paquete nuevo, `rig/`, con su propio venv de Python 3.12** (`rig/.venv`), separado del worker. El worker arrastra torch y Demucs, y el Rig tiene que ser liviano y arrancar rápido. Comparte con el worker solo las convenciones (pyproject, ruff, pytest). → ADR 0017 en T01.
- **Interfaz única de host.** `RigHost` (protocolo de Python) con `start`, `stop`, `load_preset`, `set_bypass(bloque | todo)`, `status` (latencia informada, cortes, preset). Los dos candidatos la implementan. Así la medición es la misma para los dos, y la 4b (WebSocket) no depende de cuál gane.
- **Preset = JSON** según el plan (plugins, parámetros, modelo NAM, IR). En la 4a alcanzan 2 o 3 presets de prueba (clean con chorus, crunch, y bypass total), no la biblioteca: esa es de la 4b.
- **Dos drivers, no uno.** Además de ASIO4ALL se mide **FlexASIO** (gratis, open source, ASIO sobre WASAPI). El plan pide probar una alternativa gratuita si aparece, y esta es la obvia.
- **Medición reproducible.** Un script mide el retardo de un impulso por correlación, 20 repeticiones por configuración, con buffer de 64, 128 y 256 muestras a 48 kHz. Informa la mediana y el peor caso. La latencia que dice el driver se anota, pero no cuenta.
- **Los modelos NAM y las IR no se versionan.** Un script los baja a `%USERPROFILE%\GuitarApp\rig\models` con su licencia anotada. Si una fuente pide cuenta (Tone3000 puede pedirla), el script pide la ruta del archivo que bajaste vos.
- **Instaladores de terceros con versión y hash fijos.** `install.ps1` baja cada uno de su sitio oficial, verifica el SHA-256 y no reinstala si ya está. Lo que pida permisos de administrador o un asistente gráfico (posiblemente ASIO4ALL), el script lo avisa y espera: no lo saltea.

## Tareas

Leyenda: **Ola** = tareas independientes entre sí, en paralelo (worktree propio). Cada ola arranca cuando sus dependencias están mergeadas. 🎸 = necesita a Juan Pedro con el hardware.

| Id | Ola | Objetivo | Depende de | Estado |
| --- | --- | --- | --- | --- |
| F4a-T01 | 0 | Esqueleto de `rig/`, elección de plugins VST3 y drivers, e instalación idempotente | — | hecha (falta instalar NAM y FlexASIO con UAC en T05) |
| F4a-T02 | 0 | Medidor de latencia por impulso (driver solo, sin host) | — | hecha (falta la medición real en T05) |
| F4a-T03 | 1 | Host A: sounddevice (ASIO) + pedalboard con la cadena completa | T01 | hecha (NAM sin verificar con el plugin real) |
| F4a-T04 | 1 | Host B: Carla sin interfaz gráfica controlado por OSC | T01 | hecha (NAM sin verificar; cambio de preset corta ~0,6 s) |
| F4a-T03a | 1 | Contrato `RigHost` y esquema de preset (agregada para que A y B vayan en paralelo) | T01 | hecha |
| F4a-T01b | 1 | Limitador sin latencia: ZaMaximX2 suma 10 ms de lookahead (hallazgo de T03) | T03, T04 | hecha (LoudMax: 1,4 ms; techo forzado en -1 dBFS) |
| F4a-T05a | 1 | Medición de latencia dentro de cada host (ASIO4ALL admite un solo cliente) | T03, T04 | hecha (host B queda como cota inferior derivada) |
| F4a-T05 | 2 | 🎸 Sesión de medición: latencia de los 2 drivers y los 2 hosts, 10 min tocando, cambio de preset | T02–T04 | pendiente |
| F4a-T06 | 3 | Grabación de prueba de 3 WAV sincronizados en el host ganador | T05 | pendiente |
| F4a-T07 | 4 | 🎸 Reinicio de la PC, README y cierre de la fase | todas | pendiente |

### F4a-T01 — Esqueleto, plugins e instalación

- **Archivos:** `rig/` (pyproject, `src/guitarra_rig/`, tests), `scripts/install.ps1` (sección Rig), `rig/instaladores.json` (versión, URL oficial, SHA-256 y licencia de cada pieza), `.env.example`, `docs/adr/0017-rig-paquete-y-plugins.md`.
- **Qué:** elegir y documentar, con su licencia, un VST3 gratuito para Windows por bloque: NAM (plugin oficial), cargador de IR, gate, chorus, delay, reverb y limitador. Sin cuentas pagas ni bundles que pidan registro. Drivers: ASIO4ALL y FlexASIO. Hosts: `sounddevice` + `pedalboard` (pip, en `rig/.venv`) y Carla.
- **Criterio:** correr `install.ps1` dos veces seguidas; la segunda no baja ni instala nada. Al final, `python -m guitarra_rig --diagnostico` lista los dispositivos ASIO y carga cada VST3 en pedalboard sin error. Tests del chequeo de hash y de "ya instalado" con archivos falsos.

### F4a-T02 — Medidor de latencia

- **Archivos:** `rig/src/guitarra_rig/medicion/` (+ tests), comando `python -m guitarra_rig medir-latencia --driver ... --buffer ...`.
- **Qué:** emite un impulso (o un chirp corto) por la salida, lo graba por la entrada y calcula el retardo por correlación cruzada. Hace 20 repeticiones, informa mediana y peor caso en ms y en muestras, y guarda un CSV en `docs/fases/fase-4a/mediciones/`. Avisa si no detecta el impulso (cable mal puesto, volumen bajo) en vez de inventar un número.
- **Criterio:** tests con señales sintéticas (retardo conocido, ruido, impulso ausente, recorte) que dan el retardo exacto ±1 muestra. El modo "driver solo" no carga ningún plugin.

### F4a-T03 — Host A (sounddevice + pedalboard)

- **Archivos:** `rig/src/guitarra_rig/hosts/` (`RigHost` y `pedalboard_host.py`), `rig/src/guitarra_rig/presets/` (esquema del preset, validador y 2 o 3 presets de prueba).
- **Qué:** stream dúplex ASIO, la cadena del plan en orden fijo y el canal de guitarra configurable. Carga el modelo NAM por estado del plugin, sin abrir su ventana. Bypass por bloque y total, cambio de preset y contador de cortes (callbacks tarde o under/overflow). El callback de audio no reserva memoria ni toca disco.
- **Criterio:** tests con un stream falso (orden de la cadena, bypass, cambio de preset < 1 s, conteo de cortes, preset inválido rechazado). Prueba manual corta del dev, si hay dispositivo: sonido limpio sin guitarra, con un generador.

### F4a-T04 — Host B (Carla)

- **Archivos:** `rig/src/guitarra_rig/hosts/carla_host.py` (+ tests), plantilla de proyecto de Carla generada desde el preset.
- **Qué:** arrancar Carla sin interfaz gráfica (`carla` con `--no-gui` u otro modo que funcione en Windows) con el driver ASIO elegido. Cargar la cadena del preset, fijar el modelo NAM por estado del plugin y controlar bypass y cambio de preset por OSC. Leer cortes y latencia por lo que Carla exponga.
- **Criterio:** tests del armado del proyecto y de los mensajes OSC contra un servidor OSC falso. Si Carla en Windows no puede correr sin interfaz gráfica, o no puede fijar el modelo NAM, se documenta con evidencia en el ADR y el candidato queda descartado (está previsto como riesgo en el plan).

### F4a-T05 — 🎸 Sesión de medición

Es la única parte que no se puede hacer sin vos. Te paso una guía paso a paso y yo corro los scripts.

- **Necesito:** un cable de loopback de la salida de la UM2 a la entrada 2 (por ejemplo, de la salida de auriculares o de las RCA a un plug de 6,35 mm, con el volumen bajo), la guitarra y los auriculares. Son unos 45 a 60 minutos.
- **Qué se mide:** latencia con cada driver solo (ASIO4ALL y FlexASIO, con buffers de 64, 128 y 256), y después cada host con la cadena completa sobre el mejor driver. Además, 10 minutos tocando con cada host (los cortes los cuenta el script y vos me decís si escuchaste clics), y el cambio de preset y el bypass cronometrados por script.
- **Criterio:** `docs/adr/0018-host-del-rig.md` con la tabla de mediciones de los 2 drivers y los 2 hosts, y el ganador según el criterio del plan (la menor latencia sin cortes en 10 minutos; si empatan, gana A). **Parada:** si nada baja de 15 ms por culpa del driver, frenamos y lo decidimos juntos.

### F4a-T06 — Grabación de prueba

- **Archivos:** `rig/src/guitarra_rig/grabacion/` (+ tests), comando `python -m guitarra_rig grabar --segundos N`.
- **Qué:** 3 WAV a 48 kHz del mismo flujo de audio: voz seca (entrada 1), guitarra con efectos y guitarra limpia (entrada 2). Se escriben a disco desde un hilo aparte, nunca desde el callback de audio, en `%USERPROFILE%\GuitarApp\recordings\`.
- **Criterio:** tests de que los 3 archivos tienen el mismo largo exacto en muestras y de que un impulso común cae en la misma muestra en las pistas limpia y seca. Una grabación real tuya de 30 s (voz + guitarra) que suena bien.

### F4a-T07 — 🎸 Reinicio y cierre

- **Qué:** reiniciar la PC y, sin tocar nada, correr `--diagnostico` y una medición corta de latencia, que tienen que dar lo mismo que antes. Correr `install.ps1` otra vez (no debe hacer nada). Agregar al README la sección del Rig (instalar, diagnosticar, medir, grabar). Escribir el resumen con evidencia por criterio.
- **Criterio:** los 7 criterios de la fase con evidencia en este archivo.

## Qué no entra en la 4a (va a la 4b)

El WebSocket con la UI, la biblioteca de 15 a 20 presets, la selección automática con el modelo local, los vúmetros, grabar desde la UI, el backing por el Rig y el arranque automático al iniciar sesión.
