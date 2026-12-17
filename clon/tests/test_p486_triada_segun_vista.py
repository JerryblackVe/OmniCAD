"""P-486: la tríada de Mover/copiar se adapta a la vista, como Fusion: de frente a un eje deja solo los otros dos, el
plano entre ellos y el arco de ese eje; en la vista inclinada queda completa."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def _partes(ventana, vista):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": next(iter(ventana.doc.estado_final.cuerpos))}}])
    g = p.manipuladores
    ventana.visor.vista(vista)
    g.actualizar()
    t = next(m for m in g.manips if m.ident == "triada")
    giros = [("giro", i) for i, m in enumerate(m for m in g.manips if m.ident.startswith("angulo:r"))
             if not m._oculto(g)]
    return sorted([sub for sub, _ in t._partes(g)[0]] + giros)


@pytest.mark.parametrize("vista,falta", [("arriba", 2), ("frente", 1), ("derecha", 0)])
def test_de_frente_a_un_eje_quedan_dos_ejes_un_plano_y_un_arco(ventana, vista, falta):
    partes = _partes(ventana, vista)
    assert [s for s in partes if s[0] == "eje"] == [("eje", i) for i in range(3) if i != falta]
    assert [s for s in partes if s[0] == "plano"] == [("plano", falta)]
    assert [s for s in partes if s[0] == "giro"] == [("giro", falta)]


def test_en_isometrica_queda_completa(ventana):
    partes = _partes(ventana, "iso")
    assert [len([s for s in partes if s[0] == k]) for k in ("eje", "plano", "giro")] == [3, 3, 3]
