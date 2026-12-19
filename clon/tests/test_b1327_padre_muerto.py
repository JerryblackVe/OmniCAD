"""B-1327: el anfitrión de un plugin se va solo si OmniCAD muere (había 8 huérfanos en la PC). Esta prueba cubre POSIX;
la rama de Windows (esperar al proceso padre) hay que mirarla en la PC."""
import os
import subprocess
import sys
import time

import pytest

CODIGO_PADRE = """
import subprocess, sys
hijo = subprocess.Popen([sys.executable, "-c", {hijo!r}])
print(hijo.pid, flush=True)
import time; time.sleep(60)
"""
CODIGO_HIJO = """
import time
from omnicad import sdk_anfitrion
sdk_anfitrion._vigilar_padre()
print('listo', flush=True)
time.sleep(60)
"""


def _vivo(pid):
    import os
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    estado = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(estado) and not estado.startswith("Z")


def test_omnicad_le_pasa_su_pid_al_anfitrion_para_que_vigile_a_OmniCAD_y_no_al_lanzador_del_venv():
    """S3 (revisión de Fable): en Windows el padre directo del anfitrión es el python.exe lanzador del venv, no OmniCAD."""
    from omnicad import sdk_anfitrion, sdk_proceso
    argv, _ = sdk_proceso._argv("a.whl", "x")
    assert argv[-1] == str(os.getpid()) and sdk_anfitrion._pid_de_omnicad(argv[-3:]) == os.getpid()
    assert sdk_anfitrion._pid_de_omnicad(["a.whl", "x"]) is None and sdk_anfitrion._pid_de_omnicad(["a", "x", "no"]) is None


@pytest.mark.skipif(sys.platform == "win32", reason="usa ps y kill de POSIX; la rama de Windows se mira en la PC")
def test_el_hijo_se_va_cuando_el_padre_muere():
    padre = subprocess.Popen([sys.executable, "-c", CODIGO_PADRE.format(hijo=CODIGO_HIJO)], stdout=subprocess.PIPE, text=True)
    hijo = int(padre.stdout.readline())
    assert padre.stdout.readline().strip() == "listo"       # ya está vigilando (importar tarda)
    try:
        assert _vivo(hijo)
        padre.kill()
        padre.wait()
        for _ in range(60):
            if not _vivo(hijo):
                break
            time.sleep(0.1)
        assert not _vivo(hijo), "el hijo quedó huérfano"
    finally:
        padre.kill()
        padre.wait()
        padre.stdout.close()
        subprocess.run(["kill", "-9", str(hijo)], capture_output=True)
