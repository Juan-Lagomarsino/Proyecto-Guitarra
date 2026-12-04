# 0015 — El audio viaja por la API, no por disco compartido

- Fecha: 2026-12-03
- Estado: aceptada
- Fase: 3

## Contexto

La Fase 3 reproduce el audio original y la mezcla sin guitarra sincronizados con el chart. El worker (nativo en Windows) genera esos archivos; la UI (navegador, a veces en otro dispositivo) los reproduce. Hoy API y worker corren en el mismo PC, pero en la Fase 7 la API se muda a Naxxon y el worker queda en el escritorio, así que no se puede suponer una carpeta compartida.

## Decisión

- El worker **sube** el audio con `PUT /api/v1/songs/{id}/audio/{kind}` (token del worker, cuerpo = archivo, `Content-Type` = formato). Tipos aceptados: `audio/ogg`, `audio/mpeg`, `audio/mp4`, `audio/wav`; se guarda el formato. Tope por `GUITAR_AUDIO_MAX_MB` (default 200): 413 si lo supera, 415 si el tipo no es uno de esos, 422 si llega vacío. Un solo audio por canción y tipo: subir otra vez reemplaza.
- La API guarda el archivo en `GUITAR_AUDIO_DIR` (en Docker, el volumen `audio` montado en `/app/audio`) con nombre propio `<song_id>/<kind>.<formato>`; nada de lo que manda el cliente llega al sistema de archivos. Escritura atómica: temporal en la misma carpeta y `os.replace`. La ruta relativa queda en `audio_assets.path`.
- La UI **baja** el audio con `GET /api/v1/songs/{id}/audio/{kind}` (token de la UI). La respuesta es `FileResponse` de Starlette: `Accept-Ranges: bytes`, 206 con `Content-Range` y 416 con `Content-Range: bytes */<tamaño>`. La UI lo pide con `fetch` y su Bearer y lo decodifica a un buffer (hace falta para el time-stretch); el Range sirve para reanudar y para clientes que lo usen.
- Tipos (`kind`): `original` y `no_guitar`, como en el modelo. `stem` queda reservado en la base pero la API todavía no lo acepta.
- `GET /songs/{id}` informa en `audio` qué tipos tienen archivo. El estado de la separación (pendiente, corriendo, falló) se agrega con el tipo de trabajo de la separación.
- La API no sabe nada de Demucs ni de ffmpeg: solo guarda y sirve bytes.

## Alternativas consideradas

- Carpeta compartida entre worker y API: anda hoy en el mismo PC, pero se rompe en la Fase 7 (API en Naxxon) y obliga a montar rutas entre sistemas.
- Que la UI lea archivos locales o el worker sirva el audio: el audio quedaría atado al escritorio y al worker encendido; la UI ya habla solo con la API.
- Guardar el audio en Postgres (`bytea` o large objects): infla la base y los backups, sin ventaja para archivos de decenas de MB que no se consultan.

## Consecuencias

- Una canción nueva implica subir unos MB por HTTP local; el original va comprimido para que sea barato. Lo valioso sigue siendo la base; el volumen `audio` se puede regenerar volviendo a subir desde la caché del worker.
- El volumen sobrevive a reiniciar el contenedor; `docker compose down -v` lo borra (el E2E usa un proyecto aislado, así que no toca el real).
- Si se quiere servir con el mismo contrato desde otro almacenamiento (por ejemplo S3), alcanza con cambiar `AudioStore`.
- Vigilar: si la base commitea y el archivo ya se movió (fallo entre ambos pasos), puede quedar una fila sin su archivo nuevo; el `GET` responde 404 en ese caso y volver a subir lo arregla.
