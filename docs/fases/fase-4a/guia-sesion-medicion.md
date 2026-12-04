# Guía de la sesión de medición (F4a-T05)

La sesión es para decidir con números qué driver y qué host usa el Rig. Yo corro los comandos y anoto los resultados; vos hacés lo físico (cables, perillas, tocar) y me decís lo que escuchás.

**Duración:** entre 60 y 90 minutos. La parte 1 se puede hacer otro día, antes de la sesión.

**Qué tiene que estar a mano:**

- La UM2 conectada por USB, la guitarra y los auriculares.
- Un **cable de loopback**: de una salida de la UM2 a la entrada 2 (INST, plug de 6,35 mm). Puede ser RCA → 6,35 mm mono, o 6,35 → 6,35 desde la salida de auriculares. Si usás la salida de auriculares, poné el volumen bajo.

**Antes de empezar:** cerrá todo lo que use audio (navegador con videos, Spotify, Discord, juegos). ASIO4ALL deja usar la placa a un solo programa a la vez.

## Parte 1 — Instalación y NAM (unos 15 minutos, sin cable)

1. Corré `.\scripts\install.ps1 -Componente Rig`. Se abren dos asistentes que piden permisos de administrador:
   - **Neural Amp Modeler:** dejá marcado solo VST3 y seguí hasta el final.
   - **FlexASIO:** aceptá las opciones por defecto.
2. Yo corro `python -m guitarra_rig --diagnostico`. Tiene que ver ASIO4ALL y FlexASIO, y cargar los 8 plugins (con NAM).
3. Yo corro `python -m guitarra_rig parametros nam`. Con eso se confirman tres cosas que hasta ahora no se pudieron probar:
   - cómo se llama el interruptor de la IR integrada de NAM;
   - si NAM trae un noise gate propio;
   - si el modelo se carga por estado del plugin, sin abrir su ventana. Este es el **riesgo principal de la fase**.
4. Yo pruebo `host-a` y `host-b` con el preset `crunch`, que carga el modelo NAM de prueba y una IR sintética. Si alguno no puede cargar NAM sin interfaz gráfica, queda descartado como amp. El plan prevé ese caso.

## Parte 2 — Latencia del driver solo (unos 20 minutos, con cable)

**Conexión:**

1. Cable de la salida L de la UM2 a la entrada 2 (INST). La entrada 1 (micrófono) queda libre, sin phantom.
2. Ganancia de la entrada 2 a mitad de recorrido. Volumen de salida bajo, porque el chirp también suena en los auriculares durante unos 10 segundos por medición.
3. Si la UM2 tiene activado el monitoreo directo de la entrada, apagalo. Si no, el retorno se suma y ensucia la medición.

**Mediciones:** con `medir-latencia`, 20 repeticiones cada una.

| Driver | Buffers |
| --- | --- |
| ASIO4ALL | 64, 128 y 256 muestras |
| FlexASIO | 64, 128 y 256 muestras |

- **ASIO4ALL:** el tamaño real lo fija su panel, no el comando. Cuando te diga, abrí el panel desde el ícono de ASIO4ALL en la bandeja (aparece mientras el driver está abierto) y poné el buffer que te pida. El CSV anota el buffer pedido, el efectivo y la latencia que informa el driver, así que se nota si no coinciden.
- **FlexASIO:** el buffer lo configuro yo en su archivo `FlexASIO.toml`.

Si un buffer da cortes (el chirp no se detecta, o el script avisa recorte o nivel bajo), lo anoto y pasamos al siguiente. Con estos datos elegimos el mejor driver y el buffer más chico que no corta.

## Parte 3 — Latencia de cada host (unos 15 minutos, con el mismo cable)

Se usa el driver y el buffer ganadores de la parte 2.

- **Host A (pedalboard):** se mide desde adentro del host, con `host-a --medir-latencia`, primero con el preset `directo` y después con `crunch`. El chirp sale por L y vuelve por la entrada 2. La guitarra procesada sale por R, así no hay realimentación.
  - Con `directo` tiene que dar casi lo mismo que el driver solo más la latencia del limitador (1,4 ms). Si no, algo está mal medido y lo revisamos antes de seguir.
- **Host B (Carla):** ASIO4ALL admite un solo cliente, así que Carla no se puede medir desde adentro. Su valor es **derivado**: el driver solo más los plugins. Es una cota inferior, porque no incluye los buffers propios de Carla.
  - Si Carla sale mejor que pedalboard por poco, eso no alcanza para que gane. En ese caso, o la medimos de otra forma, o gana A por empate, como dice el plan.

## Parte 4 — 10 minutos tocando, con cada host (unos 25 minutos)

1. Sacá el cable de loopback y enchufá la guitarra en la entrada 2. Auriculares puestos.
2. **Host A:** `host-a --preset crunch --segundos 600`. Tocá normal: acordes, punteo, golpes fuertes y silencios. El script cuenta los cortes; vos anotá si escuchás algún clic o corte, y en qué momento más o menos.
3. Durante esos 10 minutos, desde otra consola, yo cambio de preset y prendo y apago bloques por script, y mido cuánto tarda cada cambio. Tiene que ser menos de 1 s.
4. **Host B:** lo mismo con `host-b`. En Carla, cambiar de preset corta el audio unos 0,6 s porque relanza Carla (el bypass es instantáneo). Decime si ese corte te molesta para practicar.
5. Contame qué te pareció el sonido de cada uno. No es criterio de elección, porque la cadena es la misma, pero sirve saberlo.

## Después de la sesión

- Con los CSV y tus notas escribo el ADR 0018: tabla de mediciones de los 2 drivers y los 2 hosts, el ganador según el criterio del plan, y el desvío de Carla (corte al cambiar de preset).
- **Parada:** si ningún host baja de 15 ms por culpa del driver, frenamos y lo decidimos juntos antes de seguir.
- Siguen la grabación de prueba (F4a-T06) en el host ganador y el reinicio de la PC (F4a-T07).
