"""B-2364 / B-2365 / B-2366: la Calcomanía se ve mientras se arma, no va al proceso aparte y no avisa en falso."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.api.registro import llamar  # noqa: E402
from omnicad.api.sesion import Sesion  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.nucleo import referencias as refs  # noqa: E402
from omnicad.timeline.ops_insertar import OpLienzo  # noqa: E402
from omnicad.timeline.ops_modificar import OpVaciado  # noqa: E402


def _sesion():
    """Una tela girada (B-2366) y otros cuerpos."""
    s = Sesion()
    for args in ({"length": 80, "width": 40, "height": 1}, {"length": 8, "width": 8, "height": 8, "x": 120}):
        assert llamar(s, "create_box", args)["ok"]
    assert llamar(s, "move_body", {"body": list(s.doc.estado_final.cuerpos)[0], "rotate": [0, 0, 15]})["ok"]
    return s


def _cara_de_arriba(s):
    cid, c = next(iter(s.doc.estado_final.cuerpos.items()))
    cara = next(f for f in refs.subformas(c.forma, "cara")
                if (p := geo.plano_de_cara(f)) is not None and p.normal[2] > 0.9)
    return refs.referencia(cid, cara, c.forma)


def test_b2366_la_previa_de_una_cara_de_un_cuerpo_girado_no_avisa():
    s = _sesion()
    op = OpLienzo(s.doc.nuevo_id(), "Calco", False, plano=_cara_de_arriba(s), imagen="eA==", calcomania=True, ancho="50 mm")
    original = op.p
    _estado, avisos = s.doc.previsualizar(op, len(s.doc.operaciones), en_vivo=True)
    assert avisos == []
    assert op.p is original and "historia" not in op.p["plano"]    # la previa no toca el paso


def test_b2366_tampoco_avisa_la_previa_de_otro_paso_vaciado():
    s = _sesion()
    op = OpVaciado(s.doc.nuevo_id(), "Vaciado", False, caras=[_cara_de_arriba(s)], espesor_interior="0.3 mm")
    _estado, avisos = s.doc.previsualizar(op, len(s.doc.operaciones), en_vivo=True)
    assert not [a for a in avisos if "puede haber tomado" in a]


def test_b2365_la_calcomania_no_se_calcula_aparte(monkeypatch):
    from omnicad.nucleo import aislado
    s = _sesion()
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # un documento «grande»
    monkeypatch.setattr(s.doc, "_solicitar_calculo", lambda *a: pytest.fail("fue al proceso aparte"))
    op = OpLienzo(s.doc.nuevo_id(), "Calco", False, plano=_cara_de_arriba(s), imagen="eA==", calcomania=True, ancho="50 mm")
    s.doc.agregar(op)
    s.doc.reemplazar(op.id, OpLienzo(op.id, "Calco", False, **dict(op.p, escala="2")))
    assert s.doc.estado_final.lienzos[op.id]["ancho"] == pytest.approx(100)


def test_b2364_la_imagen_se_ve_apenas_se_elige_y_queda_al_aceptar(tmp_path, monkeypatch):
    from omnicad.ui import comando
    from omnicad.ui.comando import hit_desde_ref
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)     # como en la app
    app = QApplication.instance() or QApplication([])
    png = tmp_path / "i.png"
    img = QImage(40, 20, QImage.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(png))
    s = _sesion()
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        p = v.ejecutar_comando(CATALOGO["calcomania"](), valores={
            "archivo": str(png), "plano": [hit_desde_ref(_cara_de_arriba(s), s.doc.estado_final)]})
        p._calcular_previa_ahora()
        assert not p._previa_aparte and p._hijo_previa is None
        assert [d for _i, d in v.visor.config.lienzos if d.get("malla") is not None]
        p.aceptar()
        app.processEvents()
        assert v.panel is None and v.visor.config.lienzos
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
