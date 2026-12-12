# -*- coding: utf-8 -*-
"""B-337: al abrir un STEP grande, procesos ayudantes mallan los cuerpos en paralelo y dejan la misma malla que el
trabajador; si un ayudante falla, lo suyo queda para el camino de siempre y no quedan procesos ni carpetas."""
import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.timeline import calculo_aislado

MALLAR = (0.05, 0.3)


@pytest.fixture(autouse=True)
def opencascade(monkeypatch):
    monkeypatch.setattr(calculo_aislado, "AYUDANTES", 2)
    yield
    calculo_aislado.soltar_ayudantes()


def _formas():
    """Una caja ya modificada por un empalme (paso anterior), un cilindro y una copia movida de la caja."""
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20, "name": "Caja"})["ok"]
    assert api.llamar(s, "fillet", {"edges": "|Z", "radius": 3, "body": "Caja"})["ok"]
    caja = s.doc.estado_final.cuerpos[next(iter(s.doc.estado_final.cuerpos))].forma
    return {"caja": caja, "cilindro": geo.cilindro(5, 30, base=(50, 0, 0)), "copia": geo.trasladar(caja, (0, 60, 0))}


def _iguales(a, b):
    for x, y in zip(a, b, strict=True):
        assert x.dtype == y.dtype and np.array_equal(x, y)


def test_los_ayudantes_dejan_la_misma_malla_que_el_trabajador():
    formas = _formas()
    calculo_aislado.preparar_ayudantes(MALLAR)
    carpetas = [c for _, c in calculo_aislado._ayudantes]
    hechas = calculo_aislado._mallas_repartidas(formas, MALLAR)
    assert set(hechas) == set(formas)
    for cid, forma in formas.items():
        _iguales(hechas[cid], calculo_aislado._malla(forma, *MALLAR))
    assert not calculo_aislado._ayudantes and not any(c.exists() for c in carpetas)


def test_si_un_ayudante_falla_lo_suyo_queda_para_el_trabajador():
    formas = _formas()
    calculo_aislado.preparar_ayudantes(MALLAR)
    muerto, carpeta = calculo_aislado._ayudantes[0]
    muerto.kill()
    muerto.wait()
    hechas = calculo_aislado._mallas_repartidas(formas, MALLAR)
    assert hechas and set(hechas) < set(formas)
    assert not calculo_aislado._ayudantes and not carpeta.exists()


def test_sin_ayudantes_preparados_no_reparte():
    assert calculo_aislado._mallas_repartidas(_formas(), MALLAR) == {}


@pytest.mark.parametrize("falla", [False, True])
def test_una_copia_movida_toma_la_malla_de_su_pieza(monkeypatch, falla):
    """B-337: la copia girada y movida de una pieza ya empalmada (la misma forma con otra ubicación) toma la malla de
    la pieza movida, sin mallarla otra vez; si mover falla, se malla como siempre (B-453)."""
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
    from OCP.TopLoc import TopLoc_Location
    caja = _formas()["caja"]
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(), gp_Dir(0, 0, 1)), 0.7)
    t.SetTranslationPart(gp_Vec(5, 60, 2))
    copia = caja.Moved(TopLoc_Location(t))
    if falla:
        monkeypatch.setattr(calculo_aislado, "_malla_movida", lambda *a: 1 / 0)
    malla, contar = calculo_aislado._malla, []
    monkeypatch.setattr(calculo_aislado, "_malla", lambda *a, **k: contar.append(1) or malla(*a, **k))
    hechas = calculo_aislado._mallas_de([caja, copia], MALLAR)
    assert len(contar) == (2 if falla else 1)
    for x, y in zip(hechas[1], malla(copia, *MALLAR), strict=True):
        assert x.dtype == y.dtype and x.shape == y.shape and np.allclose(x, y, atol=1e-4)


@pytest.mark.parametrize("enviadas, arranca", [(None, True), ({"op1.c1": 1}, False)])
def test_solo_arrancan_al_abrir_el_step(monkeypatch, enviadas, arranca):
    """Un recálculo posterior del mismo documento (ya mandó cuerpos a la ventana) no paga el arranque de los ayudantes."""
    from omnicad.nucleo import aislado
    llamadas = []
    monkeypatch.setattr(aislado, "formas_enviadas", enviadas)
    monkeypatch.setattr(calculo_aislado, "preparar_ayudantes", lambda mallar: llamadas.append(1))
    monkeypatch.setattr(aislado, "_documento", lambda receta: (_ for _ in ()).throw(RuntimeError("alto")))
    receta = {"operaciones": [{"params": {"contenido": "x" * (aislado.TEXTO_GRANDE + 1)}}]}
    with pytest.raises(RuntimeError, match="alto"):
        aislado._recalcular_documento(receta, mallar=MALLAR)
    assert bool(llamadas) is arranca


