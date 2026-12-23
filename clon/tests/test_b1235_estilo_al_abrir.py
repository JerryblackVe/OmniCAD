"""B-1235: al abrir un documento se ve el estilo visual que guarda (y al volver a otro, el de las preferencias)."""
from PySide6.QtWidgets import QApplication

from omnicad.timeline.documento import Documento
from omnicad.ui.ventana import VentanaPrincipal


def test_abrir_aplica_el_estilo_guardado_y_cambiar_de_pestana_lo_suelta():
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal()
    antes = v.visor.config.estilo_visual, v.visor.config.entorno, dict(v.visor.config.efectos)
    doc = Documento()
    doc.espacios["visor"] = {"estilo": {"estilo": "wireframe", "entorno": "luz_calida", "efectos": {"suelo": True}}}
    v.abrir_en_pestana(doc, reemplazar_vacio=False)
    c = v.visor.config
    assert (c.estilo_visual, c.entorno, c.efectos["suelo"]) == ("alambrico", "luz_calida", True)
    v.cambiar_pestana(0)                                     # el otro documento no guarda nada: lo de las preferencias
    assert (c.estilo_visual, c.entorno, dict(c.efectos)) == antes
    v.cambiar_pestana(1)
    assert c.entorno == "luz_calida"
    v.doc.modificado = False
    v.close()
    app.processEvents()
