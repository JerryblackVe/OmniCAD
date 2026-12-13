"""P-269: empaquetado local con clave efímera, sin compilar ni ejecutar Rust."""
import importlib.util
from pathlib import Path
from zipfile import ZipFile

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from _omplugin import id_valido

from omnicad import sdk_firmas_nativas as firmas, sdk_paquetes_nativos as paquetes

_EJEMPLO = Path(__file__).resolve().parents[2] / "clon/tests/plugins_prueba/motor_nativo/empaquetar.py"


def test_ejemplo_firmado(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("empaquetar", _EJEMPLO)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    origen = {}
    for nombre in modulo.archivos():
        ruta = tmp_path / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        elf = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00" + bytes(44)
        ruta.write_bytes(elf if nombre == "engines/motor" else b"ejemplo")
        origen[nombre] = ruta
    monkeypatch.setattr(modulo, "archivos", lambda: origen)
    clave = ec.generate_private_key(ec.SECP256R1())
    pem = clave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())
    ruta = tmp_path / "clave.pem"
    ruta.write_bytes(pem)
    paquete = modulo.empaquetar(tmp_path / "motor.omplugin", formato=6, clave=ruta, publicador="Ejemplo ñ")
    m = paquetes.inspeccionar(paquete, id_valido, plataforma="linux-x64" if modulo.LINUX else "win-amd64")
    assert m["format"] == 6 and m["self_tests"] == {"motor": "autoprueba"}
    assert firmas.estado_firma(m)["state"] == "valid"
    with ZipFile(paquete) as z:
        assert set(z.namelist()) == {"manifest.json", *origen}
        assert pem not in z.read("manifest.json")
    with pytest.raises(ValueError, match="requiere"):
        modulo.empaquetar(tmp_path / "mal.omplugin", formato=6)
    assert not (tmp_path / "mal.omplugin").exists()
    assert ruta.read_bytes() == pem

    # Nunca admitir que la clave sea un archivo del inventario.
    monkeypatch.setattr(modulo, "archivos", lambda: {**origen, "resources/clave.pem": ruta})
    with pytest.raises(ValueError, match="clave privada"):
        modulo.empaquetar(tmp_path / "filtrado.omplugin", formato=6, clave=ruta, publicador="Ejemplo")
    assert not (tmp_path / "filtrado.omplugin").exists()
