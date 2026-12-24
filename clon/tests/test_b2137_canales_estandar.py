"""B-2137: el proceso de un plugin redirige su entrada y salida; en Windows, los canales estándar tienen que seguirlas."""
import subprocess
import sys
from pathlib import Path

import pytest

_PRUEBA = """
import ctypes, sys
sys.path.insert(0, sys.argv[1])
from omnicad import sdk_anfitrion
_, salida = sdk_anfitrion._apartar_canales()
k = ctypes.WinDLL("kernel32")
k.GetStdHandle.restype = ctypes.c_void_p
k.GetFileType.argtypes = [ctypes.c_void_p]
salida.write(repr([k.GetFileType(k.GetStdHandle(n & 0xFFFFFFFF)) for n in (-10, -11, -12)]).encode())
"""


@pytest.mark.skipif(sys.platform != "win32", reason="canales estándar de Windows")
def test_los_canales_estandar_quedan_validos_en_un_proceso_de_ventana():
    ventana = Path(sys._base_executable).with_name("pythonw.exe")     # el caso que fallaba: subsistema de ventana
    r = subprocess.run([str(ventana), "-c", _PRUEBA, str(Path(__file__).parent.parent)], input=b"", capture_output=True,
                       timeout=60)
    assert r.stdout == b"[3, 3, 3]", (r.stdout, r.stderr)             # 3 = tubería; 0 = handle cerrado
