# -*- coding: utf-8 -*-
"""P-609 y B-2201: elegir una cara curva para dibujar, con clics en la ventana."""
import os
import shutil
import time

import numpy as np
import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeVertex,
                                BRepBuilderAPI_MakeWire, BRepBuilderAPI_NurbsConvert)
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeSphere, BRepPrimAPI_MakeTorus
from OCP.BRepTools import BRepTools
from OCP.GProp import GProp_GProps
from OCP.GeomAPI import GeomAPI_Interpolate
from OCP.OCP.collections import HArray1_gp_Pnt
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Elips, gp_Pnt, gp_Vec
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import aislado, envolver
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.nucleo.solidos_crear_comun import _cara, _poligono
from omnicad.nucleo.solidos_crear_repujado import repujado
from omnicad.timeline import documento
from omnicad.timeline.operaciones import OpExtrusion
from omnicad.ui import comando
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos.modificar import Empalme
from omnicad.ui.comandos.solido import Extruir
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal
from test_b579_operacion_elegida_a_mano import elegir_en_lista

AVISO = "En esta cara curva todavía no se puede dibujar"


@pytest.fixture
def abrir(tmp_path):
    app = QApplication.instance() or QApplication([])
    abiertas = []

    def _abrir(sesion):
        v = VentanaPrincipal(sesion.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
        abiertas.append(v)
        v.resize(1280, 800)
        v.show()
        QTest.qWait(150)
        v.visor.encuadrar()
        QTest.qWait(100)
        v.crear_boceto()
        QTest.qWait(50)
        return v
    yield _abrir
    for v in abiertas:
        if v.modo_boceto.activo:
            v.modo_boceto.terminar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
    app.processEvents()


def _pixel(vis, curva, plano):
    """Un píxel cuyo rayo toca un cuerpo (cara curva o plana) y un plano de origen 'delante', 'detras' o None. Se mira el
    rayo, no lo que decide `elegir`: es lo que se prueba."""
    hallados = []
    for x in range(10, vis.width(), 14):
        for y in range(10, vis.height(), 14):
            p = QPointF(x, y)
            cara = vis.elegir(p, planos=False)
            if cara is None or cara.get("cuerpo") is None or (cara["plano"] is None or cara.get("ancla") is not None) != curva:
                continue
            o, d = vis.rayo(p)
            t_cara = vis._choque_dibujado(cara["cuerpo"], o, d, np.inf, [], 0.01)[0]
            suelto = vis.elegir(p, caras=False)
            donde = None
            if suelto is not None:
                pl = suelto["plano"]
                donde = "delante" if float((pl.origen - o) @ pl.normal) / float(d @ pl.normal) < t_cara else "detras"
            if donde == plano:
                hallados.append((x, y))
    assert hallados, (curva, plano)
    return QPoint(*hallados[len(hallados) // 2])


def _esfera(centro):
    s = api.Sesion()
    r = api.llamar(s, "create_sphere", {"radius": 20, "x": centro[0], "y": centro[1], "z": centro[2]})
    assert r["ok"], r
    return s


@pytest.mark.parametrize("plano", ["detras", None])
def test_b2201_el_clic_en_una_cara_curva_no_admitida_avisa_y_no_toma_otra_cosa(abrir, plano):
    v = abrir(_esfera([0, 0, 0] if plano else [30, 30, 30]))
    q = _pixel(v.visor, curva=True, plano=plano)
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, q)
    assert not v.modo_boceto.activo and v.visor.modo == "elegir_plano"
    assert v.visor._hover is None                       # el plano de atrás tampoco se resalta al pasar
    assert v.area.aviso.isVisibleTo(v.area) and v.area.aviso.text() == AVISO
    QTest.keyClick(v.visor, Qt.Key_Escape)
    assert v.visor.modo is None and not v.area.aviso.isVisibleTo(v.area)


def test_b2201_un_plano_delante_de_la_cara_curva_sigue_ganando(abrir):
    v = abrir(_esfera([-18, 18, -18]))
    q = _pixel(v.visor, curva=True, plano="delante")
    QTest.mouseMove(v.visor, q)
    assert v.visor._hover is not None and v.visor._hover[0] == "plano"       # se ve resaltado antes del clic
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, q)
    assert v.modo_boceto.activo and v.modo_boceto.datos["plano"] in ("XY", "XZ", "YZ")


def test_b2201_un_cilindro_que_tapa_un_plano_gana_al_plano(abrir):
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 20, "height": 40})["ok"]
    v = abrir(s)
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, _pixel(v.visor, curva=True, plano="detras"))
    assert v.modo_boceto.activo and v.modo_boceto.datos.get("ancla") is not None


