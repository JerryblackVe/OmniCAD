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
