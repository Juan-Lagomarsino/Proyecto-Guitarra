"""python -m guitarra_worker [--once | --subir-audio [--cancion CARPETA=ID ...] [--forzar]
| --reseparar ID ...]"""

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from guitarra_worker.api_client import ApiClient, Job
from guitarra_worker.audio_upload import (
    OriginalAudioUploader,
    assign_song_ids,
    backfill,
    request_forced_separations,
    separation_action,
    upload_action,
)
from guitarra_worker.config import Settings
from guitarra_worker.loop import run_loop
from guitarra_worker.pipeline.registry import assemble_result, default_steps, separation_steps


def configure_logging(settings: Settings) -> None:
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(
            settings.logs_dir / "worker.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
    ]
    if sys.stderr is not None:  # pythonw no tiene consola
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def parse_assignment(text: str) -> tuple[str, int]:
    folder, _, raw_id = text.partition("=")
    if not folder or not raw_id.isdigit():
        raise argparse.ArgumentTypeError(f"esperaba CARPETA=ID, recibí {text!r}")
    return folder, int(raw_id)


def run_audio_backfill(
    client: ApiClient, settings: Settings, assignments: dict[str, int], *, force: bool = False
) -> int:
    log = logging.getLogger("guitarra_worker")
    uploader = OriginalAudioUploader(client, settings.ffmpeg)
    try:
        assign_song_ids(settings.cache_dir, assignments)
    except ValueError as exc:
        log.error("%s", exc)
        return 2
    report = backfill(
        settings.cache_dir, [upload_action(uploader, force=force), separation_action(client)]
    )
    log.info(
        "Audio: %d al día, %d sin song_id, %d con error",
        len(report.done),
        len(report.unknown),
        len(report.failed),
    )
    return 1 if report.failed or report.unknown else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="guitarra_worker")
    parser.add_argument("--once", action="store_true", help="procesa un solo trabajo y sale")
    parser.add_argument(
        "--subir-audio",
        action="store_true",
        help="sube a la API el audio de las canciones ya en caché y encola su separación "
        "(sin re-analizar) y sale",
    )
    parser.add_argument(
        "--cancion",
        action="append",
        default=[],
        type=parse_assignment,
        metavar="CARPETA=ID",
        help="con --subir-audio: song_id de una carpeta de la caché que no lo tiene anotado",
    )
    parser.add_argument(
        "--forzar",
        action="store_true",
        help="con --subir-audio: sube aunque ya figure subido (por si la API perdió el archivo)",
    )
    parser.add_argument(
        "--reseparar",
        action="append",
        default=[],
        type=int,
        metavar="ID",
        help="rehace la separación de la canción ID aunque ya tenga sin guitarra: borra de su "
        "carpeta de caché steps/no_guitar.json, steps/upload_no_guitar.json y no_guitar.ogg "
        "(no el original.wav), re-encola con force y sale (repetible)",
    )
    args = parser.parse_args(argv)

    settings = Settings()
    configure_logging(settings)
    log = logging.getLogger("guitarra_worker")
    if not settings.worker_token:
        log.error("Falta GUITAR_WORKER_TOKEN (en el entorno o en el .env de la raíz)")
        return 2
    client = ApiClient(settings.api_url, settings.worker_token, settings.worker_id)
    log.info("Worker %s contra %s", settings.worker_id, settings.api_url)
    if args.reseparar:
        try:
            return (
                1 if request_forced_separations(client, args.reseparar, settings.cache_dir) else 0
            )
        finally:
            client.close()
    if args.subir_audio:
        try:
            return run_audio_backfill(client, settings, dict(args.cancion), force=args.forzar)
        finally:
            client.close()
    uploader = OriginalAudioUploader(client, settings.ffmpeg)

    def after_result(job: Job, song_dir: Path) -> None:
        uploader.upload_after_result(song_dir, job.song_id, job.youtube_id)

    try:
        run_loop(
            client,
            settings,
            default_steps(settings),
            assemble_result,
            once=args.once,
            after_result=after_result,
            separation_steps=separation_steps(settings, client),
        )
    except KeyboardInterrupt:
        log.info("Cortado con Ctrl+C")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
