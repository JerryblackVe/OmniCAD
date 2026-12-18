"""B-1316: la documentación contradecía al código (versión de la API, plugins sin aislar, aprobación que nunca se renueva)."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
VIEJOS = {"docs/plugins/SDK_3.0_plan.md": "sin romper `VERSION_API = 1`",
          "clon/omnicad/sdk.py": "No aísla código Python",
          "clon/omnicad/sdk_permisos.py": "un plugin Python no está aislado",
          "clon/omnicad/sdk_aprobaciones.py": "nunca se renueva sola"}


def test_los_textos_viejos_ya_no_estan():
    for archivo, frase in VIEJOS.items():
        assert frase not in (RAIZ / archivo).read_text(encoding="utf-8"), f"{archivo}: «{frase}»"

