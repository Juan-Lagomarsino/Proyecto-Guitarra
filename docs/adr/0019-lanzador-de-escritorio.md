# 0019 — Lanzador de escritorio: scripts PowerShell + acceso directo + Edge `--app`

- Fecha: 2026-12-04
- Estado: aceptada
- Fase: extra (fuera del plan de fases)

## Contexto

Para usar la app hay que abrir Docker Desktop, correr `docker compose up -d`, arrancar el worker y abrir el navegador. Juan Pedro quiere un clic: un acceso directo "Guitarra" que levante lo que falte y abra la app como una aplicación, y otro para cerrarla.

## Decisión

- **Scripts PowerShell + accesos `.lnk`.** `scripts\abrir-guitarra.ps1`, `cerrar-guitarra.ps1` y `crear-accesos.ps1` (la lógica pura vive en `lanzador-lib.ps1`, con tests Pester en `scripts\tests`). Los accesos ejecutan `powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ...` con un ícono propio versionado (`scripts\assets\guitarra.ico`, generado con `scripts\generar-icono.py`, solo biblioteca estándar).
- **Ventana de aplicación con Edge `--app=URL`** y un perfil propio (`--user-data-dir` en `%USERPROFILE%\GuitarApp\navegador`): ventana sin barra de pestañas y con su propio ícono en la barra de tareas, sin tocar el perfil de navegación de Juan Pedro. Sin Edge, navegador por defecto.
- **Idempotente:** cada paso solo si falta (motor de Docker, health de la API, proceso del worker). El worker lo lanza `pythonw` oculto y se anota su PID para que "Cerrar Guitarra" lo corte; el cierre hace `docker compose stop` (nunca `down`) y no cierra Docker Desktop.
- **Configurable:** `GUITAR_APP_URL`, `GUITAR_DOCKER_DESKTOP`, `GUITAR_EDGE_EXE`, `GUITAR_BROWSER_PROFILE`, `GUITAR_LANZADOR_DOCKER_TIMEOUT_S`, `GUITAR_LANZADOR_HEALTH_TIMEOUT_S` (entorno o `.env`).

## Alternativas descartadas

- **Un `.exe` empaquetado (ps2exe, Electron, Tauri):** agrega dependencias y una cadena de build, el `.exe` sin firmar dispara SmartScreen y antivirus, y el código deja de ser legible. Los scripts se leen y se arreglan en el lugar.
- **Solo la tarea programada del worker:** no abre Docker ni la ventana.

## Consecuencias

- Sin dependencias nuevas ni nada que firmar. Un parpadeo mínimo de consola al iniciar (la ventana de PowerShell arranca minimizada) es el costo de no empaquetar.
- Si el worker ya corre por la tarea programada `Guitarra Worker`, el lanzador lo detecta y no lo duplica; pero "Cerrar Guitarra" solo corta el que lanzó él.