# ---------------------------------------------------------------- núcleo: el mapa y el Repujado
def _spline(puntos, cerrada=False):
    arreglo = HArray1_gp_Pnt(1, len(puntos))
    for k, (x, y) in enumerate(puntos):
        arreglo.SetValue(k + 1, gp_Pnt(x, y, 0))
    interp = GeomAPI_Interpolate(arreglo, cerrada, 1e-9)
    interp.Perform()
    return BRepBuilderAPI_MakeEdge(interp.Curve()).Edge()


def _prisma(forma, direccion=(0, 0, 40)):
    """Sólido extruido de una forma cerrada: «s» (pared en S de 5 mm), «elipse» (30 × 18) o «cerrada» (spline cerrada)."""
    if forma == "s":
        a = [(0, 0), (20, 10), (40, -10), (60, 0)]
        b = [(x, y + 5) for x, y in a]
        aristas = [_spline(a), BRepBuilderAPI_MakeEdge(gp_Pnt(60, 0, 0), gp_Pnt(60, 5, 0)).Edge(), _spline(b),
                   BRepBuilderAPI_MakeEdge(gp_Pnt(0, 5, 0), gp_Pnt(0, 0, 0)).Edge()]
    elif forma == "elipse":
        aristas = [BRepBuilderAPI_MakeEdge(gp_Elips(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 30, 18)).Edge()]
    else:
        aristas = [_spline([(30, 0), (8, 22), (-26, 8), (-20, -18), (10, -24)], cerrada=True)]
    alambre = BRepBuilderAPI_MakeWire()
    for arista in aristas:
        alambre.Add(arista)
    base = BRepBuilderAPI_MakeFace(alambre.Wire(), True).Face()
    return BRepPrimAPI_MakePrism(base, gp_Vec(*direccion)).Shape()


FORMAS = {
    "s": lambda: _prisma("s"),
    "s_nurbs": lambda: BRepBuilderAPI_NurbsConvert(_prisma("s")).Shape(),     # así llega de un STEP o de una booleana
    "s_oblicua": lambda: _prisma("s", (6, 3, 40)),
    "elipse": lambda: _prisma("elipse"),
    "cerrada": lambda: _prisma("cerrada"),
}


def _curvas(cuerpo):
    # las paredes: al convertir a BSpline las tapas planas también dejan de decirse planas
    return [c for c in geo.caras(cuerpo) if geo.plano_de_cara(c) is None and geo.area(c) > 1000]


def _anclado(cara, fraccion=0.5):
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    p = BRepAdaptor_Surface(cara).Value(u0 + (u1 - u0) * fraccion, (v0 + v1) / 2)
    ancla = envolver.ancla_de_cara(cara, (p.X(), p.Y(), p.Z()))
    return envolver.hoja_de_cara(cara, ancla), ancla


def _volumen(forma):
    """Volumen con integración adaptativa: `geo.volumen` erra ~0,2 mm³ en caras desfasadas de spline."""
    propiedades = GProp_GProps()
    BRepGProp.VolumePropertiesGK_s(forma, propiedades, 1e-7, False, False)
    return propiedades.Mass()


def _rectangulo(mapa, x, y, ancho, alto):
    pl = mapa.plano_hoja()
    esquinas = [pl.a_3d(x + a * ancho / 2, y + b * alto / 2) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return _cara(_poligono(esquinas))


def _circulo(mapa, x, y, r):
    pl = mapa.plano_hoja()
    c = gp_Circ(gp_Ax2(gp_Pnt(*pl.a_3d(x, y)), gp_Dir(*pl.normal), gp_Dir(*pl.u)), r)
    return BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(c).Edge()).Wire(), True).Face()


def _exacto(mapa, x0, x1, alto, profundidad, sentido):
    """∫∫∫ (1 − κz): área × profundidad corregida por la curvatura. `alto(x)` = cuánto mide el perfil en cada x."""
    x = np.linspace(x0, x1, 4001)
    normal = mapa.normal(x)
    h = 1e-4
    giro = (mapa.normal(x + h) - mapa.normal(x - h)) / (2 * h)               # dN/ds = κ·T: κ > 0 si se abre hacia afuera
    tangente = np.cross(mapa.eje, normal)
    k = sentido * (giro * tangente).sum(axis=1)
    f = alto(x) * (profundidad + k * profundidad ** 2 / 2)
    return float(((f[:-1] + f[1:]) / 2 * np.diff(x)).sum())


