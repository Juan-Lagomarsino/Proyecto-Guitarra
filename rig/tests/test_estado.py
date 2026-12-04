import hashlib
import zipfile

from guitarra_rig.instalacion.catalogo import Pieza
from guitarra_rig.instalacion.estado import MARCA, Entorno, Estado, decidir_estado, marca_de


def entorno(tmp_path, registro=()):
    return Entorno(
        descargas=tmp_path / "descargas",
        destinos={"vst3": tmp_path / "vst3", "carla": tmp_path / "carla"},
        registro_asio=lambda nombre: nombre in registro,
    )


def sha(contenido: bytes) -> str:
    return hashlib.sha256(contenido).hexdigest()


def pieza_zip(contenido=b"zip"):
    return Pieza.model_validate(
        {
            "id": "zam",
            "nombre": "Zam",
            "version": "4.5",
            "url": "https://sitio/z.zip",
            "sha256": sha(contenido),
            "licencia": "GPL",
            "tipo": "zip",
            "archivo": "z.zip",
            "extraer": [{"origen": "raiz/ZamGate.vst3", "destino": "vst3"}],
        }
    )


def pieza_instalador(comprobacion):
    return Pieza.model_validate(
        {
            "id": "flex",
            "nombre": "FlexASIO",
            "version": "1.10b",
            "url": "https://sitio/f.exe",
            "sha256": sha(b"exe"),
            "licencia": "MIT",
            "tipo": "instalador",
            "archivo": "f.exe",
            "comprobacion": comprobacion,
        }
    )


def poner_descarga(entorno, pieza, contenido):
    carpeta = entorno.descargas / pieza.id
    carpeta.mkdir(parents=True)
    (carpeta / pieza.archivo).write_bytes(contenido)


def test_zip_sin_descargar_ni_extraer_falta_descargar(tmp_path):
    assert decidir_estado(pieza_zip(), entorno(tmp_path)) is Estado.FALTA_DESCARGAR


def test_zip_ya_extraido_esta_instalado_aunque_no_este_el_zip(tmp_path):
    env = entorno(tmp_path)
    pieza = pieza_zip()
    carpeta = env.destinos["vst3"] / "ZamGate.vst3"
    carpeta.mkdir(parents=True)
    (carpeta / MARCA).write_text(marca_de(pieza), encoding="utf-8")
    assert decidir_estado(pieza, env) is Estado.INSTALADA


def test_zip_extraido_sin_marca_se_reinstala(tmp_path):
    env = entorno(tmp_path)
    (env.destinos["vst3"] / "ZamGate.vst3").mkdir(parents=True)
    assert decidir_estado(pieza_zip(), env) is Estado.FALTA_DESCARGAR


def test_zip_extraido_con_otra_version_se_reinstala(tmp_path):
    env, pieza = entorno(tmp_path), pieza_zip()
    carpeta = env.destinos["vst3"] / "ZamGate.vst3"
    carpeta.mkdir(parents=True)
    (carpeta / MARCA).write_text("4.4\n" + "0" * 64, encoding="utf-8")
    assert decidir_estado(pieza, env) is Estado.FALTA_DESCARGAR


def test_zip_extraido_con_otro_hash_se_reinstala(tmp_path):
    env, pieza = entorno(tmp_path), pieza_zip()
    carpeta = env.destinos["vst3"] / "ZamGate.vst3"
    carpeta.mkdir(parents=True)
    (carpeta / MARCA).write_text(f"{pieza.version}\n" + "0" * 64, encoding="utf-8")
    assert decidir_estado(pieza, env) is Estado.FALTA_DESCARGAR


def test_zip_descargado_con_hash_bueno_falta_instalar(tmp_path):
    env, pieza = entorno(tmp_path), pieza_zip()
    poner_descarga(env, pieza, b"zip")
    assert decidir_estado(pieza, env) is Estado.FALTA_INSTALAR


def test_zip_descargado_con_hash_malo(tmp_path):
    env, pieza = entorno(tmp_path), pieza_zip()
    poner_descarga(env, pieza, b"corrupto")
    assert decidir_estado(pieza, env) is Estado.HASH_INCORRECTO


def test_zip_con_extraccion_a_medias_no_cuenta_como_instalado(tmp_path):
    env = entorno(tmp_path)
    (env.destinos["vst3"] / "ZamGate.vst3.tmp").mkdir(parents=True)
    assert decidir_estado(pieza_zip(), env) is Estado.FALTA_DESCARGAR


def test_instalador_con_ruta_existente_esta_instalado(tmp_path, monkeypatch):
    destino = tmp_path / "VST3" / "NAM.vst3"
    destino.parent.mkdir()
    destino.mkdir()
    monkeypatch.setenv("RIG_PRUEBA_VST3", str(destino.parent))
    pieza = pieza_instalador({"tipo": "ruta", "valor": "%RIG_PRUEBA_VST3%/NAM.vst3"})
    assert decidir_estado(pieza, entorno(tmp_path)) is Estado.INSTALADA


def test_instalador_con_ruta_ausente_y_sin_descarga_falta_descargar(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_PRUEBA_VST3", str(tmp_path / "vacio"))
    pieza = pieza_instalador({"tipo": "ruta", "valor": "%RIG_PRUEBA_VST3%/NAM.vst3"})
    assert decidir_estado(pieza, entorno(tmp_path)) is Estado.FALTA_DESCARGAR


def test_instalador_descargado_falta_instalar(tmp_path):
    env = entorno(tmp_path)
    pieza = pieza_instalador({"tipo": "registro_asio", "valor": "FlexASIO"})
    poner_descarga(env, pieza, b"exe")
    assert decidir_estado(pieza, env) is Estado.FALTA_INSTALAR


def test_instalador_con_driver_en_el_registro_esta_instalado(tmp_path):
    env = entorno(tmp_path, registro=("FlexASIO",))
    pieza = pieza_instalador({"tipo": "registro_asio", "valor": "FlexASIO"})
    assert decidir_estado(pieza, env) is Estado.INSTALADA


def test_pieza_manual_pendiente_y_luego_instalada(tmp_path):
    pieza = Pieza.model_validate(
        {
            "id": "asio4all",
            "nombre": "ASIO4ALL",
            "version": "2.16",
            "url": "https://www.asio4all.org/",
            "licencia": "Freeware",
            "tipo": "manual",
            "comprobacion": {"tipo": "registro_asio", "valor": "ASIO4ALL v2"},
        }
    )
    assert decidir_estado(pieza, entorno(tmp_path)) is Estado.MANUAL_PENDIENTE
    con_driver = entorno(tmp_path, registro=("ASIO4ALL v2",))
    assert decidir_estado(pieza, con_driver) is Estado.INSTALADA


def test_zip_real_descargado_con_hash_bueno(tmp_path):
    contenido = tmp_path / "z.zip"
    with zipfile.ZipFile(contenido, "w") as z:
        z.writestr("raiz/ZamGate.vst3/a", "x")
    datos = contenido.read_bytes()
    env, pieza = entorno(tmp_path), pieza_zip(datos)
    poner_descarga(env, pieza, datos)
    assert decidir_estado(pieza, env) is Estado.FALTA_INSTALAR
