"""B-1386 y B-1390: Patrones, Alinear, Malla y Ensamblar dejan a la vista como mucho 5 campos (UX-5)."""
import importlib.util
from pathlib import Path

from test_manipuladores import app_qt  # noqa: F401  (fixture)

RUTA = Path(__file__).resolve().parents[2] / "scripts" / "auditoria_tarjetas.py"
TARJETAS = ["multitransformar", "patron_rectangular_3d", "patron_ruta", "patron_geometrico", "patron_circular_3d", "alinear",
            "patron_puntos", "cortar_plano", "limpiar_malla", "posicion_inicial", "restriccion_componentes", "union",
            "vinculo_movimiento"]


def test_b1386_cinco_campos_a_la_vista():
    spec = importlib.util.spec_from_file_location("auditoria_tarjetas", RUTA)
    auditoria = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(auditoria)
    resultado = auditoria.auditar(TARJETAS)
    assert {k: r["error"] for k, r in resultado.items() if r["error"]} == {}
    assert {k: t for k, r in resultado.items() for letra, t in r["violaciones"] if letra == "a"} == {}