@pytest.mark.parametrize("forma", list(FORMAS))
def test_p609_el_mapa_no_deforma_y_va_y_vuelve(forma):
    for cara in _curvas(FORMAS[forma]()):
        mapa, _ancla = _anclado(cara)
        assert mapa.tipo == "extrusion" and mapa.cerrada == (forma in ("elipse", "cerrada"))
        desde, hasta = mapa.rango_x
        for x in np.linspace(desde, hasta, 23):                              # sobre la cara real: ≤ 0,001 mm
            punto = BRepBuilderAPI_MakeVertex(gp_Pnt(*mapa.a_cara((x, 0.0)))).Vertex()
            assert BRepExtrema_DistShapeShape(punto, cara).Value() <= 0.001
        hoja = np.random.RandomState(1).uniform([desde, -10], [hasta, 10], (500, 2))
        assert np.abs(mapa.a_hoja(mapa.a_cara(hoja)) - hoja).max() <= 1e-6
        a, b = np.array([desde + 1, -5.0]), np.array([hasta - 1, 7.0])
        puntos = mapa.a_cara(a + np.linspace(0, 1, 100001)[:, None] * (b - a))
        assert np.linalg.norm(np.diff(puntos, axis=0), axis=1).sum() == pytest.approx(np.linalg.norm(b - a), abs=0.001)


@pytest.mark.parametrize("forma", list(FORMAS))
@pytest.mark.parametrize("tipo", ["relieve", "grabado"])
def test_p609_rectangulo_y_circulo_dan_un_solido_valido_con_su_volumen(forma, tipo):
    cuerpo = FORMAS[forma]()
    base, sentido = _volumen(cuerpo), 1 if tipo == "relieve" else -1
    for cara in _curvas(cuerpo):
        mapa, ancla = _anclado(cara, 0.0 if forma in ("elipse", "cerrada") else 0.5)     # cerrada: la costura bajo el dibujo
        casos = [(_rectangulo(mapa, 0, 0, 20, 10), _exacto(mapa, -10, 10, lambda x: 10 + 0 * x, 1.0, sentido)),
                 (_circulo(mapa, 4, 2, 6), _exacto(mapa, -2, 10, lambda x: 2 * np.sqrt(np.clip(36 - (x - 4) ** 2, 0, None)),
                                                   1.0, sentido))]
        for perfil, esperado in casos:
            r = repujado(cuerpo, [perfil], cara, 1.0, tipo=tipo, envuelto=ancla)
            assert geo.es_valida(r) and len(geo.solidos(r)) == 1
            assert (_volumen(r) - base) * sentido == pytest.approx(esperado, abs=0.02)


def test_p609_abierta_termina_en_el_borde_y_demasiado_hondo_avisa():
    cuerpo = _prisma("s")
    cara = _curvas(cuerpo)[0]
    mapa, ancla = _anclado(cara)
    borde = mapa.rango_x[1]
    r = repujado(cuerpo, [_rectangulo(mapa, borde, 0, 10, 8)], cara, 1.0, envuelto=ancla)        # la mitad queda afuera
    assert geo.es_valida(r) and len(geo.solidos(r)) == 1
    assert _volumen(r) - _volumen(cuerpo) == pytest.approx(_exacto(mapa, borde - 5, borde, lambda x: 8 + 0 * x, 1.0, 1), abs=0.02)
    for tipo in ("relieve", "grabado"):                              # el radio más chico de la S es ~8,7 mm
        with pytest.raises(geo.ErrorGeometria, match="Ahí entra hasta"):
            repujado(cuerpo, [_rectangulo(mapa, 0, 0, 40, 10)], cara, 30.0, tipo=tipo, envuelto=ancla)


def test_p609_cerrada_mas_ancho_que_la_cara_avisa_y_sobre_un_cuerpo_ya_modificado():
    cuerpo = _prisma("elipse")
    cara = _curvas(cuerpo)[0]
    mapa, ancla = _anclado(cara)
    with pytest.raises(geo.ErrorGeometria, match="Más ancho que la cara"):
        repujado(cuerpo, [_rectangulo(mapa, 0, 0, mapa.largo + 5, 5)], cara, 1.0, envuelto=ancla)
    antes = repujado(cuerpo, [_rectangulo(mapa, -15, 0, 8, 8)], cara, 1.0, envuelto=ancla)      # y otro encima
    r = repujado(antes, [_rectangulo(mapa, 15, 0, 8, 8)], _curvas(antes)[0], 1.0, tipo="grabado", envuelto=ancla)
    assert geo.es_valida(r) and len(geo.solidos(r)) == 1
    assert _volumen(r) - _volumen(antes) == pytest.approx(-_exacto(mapa, 11, 19, lambda x: 8 + 0 * x, 1.0, -1), abs=0.02)


def test_p609_la_doble_curvatura_sigue_sin_admitirse():
    esfera = BRepPrimAPI_MakeSphere(10).Shape()
    toro = BRepPrimAPI_MakeTorus(20, 5).Shape()
    for cara in geo.caras(esfera) + geo.caras(toro):
        assert envolver.hoja_de_cara_curva(cara, (10, 0, 0)) == (None, None)


