"""B-2137: «DLL load failed … initialization routine failed» al arrancar un plugin aislado se reintenta una vez; si sigue
(OmniCAD sin escritorio, por SSH) el error dice cuándo pasa. Cualquier otro fallo no se reintenta."""
import pytest

from omnicad.sdk_proceso import Anfitrion, ErrorPlugin

DLL = "DLL load failed while importing OCP: A dynamic link library (DLL) initialization routine failed."


def _host(monkeypatch, fallos, texto=DLL):
    host, intentos = Anfitrion("x", "x.whl", ("lee",)), []

    def una_vez():
        intentos.append(1)
        if len(intentos) <= fallos:
            raise ErrorPlugin(texto)
        return "manifiesto"

    monkeypatch.setattr(host, "_arrancar_una_vez", una_vez)
    return host, intentos


def test_un_fallo_suelto_no_se_ve(monkeypatch):
    host, intentos = _host(monkeypatch, 1)
    assert host.arrancar() == "manifiesto" and len(intentos) == 2


def test_si_sigue_fallando_dice_cuando_pasa(monkeypatch):
    host, intentos = _host(monkeypatch, 9)
    with pytest.raises(ErrorPlugin, match="sin escritorio"):
        host.arrancar()
    assert len(intentos) == 2


def test_otro_fallo_no_se_reintenta(monkeypatch):
    host, intentos = _host(monkeypatch, 9, "MemoryError")
    with pytest.raises(ErrorPlugin, match="^MemoryError$"):
        host.arrancar()
    assert len(intentos) == 1
