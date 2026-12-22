"""B-1326 (N4): `vivo()` recogía al hijo con `poll()`; con el grupo ya sin jefe, el número podía reusarse como jefe de otro grupo y el
`killpg` del relanzamiento le pegaba a ese. Medido el 19/12: pid_max de este Linux 4 194 304 (no da la vuelta en la práctica); en macOS
99 999 sí. Ahora el hijo que terminó queda sin recoger (zombi) hasta que el grupo se mata: su número no se reusa."""
import os
import subprocess
import sys
import time

import pytest

from omnicad.sdk_proceso import Anfitrion, _salio

pytestmark = pytest.mark.skipif(not hasattr(os, "waitid") or sys.platform == "win32", reason="Linux")


def _estado(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0]
    except OSError:
        return None


def _jefe_que_se_va_y_deja_un_nieto():
    """Un jefe de grupo que sale solo dejando un nieto dormido en su grupo (lo que hace un plugin con «programas»)."""
    return subprocess.Popen([sys.executable, "-c", "import subprocess,sys; subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])"],
                            start_new_session=True)


def test_el_hijo_que_termino_no_se_recoge_hasta_matar_su_grupo(tmp_path):
    a = Anfitrion("x", tmp_path, ())
    p = a.proceso = _jefe_que_se_va_y_deja_un_nieto()
    a.trabajo.grupo = p.pid
    for _ in range(100):
        if _salio(p):
            break
        time.sleep(0.05)
    assert _salio(p) and p.returncode is None and _estado(p.pid) == "Z"      # terminó y su número sigue reservado
    nieto = int(subprocess.run(["pgrep", "-g", str(p.pid), "-n"], capture_output=True, text=True).stdout.split()[0])
    assert nieto != p.pid and _estado(nieto) in ("S", "R")
    assert not a.vivo() and p.returncode is None and _estado(p.pid) == "Z"      # B-1346: `vivo()` mata el grupo, pero sigue sin recogerlo
    a.trabajo.matar(p)                                   # mata el grupo entero ANTES de recoger al jefe
    p.wait(2)
    time.sleep(0.2)
    assert _estado(nieto) in (None, "Z")


def test_salio_con_un_hijo_vivo_y_con_uno_ya_recogido():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
    try:
        assert not _salio(p)
    finally:
        p.kill()
        p.wait()
    assert _salio(p)
