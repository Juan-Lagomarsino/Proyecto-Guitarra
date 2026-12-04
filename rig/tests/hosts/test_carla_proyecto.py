import base64
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from guitarra_rig.errores import ErrorDeHost, PluginNoEncontrado, PresetInvalido
from guitarra_rig.hosts.carla_nam import estado_nam_sin_verificar
from guitarra_rig.hosts.carla_proyecto import CarpetasDeArchivos, generar_proyecto, resolver_cadena
from guitarra_rig.hosts.contrato import ConfigAudio
from guitarra_rig.presets.esquema import Preset, TipoBloque

CONFIG = ConfigAudio("ASIO4ALL v2", 48000, 128, 1, 0, (0, 1))
ARCHIVOS = {
    "zam-gate": "ZamGate.vst3",
    "zam-delay": "ZamDelay.vst3",
    "dragonfly-hall": "DragonflyHallReverb.vst3",
    "zam-maximx2": "ZaMaximX2.vst3",
    "tal-chorus-lx": "TAL-Chorus-LX.vst3",
}


CATALOGO = {
    "zam-gate": {
        "threshold_db": {"indice": 5, "nombre": "Threshold", "minimo": -60.0, "maximo": 0.0},
        "sidechain": {"indice": 7, "nombre": "Sidechain", "minimo": 0.0, "maximo": 1.0},
    }
}


def _archivos(tmp_path: Path) -> CarpetasDeArchivos:
    return CarpetasDeArchivos(modelos=tmp_path / "models", ir=tmp_path / "ir")


def _resolver(preset, carpeta, estado_nam=estado_nam_sin_verificar):
    return resolver_cadena(preset, [carpeta], estado_nam, _archivos(carpeta.parent), CATALOGO)


def _preset(bloques: list[dict], **extra) -> Preset:
    return Preset.model_validate(
        {"id": "p", "nombre": "P", "estilo": "x", "bloques": bloques, **extra}
    )


def _carpeta_con_plugins(tmp_path: Path, *nombres: str) -> Path:
    carpeta = tmp_path / "vst3"
    for nombre in nombres:
        binario = carpeta / nombre / "Contents" / "x86_64-win" / nombre
        binario.parent.mkdir(parents=True)
        binario.write_bytes(b"")
    return carpeta


@pytest.fixture
def carpeta(tmp_path):
    return _carpeta_con_plugins(tmp_path, *ARCHIVOS.values())


def _proyecto(preset: Preset, carpeta: Path, config: ConfigAudio = CONFIG):
    cadena = _resolver(preset, carpeta)
    return cadena, ET.fromstring(generar_proyecto(cadena, config).split("\n", 2)[2])


def _preset_completo() -> Preset:
    return _preset(
        [
            {"tipo": "gate", "plugin": "zam-gate"},
            {"tipo": "modulacion", "plugin": "tal-chorus-lx"},
            {"tipo": "delay", "plugin": "zam-delay"},
            {"tipo": "reverb", "plugin": "dragonfly-hall"},
            {"tipo": "limitador", "plugin": "zam-maximx2"},
        ]
    )


def _conexiones(raiz: ET.Element) -> list[tuple[str, str]]:
    return [
        (c.findtext("Source"), c.findtext("Target")) for c in raiz.iterfind("./Patchbay/Connection")
    ]


def test_el_proyecto_lleva_doctype_de_carla():
    texto = generar_proyecto([], CONFIG)
    assert texto.startswith("<?xml")
    assert "<!DOCTYPE CARLA-PROJECT>" in texto.splitlines()[1]


def test_los_plugins_van_en_el_orden_de_la_cadena(carpeta):
    _, raiz = _proyecto(_preset_completo(), carpeta)
    nombres = [p.findtext("Info/Name") for p in raiz.iterfind("Plugin")]
    assert nombres == ["gate", "modulacion", "delay", "reverb", "limitador"]


def test_cada_plugin_apunta_al_binario_vst3_con_su_etiqueta(carpeta):
    _, raiz = _proyecto(_preset_completo(), carpeta)
    gate = raiz.find("Plugin")
    assert gate.findtext("Info/Type") == "VST3"
    assert gate.findtext("Info/Label") == "ZamGate"
    binario = gate.findtext("Info/Binary")
    assert (
        binario
        == (carpeta / "ZamGate.vst3" / "Contents" / "x86_64-win" / "ZamGate.vst3").as_posix()
    )


def test_rutas_con_espacios_y_ampersand_se_escapan_bien(tmp_path):
    carpeta = _carpeta_con_plugins(tmp_path / "Mis & Cosas", "ZaMaximX2.vst3")
    preset = _preset([{"tipo": "limitador", "plugin": "zam-maximx2"}])
    _, raiz = _proyecto(preset, carpeta)
    assert "Mis & Cosas" in raiz.findtext("Plugin/Info/Binary")


