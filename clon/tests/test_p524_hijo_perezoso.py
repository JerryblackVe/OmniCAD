"""P-524: el proceso hijo de un plugin no importa OCP hasta que el plugin pide geometría o pasos."""
import subprocess
import sys

CODIGO = """
import sys
from omnicad import sdk, sdk_anfitrion as a
a._conectar(sdk)
print("antes", "omnicad.timeline.operaciones" in sys.modules, "omnicad.nucleo.geometria" in sys.modules)
from omnicad.timeline import operaciones
print("despues", operaciones.aplicar_resultado is a._aplicar_resultado, sdk.aplicar_resultado is a._aplicar_resultado)
"""


def test_el_hijo_importa_pasos_solo_cuando_se_piden_y_los_parcha():
    r = subprocess.run([sys.executable, "-c", CODIGO], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert "antes False False" in r.stdout
    assert "despues True True" in r.stdout
