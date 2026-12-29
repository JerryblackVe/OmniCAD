"""B-2439: «Dejar holgura» sobre una rosca modelada. El desfase 3D del kernel sobre el sólido helicoidal tardaba
26–60 s y fallaba; ahora la rosca se rehace por fórmula (`nucleo/holgura_rosca.py`)."""
import pytest
from OCP.BRepExtrema import BRepExtrema_DistShapeShape

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import holgura_rosca as hr
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import solidos_modificar as sm
from omnicad.timeline.operaciones import OpCombinar

H = 0.2


def _eje(**opciones):
    return sc.rosca(geo.cilindro(10, 10), clase="auto", **opciones)


def _tapa():
    """Tuerca ciega M45×4.5 (la forma de la pieza del reporte: faldón con rosca interior y tapa)."""
    blanco = geo.booleano(geo.cilindro(27, 14), geo.cilindro(20.1, 10), "cortar")
    cara = min((c for c in geo.caras(blanco) if "Cyl" in str(sc.BRepAdaptor_Surface(c).GetType())),
               key=sc._radio_cilindro)
    return sc.rosca(blanco, cara, clase="auto")


def _con_placa():
    """Un eje ya modificado después de roscarlo (placa unida en la punta)."""
    return geo.booleano(_eje(), geo.trasladar(geo.caja(30, 30, 5), (-15, -15, 10)), "unir")


def _comprobar(pieza, agrandada, h=H):
    """La pieza de la que se saca el molde queda a `h` de la herramienta original, medido sobre el sólido."""
    assert geo.es_valida(agrandada) and len(geo.solidos(agrandada)) == 1
    (_, _, z0), (x1, y1, z1) = geo.caja_envolvente(pieza)
    molde = geo.booleano(geo.cilindro(max(x1, y1) + 4, z1 - z0 - 1, base=(0, 0, z0 + 0.5)), agrandada, "cortar")
    assert BRepExtrema_DistShapeShape(molde, pieza).Value() == pytest.approx(h, abs=0.02)
    assert geo.volumen_exacto(agrandada) > geo.volumen_exacto(pieza)


@pytest.mark.parametrize("armar", [_eje, _tapa, _con_placa, lambda: _eje(mano="izquierda")],
                         ids=["eje", "tapa", "modificado", "izquierda"])
def test_holgura_sobre_rosca_sale_con_la_separacion_pedida(armar, monkeypatch):
    pieza = armar()
    # solo el atajo: si el kernel desfasara la pieza roscada entera, el test falla (así fallaba sin el arreglo)
    real, entera = sm._agrandar_liso, geo.solidos(pieza)[0]
    monkeypatch.setattr(sm, "_agrandar_liso",
                        lambda s, h: pytest.fail("no usó la rosca por fórmula") if s.IsSame(entera) else real(s, h))
    _comprobar(pieza, sm.agrandar_con_holgura(pieza, H))


def test_lo_que_no_se_puede_se_rechaza_sin_probar_el_kernel_y_dice_que_hacer(monkeypatch):
    monkeypatch.setattr(sm, "_desfase_cuerpo", lambda *a: pytest.fail("probó el desfase del kernel sobre la rosca"))
    monkeypatch.setattr(sm, "_prisma_agrandado", lambda *a: None)
    ranurado = geo.booleano(_eje(), geo.trasladar(geo.caja(30, 3, 30), (-15, -1.5, 3)), "cortar")
    with pytest.raises(hr.HolguraEnRosca) as error:
        sm.agrandar_con_holgura(ranurado, H)
    assert "tildá Holgura" in str(error.value) and len(str(error.value)) <= 45


def test_receta_guardada_conserva_el_desfase_de_siempre(monkeypatch):
    viejo = OpCombinar.migrar_receta({"tipo": "combinar", "params": {"holgura": "0.2 mm"}})
    assert viejo["params"]["version_holgura"] == 1
    assert OpCombinar("op1").p["version_holgura"] == 2
    caja = geo.caja(10, 10, 10)
    monkeypatch.setattr(hr, "agrandar_roscado", lambda *a: pytest.fail("la vía nueva no va primero"))
    assert geo.volumen(sm.agrandar_con_holgura(caja, H, rosca_primero=False)) > 1000


def test_receta_guardada_que_fallaba_usa_la_rosca_por_formula(monkeypatch):
    pieza = _eje()

    def falla(*a):
        raise geo.ErrorGeometria("el kernel no pudo")

    real = sm._agrandar_liso
    monkeypatch.setattr(sm, "_agrandar_liso", lambda s, h: falla() if s is pieza else real(s, h))
    monkeypatch.setattr(geo, "solidos", lambda f, _s=geo.solidos: [pieza] if f is pieza else _s(f))
    _comprobar(pieza, sm.agrandar_con_holgura(pieza, H, rosca_primero=False))


def test_combinar_cortar_con_holgura_sobre_rosca():
    """De punta a punta, como lo usa la tarjeta: Combinar › Cortar, Conservar, 0,2 mm."""
    s = api.Sesion()
    for nombre, args in (("create_cylinder", {"radius": 10, "height": 10, "name": "perno"}),
                         ("create_thread", {"faces": "%CYLINDER", "body": "perno", "modeled": True}),
                         ("create_cylinder", {"radius": 13, "height": 8, "name": "molde"}),
                         ("boolean_operation", {"target": "molde", "tools": ["perno"], "operation": "cut", "keep_tools": True,
                                      "print_clearance": 0.2})):
        respuesta = api.llamar(s, nombre, args)
        assert respuesta["ok"], respuesta
    molde, perno = s.cuerpo("molde").forma, s.cuerpo("perno").forma
    assert geo.es_valida(molde)
    assert BRepExtrema_DistShapeShape(molde, perno).Value() == pytest.approx(H, abs=0.02)


def test_combinar_dice_que_hacer_con_la_rosca(monkeypatch):
    def no_se_puede(*a):
        raise hr.HolguraEnRosca()

    monkeypatch.setattr(sm, "agrandar_con_holgura", no_se_puede)
    s = api.Sesion()
    api.llamar(s, "create_cylinder", {"radius": 3, "height": 8, "name": "perno"})
    api.llamar(s, "create_cylinder", {"radius": 6, "height": 8, "name": "molde"})
    respuesta = api.llamar(s, "boolean_operation", {"target": "molde", "tools": ["perno"], "operation": "cut",
                                          "print_clearance": 0.2})
    assert not respuesta["ok"] and "tildá Holgura" in str(respuesta)