def test_el_motor_se_declara_en_el_proyecto(carpeta):
    _, raiz = _proyecto(_preset_completo(), carpeta)
    assert raiz.findtext("EngineSettings/ForceStereo") == "false"
    assert raiz.findtext("EngineSettings/PreferUiBridges") == "false"


def test_cadena_serie_con_guitarra_por_su_canal_y_salida_estereo(carpeta):
    _, raiz = _proyecto(_preset_completo(), carpeta)
    assert _conexiones(raiz) == [
        ("Audio Input:Right", "gate:input_1"),
        ("gate:output_1", "modulacion:input_1"),
        ("gate:output_1", "modulacion:input_2"),
        ("modulacion:output_1", "delay:input_1"),
        ("delay:output_1", "reverb:input_1"),
        ("delay:output_1", "reverb:input_2"),
        ("reverb:output_1", "limitador:input_1"),
        ("reverb:output_2", "limitador:input_2"),
        ("limitador:output_1", "Audio Output:Left"),
        ("limitador:output_2", "Audio Output:Right"),
    ]


def test_canal_de_guitarra_cero_usa_left(carpeta):
    config = ConfigAudio("ASIO4ALL v2", 48000, 128, 0, 1, (0, 1))
    preset = _preset([{"tipo": "limitador", "plugin": "zam-maximx2"}])
    _, raiz = _proyecto(preset, carpeta, config)
    assert _conexiones(raiz)[0] == ("Audio Input:Left", "limitador:input_1")


def test_guitarra_mono_entra_a_las_dos_entradas_del_primer_plugin_estereo(carpeta):
    preset = _preset([{"tipo": "limitador", "plugin": "zam-maximx2"}])
    _, raiz = _proyecto(preset, carpeta)
    assert _conexiones(raiz)[:2] == [
        ("Audio Input:Right", "limitador:input_1"),
        ("Audio Input:Right", "limitador:input_2"),
    ]


def test_salida_en_un_solo_canal_conecta_solo_ese_canal(carpeta):
    config = ConfigAudio("ASIO4ALL v2", 48000, 128, 1, 0, (1,))
    preset = _preset([{"tipo": "limitador", "plugin": "zam-maximx2"}])
    _, raiz = _proyecto(preset, carpeta, config)
    salidas = [c for c in _conexiones(raiz) if c[1].startswith("Audio Output")]
    assert salidas == [("limitador:output_1", "Audio Output:Right")]


def test_canal_mas_alla_de_las_dos_entradas_de_carla_se_rechaza(carpeta):
    config = ConfigAudio("ASIO4ALL v2", 48000, 128, 2, 0, (0, 1))
    preset = _preset([{"tipo": "limitador", "plugin": "zam-maximx2"}])
    with pytest.raises(ErrorDeHost, match="canal"):
        generar_proyecto(_resolver(preset, carpeta), config)


def test_bloque_inactivo_arranca_sin_activar(carpeta):
    preset = _preset(
        [
            {"tipo": "gate", "plugin": "zam-gate", "activo": False},
            {"tipo": "limitador", "plugin": "zam-maximx2"},
        ]
    )
    _, raiz = _proyecto(preset, carpeta)
    activos = [p.findtext("Data/Active") for p in raiz.iterfind("Plugin")]
    assert activos == ["No", "Yes"]


def test_plugin_desconocido_se_informa_en_castellano(carpeta):
    preset = _preset(
        [
            {"tipo": "gate", "plugin": "no-existe"},
            {"tipo": "limitador", "plugin": "zam-maximx2"},
        ]
    )
    with pytest.raises(PluginNoEncontrado, match="no-existe"):
        _resolver(preset, carpeta)


def test_plugin_conocido_pero_no_instalado_nombra_el_bundle(tmp_path):
    carpeta = _carpeta_con_plugins(tmp_path, "ZaMaximX2.vst3")
    preset = _preset(
        [
            {"tipo": "gate", "plugin": "zam-gate"},
            {"tipo": "limitador", "plugin": "zam-maximx2"},
        ]
    )
    with pytest.raises(PluginNoEncontrado, match="ZamGate.vst3"):
        _resolver(preset, carpeta)


def test_la_cadena_expone_indice_de_plugin_por_tipo(carpeta):
    cadena = _resolver(_preset_completo(), carpeta)
    assert [b.tipo for b in cadena] == [
        TipoBloque.GATE,
        TipoBloque.MODULACION,
        TipoBloque.DELAY,
        TipoBloque.REVERB,
        TipoBloque.LIMITADOR,
    ]


def test_parametros_por_nombre_se_resuelven_a_indice_y_valor_normalizado(carpeta):
    preset = _preset(
        [
            {
                "tipo": "gate",
                "plugin": "zam-gate",
                "parametros": {"threshold_db": -45.0, "sidechain": True},
            },
            {"tipo": "limitador", "plugin": "zam-maximx2"},
        ]
    )
    cadena = _resolver(preset, carpeta)
    assert cadena[0].parametros == ((5, pytest.approx(0.25)), (7, 1.0))


