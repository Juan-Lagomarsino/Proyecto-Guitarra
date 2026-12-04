# 0017 — Paquete `rig/` aparte y plugins VST3 gratuitos del Rig

- Fecha: 2026-12-04
- Estado: aceptada
- Fase: 4a

## Contexto

La Fase 4a prueba el audio del Rig en Windows: driver ASIO, cadena de efectos en VST3 con Neural Amp Modeler (NAM) como amplificador, y dos hosts candidatos (`sounddevice` + `pedalboard`, o Carla). Requisitos del plan: todo gratis, sin cuentas ni registros, VST3 de 64 bits para Windows, y que la instalación sea idempotente. El worker ya tiene su venv con torch y Demucs; el Rig tiene que ser liviano y arrancar rápido.

## Decisión

**Paquete aparte.** `rig/` es un paquete propio (`guitarra-rig`, `src/guitarra_rig`) con su venv de Python 3.12 (`rig/.venv`). Comparte con el worker solo las convenciones (pyproject, ruff con línea de 100, pytest). `sounddevice` y `pedalboard` se importan recién al usarlos, para que los tests corran en el Linux de la CI sin PortAudio. Las piezas externas (versión, URL oficial, SHA-256, licencia) viven en `rig/instaladores.json`; la lógica de instalación está en `guitarra_rig.instalacion` (testeada) y `scripts/install.ps1` solo la llama y lanza los asistentes.

**Plugins, uno por bloque** (los hashes y URLs exactos están en `rig/instaladores.json`):

| Bloque | Plugin | Versión | Licencia | Origen |
| --- | --- | --- | --- | --- |
| Amplificador | Neural Amp Modeler (plugin oficial de Steven Atkinson) | 0.7.13 | MIT | github.com/sdatkinson/NeuralAmpModelerPlugin (release `v0.7.13`) |
| Cargador de IR (caja) | El mismo plugin de NAM trae un cargador de IR integrado | 0.7.13 | MIT | idem |
| Noise gate | ZamGate (Zam-plugins) | 4.5 | GPL-2.0-o-posterior | github.com/zamaudio/zam-plugins |
| Chorus | TAL-Chorus-LX | build 2023-07 | Freeware de TAL Software | tal-software.com/downloads/plugins/install_TAL-Chorus-LX.zip |
| Delay | ZamDelay (Zam-plugins) | 4.5 | GPL-2.0-o-posterior | idem |
| Reverb | Dragonfly Hall Reverb y Room Reverb | 3.2.10 | GPL-3.0-o-posterior | github.com/michaelwillis/dragonfly-reverb |
| Limitador | LoudMax | 1.47 | Freeware de Thomas Mundt (código cerrado, sin registro) | loudmax.blogspot.com (enlace de descarga de la página oficial) |
| Limitador alternativo | ZaMaximX2 (Zam-plugins) | 4.5 | GPL-2.0-o-posterior | idem Zam; sigue en los catálogos, no se usa en los presets |

- NAM trae su propio cargador de IR y un noise gate. La cadena fija del plan sigue siendo gate, NAM, IR, modulación, delay, reverb, limitador: se usa el IR integrado y, si el gate de NAM alcanza, ZamGate queda como respaldo. Se confirma al listar los parámetros del plugin en F4a-T03; hasta entonces es lo que dice el proyecto de NAM, no algo verificado acá.
- NAM solo se distribuye como instalador de Windows (pide permisos de administrador y copia el VST3 a `C:\Program Files\Common Files\VST3`). No se ejecuta solo: `install.ps1` lo baja, verifica el hash, avisa en castellano qué va a abrir y lo lanza si no está instalado.
- Zam, Dragonfly y TAL se distribuyen como bundles `.vst3` dentro de un zip: se descomprimen sin administrador en `%USERPROFILE%\GuitarApp\rig\vst3` (`GUITAR_RIG_VST3_DIR`). Se eligió esa carpeta propia y no la estándar para no tocar el sistema y poder borrar todo con una carpeta. Carla y `pedalboard` cargan por ruta explícita; si Carla necesita descubrirlos, se agrega esa carpeta en sus ajustes (F4a-T04).
- De TAL se usa el `install_TAL-Chorus-LX.zip` sin versión en la URL (build de julio de 2023, trae VST3 de 64 bits). El `..._1.3.1.zip` es de 2017 y solo trae VST2: no sirve.
- Con pedalboard 0.9.26 en Windows, `load_plugin` falla sobre la carpeta del bundle (`X.vst3`) y anda sobre el binario `X.vst3/Contents/x86_64-win/X.vst3`. El diagnóstico y los hosts tienen que cargar el binario.

