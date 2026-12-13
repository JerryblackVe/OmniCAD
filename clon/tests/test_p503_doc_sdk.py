"""P-503 · la doc del SDK no esconde asas que el SDK exporta ni calla la regla de `sdk.llamar` en `ejecutar`."""
from pathlib import Path

from omnicad import sdk

README = (Path(__file__).resolve().parents[2] / "docs" / "plugins" / "README.md").read_text(encoding="utf-8")
ASAS = ("Flecha", "AsaRadial", "Angulo", "AnilloAngulo", "CajaValor", "Triada", "AsaPropia", "AsaBoceto")


def _fila_asas():
    return next(f for f in README.splitlines() if f.startswith("| Asas |"))


def test_la_tabla_de_importacion_lista_todas_las_asas():
    fila = _fila_asas()
    for nombre in ASAS:
        assert hasattr(sdk, nombre), nombre          # existe de verdad en el SDK
        assert f"`{nombre}`" in fila, nombre         # y la tabla lo dice


def test_toda_clase_de_asa_del_sdk_esta_en_la_tabla():
    fila = _fila_asas()
    exportadas = {n for n in dir(sdk) if isinstance(getattr(sdk, n), type) and (n.startswith("Asa") or n == "Triada")}
    assert exportadas - {"Asa"} <= {n for n in ASAS if f"`{n}`" in fila}


def test_readme_avisa_que_sdk_llamar_no_va_en_ejecutar():
    assert "No uses `sdk.llamar` dentro de `ejecutar`" in README
