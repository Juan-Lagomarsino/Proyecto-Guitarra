import hashlib
import zipfile
from pathlib import Path

from guitarra_rig.instalacion.aplicar import Resultado, aplicar
from guitarra_rig.instalacion.catalogo import Catalogo
from guitarra_rig.instalacion.estado import Entorno


def zip_bytes(tmp_path: Path, entradas: dict[str, str]) -> bytes:
    ruta = tmp_path / "tmp.zip"
    with zipfile.ZipFile(ruta, "w") as z:
        for nombre, contenido in entradas.items():
            z.writestr(nombre, contenido)
    return ruta.read_bytes()


def armar(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_PRUEBA", str(tmp_path / "programas"))
    zip_plugin = zip_bytes(tmp_path, {"raiz/P.vst3/Contents/p.dll": "dll"})
    zip_instalador = zip_bytes(tmp_path, {"Instalador.exe": "exe"})
    contenidos = {"https://sitio/p.zip": zip_plugin, "https://sitio/i.zip": zip_instalador}
    catalogo = Catalogo.model_validate(
        {
            "piezas": [
                {
                    "id": "plugin",
                    "nombre": "Plugin",
                    "version": "1",
                    "url": "https://sitio/p.zip",
                    "sha256": hashlib.sha256(zip_plugin).hexdigest(),
                    "licencia": "GPL",
                    "tipo": "zip",
                    "archivo": "p.zip",
                    "extraer": [{"origen": "raiz/P.vst3", "destino": "vst3"}],
                },
                {
                    "id": "amp",
                    "nombre": "Amp",
                    "version": "1",
                    "url": "https://sitio/i.zip",
                    "sha256": hashlib.sha256(zip_instalador).hexdigest(),
                    "licencia": "MIT",
                    "tipo": "instalador",
                    "archivo": "i.zip",
                    "ejecutable": "Instalador.exe",
                    "comprobacion": {"tipo": "ruta", "valor": "%RIG_PRUEBA%/Amp.vst3"},
                },
                {
                    "id": "driver",
                    "nombre": "Driver",
                    "version": "1",
                    "url": "https://driver.example/",
                    "licencia": "Freeware",
                    "tipo": "manual",
                    "comprobacion": {"tipo": "registro_asio", "valor": "Driver"},
                },
            ]
        }
    )
    entorno = Entorno(
        descargas=tmp_path / "descargas",
        destinos={"vst3": tmp_path / "vst3", "carla": tmp_path / "carla"},
        registro_asio=lambda nombre: False,
    )
    llamadas: list[str] = []

    def descargar(url, destino, sha256):
        llamadas.append(url)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(contenidos[url])

    return catalogo, entorno, descargar, llamadas


def por_id(resultados):
    return {r.pieza_id: r for r in resultados}


def test_primera_corrida_baja_extrae_y_deja_pendientes(tmp_path, monkeypatch):
    catalogo, entorno, descargar, llamadas = armar(tmp_path, monkeypatch)
    resultados = por_id(aplicar(catalogo, entorno, descargar))
    assert resultados["plugin"].resultado is Resultado.EXTRAIDA
    assert resultados["amp"].resultado is Resultado.PENDIENTE_INSTALADOR
    assert resultados["driver"].resultado is Resultado.PENDIENTE_MANUAL
    assert (tmp_path / "vst3/P.vst3/Contents/p.dll").exists()
    assert resultados["amp"].ejecutable == tmp_path / "descargas/amp/instalador/Instalador.exe"
    assert resultados["amp"].ejecutable.exists()
    assert sorted(llamadas) == ["https://sitio/i.zip", "https://sitio/p.zip"]


def test_segunda_corrida_no_baja_ni_extrae_nada(tmp_path, monkeypatch):
    catalogo, entorno, descargar, llamadas = armar(tmp_path, monkeypatch)
    aplicar(catalogo, entorno, descargar)
    llamadas.clear()
    resultados = por_id(aplicar(catalogo, entorno, descargar))
    assert llamadas == []
    assert resultados["plugin"].resultado is Resultado.YA_ESTABA
    assert resultados["amp"].resultado is Resultado.PENDIENTE_INSTALADOR


def test_un_instalador_ya_instalado_no_se_baja(tmp_path, monkeypatch):
    catalogo, entorno, descargar, llamadas = armar(tmp_path, monkeypatch)
    (tmp_path / "programas").mkdir()
    (tmp_path / "programas" / "Amp.vst3").mkdir()
    resultados = por_id(aplicar(catalogo, entorno, descargar))
    assert resultados["amp"].resultado is Resultado.YA_ESTABA
    assert "https://sitio/i.zip" not in llamadas


def test_un_zip_corrupto_se_vuelve_a_bajar(tmp_path, monkeypatch):
    catalogo, entorno, descargar, llamadas = armar(tmp_path, monkeypatch)
    corrupto = tmp_path / "descargas" / "plugin" / "p.zip"
    corrupto.parent.mkdir(parents=True)
    corrupto.write_bytes(b"basura")
    resultados = por_id(aplicar(catalogo, entorno, descargar))
    assert resultados["plugin"].resultado is Resultado.EXTRAIDA
    assert "https://sitio/p.zip" in llamadas


def catalogo_de_tres_zips(tmp_path, zips):
    piezas = []
    for nombre, datos in zips.items():
        piezas.append(
            {
                "id": nombre,
                "nombre": nombre,
                "version": "1",
                "url": f"https://sitio/{nombre}.zip",
                "sha256": hashlib.sha256(datos).hexdigest(),
                "licencia": "GPL",
                "tipo": "zip",
                "archivo": f"{nombre}.zip",
                "extraer": [{"origen": f"raiz/{nombre}.vst3", "destino": "vst3"}],
            }
        )
    entorno = Entorno(
        descargas=tmp_path / "descargas",
        destinos={"vst3": tmp_path / "vst3", "carla": tmp_path / "carla"},
        registro_asio=lambda nombre: False,
    )
    return Catalogo.model_validate({"piezas": piezas}), entorno


def test_una_pieza_que_falla_no_frena_a_las_demas(tmp_path):
    buena1 = zip_bytes(tmp_path, {"raiz/uno.vst3/f": "x"})
    rota = b"no es un zip"  # el hash coincide pero el zip está corrupto: BadZipFile al extraer
    buena2 = zip_bytes(tmp_path, {"raiz/tres.vst3/f": "x"})
    catalogo, entorno = catalogo_de_tres_zips(
        tmp_path, {"uno": buena1, "dos": rota, "tres": buena2}
    )
    contenidos = {
        f"https://sitio/{n}.zip": d for n, d in {"uno": buena1, "dos": rota, "tres": buena2}.items()
    }

    def descargar(url, destino, sha256):
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(contenidos[url])

    avances = []
    resumenes = por_id(
        aplicar(catalogo, entorno, descargar, al_avanzar=lambda r: avances.append(r.pieza_id))
    )
    assert resumenes["uno"].resultado is Resultado.EXTRAIDA
    assert resumenes["dos"].resultado is Resultado.FALLO
    assert resumenes["dos"].motivo
    assert resumenes["tres"].resultado is Resultado.EXTRAIDA
    assert avances == ["uno", "dos", "tres"]
    assert (tmp_path / "vst3/tres.vst3/f").exists()


def test_una_descarga_fallida_queda_como_fallo_de_esa_pieza(tmp_path):
    from guitarra_rig.instalacion.descarga import DescargaFallida

    datos = zip_bytes(tmp_path, {"raiz/uno.vst3/f": "x"})
    catalogo, entorno = catalogo_de_tres_zips(tmp_path, {"uno": datos})

    def descargar(url, destino, sha256):
        raise DescargaFallida("sin red")

    resumen = aplicar(catalogo, entorno, descargar)[0]
    assert resumen.resultado is Resultado.FALLO
    assert "sin red" in resumen.motivo
