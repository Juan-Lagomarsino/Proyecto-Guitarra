# 0014 — Separación de pistas con Demucs

- Fecha: 2026-12-03
- Estado: aceptada
- Fase: 3

## Contexto

La Fase 3 ofrece "sin guitarra" (experimental) además del original. El ADR 0007 difirió Demucs a esta fase y pidió dos cosas: instalarlo y repetir la medición de acordes con la mezcla sin voz. El spike F3-T01 (`spikes/acompanamiento/`) corrió `htdemucs_6s` (da guitarra, voz, batería, bajo, piano y "otros") y `htdemucs` (4 pistas) sobre las 5 canciones del spike de análisis, en CPU, en la PC de Juan Pedro (Ryzen 7 5700X, 24 GB de RAM, Windows 11, Python 3.12, torch 2.14.1+cpu).

## Qué se instaló y cómo

Todo en el venv del worker (`worker/.venv`); no se tocó `scripts/install.ps1` ni `worker/pyproject.toml` (eso es F3-T05).

```powershell
cd worker
.\.venv\Scripts\python -m pip install demucs
```

- Resultado: `demucs 4.1.0` (MIT) y sus dependencias nuevas `click 8.5.1`, `hf-xet 1.8.0`, `httpcore2 2.17.1`, `httpx2 2.17.1`, `huggingface_hub 2.5.0`, `julius 0.2.8`, `lameenc 1.9.0`, `sphn 0.2.1`, `tqdm 4.70.1`, `truststore 0.10.5`. `torch 2.14.1+cpu` y `torchaudio 2.11.0+cpu` no se tocaron (ya estaban); `einops`, `pyyaml` y `safetensors` ya estaban. Se comparó `pip freeze` antes y después: solo se agregaron paquetes, no se cambió ninguno.
- Los pesos se bajan en el primer uso con `demucs.pretrained.get_model("htdemucs_6s")` desde los repos del autor en Hugging Face (`adefossez/HTDemucs-6s`, 53 MB; `adefossez/HTDemucs`, 81 MB) y quedan en `~/.cache/huggingface/hub`. En Windows `huggingface_hub` avisa que no hay symlinks (sin consecuencias; se silencia con `HF_HUB_DISABLE_SYMLINKS_WARNING=1`). Para T05: apuntar `HF_HOME` a la caché del worker, como el resto de los modelos.
- Se usa la API de Python (`get_model` + `apply_model(split=True, overlap=0.25)`), no la CLI: lee y escribe con `soundfile` y no depende de `torchaudio.save`. Normaliza como la CLI (resta la media y divide por el desvío del mono) y trabaja a 44,1 kHz (el audio de la caché está a 48 kHz y se remuestrea con `julius`).
- Script: `spikes/acompanamiento/demucs_separar.py` (un proceso por canción y modelo; mide tiempo y RAM pico con `GetProcessMemoryInfo`).

GPU: **no se instaló**. `torch-directml` (0.2.5.dev240914) exige `torch==2.4.1` y trae `torchvision==0.19.1`: `pip install --dry-run` muestra que reemplazaría el torch 2.14.1 del venv, con `torchaudio 2.11` y `beat_this`/BTC detrás. No instala limpio, así que se descartó, como pedía la regla de la tarea. No se probó ROCm.

## Mediciones

Tiempo y RAM por canción (CPU, un proceso por corrida; `x tiempo real` = segundos de cómputo por segundo de audio):

| Canción | Dur. | `htdemucs_6s` tiempo | x t. real | RAM pico | `htdemucs` tiempo | x t. real | RAM pico |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Flaca | 4:32 | 177 s | 0,65 | 2,26 GB | 159 s | 0,58 | 1,91 GB |
| De música ligera | 3:30 | 105 s | 0,50 | 1,99 GB | 164 s (*) | 0,78 | 1,69 GB |
| Boys Don't Cry | 2:54 | 90 s | 0,51 | 1,69 GB | 123 s (*) | 0,71 | 1,55 GB |
| No voy en tren | 3:03 | 101 s | 0,55 | 1,77 GB | 93 s | 0,50 | 1,60 GB |
| Cerca del fuego | 2:25 | 83 s | 0,57 | 1,57 GB | 74 s | 0,51 | 1,49 GB |

(*) Corrieron mientras la misma PC hacía otras cosas (mediciones del navegador): el tiempo está inflado. En limpio, los dos modelos andan en 0,5-0,65 veces el tiempo real; el de 4 pistas no es más rápido en forma apreciable. Una canción de 3-4 minutos tarda 1,5-3 minutos y usa 1,5-2,3 GB de RAM. Con la separación como trabajo aparte (después del análisis) no frena nada.

Fidelidad y energía por pista (nivel RMS en dB; "suma vs original" = relación entre la energía del original y la del error original - suma de pistas):

| Canción | Suma vs original `6s` | Suma vs original 4 pistas | Nivel de la mezcla | Guitarra `6s` | Voz `6s` |
| --- | --- | --- | --- | --- | --- |
| Flaca | 21,1 dB | 31,3 dB | -16,5 | -25,2 | -24,4 |
| De música ligera | 22,1 dB | 30,4 dB | -13,9 | -20,0 | -24,6 |
| Boys Don't Cry | 23,8 dB | 29,9 dB | -11,1 | -15,7 | -17,8 |
| No voy en tren | 18,8 dB | 30,3 dB | -17,1 | -28,0 | -25,4 |
| Cerca del fuego | 17,8 dB | 28,6 dB | -17,7 | -25,4 | -40,0 |

