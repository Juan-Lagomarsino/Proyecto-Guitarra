from pathlib import Path

import pytest

from guitarra_rig.errores import DriverNoDisponible, PluginNoEncontrado, PresetInvalido
from guitarra_rig.hosts.pedalboard_audio import buscar_dispositivo_asio
from guitarra_rig.hosts.pedalboard_plugins import CATALOGO_VST3, resolver_plugin


class SdFalso:
    def __init__(self, hostapis: list[str], dispositivos: list[tuple[int, str]]) -> None:
        self._hostapis = hostapis
        self._dispositivos = dispositivos

    def query_hostapis(self):
        return [{"name": n} for n in self._hostapis]

    def query_devices(self):
        return [{"hostapi": h, "name": n} for h, n in self._dispositivos]


SD = SdFalso(["MME", "ASIO"], [(0, "Micrófono"), (1, "ASIO4ALL v2"), (1, "FlexASIO")])


def test_busca_el_driver_por_nombre_dentro_del_host_asio():
    assert buscar_dispositivo_asio(SD, "ASIO4ALL v2") == 1
    assert buscar_dispositivo_asio(SD, "flexasio") == 2


def test_driver_que_no_existe_lista_los_que_hay():
    with pytest.raises(DriverNoDisponible, match="ASIO4ALL v2, FlexASIO"):
        buscar_dispositivo_asio(SD, "Otro")


def test_un_dispositivo_no_asio_no_cuenta():
    with pytest.raises(DriverNoDisponible):
        buscar_dispositivo_asio(SD, "Micrófono")


def test_sin_host_asio():
    sd = SdFalso(["MME"], [(0, "x")])
    with pytest.raises(DriverNoDisponible, match="SD_ENABLE_ASIO"):
        buscar_dispositivo_asio(sd, "ASIO4ALL v2")


def test_resolver_plugin_devuelve_el_binario(tmp_path: Path):
    binario = tmp_path / "ZamGate.vst3" / "Contents" / "x86_64-win" / "ZamGate.vst3"
    binario.parent.mkdir(parents=True)
    binario.write_bytes(b"")
    assert resolver_plugin("zam-gate", [tmp_path]) == binario


def test_resolver_plugin_usa_la_primera_carpeta_que_lo_tenga(tmp_path: Path):
    for carpeta in ("a", "b"):
        binario = tmp_path / carpeta / "ZamGate.vst3" / "Contents" / "x86_64-win" / "ZamGate.vst3"
        binario.parent.mkdir(parents=True)
        binario.write_bytes(b"")
    assert resolver_plugin("zam-gate", [tmp_path / "a", tmp_path / "b"]).is_relative_to(
        tmp_path / "a"
    )


def test_plugin_faltante_informa_las_rutas_buscadas(tmp_path: Path):
    with pytest.raises(PluginNoEncontrado) as error:
        resolver_plugin("nam", [tmp_path / "uno", tmp_path / "dos"])
    mensaje = str(error.value)
    assert "NeuralAmpModeler.vst3" in mensaje
    assert str(tmp_path / "uno") in mensaje and str(tmp_path / "dos") in mensaje


def test_plugin_desconocido():
    with pytest.raises(PresetInvalido, match="inventado"):
        resolver_plugin("inventado", [])


def test_el_catalogo_cubre_los_plugins_de_los_presets_de_prueba():
    from guitarra_rig.presets.cargar import listar_presets

    carpeta = Path(__file__).resolve().parents[2] / "presets" / "prueba"
    usados = {b.plugin for p in listar_presets(carpeta) for b in p.bloques}
    assert usados <= set(CATALOGO_VST3)
