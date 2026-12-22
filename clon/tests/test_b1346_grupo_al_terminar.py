"""B-1346: el grupo de procesos de un plugin que terminó solo se mataba al RELANZARLO, horas después: su nieto (lanzado con
«programas») vivía todo ese tiempo. Ahora se mata al verlo terminar: `vivo()` o el fin de la lectura de su salida."""
import contextlib
import os
import signal
import subprocess
import sys
import time

import pytest

from omnicad.sdk_proceso import Anfitrion, _ColaMedida, _salio

pytestmark = [pytest.mark.skipif(not hasattr(os, "waitid") or sys.platform == "win32", reason="Linux"),
              pytest.mark.skipif(not os.path.isdir("/proc"), reason="se mira el nieto en /proc")]

NIETO = "import time; time.sleep(60)"


def _estado(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0]
    except OSError:
        return None


def _vivo(pid):
    return _estado(pid) not in (None, "Z")


@pytest.fixture
def jefes():
    """Los jefes que arma el test, recogidos y con sus tuberías cerradas al terminar (si no, avisa de archivos sin cerrar)."""
    lista = []
    yield lista
    for p in lista:
        with contextlib.suppress(Exception):
            os.killpg(p.pid, signal.SIGKILL)
        p.wait(5)
        p.stdout.close()


def _jefe(salida_del_nieto):
    """Un plugin que sale solo dejando un nieto dormido en su grupo; imprime el número del nieto."""
    codigo = (f"import subprocess,sys; n=subprocess.Popen([sys.executable,'-c','{NIETO}'],{salida_del_nieto}); "
              "print(n.pid, flush=True)")
    return subprocess.Popen([sys.executable, "-c", codigo], start_new_session=True, stdout=subprocess.PIPE)


def _esperar_muerte(pid):
    for _ in range(50):
        if not _vivo(pid):
            return True
        time.sleep(0.1)
    return False


def test_vivo_mata_al_nieto_cuando_el_plugin_ya_termino(tmp_path, jefes):
    a = Anfitrion("x", tmp_path, ())
    p = a.proceso = _jefe("")
    jefes.append(p)              # el nieto hereda la salida: el hijo termina pero su tubería no se cierra
    a.trabajo.grupo = p.pid
    nieto = int(p.stdout.readline())
    for _ in range(100):
        if _salio(p):
            break
        time.sleep(0.05)
    assert _vivo(nieto) and p.returncode is None            # N4: sin recoger, su número sigue reservado
    assert not a.vivo()
    assert _esperar_muerte(nieto), "el nieto siguió vivo hasta el relanzamiento"
    assert a.trabajo.grupo is None


def test_el_fin_de_la_lectura_mata_al_nieto_que_no_tenia_su_salida(tmp_path):
    a = Anfitrion("x", tmp_path, ())
    p = a.proceso = _jefe("stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL")
    a.trabajo.grupo = p.pid
    nieto = int(p.stdout.readline())
    assert _vivo(nieto)
    a._leer(p, _ColaMedida())                               # termina cuando la tubería se cierra: el hijo salió
    assert _esperar_muerte(nieto), "el nieto siguió vivo hasta el relanzamiento"
    assert a.trabajo.grupo is None
    p.wait(5)


def test_un_arranque_viejo_no_mata_el_grupo_del_nuevo(tmp_path, jefes):
    """El fin de la lectura de un proceso viejo (ya reemplazado) no toca al grupo del que lo reemplazó."""
    a = Anfitrion("x", tmp_path, ())
    viejo = _jefe("stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL")
    nuevo = a.proceso = _jefe("stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL")
    jefes += [viejo, nuevo]
    a.trabajo.grupo = nuevo.pid
    nieto_nuevo = int(nuevo.stdout.readline())
    viejo.stdout.readline()
    try:
        a._leer(viejo, _ColaMedida())
        assert _vivo(nieto_nuevo) and a.trabajo.grupo == nuevo.pid
    finally:
        a.trabajo.matar(nuevo)
