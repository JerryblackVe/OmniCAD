"""B-1385: las tarjetas de Sólido › Crear dejan a la vista como mucho 5 campos (UX-5); lo plegado no se pierde al editar."""
import importlib.util
from pathlib import Path

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.comando import ContextoComando, PanelComando
from omnicad.ui.comandos import CATALOGO

RUTA = Path(__file__).resolve().parents[2] / "scripts" / "auditoria_tarjetas.py"
TARJETAS = ["grampa", "bobina", "apoyo", "nervio", "rosca", "red", "barrido", "engranaje", "revolucion", "solevacion",
            "fijacion", "engrosar", "labio", "saliente", "tuberia", "eje_escalonado"]


def _auditoria():
    spec = importlib.util.spec_from_file_location("auditoria_tarjetas", RUTA)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_b1385_cinco_campos_a_la_vista():
    resultado = _auditoria().auditar(TARJETAS)
    assert {k: r["error"] for k, r in resultado.items() if r["error"]} == {}
    pasadas = {k: t for k, r in resultado.items() for letra, t in r["violaciones"] if letra == "a"}
    assert list(pasadas) == ["eje_escalonado"] and pasadas["eje_escalonado"].startswith("9 campos")   # diámetro y largo de 3 tramos


def test_b1385_una_seleccion_plegada_con_algo_elegido_abre_la_seccion():
    """Editar un paso que usa una opción plegada la tiene que mostrar, también si la opción es una selección."""
    comando = CATALOGO["nervio"]()
    ctx = ContextoComando(crear_documento_ejemplo(), None)
    panel = PanelComando.__new__(PanelComando)                 # solo el resumen: sin ventana
    panel.campos = comando.campos(ctx)
    panel.valores = {c.clave: c.defecto for c in panel.campos}
    assert panel._resumen_avanzados() == ""
    panel.valores["direccion_desmoldeo"] = [{"ref": {"tipo": "cuerpo", "cuerpo": "c1"}}]
    assert panel._resumen_avanzados() == "Dirección de extracción"


def test_b1385_sin_clase_de_rosca_plegada_abre_la_seccion():
    """«Sin clase» vale "" y es una elección: editar el paso tiene que mostrarla."""
    comando = CATALOGO["rosca"]()
    panel = PanelComando.__new__(PanelComando)
    panel.campos = comando.campos(ContextoComando(crear_documento_ejemplo(), None))
    panel.valores = {c.clave: c.defecto for c in panel.campos}
    panel.valores["clase_iso_metrica"] = ""
    assert "Clase" in panel._resumen_avanzados()
