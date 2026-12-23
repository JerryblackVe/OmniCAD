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


def test_un_archivo_con_la_vista_rota_se_abre_igual():
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal()
    for visor in ({"camara": {"R": [1, 2]}}, {"camara": {"x": 1}}, {"estilo": "abc"}, {"vistas_cara": 3}, "abc"):
        doc = Documento()
        doc.espacios["visor"] = visor
        v.abrir_en_pestana(doc, reemplazar_vacio=False)
        assert v.doc is doc and v.visor.R.shape == (3, 3)
    for i in range(6):                                       # volver por las pestañas tampoco rompe
        assert v.cambiar_pestana(i)
    v.close()
    app.processEvents()
