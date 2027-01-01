"""B-2169: cuando el agujero partía el hueco en dos, Vaciado ahuecaba un solo lado y decía ok (cambiaba entre procesos).
El hueco sale de vaciar el cuerpo con el agujero tapado y sacarle el agujero agrandado. Volúmenes de Fusion (24/12).
Lo guardado no cambia solo: avisa."""
import math

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt


def _caja(x, y, z, a, b, c):
    return BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), a, b, c).Shape()


def _cilindro(x, y, z, radio, alto, eje=(0, 0, 1)):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z), gp_Dir(*eje)), radio, alto).Shape()


def _atravesada(radio):
    """Caja 40 × 30 × 20 con un agujero que la cruza en Y (centro x = 20, z = 10)."""
    return geo.booleano(_caja(0, 0, 0, 40, 30, 20), _cilindro(20, -50, 10, radio, 130, (0, 1, 0)), "cortar")


def _barra():
    return geo.unir_todos([_caja(0, 0, 0, 20, 20, 20), _caja(19, 8.5, 8.5, 20, 3, 3), _caja(38, 0, 0, 20, 20, 20)])


def _disco():
    forma = _cilindro(0, 0, 0, 18, 6)
    for i in range(4):
        a = i * math.pi / 2
        forma = geo.booleano(forma, _cilindro(14 * math.cos(a), 14 * math.sin(a), -5, 2, 20), "cortar")
    return forma


def _tapa(forma, arriba):
    return [(max if arriba else min)(geo.caras(forma), key=lambda c: sum(p[2] for p in geo.caja_envolvente(c)))]


def _medir(forma, caras, espesor, volumen, **args):
    avisos = []
    resultado = sm.vaciado(forma, caras, espesor_interior=espesor, avisos=avisos, **args)
    assert geo.es_valida(resultado) and len(geo.solidos(resultado)) == 1
    assert geo.volumen_exacto(resultado) == pytest.approx(volumen, rel=1e-4)
    return avisos


@pytest.mark.parametrize("tipo", ["afilado", "redondeado"])
@pytest.mark.parametrize("radio,espesor,abierta,volumen", [
    (7, 2, False, 10732.85), (4, 5, False, 19897.16), (7, 1.4, False, 8007.66), (5, 4, False, 17567.52),
    (7, 2.5, False, 12549.62), (7, 2, True, 9005.45), (4, 5, True, 17739.29)])
def test_b2169_los_dos_lados(radio, espesor, abierta, volumen, tipo):
    forma = _atravesada(radio)
    assert _medir(forma, _tapa(forma, True) if abierta else [], espesor, volumen, tipo=tipo) == []


def test_b2169_dos_cajas_unidas_por_una_barra_fina():
    _medir(_barra(), [], 2, 7970.00)


@pytest.mark.parametrize("espesor,volumen", [(0.9, 1659.62), (1, 1831.55), (1.2, 2149.55)])
def test_b2169_disco_con_agujeros(espesor, volumen):
    """A 1 mm la pared de cada agujero toca justo la del borde."""
    forma = _disco()
    _medir(forma, _tapa(forma, False), espesor, volumen)


def test_b2169_si_no_sale_por_partes_no_dice_ok_con_un_lado_macizo(monkeypatch):
    """El kernel a veces entrega un solo lado; acá se fuerza y sin la vía por partes: es error, no «ok»."""
    forma = _atravesada(7)
    medio = geo.booleano(forma, _caja(2, 2, 2, 9, 26, 16), "cortar")
    monkeypatch.setattr(sm, "_vaciar_como_salga", lambda *a: medio)
    with pytest.raises(geo.ErrorGeometria, match="sin vaciar"):
        sm.vaciado(forma, [], espesor_interior=2)
    # lo ya guardado queda como estaba y avisa
    avisos = []
    assert sm.vaciado(forma, [], espesor_interior=2, esquina_viva=False, avisos=avisos) is medio
    assert avisos == ["Quedó un lado macizo: editá el paso."]


