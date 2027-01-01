# -*- coding: utf-8 -*-
"""H-127 y H-128: Dividir cuerpo con varias herramientas en un paso y con curvas de boceto."""
import pytest
from omnicad import api
from omnicad.nucleo import geometria as geo


def ok(s, herramienta, **a):
    r = api.llamar(s, herramienta, a)
    assert r["ok"], r
    return r["result"]


def _volumenes(s):
    formas = [c.forma for c in s.doc.estado_final.cuerpos.values()]
    assert all(geo.es_valida(f) for f in formas)
    return sorted(round(geo.volumen(f), 3) for f in formas)


@pytest.fixture
def caja():
    s = api.Sesion()
    ok(s, "create_box", length=40, width=30, height=10, name="A")
    return s


def test_dos_planos_en_un_paso(caja):
    ok(caja, "create_construction_plane", plane="YZ", offset=5, name="P1")
    ok(caja, "create_construction_plane", plane="XZ", offset=0, name="P2")
    pasos = len(caja.doc.operaciones)
    ok(caja, "split_body", body="A", tool=["P1", "P2"])
    assert len(caja.doc.operaciones) == pasos + 1
    assert _volumenes(caja) == [2250, 2250, 3750, 3750]


def _boceto(s, puntos):
    ok(s, "create_sketch", plane="XY", name="B")
    for a, b in zip(puntos, puntos[1:], strict=False):
        ok(s, "draw_line", sketch="B", start_x=a[0], start_y=a[1], end_x=b[0], end_y=b[1])
    curvas = list(s.doc.estado_final.bocetos.values())[-1].boceto.curvas
    return [{"sketch": "B", "curve": c} for c in curvas]


def test_linea_corta_que_se_extiende(caja):
    curvas = _boceto(caja, [[5, -2], [5, 2]])
    ok(caja, "split_body", body="A", tool=curvas[0])
    assert _volumenes(caja) == [4500, 7500]


def test_sin_extender_la_linea_corta_no_divide(caja):
    curvas = _boceto(caja, [[5, -2], [5, 2]])
    r = api.llamar(caja, "split_body", {"body": "A", "tool": curvas[0], "extend": False})
    assert not r["ok"] and "no divide" in r["mensaje"]
    assert len(caja.doc.estado_final.cuerpos) == 1


def test_trazo_en_l_de_dos_lineas(caja):
    curvas = _boceto(caja, [[0, -15], [0, 0], [20, 0]])
    ok(caja, "split_body", body="A", tool=curvas)
    assert _volumenes(caja) == [3000, 9000]


def test_guardar_y_reabrir(caja, tmp_path):
    curvas = _boceto(caja, [[5, -20], [5, 20]])
    ok(caja, "create_construction_plane", plane="XZ", offset=0, name="P")
    ok(caja, "split_body", body="A", tool=[curvas[0], "P"])
    antes = _volumenes(caja)
    ruta = str(tmp_path / "d.omnicad")
    ok(caja, "save_document", path=ruta)
    otra = api.Sesion()
    ok(otra, "open_document", path=ruta)
    assert _volumenes(otra) == antes == [2250, 2250, 3750, 3750]


def test_la_tarjeta_toma_varias_y_reabre_el_paso(caja, tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.comando import hit_desde_ref
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    curvas = _boceto(caja, [[5, -20], [5, 20]])
    ok(caja, "create_construction_plane", plane="XZ", offset=0, name="P")
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(caja.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    try:
        estado = v.doc.estado_final
        plano = next(i for i, p in estado.planos.items() if p.nombre == "P")
        p = v.ejecutar_comando(CATALOGO["dividir_cuerpo"]())
        p.set_valor("cuerpo", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": next(iter(estado.cuerpos))}, estado)])
        boceto = next(iter(estado.bocetos))
        p.set_valor("herramienta", [hit_desde_ref({"tipo": "curva_boceto", "boceto": boceto, "curva": curvas[0]["curve"]},
                                                  estado),
                                    hit_desde_ref({"tipo": "plano", "id": plano}, estado)])
        p._t_previa.stop()
        p._calcular_previa(en_ventana=True)
        p.aceptar()
        paso = v.doc.operaciones[-1]
        assert len(paso.p["herramienta"]) == 2 and len(v.doc.estado_final.cuerpos) == 4
        v.editar_operacion(paso.id)
        assert len(v.panel.valores["herramienta"]) == 2
    finally:
        v.doc.modificado = False
        v.close()
        app.processEvents()