**Cambio de limitador (F4a-T01b, 2026-12-04).** ZaMaximX2 declara 480 muestras de latencia (lookahead fijo, 10 ms a 48 kHz) y el objetivo de ida y vuelta es 12 ms. Se reemplazó por **LoudMax 1.47**, limitador brickwall con lookahead mínimo. Mediciones con pedalboard 0.9.26 a 48 kHz, con una ráfaga de +12 dBFS sobre una senoide a -20 dBFS:

| Limitador | Latencia declarada | Pico de salida (techo pedido -1 dBFS) |
| --- | --- | --- |
| ZaMaximX2 (umbral 0 dB) | 480 muestras (10 ms) | -0,08 dBFS |
| LoudMax (`thresh_db` 0, `output_db` 0) | 55 muestras (1,15 ms) | -0,03 dBFS |
| LoudMax (`output_db` -1) | 55 muestras (1,15 ms) | -1,00 dBFS |

Con `python -m guitarra_rig host-a --preset presets/prueba/directo.json --segundos 5`: 0 cortes y "Latencia declarada por los plugins activos: 1.2 ms". En Carla (host B) el mismo preset corre 5 s sin cortes. El techo se fija con `output_db` (el parámetro es el fader de salida: baja 1 dB todo el nivel, no solo los picos) y `thresh_db` 0 deja el umbral sin empujar la señal. Los presets de prueba usan `{"thresh_db": 0.0, "output_db": -1.0}`.

- No se logró latencia 0: LoudMax es el limitador gratuito de sitio oficial, VST3 de 64 bits y sin registro con menor latencia encontrado (1,15 ms). Se consideró **Airwindows Consolidated** (baconpaul/airwin2rack, GPL-3.0 el contenedor, efectos MIT, latencia 0): es un solo plugin con selector de efecto, y el efecto elegido no es un parámetro sino estado del plugin, así que no se puede fijar por nombre de parámetro ni desde Carla. Los VST3 sueltos de Airwindows no existen para Windows (solo VST2). Se descartó.
- LoudMax es código cerrado. El zip se baja de un enlace de Dropbox publicado en la página oficial del autor; el SHA-256 queda fijado en `instaladores.json`, así que si el enlace cambia de contenido la instalación avisa. El zip trae un único archivo `LoudMax.vst3` (no un bundle): `extraer_zip` lo envuelve en `LoudMax.vst3/Contents/x86_64-win/` para que los dos hosts lo resuelvan como a los demás.
- **Enlace de LoudMax verificado el 2026-12-04** (página oficial loudmax.blogspot.com, v1.47 publicada el 23-06-2026; el zip bajado coincide con el SHA-256 del catálogo). **Plan B si el enlace muere** (Dropbox deja de servirlo o cambia el archivo y el hash falla): se vuelve a ZaMaximX2, que sigue en `instaladores.json` y en los dos catálogos de plugins; basta poner `"plugin": "zam-maximx2"` en el limitador de los presets. Cuesta 10 ms de latencia (480 muestras): con él no se llega a 12 ms, sí a unos 15 ms.
- **El techo no lo decide el preset.** `presets/limitador.py` define los parámetros seguros por limitador (LoudMax: `thresh_db` 0, `output_db` -1, `bypass` apagado, `fader_link` apagado, `isp_detection` encendido; ZaMaximX2: `threshold_db` -1). El esquema rechaza un preset que ponga el limitador en bypass o un techo por encima de -1 dBFS, y los dos hosts cargan siempre `Preset.con_limitador_seguro()`, que impone esos valores por encima de los del preset; solo el techo puede bajarlo el preset (techo efectivo = mínimo entre el del preset y -1 dBFS). Con `isp_detection` encendido LoudMax declara 66 muestras (1,4 ms) y el pico de salida con la ráfaga de +12 dBFS es -1,03 dBFS.
- **Techo en el host B (Carla).** No se puede inyectar audio en el motor de Carla en vivo, así que se verificó por lectura: se cargó LoudMax en el motor de Carla, se enviaron los valores normalizados que genera el Rig para `directo` y se leyeron de vuelta: `thresh_db` 0, `output_db` -1,000, `fader_link` 0, `isp_detection` 1, `bypass` 0. Sumado a que pedalboard mide -1,00 dBFS con ese mismo valor real y a que el generador del catálogo comprueba que cada parámetro es lineal, el techo de Carla es -1 dBFS.

