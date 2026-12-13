"""Motor de ejemplo: salida de datos y autoprueba P-276."""
import json
import sys
from pathlib import Path

from propio import cuadrado


def main():
    modo, destino = sys.argv[1:3]
    if modo == "autoprueba":
        bien = cuadrado(7) == 49 and sys.flags.isolated and sys.flags.no_site
        resultado = {"ok": bool(bien), "checks": [{"name": "cuadrado", "ok": bool(bien), "message": "7 × 7 = 49"}]}
    elif modo == "calcular":
        resultado = {"cuadrado": cuadrado(int(sys.argv[3])), "python": ".".join(map(str, sys.version_info[:3]))}
    else:
        raise ValueError("Modo desconocido")
    Path(destino).write_text(json.dumps(resultado), encoding="utf-8")


if __name__ == "__main__":
    main()
