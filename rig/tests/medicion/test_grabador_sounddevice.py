import pytest

from guitarra_rig.medicion.grabador_sounddevice import (
    DispositivoNoEncontrado,
    resolver_dispositivo,
)


class _SdFalso:
    def query_hostapis(self):
        return [{"name": "MME"}, {"name": "ASIO"}]

    def query_devices(self):
        return [
            {"name": "Microsoft Sound Mapper", "hostapi": 0},
            {"name": "FlexASIO UM2", "hostapi": 0},
            {"name": "FlexASIO", "hostapi": 1},
            {"name": "ASIO4ALL v2", "hostapi": 1},
        ]


def test_resuelve_por_nombre_de_driver_solo_entre_dispositivos_asio():
    assert resolver_dispositivo(_SdFalso(), "FlexASIO", None) == 2


def test_dispositivo_explicito_tiene_prioridad():
    assert resolver_dispositivo(_SdFalso(), "FlexASIO", "asio4all") == 3


def test_predeterminado_devuelve_none():
    assert resolver_dispositivo(_SdFalso(), "predeterminado", None) is None


def test_sin_dispositivo_asio_da_error_claro():
    with pytest.raises(DispositivoNoEncontrado, match="ASIO"):
        resolver_dispositivo(_SdFalso(), "Inexistente", None)