# ---------------------------------------------------------------- de punta a punta: ventana y API
def _sesion_con_pared():
    s = api.Sesion()
    a = [[0, 0], [20, 10], [40, -10], [60, 0]]
    b = [[x, y + 5] for x, y in a]
    _ok(s, "sketch_from_spec", plane="XY", entities=[
        {"type": "spline", "points": a}, {"type": "spline", "points": b},
        {"type": "line", "start": a[0], "end": b[0]}, {"type": "line", "start": a[-1], "end": b[-1]}])
    _ok(s, "extrude", sketch=s.doc.operaciones[-1].id, profile=0, distance=40)
    return s


def _ok(s, herramienta, **argumentos):
    r = api.llamar(s, herramienta, argumentos)
    assert r["ok"], r
    return r["result"]


def _volumen_de(s):
    return sum(c["volume"] for c in _ok(s, "get_scene_info")["bodies"])


def test_p609_crear_boceto_sobre_la_pared_en_s_dibujar_y_extruir(abrir):
    s = _sesion_con_pared()
    v = abrir(s)
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, _pixel(v.visor, curva=True, plano="detras"))
    mb = v.modo_boceto
    assert mb.activo and mb._mapa.tipo == "extrusion" and len(v.visor._capas["hoja_cara"]) > 0
    mb.boceto.agregar_rectangulo((-6, -5), (6, 5))
    mb._cambio()
    azul, rojo = (len(capa[1]) for capa in v.visor._capas["envuelto"])
    assert azul > 0 and rojo == 0                               # el dibujo se ve puesto sobre la cara
    cara = next(iter(s.doc.estado_final.cuerpos.values())).forma
    for punto in v.visor._capas["envuelto"][0][1][::7]:
        vertice = BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, punto))).Vertex()
        assert BRepExtrema_DistShapeShape(vertice, cara).Value() < 0.01
    mb.terminar()
    QTest.qWait(100)
    antes = _volumen_de(s)
    _ok(s, "extrude", sketch=s.doc.operaciones[-1].id, profile=0, distance=1, operation="join")
    assert _volumen_de(s) - antes == pytest.approx(120, rel=0.08)        # 12 × 10 × 1, menos o más la curvatura


@pytest.mark.parametrize(("operacion", "signo"), [("join", 1), ("cut", -1)])
def test_p609_por_api_extruir_guardar_abrir_y_cambiar_un_parametro(tmp_path, operacion, signo):
    s = _sesion_con_pared()
    for cara in _ok(s, "find_faces", selector="%OTHER")["faces"]:          # las dos paredes de la S: adentro y afuera
        t = _sesion_con_pared()
        base = _volumen_de(t)
        dibujo = _ok(t, "create_sketch", plane=cara["id"])
        assert dibujo["wrapped"]["kind"] == "extrusion"
        boceto = dibujo["sketch"]["id"]
        _ok(t, "draw_rectangle", sketch=boceto, center_x=0, center_y=0, width=20, height=10)
        _ok(t, "extrude", sketch=boceto, profile=0, distance=1, operation=operacion)
        assert (_volumen_de(t) - base) * signo == pytest.approx(200, rel=0.002)
        hoja = [[0, 0], [5, 3], [-8, -2]]
        en_cara = _ok(t, "map_to_face", sketch=boceto, points=hoja)["points"]
        vuelta = _ok(t, "map_to_face", sketch=boceto, points=en_cara, direction="to_sheet")["points"]
        assert np.abs(np.array(vuelta) - hoja).max() < 1e-5
        ruta = str(tmp_path / f"p{len(list(tmp_path.iterdir()))}.omnicad")
        _ok(t, "save_document", path=ruta)
        otra = api.Sesion()
        _ok(otra, "open_document", path=ruta)
        assert _volumen_de(otra) == pytest.approx(_volumen_de(t), abs=1e-6)
        _ok(otra, "edit_feature", feature=otra.doc.operaciones[1].id, params={"distancia": "50 mm"})     # la pared, más alta
        assert np.allclose(_ok(otra, "map_to_face", sketch=boceto, points=hoja)["points"], en_cara, atol=1e-6)
        assert all(geo.es_valida(c.forma) for c in otra.doc.estado_final.cuerpos.values())


