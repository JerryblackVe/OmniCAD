"""B-1311: en Linux y macOS, `_Trabajo.matar` solo hacía `proceso.kill()`: un plugin con «programas» aprobado que lanzó un
proceso y se colgó dejaba al nieto vivo y huérfano. Ahora se mata el grupo de procesos entero."""
import os
import sys
import time

import pytest

from omnicad import sdk_proceso

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="el grupo de procesos es de Linux y macOS")

HIJO = "import subprocess,sys; n=subprocess.Popen(['sleep','60']); print(n.pid, flush=True); sys.stdin.read()"


def _vivo(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


@pytest.mark.skipif(not os.path.isdir("/proc"), reason="se mira el nieto en /proc")
def test_matar_mata_tambien_al_nieto():
    trabajo = sdk_proceso._Trabajo()
    proceso = trabajo.lanzar([sys.executable, "-c", HIJO], None, dict(os.environ))
    nieto = int(proceso.stdout.readline())
    assert _vivo(nieto)
    try:
        trabajo.matar(proceso)
        proceso.wait(5)
        for _ in range(50):
            if not _vivo(nieto):
                break
            time.sleep(0.1)
        assert not _vivo(nieto), "el nieto quedó vivo y huérfano"
        trabajo.matar(proceso)           # una segunda vez no toca nada (el grupo ya no existe)
    finally:
        for tuberia in (proceso.stdin, proceso.stdout, proceso.stderr):
            tuberia.close()


@pytest.mark.skipif(not os.path.isdir("/proc"), reason="se mira el nieto en /proc")
def test_relanzar_mata_al_nieto_del_arranque_anterior():
    """B-1324: si el plugin termina solo y se relanza, `lanzar` pisaba `grupo` y el nieto viejo quedaba vivo."""
    trabajo = sdk_proceso._Trabajo()
    primero = trabajo.lanzar([sys.executable, "-c", HIJO], None, dict(os.environ))
    nieto = int(primero.stdout.readline())
    primero.stdin.close()                    # el hijo sale solo; el nieto sigue en su grupo
    primero.wait(5)
    assert _vivo(nieto)
    segundo = trabajo.lanzar([sys.executable, "-c", HIJO], None, dict(os.environ))
    try:
        for _ in range(50):
            if not _vivo(nieto):
                break
            time.sleep(0.1)
        assert not _vivo(nieto), "el nieto del primer arranque quedó vivo"
        otro = int(segundo.stdout.readline())
    finally:
        trabajo.matar(segundo)
        segundo.wait(5)
        for p in (primero, segundo):
            for tuberia in (p.stdin, p.stdout, p.stderr):
                tuberia.close()
    for _ in range(50):
        if not _vivo(otro):
            break
        time.sleep(0.1)
    assert not _vivo(otro)
