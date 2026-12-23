"""VEL-22: editar una operación con cuerpos elegidos los resalta con la malla que el visor ya tiene, sin rehacerla."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui import visor3d


def _llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


@pytest.fixture
def ventana(tmp_path):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)))
    v.resize(1280, 720)
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _modificar(s):
    _llamar(s, "create_box", length=40, width=40, height=10, name="Placa")
    _llamar(s, "scale_body", bodies=["Placa"], factor=2)


def _superficie(s):
    _llamar(s, "create_surface_cylinder", radius=5, height=10)
    _llamar(s, "reverse_surface_normal", bodies=[next(iter(s.doc.estado_final.cuerpos))])


@pytest.mark.parametrize("armar", [_modificar, _superficie])
def test_editar_no_vuelve_a_mallar_los_cuerpos_elegidos(ventana, monkeypatch, armar):
    s = api.Sesion()
    armar(s)
    ventana.set_documento(s.doc)
    QApplication.processEvents()
    original, del_resalte = visor3d.teselar_cuerpo, []

    def contar(forma, deflexion, *a, **k):
        if deflexion == 0.1 and not a and not k:           # así malla `hit_desde_ref`; el visor pasa ángulo y `rehacer`
            del_resalte.append(forma)
        return original(forma, deflexion, *a, **k)

    monkeypatch.setattr(visor3d, "teselar_cuerpo", contar)
    ventana.editar_operacion(s.doc.operaciones[-1].id)
    panel = ventana.panel
    try:
        hit = next(v[0] for v in panel.valores.values()
                   if isinstance(v, list) and v and isinstance(v[0], dict) and v[0].get("tipo") == "cuerpo")
        assert hit["dibujo"][0][1] is ventana.mallas_visor()[hit["ref"]["cuerpo"]]
        assert del_resalte == []
    finally:
        panel.cancelar()


@pytest.mark.parametrize("armar", [_modificar, _superficie])
def test_cerrar_y_reabrir_la_tarjeta_no_vuelve_a_mallar_nada(ventana, monkeypatch, armar):
    s = api.Sesion()
    armar(s)
    ventana.set_documento(s.doc)
    QApplication.processEvents()
    ultima = s.doc.operaciones[-1].id
    ventana.editar_operacion(ultima)                       # la primera vez se malla el modelo de antes del paso
    ventana.panel.cancelar()
    original, mallados = visor3d.teselar_cuerpo, []

    def contar(forma, *a, **k):
        mallados.append(forma)
        return original(forma, *a, **k)

    monkeypatch.setattr(visor3d, "teselar_cuerpo", contar)
    ventana.editar_operacion(ultima)
    ventana.panel.cancelar()
    QApplication.processEvents()
    assert mallados == []


def test_editar_con_el_cuerpo_oculto_tampoco_lo_vuelve_a_mallar(ventana, monkeypatch):
    s = api.Sesion()
    _modificar(s)
    ventana.set_documento(s.doc)
    ventana.ocultos.add(next(iter(s.doc.estado_final.cuerpos)))
    ventana._refrescar_visibilidad()
    original, mallados = visor3d.teselar_cuerpo, []

    def contar(forma, deflexion, *a, **k):
        if deflexion == 0.1 and not a and not k:           # la del resalte; el modelo de antes del paso lo malla el visor
            mallados.append(forma)
        return original(forma, deflexion, *a, **k)

    monkeypatch.setattr(visor3d, "teselar_cuerpo", contar)
    ventana.editar_operacion(s.doc.operaciones[-1].id)
    try:
        assert mallados == []
    finally:
        ventana.panel.cancelar()