@pytest.mark.parametrize("efecto", ["emboss", "deboss"])
def test_p609_repujado_de_texto_sobre_la_pared(efecto):
    s = _sesion_con_pared()
    pared = lambda: next(iter(s.doc.estado_final.cuerpos.values())).forma
    base = _volumen(pared())                  # integrado fino: `geo.volumen` erra 0,16 % de la pieza con letras sobre spline
    boceto = _ok(s, "create_sketch", plane=_ok(s, "find_faces", selector="%OTHER")["faces"][0]["id"])["sketch"]["id"]
    _ok(s, "add_text", sketch=boceto, text="OMNI", x=-12, y=-4, height=8)
    letras = _ok(s, "get_sketch", sketch=boceto)["profiles"]
    _ok(s, "create_emboss", sketch=boceto, profile=[p["index"] for p in letras], depth=1, emboss_type=efecto)
    assert geo.es_valida(pared()) and len(geo.solidos(pared())) == 1
    area = sum(p["area"] for p in letras)
    assert (_volumen(pared()) - base) * (1 if efecto == "emboss" else -1) == pytest.approx(area, rel=0.08)   # área × 1 mm


def test_p609_una_spline_larga_tambien_se_admite():
    arista = _spline([(i * 25.0, (i % 2) * 12.0) for i in range(40)])                       # ~1,1 m
    cara = geo.caras(BRepPrimAPI_MakePrism(arista, gp_Vec(0, 0, 40)).Shape())[0]
    mapa, _ancla = _anclado(cara)
    assert mapa.tipo == "extrusion" and mapa.largo > 1000
    hoja = np.array([[mapa.rango_x[0] + 1, 0.0], [0.0, 5.0], [mapa.rango_x[1] - 1, -5.0]])
    assert np.abs(mapa.a_hoja(mapa.a_cara(hoja)) - hoja).max() <= 1e-6


@pytest.mark.parametrize("tipo", ["relieve", "grabado"])
def test_p609_s_de_radio_chico_cruzando_el_cambio_de_lado(tipo):
    a = [(0, 0), (5, 4), (10, -4), (15, 0)]
    b = [(x, y + 2) for x, y in a]
    alambre = BRepBuilderAPI_MakeWire()
    for arista in (_spline(a), BRepBuilderAPI_MakeEdge(gp_Pnt(15, 0, 0), gp_Pnt(15, 2, 0)).Edge(), _spline(b),
                   BRepBuilderAPI_MakeEdge(gp_Pnt(0, 2, 0), gp_Pnt(0, 0, 0)).Edge()):
        alambre.Add(arista)
    cuerpo = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(alambre.Wire(), True).Face(), gp_Vec(0, 0, 20)).Shape()
    base, sentido = _volumen(cuerpo), 1 if tipo == "relieve" else -1
    for cara in [c for c in geo.caras(cuerpo) if geo.plano_de_cara(c) is None]:                # las dos paredes
        mapa, ancla = _anclado(cara)
        assert mapa.radio < 2 and mapa.radio_hacia(-4, 0, sentido) < 10 or mapa.radio_hacia(0, 4, sentido) < 10
        perfil = _rectangulo(mapa, 0, 0, 8, 6)
        r = repujado(cuerpo, [perfil], cara, 0.8, tipo=tipo, envuelto=ancla)
        assert geo.es_valida(r) and len(geo.solidos(r)) == 1
        assert (_volumen(r) - base) * sentido == pytest.approx(_exacto(mapa, -4, 4, lambda x: 6 + 0 * x, 0.8, sentido), abs=0.001)
        with pytest.raises(geo.ErrorGeometria, match="Ahí entra hasta") as aviso:
            repujado(cuerpo, [perfil], cara, 50.0, tipo=tipo, envuelto=ancla)
        maximo = float(str(aviso.value).split()[-2].replace(",", "."))                         # el número dicho anda
        r = repujado(cuerpo, [perfil], cara, maximo, tipo=tipo, envuelto=ancla)
        assert geo.es_valida(r) and len(geo.solidos(r)) == 1


