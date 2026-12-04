from guitarra_rig.diagnostico import (
    binario_vst3,
    buscar_vst3,
    ejecutar_diagnostico,
    listar_dispositivos,
    vst3_esperados,
)
from guitarra_rig.instalacion.catalogo import Catalogo


class SdFalso:
    def __init__(self, hostapis, dispositivos):
        self._hostapis = hostapis
        self._dispositivos = dispositivos

    def query_hostapis(self):
        return self._hostapis

    def query_devices(self):
        return self._dispositivos


SD_CON_ASIO = SdFalso(
    hostapis=({"name": "MME", "devices": [0]}, {"name": "ASIO", "devices": [1]}),
    dispositivos=[
        {"name": "Micrófono", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0},
        {
            "name": "ASIO4ALL v2",
            "hostapi": 1,
            "max_input_channels": 2,
            "max_output_channels": 2,
            "default_samplerate": 48000.0,
        },
    ],
)
SD_SIN_ASIO = SdFalso(
    hostapis=({"name": "MME", "devices": [0]},),
    dispositivos=[
        {"name": "Micrófono", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0}
    ],
)


def crear_bundle(carpeta, nombre):
    (carpeta / nombre / "Contents" / "x86_64-win").mkdir(parents=True)
    return carpeta / nombre


def test_lista_los_dispositivos_con_su_host_api():
    lineas = listar_dispositivos(SD_CON_ASIO)
    assert any("ASIO" in linea and "ASIO4ALL v2" in linea for linea in lineas)
    assert any("MME" in linea and "Micrófono" in linea for linea in lineas)


def test_busca_bundles_vst3_sin_entrar_en_ellos(tmp_path):
    crear_bundle(tmp_path, "ZamGate.vst3")
    crear_bundle(tmp_path / "Vendor", "Otro.vst3")
    (tmp_path / "ZamGate.vst3" / "Contents" / "Falso.vst3").mkdir()
    encontrados = sorted(p.name for p in buscar_vst3([tmp_path, tmp_path / "no-existe"]))
    assert encontrados == ["Otro.vst3", "ZamGate.vst3"]


def test_esperados_salen_del_catalogo():
    catalogo = Catalogo.model_validate(
        {
            "piezas": [
                {
                    "id": "zam",
                    "nombre": "Zam",
                    "version": "1",
                    "url": "https://s/z.zip",
                    "sha256": "a" * 64,
                    "licencia": "GPL",
                    "tipo": "zip",
                    "archivo": "z.zip",
                    "extraer": [
                        {"origen": "r/ZamGate.vst3", "destino": "vst3"},
                        {"origen": "r/carpeta-sin-plugin", "destino": "carla"},
                    ],
                },
                {
                    "id": "nam",
                    "nombre": "NAM",
                    "version": "1",
                    "url": "https://s/n.zip",
                    "sha256": "b" * 64,
                    "licencia": "MIT",
                    "tipo": "instalador",
                    "archivo": "n.zip",
                    "comprobacion": {"tipo": "ruta", "valor": "%ProgramFiles%/VST3/NAM.vst3"},
                },
            ]
        }
    )
    assert vst3_esperados(catalogo) == ["ZamGate.vst3", "NAM.vst3"]


def hacer_diagnostico(sd, carpetas, esperados, cargar):
    salida: list[str] = []
    codigo = ejecutar_diagnostico(sd, carpetas, esperados, cargar, salida.append)
    return codigo, "\n".join(salida)


def test_todo_en_orden_sale_con_cero(tmp_path):
    crear_bundle(tmp_path, "ZamGate.vst3")
    codigo, texto = hacer_diagnostico(SD_CON_ASIO, [tmp_path], ["ZamGate.vst3"], lambda ruta: None)
    assert codigo == 0
    assert "ZamGate.vst3: ok" in texto


def test_sin_asio_falla(tmp_path):
    codigo, texto = hacer_diagnostico(SD_SIN_ASIO, [tmp_path], [], lambda ruta: None)
    assert codigo != 0
    assert "ASIO" in texto and "SD_ENABLE_ASIO" in texto


def test_plugin_que_no_carga_falla_y_dice_por_que(tmp_path):
    crear_bundle(tmp_path, "Roto.vst3")

    def cargar(ruta):
        raise ImportError("no se pudo cargar la DLL")

    codigo, texto = hacer_diagnostico(SD_CON_ASIO, [tmp_path], [], cargar)
    assert codigo != 0
    assert "Roto.vst3: ERROR" in texto and "no se pudo cargar la DLL" in texto


def test_plugin_esperado_que_falta_falla(tmp_path):
    codigo, texto = hacer_diagnostico(SD_CON_ASIO, [tmp_path], ["NAM.vst3"], lambda ruta: None)
    assert codigo != 0
    assert "NAM.vst3: FALTA" in texto


def test_binario_de_un_bundle_es_la_dll_de_x86_64_win(tmp_path):
    bundle = crear_bundle(tmp_path, "ZamGate.vst3")
    dll = bundle / "Contents" / "x86_64-win" / "ZamGate.vst3"
    dll.write_bytes(b"dll")
    assert binario_vst3(bundle) == dll


def test_binario_de_un_vst3_suelto_es_el_mismo_archivo(tmp_path):
    suelto = tmp_path / "Suelto.vst3"
    suelto.write_bytes(b"dll")
    assert binario_vst3(suelto) == suelto


def test_se_carga_el_binario_y_no_la_carpeta_del_bundle(tmp_path):
    bundle = crear_bundle(tmp_path, "ZamGate.vst3")
    (bundle / "Contents" / "x86_64-win" / "ZamGate.vst3").write_bytes(b"dll")
    cargados = []
    ejecutar_diagnostico(SD_CON_ASIO, [tmp_path], [], cargados.append, lambda texto: None)
    assert [p.name for p in cargados] == ["ZamGate.vst3"]
    assert cargados[0].is_file()
