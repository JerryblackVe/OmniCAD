"""P-269: instalación, identidad, continuidad y archivos firmados."""
import copy
import os

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from _omplugin import escribir, manifiesto

from omnicad import sdk, sdk_firmas_nativas as firmas, sdk_gestor_nativo as gestor


@pytest.fixture
def datos(tmp_path, monkeypatch):
    carpeta = tmp_path / "datos"
    monkeypatch.setattr(gestor, "carpeta_datos", lambda: carpeta)
    monkeypatch.setattr(sdk, "plugins_instalados", lambda: {})
    monkeypatch.setattr(gestor.paquetes, "plataforma_actual", lambda: "win-amd64")
    return carpeta


def _paquete(tmp_path, clave=None, version="1.0.0", contenido=b"motor", alterar=None):
    archivos = {"engines/motor.exe": contenido, "resources/aviso.txt": b"aviso"}
    m = manifiesto(archivos, version=version, format=5)
    if clave is not None:
        m = firmas.firmar(m, "Publicador", clave)
    if alterar is not None:
        alterar(m)
    return escribir(tmp_path / f"motor-{version}.omplugin", archivos, m)


def test_instalar_y_actualizar_firmado(datos, tmp_path):
    clave = ec.generate_private_key(ec.SECP256R1())
    ruta = _paquete(tmp_path, clave)
    r = gestor.instalar(ruta)
    assert r["publisher"]["state"] == "valid" and not gestor.concedido("motor")
    assert gestor.estado_publicador("motor") == r["publisher"]
    assert gestor.resumen(gestor.instalados()["motor"])["publisher"] == r["publisher"]
    gestor.conceder("motor", sha_esperado=r["sha256"])
    assert gestor.concedido("motor")
    antes = gestor.instalados()["motor"]
    copia = (datos / "plugins_nativos/motor.omplugin").read_bytes()
    for otra in (ec.generate_private_key(ec.SECP256R1()), None):
        with pytest.raises(ValueError, match="Cambió"):
            gestor.actualizar("motor", _paquete(tmp_path, otra, "2.0.0"))
        assert gestor.instalados()["motor"] == antes and gestor.concedido("motor")
        assert (datos / "plugins_nativos/motor.omplugin").read_bytes() == copia
    with pytest.raises(ValueError, match="Firma"):
        gestor.actualizar("motor", _paquete(tmp_path, clave, "2.0.0", alterar=lambda m: m.update(version="3.0.0")))
    assert gestor.instalados()["motor"] == antes
    nuevo = gestor.actualizar("motor", _paquete(tmp_path, clave, "2.0.0", b"nuevo"))
    assert nuevo["publisher"] == r["publisher"] and nuevo["sha256"] != r["sha256"]
    assert not gestor.concedido("motor")
    with pytest.raises(ValueError, match="Cambió la versión"):
        gestor.conceder("motor", sha_esperado=r["sha256"])
    assert (gestor.extraccion("motor") / "engines/motor.exe").read_bytes() == b"nuevo"


def test_heredado_sin_firma_y_migracion(datos, tmp_path):
    assert gestor.instalar(_paquete(tmp_path))["publisher"]["state"] == "unsigned"
    gestor.conceder("motor")
    assert gestor.concedido("motor")
    r = gestor.actualizar("motor", _paquete(tmp_path, ec.generate_private_key(ec.SECP256R1()), "2.0.0"))
    assert r["publisher"]["state"] == "valid" and not gestor.concedido("motor")


@pytest.mark.parametrize("caso", ["archivo", "extra", "enlace", "registro", "degradado", "biblioteca"])
def test_no_autorizar_firma_danada(datos, tmp_path, monkeypatch, caso):
    clave = ec.generate_private_key(ec.SECP256R1())
    gestor.instalar(_paquete(tmp_path, clave))
    gestor.conceder("motor")
    carpeta = gestor.extraccion("motor")
    ruta = carpeta / "engines/motor.exe"
    if caso == "archivo":
        info = ruta.stat()
        ruta.write_bytes(b"falso")
        os.utime(ruta, ns=(info.st_atime_ns, info.st_mtime_ns))
    elif caso == "extra":
        (carpeta / "engines/extra.dll").write_bytes(b"extra")
    elif caso == "enlace":
        otra = carpeta / "resources/aviso.txt"
        try:
            os.link(ruta, otra.with_name("duro"))
        except OSError:
            pytest.skip("Sistema sin enlaces duros")
    elif caso in ("registro", "degradado"):
        registro = copy.deepcopy(gestor.instalados()["motor"])
        if caso == "registro":
            registro["manifest"]["publisher"]["name"] = "Otro"
        else:
            registro["manifest"].pop("publisher")
            registro["manifest"]["format"] = 5
        sdk._escribir_json(datos / "plugins_nativos/motor/registro.json", registro)
        assert not gestor.concedido("motor")
        if caso == "degradado":
            # Se perdió la concesión firmada; no hay herencia por quitar publisher.
            return
    else:
        def falta():
            raise ImportError("cryptography")
        monkeypatch.setattr(firmas, "_biblioteca", falta)
        assert not gestor.concedido("motor")
    with pytest.raises(ValueError):
        gestor.extraccion("motor")
    with pytest.raises(ValueError):
        gestor.conceder("motor")
