from pathlib import Path

import pytest

from guitarra_rig.__main__ import main as main_principal
from guitarra_rig.config import RigSettings
from guitarra_rig.errores import PluginNoEncontrado
from guitarra_rig.hosts import HostFalso
from guitarra_rig.hosts.carla_cli import main

DIRECTO = Path(__file__).parents[2] / "presets" / "prueba" / "directo.json"


class Salida:
    def __init__(self) -> None:
        self.lineas: list[str] = []

    def __call__(self, texto: str) -> None:
        self.lineas.append(texto)

    @property
    def texto(self) -> str:
        return "\n".join(self.lineas)


def _correr(argv, host=None, **extra):
    salida = Salida()
    pausas: list[float] = []
    host = host or HostFalso()
    codigo = main(
        argv,
        crear_host=lambda settings: host,
        dormir=pausas.append,
        imprimir=salida,
        settings=RigSettings(),
        **extra,
    )
    return codigo, salida, pausas, host


def test_carga_el_preset_informa_estado_y_detiene():
    codigo, salida, pausas, host = _correr(["--preset", str(DIRECTO), "--segundos", "3"])
    assert codigo == 0
    assert "directo" in salida.texto
    assert pausas == [1.0, 1.0, 1.0]
    assert host.estado().corriendo is False


def test_informa_cortes_y_preset_en_cada_segundo():
    _, salida, _, _ = _correr(["--preset", str(DIRECTO), "--segundos", "2"])
    informes = [linea for linea in salida.lineas if linea.startswith("t=")]
    assert len(informes) == 2
    assert "cortes=0" in informes[0]
    assert "preset=directo" in informes[0]


def test_segundos_por_defecto_son_diez():
    _, _, pausas, _ = _correr(["--preset", str(DIRECTO)])
    assert len(pausas) == 10


def test_preset_inexistente_da_error_en_castellano_y_codigo_1():
    codigo, salida, _, _ = _correr(["--preset", "no-existe.json"])
    assert codigo == 1
    assert "no existe" in salida.texto


def test_error_del_host_da_codigo_1_y_aun_asi_detiene():
    host = HostFalso(plugins_disponibles=set())
    codigo, salida, _, _ = _correr(["--preset", str(DIRECTO)], host=host)
    assert codigo == 1
    assert "Faltan plugins" in salida.texto
    assert host.estado().corriendo is False


def test_error_de_plugin_no_encontrado_se_muestra():
    class Roto(HostFalso):
        def cargar_preset(self, preset):
            raise PluginNoEncontrado("Falta ZaMaximX2.vst3")

    codigo, salida, _, _ = _correr(["--preset", str(DIRECTO)], host=Roto())
    assert codigo == 1
    assert "ZaMaximX2" in salida.texto


def test_segundos_negativos_se_rechazan():
    with pytest.raises(SystemExit):
        _correr(["--preset", str(DIRECTO), "--segundos", "-1"])


def test_el_comando_esta_cableado_en_el_cli_principal(capsys):
    with pytest.raises(SystemExit) as salida:
        main_principal(["host-b", "--help"])
    assert salida.value.code == 0
    assert "--preset" in capsys.readouterr().out