def _step_ensamble(ruta):
    """Conjunto con un Soporte (Placa roja con empalmes) y un Perno puesto dos veces (la misma pieza, dos ubicaciones)."""
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Trsf, gp_Vec
    from OCP.Quantity import Quantity_Color, Quantity_TypeOfColor
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFDoc import XCAFDoc_ColorType, XCAFDoc_DocumentTool
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    formas = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())

    def nombre(etiqueta, texto):
        TDataStd_Name.Set_s(etiqueta, TCollection_ExtendedString(texto))
        return etiqueta

    def corrido(x, y):
        t = gp_Trsf()
        t.SetTranslation(gp_Vec(x, y, 0))
        return TopLoc_Location(t)
    caja = BRepPrimAPI_MakeBox(10, 20, 30).Shape()
    empalme = BRepFilletAPI_MakeFillet(caja)
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    recorrido = TopExp_Explorer(caja, TopAbs_EDGE)
    empalme.Add(2, TopoDS.Edge(recorrido.Current()))
    raiz, soporte = nombre(formas.NewShape(), "Conjunto"), nombre(formas.NewShape(), "Soporte")
    placa = nombre(formas.AddShape(empalme.Shape(), False), "Placa")
    XCAFDoc_DocumentTool.ColorTool_s(doc.Main()).SetColor(
        placa, Quantity_Color(0.8, 0.1, 0.2, Quantity_TypeOfColor.Quantity_TOC_RGB), XCAFDoc_ColorType.XCAFDoc_ColorSurf)
    perno = nombre(formas.AddShape(BRepPrimAPI_MakeCylinder(5, 10).Shape(), False), "Perno")
    formas.AddComponent(soporte, placa, TopLoc_Location())
    formas.AddComponent(raiz, soporte, corrido(0, 50))
    formas.AddComponent(raiz, perno, corrido(100, 0))
    formas.AddComponent(raiz, perno, corrido(-100, 0))
    formas.UpdateAssemblies()
    w = STEPCAFControl_Writer()
    w.SetNameMode(True)
    w.SetColorMode(True)
    assert w.Transfer(doc, STEPControl_AsIs)
    w.Write(str(ruta))
    return ruta.read_text(encoding="utf-8")


@pytest.fixture
def ensamble(tmp_path, monkeypatch):
    from omnicad.nucleo import aislado
    monkeypatch.setattr(aislado, "EN_HIJO", True)     # sin la lectura de prueba de la ventana
    return _step_ensamble(tmp_path / "conjunto.step")


@pytest.mark.parametrize("invertir", [False, True])
def test_el_step_repartido_da_lo_mismo_que_el_lector_completo(ensamble, monkeypatch, invertir):
    """B-337c: los ayudantes y el trabajador (la última parte; `invertir` le da sólidos) traducen y mallan la
    geometría; el árbol, los nombres, los colores y las copias salen del esqueleto: todo igual al lector completo, con
    la malla ya hecha de cada copia."""
    from omnicad.nucleo import intercambio
    normal = intercambio.leer_step_estructura_texto(ensamble)
    if invertir:
        partir = intercambio.partir_step
        monkeypatch.setattr(intercambio, "partir_step", lambda t, n: (lambda e, tr: (e, tr[::-1]))(*partir(t, n)))
    calculo_aislado.preparar_ayudantes(MALLAR)
    carpetas = [c for _, c in calculo_aislado._ayudantes]
    try:
        rapido = intercambio.leer_step_estructura_texto(ensamble)
        assert not calculo_aislado._ayudantes and not any(c.exists() for c in carpetas)
        assert intercambio.lector_repartido is None
        assert rapido["componentes"] == normal["componentes"]
        assert len(rapido["cuerpos"]) == len(normal["cuerpos"]) == 3
        for a, b in zip(rapido["cuerpos"], normal["cuerpos"], strict=True):
            assert {k: a[k] for k in ("nombre", "tipo", "color", "componente")} == \
                {k: b[k] for k in ("nombre", "tipo", "color", "componente")}
            assert geo.es_valida(a["forma"]) and len(geo.caras(a["forma"])) == len(geo.caras(b["forma"]))
            assert geo.volumen(a["forma"]) == pytest.approx(geo.volumen(b["forma"]), rel=1e-9)
            assert np.allclose(geo.centro_masa(a["forma"]), geo.centro_masa(b["forma"]), atol=1e-9)
            _iguales(calculo_aislado._malla_lista(a["forma"]), calculo_aislado._malla(b["forma"], *MALLAR))
        assert rapido["cuerpos"][1]["forma"].IsPartner(rapido["cuerpos"][2]["forma"])   # el Perno, una sola pieza
    finally:
        calculo_aislado.mallas_listas.clear()