Los valores crudos están en `spikes/acompanamiento/resultados/demucs.json`.

Lectura: el modelo de 6 pistas reconstruye peor el original que el de 4 (18-24 dB contra 29-31 dB): reparte menos fielmente la energía. Lo que falta no está en ninguna pista y se nota como pérdida, no como resto de guitarra. En Boys Don't Cry la guitarra es la pista más fuerte (-15,7 dB) y "otros" casi no aporta (-50,9 dB): ahí quitarla se lleva buena parte de la música. En Cerca del fuego la voz sale a -40 dB (parece casi instrumental en el tramo medido).

Calidad de la mezcla "sin guitarra" (restos audibles de guitarra, voz o bajo opacos): **se juzga escuchando**. Está en `web/separacion.html`: original, sin guitarra, solo la guitarra, sin voz (6 pistas) y sin voz (4 pistas) sincronizados, recortes de 30 s desde el segundo 60. Esta parte del criterio queda abierta hasta que Juan Pedro escuche. "Sin guitarra" mantiene la etiqueta "experimental" de la fase.

### Acordes con la mezcla sin voz (pendiente del ADR 0007)

BTC `voca` (el mismo del ADR 0006) sobre cuatro versiones de cada canción: original, sin voz (suma de las otras 5 pistas), sin guitarra y "armónica" (bajo + otros + guitarra + piano, sin voz ni batería). Misma métrica por sección contra Cifra Club. "Acuerdo" = fracción del tiempo con el mismo acorde (raíz y mayor/menor) que sobre el original.

| Canción | Original: coincide / exacta | Sin voz: coincide / exacta (acuerdo) | Sin guitarra: coincide / exacta (acuerdo) | Armónica: coincide / exacta (acuerdo) |
| --- | --- | --- | --- | --- |
| Flaca (5 sec.) | 100 / 100 % | 100 / 100 % (97,7 %) | 100 / 100 % (95,2 %) | 100 / 100 % (96,6 %) |
| De música ligera (10) | 100 / 100 % | 100 / 100 % (95,6 %) | 100 / 100 % (85,0 %) | 100 / 100 % (89,7 %) |
| Boys Don't Cry (12) | 100 / 100 % | 100 / 100 % (85,1 %) | **91,7 / 41,7 %** (28,6 %) | 100 / 100 % (84,3 %) |
| No voy en tren (1, cifra plana) | 0 / 0 % | 0 / 0 % (77,4 %) | 0 / 0 % (64,6 %) | 0 / 0 % (73,7 %) |
| Cerca del fuego | sin referencia por sección | (69,5 %) | (53,2 %) | (62,2 %) |

Conclusión: las pistas armónicas **no mejoran** los acordes en lo medido (ya estaban al 100 % donde la referencia es comparable; `no-voy-en-tren` sigue mal por la referencia, como en el ADR 0007). Y la mezcla sin guitarra los **empeora** (Boys Don't Cry cae a 41,7 % de exactas). El análisis sigue corriendo sobre el original; la mezcla sin guitarra es solo para tocar encima. Cierra lo que pedía el ADR 0007. Script: `spikes/acompanamiento/acordes_sin_voz.py`; resultados en `resultados/acordes_sin_voz.json`.

## Decisión

- **Modelo `htdemucs_6s`** en CPU, como trabajo aparte que el worker toma después del análisis (no frena el chart). Es el único que da la guitarra por separado; el de 4 pistas no ofrece "sin guitarra" (la guitarra queda dentro de "otros") y no es más rápido ni más liviano en forma que importe.
- **La mezcla "sin guitarra" es la suma de las otras cinco pistas** (batería, bajo, voz, piano y otros), normalizada para que no pase de 0 dBFS.
- **Sin GPU por ahora.** `torch-directml` no instala limpio con el torch actual; si la CPU se vuelve un problema, se reabre con ADR.
- **El análisis de acordes no usa pistas separadas.** Ni la mezcla sin voz ni la armónica mejoran lo medido.
- Qué guardar de la separación lo define T05: cada pista WAV de 4 minutos pesa unos 40 MB, 6 por canción. Propuesta: conservar solo la mezcla sin guitarra comprimida (y descartar las pistas) salvo que otra tarea las necesite.

## Alternativas consideradas

- `htdemucs` (4 pistas): da una reconstrucción más fiel (29-31 dB contra 18-24 dB) pero no separa la guitarra. Sirve solo para una mezcla sin voz, que nada pide. Descartado.
- `htdemucs_ft` y otros modelos afinados: más lentos (cuatro veces el cómputo, según la documentación del proyecto, no medido acá) y sin pista de guitarra. No se probaron.
- GPU con DirectML: no instala limpio (ver arriba).
- Separar durante el análisis (como el plan original): el ADR 0007 ya lo sacó; las mediciones confirman 1,5-3 minutos por canción que no conviene meter en el camino del chart.

## Consecuencias

- Hace falta ~2,3 GB de RAM libres durante la separación y 1,5-3 minutos de CPU por canción. Con el worker en la misma PC que la UI, conviene bajar la prioridad del proceso o avisar en la UI ("separando…").
- Los pesos (53 MB) se bajan una vez desde Hugging Face; el worker necesita internet la primera vez. T05 puede predescargarlos en `install.ps1` y fijar la versión de `demucs` (4.1.0).
- La calidad del "sin guitarra" es heterogénea: en canciones donde la guitarra domina el arreglo (Boys Don't Cry) se lleva mucha música. Por eso queda etiquetado "experimental".
- Los acordes siguen saliendo del original: sin dependencia entre separación y análisis.
