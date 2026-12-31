"""La clave de API en el llavero (omnicad/llavero.py). Claves FALSAS y ningún llavero de verdad: en Linux, un Secret
Service de mentira en un bus D-Bus privado; sin llavero, la memoria del proceso."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from omnicad import llavero

CLAVE = "sk-FALSA-0123456789abcdef"


@pytest.fixture
def sin_llavero(monkeypatch):
    monkeypatch.setenv("OMNICAD_LLAVERO", "0")
    llavero._sesion.clear()
    llavero._leidas.clear()
    yield
    llavero._sesion.clear()
    llavero._leidas.clear()


def test_limpia_la_clave_y_rechaza_lo_que_no_puede_serlo():
    assert llavero.limpia(f"  {CLAVE}\n") == CLAVE
    for mala in ("", "corta", "con espacio adentro", "con\nsalto-de-linea", "con-ñ-12345", "x" * 600, None):
        assert llavero.limpia(mala) is None, mala
    with pytest.raises(ValueError) as e:
        llavero.guardar("openai", "mala clave secreta")
    assert "secreta" not in str(e.value)


def test_sin_llavero_queda_solo_en_memoria_y_lo_avisa(sin_llavero):
    assert llavero.guardar("openai", CLAVE) is False
    assert llavero.leer("openai") == CLAVE and llavero.origen("openai") == "sesion"
    assert llavero.borrar("openai") and llavero.leer("openai") is None and llavero.origen("openai") is None


def test_un_llavero_que_falla_no_rompe_ni_repite_la_clave(monkeypatch, sin_llavero):
    class Roto:
        @staticmethod
        def guardar(cuenta, clave):
            raise OSError("se rompió")

        leer = borrar = staticmethod(lambda *a: (_ for _ in ()).throw(OSError("se rompió")))

    monkeypatch.setattr(llavero, "_sistema", lambda: Roto)
    assert llavero.leer("anthropic") is None
    assert llavero.guardar("anthropic", CLAVE) is False and llavero.leer("anthropic") == CLAVE
    assert llavero.borrar("anthropic") is False


_GUION = """
import os, subprocess, sys
falso = subprocess.Popen(["/usr/bin/python3", sys.argv[1]], stdout=subprocess.PIPE)
try:
    assert falso.stdout.readline().strip() == b"listo"
    from omnicad import llavero
    clave = sys.argv[2]
    assert llavero.leer("openai") is None
    assert llavero.guardar("openai", clave) is True and llavero.origen("openai") == "llavero"
    llavero.olvidar()
    assert llavero.leer("openai") == clave and llavero.leer("anthropic") is None
    assert llavero.guardar("openai", clave + "-nueva") is True       # reemplaza, no duplica
    llavero.olvidar()
    assert llavero.leer("openai") == clave + "-nueva"
    assert llavero.borrar("openai") is True
    llavero.olvidar()
    assert llavero.leer("openai") is None
    print("LLAVERO-OK")
finally:
    falso.kill()
"""


@pytest.mark.skipif(sys.platform != "linux" or not shutil.which("dbus-run-session")
                    or subprocess.run(["/usr/bin/python3", "-c", "import dbus, gi"], capture_output=True).returncode != 0,
                    reason="hace falta dbus-run-session y python3-dbus del sistema para el Secret Service de mentira")
def test_secret_service_guarda_lee_reemplaza_y_borra(tmp_path):
    guion = tmp_path / "guion.py"
    guion.write_text(_GUION, encoding="utf-8")
    falso = Path(__file__).with_name("llavero_falso.py")
    entorno = {k: v for k, v in os.environ.items() if k not in ("OMNICAD_LLAVERO", "DBUS_SESSION_BUS_ADDRESS")}
    entorno["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run(["dbus-run-session", "--", sys.executable, str(guion), str(falso), CLAVE], env=entorno,
                       capture_output=True, text=True, timeout=60)
    assert "LLAVERO-OK" in r.stdout, r.stdout + r.stderr
