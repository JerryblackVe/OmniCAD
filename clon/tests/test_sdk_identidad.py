"""P-516 · Una cara o arista de un cuerpo ya mandado al plugin llega (y vuelve) como esa misma cara o arista."""
import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCP.TopExp import TopExp_Explorer

from omnicad import sdk_codec as codec


def _partes(forma, tipo):
    explorador, salida = TopExp_Explorer(forma, tipo), []
    while explorador.More():
        salida.append(explorador.Current())
        explorador.Next()
    return salida


def _viaje(valor, de, para):
    return codec.decodificar(codec.codificar(valor, identidad=de), identidad=para)


def test_una_cara_mandada_despues_del_cuerpo_es_parte_del_cuerpo_que_llego():
    anfitrion, hijo = codec.Identidad(), codec.Identidad()
    caja = BRepPrimAPI_MakeBox(10, 20, 30).Shape()
    cara = _partes(caja, TopAbs_FACE)[3].Reversed()
    llego_caja = _viaje(caja, anfitrion, hijo)
    llego_cara = _viaje(cara, anfitrion, hijo)
    assert any(llego_cara.IsSame(c) for c in _partes(llego_caja, TopAbs_FACE))
    assert llego_cara.Orientation() == cara.Orientation()


def test_lo_que_el_hijo_devuelve_es_la_misma_forma_del_documento():
    anfitrion, hijo = codec.Identidad(), codec.Identidad()
    caja = BRepPrimAPI_MakeBox(10, 20, 30).Shape()
    arista = _partes(caja, TopAbs_EDGE)[5]
    llego_caja = _viaje(caja, anfitrion, hijo)
    llego_arista = next(a for a in _partes(llego_caja, TopAbs_EDGE) if a.IsSame(_viaje(arista, anfitrion, hijo)))
    vuelve = _viaje([llego_arista, llego_caja], hijo, anfitrion)      # nada se vuelve a mandar: viaja el número
    assert vuelve[0].IsSame(arista) and vuelve[1].IsSame(caja)
    assert len(codec.codificar(llego_arista, identidad=hijo)["$sub"]) == 4


def test_una_forma_nueva_es_copia_y_sin_identidad_siempre_se_manda_entera():
    anfitrion, hijo = codec.Identidad(), codec.Identidad()
    caja = BRepPrimAPI_MakeBox(1, 2, 3).Shape()
    otra = BRepPrimAPI_MakeBox(1, 2, 3).Shape()
    _viaje(caja, anfitrion, hijo)
    assert "$brep" in codec.codificar(otra, identidad=anfitrion)
    assert "$sub" not in codec.codificar(caja)


def test_una_referencia_a_lo_que_no_hay_se_rechaza():
    hijo = codec.Identidad()
    for mal in ([ "m", 99, 1, 0], ["x", 1, 1, 0], ["m", "1", 1, 0], ["m", 1]):
        with pytest.raises(codec.ErrorCodec):
            codec.decodificar({"$sub": mal}, identidad=hijo)
    with pytest.raises(codec.ErrorCodec):
        codec.decodificar({"$sub": ["m", 1, 1, 0]})


def test_p532_la_forma_llega_con_su_clase_ocp_exacta():
    """API 2: un sólido llega como `TopoDS_Solid`, una cara como `TopoDS_Face` (no `TopoDS_Shape` pelado), también las partes `$sub`."""
    from OCP.TopoDS import TopoDS_Edge, TopoDS_Face, TopoDS_Solid
    anfitrion, hijo = codec.Identidad(), codec.Identidad()
    caja = BRepPrimAPI_MakeBox(10, 20, 30).Shape()
    llego = _viaje(caja, anfitrion, hijo)
    assert type(llego) is TopoDS_Solid
    assert type(_viaje(_partes(caja, TopAbs_FACE)[0], anfitrion, hijo)) is TopoDS_Face
    assert type(_viaje(_partes(caja, TopAbs_EDGE)[0], None, None)) is TopoDS_Edge   # sin identidad también