# ---------------------------------------------------------------- Aceptar de la tarjeta, con el proceso aparte de verdad
@pytest.fixture
def ventana_aparte(tmp_path, monkeypatch):
    """La ventana como la del usuario (en Windows falló ahí): la previa y el Aceptar van al proceso aparte. Los demás
    tests corren con OMNICAD_PREVIA_EN_VENTANA=1 (conftest) y no lo veían."""
    clon = os.path.dirname(os.path.dirname(os.path.dirname(aislado.__file__)))    # el hijo, el omnicad de este worktree
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, (clon, os.environ.get("PYTHONPATH")))))
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)
    app = QApplication.instance() or QApplication([])
    abiertas = []

    def _abrir(sesion):
        v = VentanaPrincipal(sesion.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
        abiertas.append(v)
        v.resize(1280, 800)
        v.show()
        QTest.qWait(150)
        v.visor.encuadrar()
        return v
    yield _abrir
    for v in abiertas:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
    app.processEvents()


def _esperar(condicion, segundos=90):
    limite = time.monotonic() + segundos
    while not condicion() and time.monotonic() < limite:
        QTest.qWait(20)
    assert condicion()


def _extruir_en_la_tarjeta(v, s, boceto):
    """La tarjeta Extruir con el primer perfil de `boceto` elegido, como tras el clic en el dibujo."""
    p = v.ejecutar_comando(Extruir())
    perfil = s.doc.estado_final.bocetos[boceto].perfiles[0]
    p._elegida(hit_desde_ref({"tipo": "perfil", "boceto": boceto, **OpExtrusion.referencia_perfil(perfil)}, p.ctx.estado))
    return p


def _pared_con_rectangulo(cara, donde, centro=0, ancho=20):
    """La pared en S con un rectángulo en el boceto de una de sus dos caras: adentro (en `centro`), o a caballo del borde
    lateral."""
    s = _sesion_con_pared()
    pared = _ok(s, "find_faces", selector="%OTHER")["faces"][cara]["id"]
    boceto = _ok(s, "create_sketch", plane=pared)["sketch"]["id"]
    if donde != "adentro":
        centro, ancho = s.doc.estado_final.bocetos[boceto].caja_hoja[1], 10
    _ok(s, "draw_rectangle", sketch=boceto, center_x=centro, center_y=0, width=ancho, height=10)
    return s, boceto


@pytest.mark.parametrize("donde", ["adentro", "cruza"])
@pytest.mark.parametrize(("operacion", "signo"), [("unir", 1), ("cortar", -1)])
@pytest.mark.parametrize("cara", [0, 1])
def test_p609_aceptar_en_la_tarjeta_con_el_proceso_aparte(ventana_aparte, tmp_path, cara, operacion, signo, donde):
    s, boceto = _pared_con_rectangulo(cara, donde)
    base, pasos = _volumen_de(s), len(s.doc.operaciones)
    hoja = [[0, 0], [5, 3], [-8, -2]]
    en_cara = _ok(s, "map_to_face", sketch=boceto, points=hoja)["points"]
    v = ventana_aparte(s)
    p = _extruir_en_la_tarjeta(v, s, boceto)
    elegir_en_lista(p.widgets["operacion"], operacion)
    campo = p.widgets["distancia"]
    QTest.mouseClick(campo, Qt.LeftButton)
    QTest.keyClick(campo, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClicks(campo, "1")
    _esperar(lambda: not p._t_previa.isActive() and p._hijo_previa is None)
    assert p._previa_aparte, p.mensaje.text()      # como en Windows: previa y paso, en el proceso aparte
    QTest.mouseClick(p.boton_ok, Qt.LeftButton)
    _esperar(lambda: v.panel is None or "falló" in p.mensaje.text())
    assert v.panel is None, p.mensaje.text()
    assert len(s.doc.operaciones) == pasos + 1 and s.doc.resultados[-1].estado == "ok", s.doc.resultados[-1].mensaje
    cambio = (_volumen_de(s) - base) * signo
    if donde == "adentro":
        assert cambio == pytest.approx(200, rel=0.002)
    else:
        assert 20 < cambio < 80                # solo la mitad de adentro (50 mm³; el canto de la pared va inclinado)
    # lo que volvió del proceso aparte es el mismo mapa: la vista dibuja el boceto sobre la cara con él
    mapa = s.doc.estado_final.bocetos[boceto].mapa
    assert mapa.tipo == "extrusion"
    assert mapa.superficie().Value(*mapa.a_uv((5, 3))).Distance(gp_Pnt(*mapa.a_cara((5, 3)))) < 1e-6
    assert np.allclose(_ok(s, "map_to_face", sketch=boceto, points=hoja)["points"], en_cara, atol=1e-6)
    assert all(geo.es_valida(c.forma) for c in s.doc.estado_final.cuerpos.values())
    ruta = str(tmp_path / "pared.omnicad")
    _ok(s, "save_document", path=ruta)
    otra = api.Sesion()
    _ok(otra, "open_document", path=ruta)
    assert _volumen_de(otra) == pytest.approx(_volumen_de(s), abs=1e-6)
    assert np.allclose(_ok(otra, "map_to_face", sketch=boceto, points=hoja)["points"], en_cara, atol=1e-6)


def test_p609_cuerpo_ya_modificado_aceptar_empalme_guardar_abrir_deshacer(ventana_aparte, tmp_path, monkeypatch):
    """Todo por el proceso aparte: cada cambio se calcula ahí (umbral en 1), no solo el que pesa."""
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)
    monkeypatch.setattr(documento, "_barata", lambda d: False)
    s = _sesion_con_pared()
    cuerpo = _ok(s, "get_scene_info")["bodies"][0]["id"]
    _ok(s, "chamfer", body=cuerpo, edges="|Z", distance="1 mm")             # la pared, ya cambiada por un paso anterior
    pared = _ok(s, "find_faces", selector="%OTHER")["faces"][0]["id"]
    boceto = _ok(s, "create_sketch", plane=pared)["sketch"]["id"]
    _ok(s, "draw_rectangle", sketch=boceto, center_x=0, center_y=0, width=20, height=10)
    base, pasos = _volumen_de(s), len(s.doc.operaciones)
    tareas, calcular = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda doc, tarea, datos, esperar=None: tareas.append(tarea) or calcular(doc, tarea, datos, esperar))
    v = ventana_aparte(s)

    def aceptar(p):
        QTest.mouseClick(p.boton_ok, Qt.LeftButton)
        _esperar(lambda: v.panel is None or "falló" in p.mensaje.text())
        assert v.panel is None, p.mensaje.text()
        assert s.doc.resultados[-1].estado == "ok", s.doc.resultados[-1].mensaje

    def teclear(campo, texto):
        QTest.mouseClick(campo, Qt.LeftButton)
        QTest.keyClick(campo, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClicks(campo, texto)

    p = _extruir_en_la_tarjeta(v, s, boceto)
    elegir_en_lista(p.widgets["operacion"], "unir")
    teclear(p.widgets["distancia"], "1")
    _esperar(lambda: not p._t_previa.isActive() and p._hijo_previa is None)
    aceptar(p)
    assert tareas == ["prevuelo_cambio"]
    extruido = _volumen_de(s)
    assert extruido - base == pytest.approx(200, rel=0.002)

    cid, forma = next((c.id, c.forma) for c in s.doc.estado_final.cuerpos.values())
    esquina = max((a for a in refs.subformas(forma, "arista") if abs(refs.firma(a)["medio"][2] - 20) < 1e-6),
                  key=lambda a: refs.firma(a)["medio"][0])          # un canto vertical del chaflán, en la punta
    p = v.ejecutar_comando(Empalme())
    p._elegida(hit_desde_ref(refs.referencia(cid, esquina, forma), p.ctx.estado))
    teclear(p.widgets["radio"], "0.3")
    _esperar(lambda: not p._t_previa.isActive() and p._hijo_previa is None)
    aceptar(p)
    assert tareas == ["prevuelo_cambio"] * 2 and len(s.doc.operaciones) == pasos + 2
    final = _volumen_de(s)
    assert 0 < abs(final - extruido) < 5

    ruta = tmp_path / "pared.omnicad"
    _ok(s, "save_document", path=str(ruta))
    copia = tmp_path / "copia.omnicad"
    shutil.copy(ruta, copia)
    v.abrir_ruta(str(copia), preguntar=False, aparte=True)          # como la persona: en otro hilo, recálculo aparte
    _esperar(lambda: str(v.doc.ruta) == str(copia))
    assert [r.estado for r in v.doc.resultados] == ["ok"] * (pasos + 2)
    assert sum(geo.volumen(c.forma) for c in v.doc.estado_final.cuerpos.values()) == pytest.approx(final, abs=1e-3)      # get_scene_info redondea
    assert v.doc.estado_final.bocetos[boceto].mapa.tipo == "extrusion"

    v.cambiar_pestana(0)
    for esperado in (extruido, base):                               # deshacer el Empalme y después Extruir
        v.acciones["deshacer"].trigger()
        _esperar(lambda v=esperado: _volumen_de(s) == pytest.approx(v, abs=1e-3))
    assert len(s.doc.operaciones) == pasos and s.doc.estado_final.bocetos[boceto].mapa.tipo == "extrusion"


@pytest.mark.parametrize("cara", [0, 1])
def test_p609_la_flecha_sale_del_dibujo_sobre_la_cara_hacia_afuera(ventana_aparte, cara):
    s, boceto = _pared_con_rectangulo(cara, "adentro")
    v = ventana_aparte(s)
    p = _extruir_en_la_tarjeta(v, s, boceto)
    assert p.valores["operacion"] == "unir" and "Unir o Cortar" not in p.mensaje.text()
    flecha, = p.manipuladores.manips
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    en_cara = _ok(s, "map_to_face", sketch=boceto, points=[[0, 0]])["points"][0]      # el centro del rectángulo
    assert np.allclose(flecha.origen, en_cara, atol=0.01)
    dentro = geo.clasificadores(forma)
    assert not geo.punto_adentro(dentro, flecha.origen + 0.2 * flecha.direccion)
    assert geo.punto_adentro(dentro, flecha.origen - 0.2 * flecha.direccion)


@pytest.mark.parametrize(("centro", "entra", "no_entra"), [(-20, "cortar", "unir"), (20, "unir", "cortar")])
@pytest.mark.parametrize("cara", [0, 1])
def test_p609_con_40mm_avisa_solo_del_lado_que_se_cierra(ventana_aparte, cara, centro, entra, no_entra):
    """Sobre una panza de la S: hacia un lado la pared se cierra y entra hasta 8,6 mm; hacia el otro, los 40 mm valen."""
    s, boceto = _pared_con_rectangulo(cara, "adentro", centro, 10)
    base = _volumen_de(s)
    v = ventana_aparte(s)
    p = _extruir_en_la_tarjeta(v, s, boceto)
    elegir_en_lista(p.widgets["operacion"], no_entra)
    campo = p.widgets["distancia"]
    QTest.mouseClick(campo, Qt.LeftButton)
    QTest.keyClick(campo, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClicks(campo, "40")
    _esperar(lambda: not p._t_previa.isActive() and p._hijo_previa is None)
    assert p.mensaje.text() == "Ahí entra hasta 8,6 mm." and not p.boton_ok.isEnabled()
    elegir_en_lista(p.widgets["operacion"], entra)
    _esperar(lambda: not p._t_previa.isActive() and p._hijo_previa is None)
    assert p.mensaje.text() == "" and p.boton_ok.isEnabled()
    QTest.mouseClick(p.boton_ok, Qt.LeftButton)
    _esperar(lambda: v.panel is None or "falló" in p.mensaje.text())
    assert v.panel is None, p.mensaje.text()
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    assert s.doc.resultados[-1].estado == "ok" and geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert (_volumen_de(s) - base) * (1 if entra == "unir" else -1) > 500


@pytest.mark.parametrize(("paso", "signo"), [("join", 1), ("cut", -1), ("emboss", 1)])
def test_b2254_simetria_repite_el_relieve_de_una_cara_curva(tmp_path, monkeypatch, paso, signo):
    """El paso anota su herramienta como un Extruir común; en un cilindro la copia espejada cae justo sobre la cara."""
    monkeypatch.setattr(documento, "_barata", lambda d: False)      # todo paso va a la caché del proyecto
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=30, height=40)
    base = _volumen_de(s)
    cara = _ok(s, "find_faces", selector="%CYLINDER")["faces"][0]["id"]
    boceto = _ok(s, "create_sketch", plane=cara)["sketch"]["id"]
    _ok(s, "draw_rectangle", sketch=boceto, center_x=0, center_y=0, width=6, height=6)
    if paso == "emboss":
        _ok(s, "create_emboss", sketch=boceto, depth=1)
    else:
        _ok(s, "extrude", sketch=boceto, distance=1, operation=paso)
    con_uno = _volumen_de(s)
    assert (con_uno - base) * signo > 30
    centro = _ok(s, "map_to_face", sketch=boceto, points=[[0, 0]])["points"][0]
    _ok(s, "mirror", features=[s.doc.operaciones[-1].id], plane="YZ" if abs(centro[0]) > 10 else "XZ")
    assert s.doc.resultados[-1].estado == "ok", s.doc.resultados[-1].mensaje
    forma, = [c.forma for c in s.doc.estado_final.cuerpos.values()]
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert _volumen_de(s) - base == pytest.approx(2 * (con_uno - base), abs=0.01)
    ruta = str(tmp_path / "espejo.omnicad")
    _ok(s, "save_document", path=ruta)
    otra = api.Sesion()
    _ok(otra, "open_document", path=ruta)
    assert [r.estado for r in otra.doc.resultados] == [r.estado for r in s.doc.resultados]
    assert _volumen_de(otra) == pytest.approx(_volumen_de(s), abs=1e-6)


def test_las_herramientas_de_los_pasos_no_se_pueden_tocar_al_leerlas(monkeypatch):
    """Un plugin lee `estado.herramientas`: la copia de estado es superficial, así que adentro no hay listas."""
    monkeypatch.setattr(documento, "_barata", lambda d: False)
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=30, height=40)
    cuerpo, = s.doc.estado_final.cuerpos
    cara = _ok(s, "find_faces", selector="%CYLINDER")["faces"][0]["id"]
    boceto = _ok(s, "create_sketch", plane=cara)["sketch"]["id"]
    _ok(s, "draw_rectangle", sketch=boceto, center_x=0, center_y=0, width=6, height=6)
    _ok(s, "extrude", sketch=boceto, distance=1, operation="join")                     # la anota el repujado
    _ok(s, "create_hole", body=cuerpo, face=">Z", points=[[0, 0, 40]], diameter=4, depth=5)    # y `aplicar_resultado`
    registros = [r for rs in s.doc.estado_final.herramientas.values() for r in rs]
    assert len(registros) >= 2 and all(isinstance(r, tuple) and not isinstance(r[2], list) for r in registros), registros
