# 0016 — Backing generado con síntesis Web Audio

- Fecha: 2026-12-03
- Estado: aceptada
- Fase: 3

## Contexto

El backing de la Fase 3 (batería, bajo y acordes) se arma en el navegador a partir del chart de la canción, sobre la grilla real de beats. El plan permitía "síntesis o samples chicos con licencia libre". Hace falta que el backing sea liviano, sin descargas extra, y que la generación quede separada del sonido para poder cambiar el timbre después.

## Decisión

El backing se sintetiza con Web Audio pelado: osciladores, ruido filtrado y envolventes. No hay samples ni dependencias de audio.

- `ui/src/backing/generate.ts`: función pura chart → eventos, sobre la grilla real de beats. No sabe nada de audio.
- `ui/src/backing/sink.ts` y `ui/src/playback/drumSink.ts`: traducen los eventos a sonido con Web Audio.
- Cada sink cumple la interfaz `EventSink` del planificador (`ui/src/playback/songScheduler.ts`) y expone `cancel` y `dispose`.

Con capo: las notas de los acordes suman el capo. `shape` es relativo al capo (la forma que se digita) y `name` es lo que suena.

## Alternativas consideradas

- Samples CC0: mejor timbre, pero suman descargas, licencias que seguir y carga inicial. Se pueden agregar después detrás de la misma interfaz `EventSink` sin tocar la generación.
- Tone.js: descartado en el ADR 0013 (no hace falta para un backing que ya se agenda directo con Web Audio).

## Consecuencias

- Gana: cero dependencias y cero descargas; la generación es una función pura y testeable; el timbre queda aislado en los sinks.
- Cuesta: timbres simples, ajustados sin escucha fina.
- Vigilar: si el backing suena pobre en el uso real, se cambian los sinks por samples sin tocar `generate.ts`, siempre que se respete la interfaz `EventSink`.
- Vigilar: el cálculo de notas con capo tiene que seguir la convención de arriba (`shape` relativo al capo, `name` lo que suena); mezclarlas da acordes desafinados respecto de lo que se ve en la tab.