**Drivers ASIO.**
- **ASIO4ALL v2** (freeware, código cerrado): es el que Behringer indica para la UM2. Sin descarga directa estable: el sitio oficial (asio4all.org) devolvía error 500 al armar el catálogo, así que no tiene hash fijo y figura como pieza manual; la instalación solo comprueba si está registrado. En la PC de Juan Pedro ya estaba instalado y `sounddevice` lo lista como host ASIO.
- **FlexASIO 1.10b** (MIT, github.com/dechamps/FlexASIO): ASIO sobre WASAPI. Alternativa gratuita que se mide en 4a contra ASIO4ALL. Instalador con permisos de administrador.

**Hosts.** `sounddevice` + `pedalboard` se instalan con pip en `rig/.venv`. **Carla 2.5.10** (GPL-2.0-o-posterior, github.com/falkTX/Carla) se baja como zip portable de 64 bits y se descomprime en `%USERPROFILE%\GuitarApp\rig\carla`, sin instalador.

## Alternativas consideradas

- **LSP Plugins** (gate, chorus, delay, limitador en un solo paquete): las compilaciones de Windows salen de un servicio de terceros (lsp-builds.com), no de un sitio oficial del proyecto. Se descartó.
- **Surge XT Effects:** una sola unidad con muchos efectos en ranuras (más difícil de controlar por parámetro) y las versiones publicadas son compilaciones nocturnas sin versión estable. Se descartó.
- **Valhalla Supermassive, Melda MFreeFXBundle:** el primero es de código cerrado y se instala con asistente; el segundo es un bundle grande con instalador. Los bundles `.vst3` sueltos de GPL tienen menos fricción.
- **Efectos integrados de pedalboard** (NoiseGate, Chorus, Delay, Reverb, Limiter): no sirven para el host Carla ni quedan en el JSON de preset como VST3. Pueden servir de respaldo en pruebas.
- **NAM 0.7.14 y 0.7.15:** tienen release en GitHub pero sin binarios adjuntos; se fija 0.7.13 (la última con instalador de Windows).
- **ASIO4ALL con hash fijo:** no se pudo bajar. Si el sitio vuelve, se agrega el hash al catálogo.

## Consecuencias

- Ocho piezas externas con versión y hash fijos; actualizar una es cambiar una entrada de `instaladores.json`. TAL no tiene URL con versión: si cambia el archivo, el hash falla y la instalación avisa.
- Hay dos pasos que dependen de una persona (permisos de administrador): NAM y FlexASIO. `install.ps1 -NoLanzarInstaladores` los deja bajados y verificados sin abrirlos.
- Hasta que NAM esté instalado, `python -m guitarra_rig --diagnostico` sale con código 1 (falta `NeuralAmpModeler.vst3`).
- Licencias GPL: se usan los plugins como binarios sin modificar ni redistribuir, sin problema para el uso personal. Si el Rig se distribuyera, habría que revisarlas.
- Vigilar: que el IR integrado de NAM cargue por estado sin interfaz gráfica (riesgo del plan, se valida en 4a).
