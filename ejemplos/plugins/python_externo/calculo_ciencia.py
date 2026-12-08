"""Motor de ejemplo P-278. NumPy es parte del .omplugin, no de OmniCAD."""
import json
import os
import sys
from pathlib import Path


def main():
    # La autoprueba tiene el presupuesto fijo de P-276; no abrir un pool grande.
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["OMP_NUM_THREADS"] = "1"
    import numpy as np

    modo, destino = sys.argv[1:3]
    a = np.array([1, 2, 3], dtype=np.int64)
    suma = int(a @ a)
    if modo == "autoprueba":
        bien = suma == 14
        resultado = {"ok": bien, "checks": [{"name": "numpy", "ok": bien, "message": f"Suma de cuadrados: {suma}"}]}
    elif modo == "calcular":
        resultado = {"suma": suma, "numpy": np.__version__}
    else:
        raise ValueError("Modo desconocido")
    Path(destino).write_text(json.dumps(resultado), encoding="utf-8")


if __name__ == "__main__":
    main()
