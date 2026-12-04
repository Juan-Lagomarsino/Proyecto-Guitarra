"""`python -m guitarra_rig --diagnostico`: dispositivos de audio y carga de cada VST3."""

import os
import sys
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from guitarra_rig.config import RigSettings
from guitarra_rig.instalacion.catalogo import Catalogo, leer_catalogo

Imprimir = Callable[[str], None]
CargarPlugin = Callable[[Path], object]


def vst3_esperados(catalogo: Catalogo) -> list[str]:
    """Nombres de los bundles .vst3 que el catálogo promete dejar instalados."""
    nombres: list[str] = []
    for pieza in catalogo.piezas:
        nombres += [PurePosixPath(e.origen).name for e in pieza.extraer]
        if pieza.comprobacion and pieza.comprobacion.tipo == "ruta":
            nombres.append(PurePosixPath(pieza.comprobacion.valor).name)
    return [nombre for nombre in nombres if nombre.lower().endswith(".vst3")]


def carpetas_vst3(settings: RigSettings) -> list[Path]:
    """La carpeta propia del Rig y las dos estándar de VST3 (sistema y usuario)."""
    carpetas = [settings.vst3_dir]
    if programas := os.environ.get("ProgramFiles"):
        carpetas.append(Path(programas) / "Common Files" / "VST3")
    if local := os.environ.get("LOCALAPPDATA"):
        carpetas.append(Path(local) / "Programs" / "Common" / "VST3")
    return carpetas


def buscar_vst3(carpetas: Iterable[Path]) -> list[Path]:
    """Bundles .vst3 bajo las carpetas, sin entrar en un bundle una vez encontrado."""
    encontrados: list[Path] = []
    for carpeta in carpetas:
        if not carpeta.is_dir():
            continue
        for raiz, subcarpetas, archivos in os.walk(carpeta):
            bundles = [d for d in subcarpetas if d.lower().endswith(".vst3")]
            subcarpetas[:] = [d for d in subcarpetas if d not in bundles]
            encontrados += [Path(raiz) / b for b in bundles]
            encontrados += [Path(raiz) / a for a in archivos if a.lower().endswith(".vst3")]
    return sorted(encontrados, key=lambda p: p.name.lower())


def binario_vst3(plugin: Path) -> Path:
    """La DLL de un bundle VST3 (pedalboard en Windows no escanea la carpeta del bundle)."""
    if plugin.is_dir():
        return plugin / "Contents" / "x86_64-win" / plugin.name
    return plugin


def listar_dispositivos(sd: Any) -> list[str]:
    hostapis = sd.query_hostapis()
    lineas = []
    for indice, dispositivo in enumerate(sd.query_devices()):
        host = hostapis[dispositivo["hostapi"]]["name"]
        lineas.append(
            f"  [{indice}] {host} | {dispositivo['name']} | "
            f"entradas {dispositivo['max_input_channels']}, "
            f"salidas {dispositivo['max_output_channels']}"
        )
    return lineas


def _hay_asio(sd: Any) -> bool:
    return any("ASIO" in host["name"].upper() for host in sd.query_hostapis())


def ejecutar_diagnostico(
    sd: Any,
    carpetas: list[Path],
    esperados: list[str],
    cargar: CargarPlugin,
    imprimir: Imprimir,
) -> int:
    problemas = 0
    imprimir("Dispositivos de audio (host API | nombre):")
    for linea in listar_dispositivos(sd):
        imprimir(linea)
    if not _hay_asio(sd):
        problemas += 1
        imprimir(
            "ERROR: PortAudio no ve ningún host ASIO. ¿Está instalado ASIO4ALL o FlexASIO "
            "y está seteada SD_ENABLE_ASIO=1?"
        )
    imprimir("Plugins VST3 (carpetas: " + "; ".join(str(c) for c in carpetas) + "):")
    plugins = buscar_vst3(carpetas)
    for plugin in plugins:
        try:
            cargar(binario_vst3(plugin))
            imprimir(f"  {plugin.name}: ok ({plugin.parent})")
        except Exception as error:  # el plugin es de terceros: cualquier falla es un diagnóstico
            problemas += 1
            imprimir(f"  {plugin.name}: ERROR al cargar: {error}")
    presentes = {p.name.lower() for p in plugins}
    for nombre in esperados:
        if nombre.lower() not in presentes:
            problemas += 1
            imprimir(f"  {nombre}: FALTA (corré scripts\\install.ps1)")
    imprimir(
        "Diagnóstico: todo en orden."
        if problemas == 0
        else f"Diagnóstico: {problemas} problema(s)."
    )
    return 0 if problemas == 0 else 1


def diagnosticar(settings: RigSettings | None = None) -> int:
    """Arma las dependencias reales (importadas recién acá) y corre el diagnóstico."""
    settings = settings or RigSettings()
    os.environ.setdefault("SD_ENABLE_ASIO", "1")  # tiene que estar antes de importar sounddevice
    import pedalboard
    import sounddevice

    def imprimir(texto: str) -> None:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        print(texto)

    return ejecutar_diagnostico(
        sounddevice,
        carpetas_vst3(settings),
        vst3_esperados(leer_catalogo()),
        lambda ruta: pedalboard.load_plugin(str(ruta)),
        imprimir,
    )