def test_b2169_si_falla_la_via_por_partes_rige_el_camino_de_siempre(monkeypatch):
    """Sobre un cuerpo ya cortado: un error adentro de la vía por partes no le llega al usuario."""
    forma = geo.booleano(_caja(0, 0, 0, 40, 30, 20), _cilindro(8, 15, -5, 3, 40), "cortar")
    esperado = geo.volumen_exacto(sm.vaciado(forma, [], espesor_interior=2))

    def roto(*_a):
        raise RuntimeError("no")

    monkeypatch.setattr(sm, "_agujeros_y_puentes", roto)
    assert geo.volumen_exacto(sm.vaciado(forma, [], espesor_interior=2)) == pytest.approx(esperado, rel=1e-6)


def test_b2169_por_la_interfaz_y_receta_vieja():
    s = api.Sesion()
    for nombre, args in (("create_box", dict(length=40, width=30, height=20, anchor="corner")),
                         ("create_cylinder", dict(radius=3, height=20, x=8, y=15, operation="cut")),
                         ("shell", dict(body="Cuerpo1", faces=[], thickness=2))):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    volumen = geo.volumen_exacto(forma)
    s.doc.operaciones[-1].p["version_vaciado"] = 2
    assert api.llamar(s, "recompute_all", {})["ok"]
    assert geo.volumen_exacto(next(iter(s.doc.estado_final.cuerpos.values())).forma) == pytest.approx(volumen, rel=1e-6)
    assert not s.doc.resultados[-1].mensaje


def test_b2169_codo_con_brida_y_agujeros():
    """Codo de tubo con brida y 4 agujeros, abierto por la brida: salía 8.392 mm³ «ok» en la mitad de las corridas."""
    s = api.Sesion()
    medio = 40 - 40 * math.cos(math.pi / 4)
    for nombre, args in (
            ("sketch_from_spec", dict(plane="XY", name="seccion", entities=[{"type": "circle", "center": [0, 0],
                                                                           "radius": 8}])),
            ("sketch_from_spec", dict(plane="XZ", name="riel", entities=[{"type": "arc", "start": [0, 0], "mid": [
                medio, 40 * math.sin(math.pi / 4)], "end": [40, 40]}])),
            ("sweep", dict(sketch="seccion", path_sketch="riel")),
            ("create_cylinder", dict(radius=18, height=6, operation="join")),
            *(("create_cylinder", dict(radius=2, height=6, x=x, y=y, operation="cut"))
              for x, y in ((14, 0), (0, 14), (-14, 0), (0, -14)))):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    _medir(forma, _tapa(forma, False), 1, 4507.1, tangente=False)


def _canal(radio):
    """Caja 40 × 30 × 20 con media caña abajo, a lo largo de Y: parte el hueco sin que haya un agujero."""
    return geo.booleano(_caja(0, 0, 0, 40, 30, 20), _cilindro(20, -50, 0, radio, 130, (0, 1, 0)), "cortar")


@pytest.mark.parametrize("radio,espesor,volumen", [(15, 3, 11358.9), (13, 5, 15594.3)])
def test_b2169_hueco_partido_sin_agujeros(radio, espesor, volumen):
    _medir(_canal(radio), [], espesor, volumen)


def test_b2169_nunca_ok_con_un_lado_macizo():
    """Las dos mitades del hueco se tocan en una línea y el kernel entrega una sola: antes decía ok, después error.
    Con B-2587 salen las dos (volumen: área del corte sin el círculo de radio 18, por 26 de largo)."""
    _medir(_canal(16), [], 2, 8324.53)


@pytest.mark.parametrize("x,y", [(8, 8), (10, 8), (12, 8), (10, 10)])
def test_b2169_el_control_no_rechaza_cuatro_agujeros(x, y):
    """El clasificador se equivocaba justo sobre un plano y daba «queda un lado sin vaciar»."""
    forma = _caja(0, 0, 0, 40, 30, 20)
    for cx in (x, 40 - x):
        for cy in (y, 30 - y):
            forma = geo.booleano(forma, _cilindro(cx, cy, -5, 2, 30), "cortar")
    assert _medir(forma, _tapa(forma, True), 2, 9765.8) == []
