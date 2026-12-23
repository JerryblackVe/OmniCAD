# -*- coding: utf-8 -*-
"""P-244: todo proceso de OmniCAD arranca con un hilo de OpenBLAS, y respeta el número que ponga el usuario."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

CLON = Path(__file__).resolve().parents[1]
# lo que hace un proceso cualquiera (ventana, CLI, MCP, hijo): importa omnicad y después numpy y scipy
CODIGO = """
import omnicad, numpy, scipy.linalg
from omnicad import hilos_blas
print([leer() for _poner, leer in hilos_blas._bibliotecas()])
"""


@pytest.mark.parametrize("del_usuario,esperado", [(None, 1), ("2", 2)], ids=["por_defecto", "del_usuario"])
def test_hilos_de_openblas_al_arrancar(del_usuario, esperado):
    if (os.cpu_count() or 1) < 2:
        pytest.skip("con un solo núcleo OpenBLAS siempre usa un hilo")
    entorno = {k: v for k, v in os.environ.items() if not k.endswith("_NUM_THREADS")}
    if del_usuario:
        entorno["OPENBLAS_NUM_THREADS"] = del_usuario
    hijo = subprocess.run([sys.executable, "-c", CODIGO], cwd=CLON, env=entorno, capture_output=True, text=True,
                          timeout=60)
    assert hijo.returncode == 0, hijo.stderr
    hilos = hijo.stdout.strip()
    if hilos == "[]":
        pytest.skip("numpy y scipy sin OpenBLAS propio")
    assert hilos == str([esperado] * (hilos.count(",") + 1))