def test_parametro_inexistente_lista_los_que_tiene_el_plugin(carpeta):
    preset = _preset(
        [
            {"tipo": "gate", "plugin": "zam-gate", "parametros": {"umbral": -40.0}},
            {"tipo": "limitador", "plugin": "zam-maximx2"},
        ]
    )
    with pytest.raises(PresetInvalido, match="threshold_db"):
        _resolver(preset, carpeta)


def test_ir_con_el_mismo_plugin_que_el_amp_no_agrega_un_segundo_plugin(tmp_path):
    carpeta = _carpeta_con_plugins(tmp_path, "NeuralAmpModeler.vst3", "ZaMaximX2.vst3")
    preset = _preset(
        [
            {"tipo": "amp", "plugin": "nam"},
            {"tipo": "ir", "plugin": "nam"},
            {"tipo": "limitador", "plugin": "zam-maximx2"},
        ],
        modelo_nam="prueba.nam",
        ir_caja="prueba.wav",
    )
    cadena = _resolver(preset, carpeta, lambda modelo, ir: b"estado")
    assert [b.tipo for b in cadena] == [TipoBloque.AMP, TipoBloque.LIMITADOR]


def test_el_estado_de_nam_va_como_chunk_en_base64(tmp_path):
    carpeta = _carpeta_con_plugins(tmp_path, "NeuralAmpModeler.vst3", "ZaMaximX2.vst3")
    preset = _preset(
        [{"tipo": "amp", "plugin": "nam"}, {"tipo": "limitador", "plugin": "zam-maximx2"}],
        modelo_nam="prueba.nam",
        ir_caja="prueba.wav",
    )
    cadena = _resolver(preset, carpeta, lambda modelo, ir: b"\x01\x02estado")
    raiz = ET.fromstring(generar_proyecto(cadena, CONFIG).split("\n", 2)[2])
    chunk = raiz.find("Plugin").findtext("Data/Chunk")
    assert base64.b64decode(chunk.strip()) == b"\x01\x02estado"


def test_el_estado_de_nam_recibe_las_rutas_resueltas_de_modelo_e_ir(tmp_path):
    carpeta = _carpeta_con_plugins(tmp_path, "NeuralAmpModeler.vst3", "ZaMaximX2.vst3")
    preset = _preset(
        [{"tipo": "amp", "plugin": "nam"}, {"tipo": "limitador", "plugin": "zam-maximx2"}],
        modelo_nam="crunch/prueba.nam",
        ir_caja="caja.wav",
    )
    recibido = []

    def estado(modelo, ir):
        recibido.append((modelo, ir))
        return b"x"

    _resolver(preset, carpeta, estado)
    assert recibido == [
        (
            (tmp_path / "models" / "crunch" / "prueba.nam").resolve(),
            (tmp_path / "ir" / "caja.wav").resolve(),
        )
    ]


def test_el_estado_de_nam_recibe_ir_none_si_el_preset_no_tiene(tmp_path):
    carpeta = _carpeta_con_plugins(tmp_path, "NeuralAmpModeler.vst3", "ZaMaximX2.vst3")
    preset = _preset(
        [
            {"tipo": "amp", "plugin": "nam"},
            {"tipo": "ir", "plugin": "zam-delay"},
            {"tipo": "limitador", "plugin": "zam-maximx2"},
        ],
        modelo_nam="prueba.nam",
    )
    recibido = []
    carpeta2 = _carpeta_con_plugins(tmp_path / "otra", "ZamDelay.vst3")
    cadena = resolver_cadena(
        preset,
        [carpeta, carpeta2],
        lambda modelo, ir: recibido.append(ir) or b"x",
        _archivos(tmp_path),
        CATALOGO,
    )
    assert recibido == [None]
    assert len(cadena) == 3


def test_nam_con_el_estado_sin_verificar_falla_avisando(tmp_path):
    carpeta = _carpeta_con_plugins(tmp_path, "NeuralAmpModeler.vst3", "ZaMaximX2.vst3")
    preset = _preset(
        [{"tipo": "amp", "plugin": "nam"}, {"tipo": "limitador", "plugin": "zam-maximx2"}],
        modelo_nam="prueba.nam",
        ir_caja="prueba.wav",
    )
    with pytest.raises(PresetInvalido, match="sin verificar"):
        _resolver(preset, carpeta)


def test_nam_no_instalado_se_informa_antes_que_el_estado(tmp_path):
    carpeta = _carpeta_con_plugins(tmp_path, "ZaMaximX2.vst3")
    preset = _preset(
        [{"tipo": "amp", "plugin": "nam"}, {"tipo": "limitador", "plugin": "zam-maximx2"}],
        modelo_nam="prueba.nam",
        ir_caja="prueba.wav",
    )
    with pytest.raises(PluginNoEncontrado, match="NeuralAmpModeler"):
        _resolver(preset, carpeta)
