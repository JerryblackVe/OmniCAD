"""B-1387: las tarjetas de Superficie y Desmoldeo dejan a la vista como mucho 5 campos (UX-5)."""
import importlib.util
from pathlib import Path

from test_manipuladores import _doc_caja, _panel, app_qt  # noqa: F401  (fixture)

from omnicad.ui.comandos import CATALOGO

RUTA = Path(__file__).resolve().parents[2] / "scripts" / "auditoria_tarjetas.py"
TARJETAS = ["sup_bobina", "sup_barrido", "sup_extruir", "desmoldeo", "sup_solevacion", "angulo_desmoldeo", "sup_empalme",
            "sup_revolucion", "editar_cara"]


def test_b1387_cinco_campos_a_la_vista():
    spec = importlib.util.spec_from_file_location("auditoria_tarjetas", RUTA)
    auditoria = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(auditoria)
    resultado = auditoria.auditar(TARJETAS)
    assert {k: r["error"] for k, r in resultado.items() if r["error"]} == {}
    assert {k: t for k, r in resultado.items() for letra, t in r["violaciones"] if letra == "a"} == {}


def test_b1387_una_seccion_plegada_con_un_valor_cambiado_arranca_abierta(app_qt):  # noqa: F811
    for valores, abierta in (({}, False), ({"n_u": 3}, True)):
        panel, *_ = _panel(CATALOGO["editar_cara"](), _doc_caja(), valores)
        assert panel.plegables["Dividir caras"].abierta is abierta, valores
        assert not panel.plegables["Simetría"].abierta
        panel.cancelar()
