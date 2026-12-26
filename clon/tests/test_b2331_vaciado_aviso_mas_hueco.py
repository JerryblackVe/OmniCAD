"""B-2331: un Vaciado guardado (version_vaciado 1 o 2) que hoy sale por un camino que antes no estaba cambia de forma:
quedaba macizo y ahora queda hueco, sin decir nada. Ahora lo dice; el paso nuevo no."""
import math

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from omnicad.nucleo import vaciado_resorte


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r


def _paso(s, version):
    s.doc.operaciones[-1].p["version_vaciado"] = version
    _ok(s, "recompute_all")
    return s.doc.resultados[-1].mensaje


@pytest.mark.parametrize("version", [1, 2])
def test_b2331_lo_guardado_que_sale_por_el_respaldo_avisa_y_el_paso_nuevo_no(tmp_path, version):
    s = api.Sesion()
    puntos = [[r * math.cos(a), r * math.sin(a)]
              for a in (2 * math.pi * i / 18 for i in range(18)) for r in (14 + 4 * math.cos(3 * a),)]
    _ok(s, "create_sketch", plane="XY", name="S")
    _ok(s, "draw_spline", points=puntos + puntos[:1], closed=False, sketch="S")
    _ok(s, "extrude", sketch="S", distance=20)
    entera = geo.volumen_exacto(s.cuerpo("Cuerpo1").forma)
    _ok(s, "shell", body="Cuerpo1", faces=[], thickness=1)
    nuevo = geo.volumen_exacto(s.cuerpo("Cuerpo1").forma)
    assert s.doc.resultados[-1].mensaje == "" and nuevo < entera / 2
    assert _paso(s, version) == sm._VACIADO_CAMBIO
    assert geo.volumen_exacto(s.cuerpo("Cuerpo1").forma) == pytest.approx(nuevo, rel=1e-6)   # solo se agrega el aviso
    archivo = str(tmp_path / "viejo.omnicad")
    _ok(s, "save_document", path=archivo)
    avisos = _ok(api.Sesion(), "open_document", path=archivo)["avisos"]
    assert any(sm._VACIADO_CAMBIO in a for a in avisos), avisos       # la API lo dice igual que la ventana


@pytest.mark.parametrize("version,aviso", [(1, True), (2, True), (4, False)])
def test_b2331_el_reintento_redondeado_tambien_avisa(monkeypatch, version, aviso):
    s = api.Sesion()
    _ok(s, "create_box", length=20, width=20, height=20)
    _ok(s, "shell", body="Cuerpo1", faces=[], thickness=2)
    assert _paso(s, version) == ""                               # por el camino de siempre no avisa nada
    original, veces = sm._ahuecado, []
    monkeypatch.setattr(sm, "_ahuecado", lambda *a: veces.append(a) is None and len(veces) > 1 and original(*a))
    assert _paso(s, version) == (sm._VACIADO_CAMBIO if aviso else "")


@pytest.mark.parametrize("camino", ["otra pared", "resorte"])
@pytest.mark.parametrize("nuevo", [True, False])
def test_b2331_los_otros_caminos_nuevos_avisan_solo_en_lo_guardado(monkeypatch, camino, nuevo):
    caja = geo.caja(20, 20, 20)
    tapa = [geo.caras(caja)[0]]
    hueca = sm.vaciado(caja, tapa, espesor_interior=2.0)

    def falla(*_a):
        raise geo.ErrorGeometria("no salió")
    if camino == "resorte":
        monkeypatch.setattr(sm, "_es_filete", lambda cara: True)
        monkeypatch.setattr(vaciado_resorte, "vaciar", lambda *a: hueca)
    else:       # el núcleo y el desfase entero no salen: queda el armado por partes
        monkeypatch.setattr(sm, "_cascara_sana", falla)
        monkeypatch.setattr(sm, "_cascara_por_desfase", lambda *a: None)
        monkeypatch.setattr(sm, "_cascara_por_partes", lambda *a: hueca)
    avisos = []
    sm.vaciado(caja, tapa, espesor_interior=2.0, esquina_viva=nuevo, avisos=avisos)
    assert avisos == ([] if nuevo else [sm._VACIADO_CAMBIO])