@pytest.mark.parametrize("k", [0, 1])
def test_si_cae_un_ayudante_el_trabajador_hace_su_parte_y_no_se_pierde_lo_demas(ensamble, monkeypatch, k):
    """B-337: un ayudante cortado (sin memoria con el tope de 3 GB de `turno.py`, violación de acceso de OpenCascade)
    no manda a releer y mallar todo el STEP (+35 s medidos con la impresora): el trabajador traduce y malla solo su
    parte, y el resultado es el del lector completo, ya con las mallas hechas."""
    from omnicad.nucleo import intercambio
    normal = intercambio.leer_step_estructura_texto(ensamble)
    calculo_aislado.preparar_ayudantes(MALLAR)
    muerto, carpeta = calculo_aislado._ayudantes[k]
    muerto.kill()
    muerto.wait()
    propias = []
    parte_propia = calculo_aislado._parte_propia
    monkeypatch.setattr(calculo_aislado, "_parte_propia", lambda *a: propias.append(1) or parte_propia(*a))
    try:
        rapido = intercambio.leer_step_estructura_texto(ensamble)
        assert propias == [1] and calculo_aislado.mallas_listas      # la vía rápida siguió: nada se releyó entero
        assert not calculo_aislado._ayudantes and not carpeta.exists()
        for a, b in zip(rapido["cuerpos"], normal["cuerpos"], strict=True):
            assert geo.es_valida(a["forma"]) and geo.volumen(a["forma"]) == pytest.approx(geo.volumen(b["forma"]), rel=1e-9)
            _iguales(calculo_aislado._malla_lista(a["forma"]), calculo_aislado._malla(b["forma"], *MALLAR))
    finally:
        calculo_aislado.mallas_listas.clear()


def test_si_una_esfera_no_se_lee_va_el_lector_completo(ensamble, monkeypatch):
    """Una esfera del esqueleto que no se puede leer no queda en lugar de su sólido: el STEP se lee entero."""
    from omnicad.nucleo import intercambio
    monkeypatch.setattr(intercambio, "numero_marcador", lambda forma: None)
    calculo_aislado.preparar_ayudantes(MALLAR)
    carpetas = [c for _, c in calculo_aislado._ayudantes]
    datos = intercambio.leer_step_estructura_texto(ensamble)
    assert sorted(round(geo.volumen(c["forma"]), 6) for c in datos["cuerpos"]) == sorted(
        round(geo.volumen(c["forma"]), 6) for c in intercambio.leer_step_estructura_texto(ensamble)["cuerpos"])
    assert all(len(geo.caras(c["forma"])) > 1 for c in datos["cuerpos"])
    assert not calculo_aislado.mallas_listas and not calculo_aislado._ayudantes and not any(c.exists() for c in carpetas)


def test_partir_step_cada_parte_lleva_sus_solidos(ensamble):
    """Dos sólidos distintos (la Placa y el Perno) van a dos partes de ayudantes; la última, de quien lee el esqueleto,
    queda vacía. El esqueleto marca cada sólido con su número y no lleva su geometría."""
    from omnicad.nucleo import intercambio
    esqueleto, trozos = intercambio.partir_step(ensamble.encode("utf-8"), 3)
    assert [len(reps) for _, reps in trozos] == [1, 1, 0]
    assert len({s for _, reps in trozos for r in reps for s in r}) == 2
    assert esqueleto.count(b"SPHERICAL_SURFACE") == 2 and b"CYLINDRICAL_SURFACE" not in esqueleto
    assert intercambio.partir_step(b"ISO-10303-21;\nHEADER;\nENDSEC;\n", 2) is None


def test_partir_step_no_parte_si_una_entidad_no_empieza_renglon(ensamble):
    """Dos entidades en un renglón: la segunda no se indexa y una parte podría quedar sin ella; se lee entero."""
    from omnicad.nucleo import intercambio
    i = ensamble.index("CLOSED_SHELL")
    i = ensamble.rindex("\n", 0, i)
    pegado = ensamble[:i] + ensamble[i + 1:]
    assert intercambio.partir_step(pegado.encode("utf-8"), 3) is None


