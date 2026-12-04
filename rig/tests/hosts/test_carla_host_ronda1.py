"""Errores de SO, estado del error, procesos huérfanos, carpeta temporal y registro de Carla."""

from pathlib import Path

import pytest
from test_carla_host import CONFIG, Entorno, ProcesoFalso, _preset

from guitarra_rig.errores import ErrorDeHost, PresetInvalido


@pytest.fixture
def entorno(tmp_path):
    return Entorno(tmp_path)


@pytest.fixture
def host(entorno):
    entorno.host.iniciar(CONFIG)
    return entorno.host


def test_un_oserror_al_lanzar_carla_sube_como_error_de_host(entorno, host):
    entorno.falla_al_lanzar = FileNotFoundError("Carla.exe")
    with pytest.raises(ErrorDeHost, match="Carla.exe"):
        host.cargar_preset(_preset())
    assert host.estado().preset_activo is None
    assert "Carla.exe" in host.estado().ultimo_error


def test_un_oserror_al_lanzar_el_nuevo_restaura_el_preset_anterior(entorno, host):
    host.cargar_preset(_preset("a"))
    original = entorno._lanzar
    llamadas = []

    def lanzar(args):
        llamadas.append(args)
        if len(llamadas) == 1:  # el nuevo falla; el relanzado del anterior sí anda
            raise PermissionError("denegado")
        return original(args)

    host._lanzar = lanzar
    with pytest.raises(ErrorDeHost, match="denegado"):
        host.cargar_preset(_preset("b"))
    assert host.estado().preset_activo == "a"
    assert host.estado().corriendo is True
    assert host.estado().ultimo_error is None


def test_si_la_restauracion_anda_se_limpia_el_error_del_intento_fallido(entorno, host):
    host.cargar_preset(_preset("a"))
    entorno.respuestas = [False, True]
    with pytest.raises(ErrorDeHost):
        host.cargar_preset(_preset("b"))
    estado = host.estado()
    assert estado.ultimo_error is None
    assert estado.preset_activo == "a"


def test_si_tambien_falla_la_restauracion_el_host_queda_parado_con_el_error_visible(entorno, host):
    host.cargar_preset(_preset("a"))
    entorno.respuestas = [False, False]
    with pytest.raises(ErrorDeHost):
        host.cargar_preset(_preset("b"))
    estado = host.estado()
    assert estado.corriendo is False
    assert estado.preset_activo is None
    assert "restaurar" in estado.ultimo_error
    assert "no respondió" in estado.ultimo_error


def test_el_error_del_primer_intento_es_visible_sin_cliente(tmp_path):
    entorno = Entorno(tmp_path, responde=False)
    entorno.host.iniciar(CONFIG)
    with pytest.raises(ErrorDeHost):
        entorno.host.cargar_preset(_preset())
    assert "no respondió" in entorno.host.estado().ultimo_error


def test_antes_de_lanzar_se_verifica_el_puerto_con_la_ruta_de_carla(entorno, host):
    host.cargar_preset(_preset())
    assert [p.name for p in entorno.puertos_preparados] == ["Carla.exe"]


def test_puerto_ocupado_por_otro_programa_no_lanza_nada(entorno, host):
    entorno.puerto_ocupado = ErrorDeHost("El puerto UDP 22752 está ocupado")
    with pytest.raises(ErrorDeHost, match="22752"):
        host.cargar_preset(_preset())
    assert entorno.procesos == []


def test_si_el_proceso_muere_justo_despues_de_la_respuesta_se_rechaza(entorno, host):
    original = entorno._lanzar

    class MuereTrasListo(ProcesoFalso):
        consultas = 0

        def poll(self):
            MuereTrasListo.consultas += 1
            return None if MuereTrasListo.consultas == 1 else 1

    def lanzar(args):
        original(args)
        return MuereTrasListo(args)

    host._lanzar = lanzar
    with pytest.raises(ErrorDeHost, match="se cerró"):
        host.cargar_preset(_preset())


def test_la_carpeta_temporal_propia_se_borra_al_detener(tmp_path):
    entorno = Entorno(tmp_path, carpeta_propia=True)
    entorno.host.iniciar(CONFIG)
    entorno.host.cargar_preset(_preset())
    carpeta = Path(entorno.procesos[0].args[2]).parent
    assert carpeta.is_dir()
    entorno.host.detener()
    assert not carpeta.exists()


def test_una_carpeta_de_proyectos_ajena_no_se_borra_al_detener(entorno, host, tmp_path):
    host.cargar_preset(_preset())
    host.detener()
    assert (tmp_path / "proyectos").is_dir()


def test_cada_carga_borra_los_carxp_viejos(entorno, host, tmp_path):
    for nombre in ("a", "b", "c"):
        host.cargar_preset(_preset(nombre))
    archivos = sorted(p.name for p in (tmp_path / "proyectos").glob("*.carxp"))
    assert len(archivos) == 1
    assert archivos[0].startswith("c-")


def test_si_falla_la_carga_se_conserva_solo_el_proyecto_del_preset_anterior(
    entorno, host, tmp_path
):
    host.cargar_preset(_preset("a"))
    entorno.respuestas = [False, True]
    with pytest.raises(ErrorDeHost):
        host.cargar_preset(_preset("b"))
    nombres = [p.name for p in (tmp_path / "proyectos").glob("*.carxp")]
    assert len(nombres) == 1
    assert nombres[0].startswith("a-")


def test_iniciar_respalda_el_registro_y_detener_lo_restaura(entorno):
    entorno.ajustes["Engine/AudioDriver"] = "JACK"
    entorno.host.iniciar(CONFIG)
    assert entorno.ajustes["Engine/AudioDriver"] == "ASIO"
    entorno.host.detener()
    assert entorno.ajustes == {"Engine/AudioDriver": "JACK"}


def test_el_respaldo_queda_en_la_carpeta_de_carla_del_rig(entorno):
    entorno.host.iniciar(CONFIG)
    respaldo = entorno.base / "carla" / "ajustes-previos.json"
    assert respaldo.is_file()
    entorno.host.detener()
    assert not respaldo.exists()


def test_cargar_un_preset_con_parametro_inexistente_no_toca_el_proceso(entorno, host):
    host.cargar_preset(_preset("a"))
    with pytest.raises(PresetInvalido, match="threshold_db"):
        host.cargar_preset(_preset("b", parametros={"umbral": 1.0}))
    assert not entorno.procesos[0].terminado
    assert host.estado().preset_activo == "a"