def test_partir_step_con_renglones_que_siguen_una_entidad(ensamble):
    """B-337: un renglón que empieza con «#» sin ser una entidad (la lista de un CLOSED_SHELL partida en dos) no la
    corta: reparte igual que sin el salto y la entidad entera va en su parte. Un número repetido no se parte."""
    from omnicad.nucleo import intercambio
    i = ensamble.index("#", ensamble.index("CLOSED_SHELL") + 20)
    partido = ensamble[:i] + "\n" + ensamble[i:]
    entidad = partido[partido.rindex("\n#", 0, i) + 1:partido.index(";", i) + 1]
    assert "\n#" in entidad
    _, trozos = intercambio.partir_step(partido.encode("utf-8"), 3)
    _, originales = intercambio.partir_step(ensamble.encode("utf-8"), 3)
    assert [reps for _, reps in trozos] == [reps for _, reps in originales]
    assert any(entidad.encode("utf-8") in parte for parte, _ in trozos)
    renglon = partido[partido.rindex("\n#", 0, i) + 1:partido.index("\n", partido.rindex("\n#", 0, i) + 1) + 1]
    j = partido.index("ENDSEC;", partido.index("DATA;"))
    assert intercambio.partir_step((partido[:j] + renglon + partido[j:]).encode("utf-8"), 3) is None


def test_partir_step_con_espacios_y_tipos_dentro_de_un_texto(ensamble):
    """B-337: «#n = TIPO» con espacios reparte igual, y un nombre que dice «=MANIFOLD_SOLID_BREP» no es un sólido."""
    import re

    from omnicad.nucleo import intercambio
    _, originales = intercambio.partir_step(ensamble.encode("utf-8"), 3)
    espaciado = re.sub(r"(?m)^(#\d+)=", r"\1 =  ", ensamble)
    nombre = ensamble.index("'", ensamble.index("PRODUCT("))
    engano = ensamble[:nombre + 1] + "x=MANIFOLD_SOLID_BREP " + ensamble[nombre + 1:]
    for texto in (espaciado, engano):
        _, trozos = intercambio.partir_step(texto.encode("utf-8"), 3)
        assert [reps for _, reps in trozos] == [reps for _, reps in originales]


@pytest.mark.parametrize("via", ["step_repartido", "ayudantes", "cache"])
def test_b979_una_malla_vacia_de_la_via_rapida_la_hace_el_trabajador(monkeypatch, tmp_path, via):
    """B-979: en Windows, 7 de 379 cuerpos de la impresora llegaron del ayudante con la malla vacía y quedaban invisibles.
    Una malla vacía no cuenta como hecha: el trabajador malla ese cuerpo (los demás conservan la del ayudante). La
    caché de B-914 pudo guardar una vacía de una apertura anterior: tampoco cuenta."""
    from omnicad.io_archivos import proyecto
    from omnicad.timeline.calculo_aislado import _empaquetar, _leer_calculo
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    assert api.llamar(s, "fillet", {"edges": "|Z", "radius": 3})["ok"]          # ya modificado por un paso anterior
    assert api.llamar(s, "create_cylinder", {"radius": 5, "height": 30, "x": 50})["ok"]
    cuerpos = s.doc.estado_final.cuerpos
    vacia = (np.zeros((0, 3), np.float32), np.zeros((0, 3), np.float32), np.zeros((0, 3), np.float32))
    marca = tuple(np.ones((3, 3), np.float32) for _ in range(3))                  # la «del ayudante», intacta
    caja, cilindro = list(cuerpos)
    if via == "step_repartido":
        monkeypatch.setitem(calculo_aislado.mallas_listas, hash(cuerpos[caja].forma), [(cuerpos[caja].forma, vacia)])
        monkeypatch.setitem(calculo_aislado.mallas_listas, hash(cuerpos[cilindro].forma),
                            [(cuerpos[cilindro].forma, marca)])
    elif via == "ayudantes":
        monkeypatch.setattr(calculo_aislado, "_mallas_repartidas", lambda formas, mallar: {caja: vacia, cilindro: marca})
    else:
        monkeypatch.setattr(proyecto, "leer_mallas_local", lambda ruta, formas: {caja: vacia, cilindro: marca})
        monkeypatch.setattr(calculo_aislado, "_mallas_por_guardar", None)
    en = tmp_path / "mallas" if via == "cache" else None
    mallas = _leer_calculo(_empaquetar(s.doc, mallar=MALLAR, mallas_en=en))["estados"][s.doc.marcador - 1]._mallas_hijo
    _iguales(mallas[caja], calculo_aislado._malla(cuerpos[caja].forma, *MALLAR))
    assert len(mallas[caja][0]) > 0
    _iguales(mallas[cilindro], marca)
    if via == "cache":                                                            # y se guarda la buena
        assert len(calculo_aislado._mallas_por_guardar[1][caja][0]) > 0
