"""P-391 · SDK 3.0: perfiles, curvas, planos, ejes y puntos en tarjetas de plugin, varios tipos en un campo y
resolvedor público. Una referencia borrada, cambiada o ambigua es un error: nunca se toma otra."""
import math

import pytest

from omnicad import api, sdk
from omnicad.api.herramientas_avanzado import traducir_referencias
from omnicad.nucleo import geometria as geo
from omnicad.timeline import entidades as ent
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import ErrorOperacion, Operacion, TIPOS_OPERACION


class _Relieve(Operacion):
    """Levanta uno o varios perfiles de un boceto."""
    TIPO = "plugin_prueba__relieve_v1"
    ETIQUETA = "Relieve"
    PARAMS = {"zonas": [], "alto": "5 mm"}
    EXPRESIONES = ("alto",)

    def dependencias(self):
        return super().dependencias() | ent.dependencias_de(self.p["zonas"])

    def ejecutar(self, estado, ctx):
        caras, plano = sdk.resolver_perfiles(self.p["zonas"], estado)
        estado.nuevo_cuerpo(self.id, geo.extruir(caras, plano.normal, ctx.evaluar(self.p["alto"])))


class _Base(Operacion):
    """«Un perfil o una cara plana» en un campo, y un campo de cada tipo nuevo."""
    TIPO = "plugin_prueba__base_v1"
    ETIQUETA = "Base"
    PARAMS = {"base": None, "plano": None, "eje": None, "punto": None, "curva": None}
    EXPRESIONES = ()
    TIPOS = {"base": ("perfil", "cara_plana"), "plano": "plano", "eje": "eje", "punto": "punto", "curva": "curva_boceto"}

    def dependencias(self):
        return super().dependencias() | ent.dependencias_de([self.p[k] for k in self.TIPOS])

    def ejecutar(self, estado, ctx):
        elegidas = {k: sdk.resolver_seleccion(self.p[k], estado, t)[0] for k, t in self.TIPOS.items() if self.p[k]}
        if base := elegidas.get("base"):
            estado.nuevo_cuerpo(self.id, geo.extruir([base.forma], base.plano.normal, 2))


CAMPOS = {
    _Relieve: (("zonas", "Perfiles", "perfiles"), ("alto", "Alto", "longitud")),
    _Base: tuple((k, k.capitalize(), t) for k, t in _Base.TIPOS.items()),
}


@pytest.fixture(autouse=True)
def declarados(monkeypatch):
    for clase, campos in CAMPOS.items():
        monkeypatch.setitem(TIPOS_OPERACION, clase.TIPO, clase)
        monkeypatch.setitem(sdk.COMANDOS_VISUALES, clase.TIPO, (clase, campos, "caja", "Prueba."))


def _ok(sesion, nombre, **args):
    respuesta = api.llamar(sesion, nombre, args)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _correr(sesion, clase, **params):
    return api.llamar(sesion, "run_operation", {"type": clase.TIPO, "params": params})


def _boceto(*rectangulos, circulos=()):
    sesion = api.Sesion(Documento())
    _ok(sesion, "create_sketch", plane="XY")
    for x1, y1, x2, y2 in rectangulos:
        _ok(sesion, "draw_rectangle", x1=x1, y1=y1, x2=x2, y2=y2)
    for x, y, r in circulos:
        _ok(sesion, "draw_circle", center_x=x, center_y=y, radius=r)
    return sesion


def _volumen(sesion):
    formas = [c.forma for c in sesion.doc.estado_final.cuerpos.values()]
    assert all(geo.es_valida(f) for f in formas)
    return sum(geo.volumen(f) for f in formas)


def _perfil(sesion):
    """La referencia guardada de «el perfil 0 de Boceto1», tal como la arma el MCP."""
    respuesta = _correr(sesion, _Relieve, zonas={"sketch": "Boceto1", "profile": 0})
    assert respuesta["ok"], respuesta
    ref = sesion.doc.operaciones[-1].p["zonas"][0]
    _ok(sesion, "undo")
    return ref


def test_tipos_de_campo_validos_e_invalidos():
    for tipo in ("perfil", "curva_boceto", "plano", "eje", "punto", "cara_plana", ("perfil", "cara_plana")):
        sdk._validar_campo(_Base, ("base", "Base", tipo))
    for tipo in ("perfiles", "curvas_boceto", "planos", "ejes", "puntos", ("perfiles", "caras_planas")):
        sdk._validar_campo(_Relieve, ("zonas", "Zonas", tipo))
    # mezcla de singular y plural, tupla vacía, tipo inventado y defecto que no corresponde
    for tipo, texto in ((("perfil", "caras_planas"), "todos en singular"), ((), "desconocido"),
                        (("perfil", "rueda"), "desconocido"), (("perfil", 3), "desconocido"),
                        ("perfiles", "valor por defecto")):
        with pytest.raises(ValueError, match=texto):
            sdk._validar_campo(_Base, ("base", "Base", tipo))
    assert sdk.tipos_seleccion(("perfil", "cara_plana")) == (("perfil", "cara_plana"), False)
    assert sdk.tipos_seleccion("ejes") == (("eje",), True) and sdk.tipos_seleccion("longitud") is None
    assert sdk.nombre_seleccion(("perfil", "cara_plana")) == "un perfil o una cara plana"
    assert {"perfil", "perfiles", "curva_boceto", "plano", "eje", "punto"} <= set(sdk.TIPOS_CAMPO)


def test_resolver_perfiles_de_un_boceto_y_error_si_son_de_dos():
    sesion = _boceto((0, 0, 20, 30), (40, 0, 50, 10))
    respuesta = _correr(sesion, _Relieve, zonas={"sketch": "Boceto1", "profile": "all"})
    assert respuesta["ok"], respuesta
    assert _volumen(sesion) == pytest.approx((600 + 100) * 5)
    refs = sesion.doc.operaciones[-1].p["zonas"]
    caras, plano = sdk.resolver_perfiles(refs, sesion.doc.estado_final)
    assert sorted(geo.area(c) for c in caras) == pytest.approx([100, 600])
    assert abs(plano.normal[2]) == pytest.approx(1)
    assert len(sdk.resolver_perfiles(refs[0], sesion.doc.estado_final)[0]) == 1      # campo «perfil»: un solo dict

    _ok(sesion, "create_sketch", plane="XY")
    _ok(sesion, "draw_rectangle", x1=60, y1=0, x2=70, y2=10)
    otra = _correr(sesion, _Relieve, zonas={"sketch": "Boceto2", "profile": 0})
    assert otra["ok"], otra
    mezcla = refs[:1] + sesion.doc.operaciones[-1].p["zonas"]
    with pytest.raises(ErrorOperacion, match="mismo boceto"):
        sdk.resolver_perfiles(mezcla, sesion.doc.estado_final)


def test_los_campos_de_cuerpo_guardan_el_id_y_el_resolvedor_lo_acepta(monkeypatch):
    sesion = _boceto()
    _ok(sesion, "create_box", length=20, width=20, height=10)
    estado = sesion.doc.estado_final
    cid = next(iter(estado.cuerpos))
    for valor, tipo in ((cid, "cuerpo"), ([cid], "cuerpos")):
        (cuerpo,) = sdk.resolver_seleccion(valor, estado, tipo)
        assert geo.volumen(cuerpo.forma) == pytest.approx(4000)
    with pytest.raises(ErrorOperacion, match="no existe|disponible"):
        sdk.resolver_seleccion("op99.c1", estado, "cuerpo")
    # por MCP el nombre del cuerpo se guarda como id, se llame como se llame el campo
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Base.TIPO, (_Base, (("base", "Base", "cuerpo"),), "caja", "Prueba."))
    assert traducir_referencias(sesion, _Base, {"base": "Cuerpo1"})[0] == {"base": cid}


def test_un_campo_acepta_perfil_o_cara_plana():
    sesion = _boceto((0, 0, 20, 30))
    respuesta = _correr(sesion, _Base, base={"sketch": "Boceto1", "profile": 0})
    assert respuesta["ok"], respuesta
    assert sesion.doc.operaciones[-1].p["base"]["tipo"] == "perfil"
    assert _volumen(sesion) == pytest.approx(600 * 2)
    respuesta = _correr(sesion, _Base, base="faces:>Z")       # la tapa del cuerpo recién creado
    assert respuesta["ok"], respuesta
    assert sesion.doc.operaciones[-1].p["base"]["tipo"] == "cara"
    assert _volumen(sesion) == pytest.approx(600 * 4)


def test_plano_eje_punto_y_curva():
    sesion = _boceto((0, 0, 20, 30))
    curva = _ok(sesion, "get_sketch")["entities"][0]["id"]
    respuesta = _correr(sesion, _Base, plano="XY", eje="Z", punto="O", curva={"sketch": "Boceto1", "curve": curva})
    assert respuesta["ok"], respuesta
    p, estado = sesion.doc.operaciones[-1].p, sesion.doc.estado_final
    (plano,) = sdk.resolver_seleccion(p["plano"], estado, "plano")
    assert ent.como_plano(plano).normal == pytest.approx((0, 0, 1))
    (eje,) = sdk.resolver_seleccion(p["eje"], estado, "eje")
    assert ent.como_eje(eje)[1] == pytest.approx((0, 0, 1))
    (punto,) = sdk.resolver_seleccion(p["punto"], estado, "punto")
    assert ent.como_punto(punto) == pytest.approx((0, 0, 0))
    (linea,) = sdk.resolver_seleccion(p["curva"], estado, "curva_boceto")
    assert linea.tipo == "curva_boceto" and linea.forma is not None


@pytest.mark.parametrize("campo, valor, texto", [
    ("base", "XY", "un perfil o una cara plana"),      # un plano de origen no es una cara
    ("base", "faces:%CYLINDER", "un perfil o una cara plana"),
    ("plano", "Z", "Se esperaba un plano"),
    ("punto", "XY", "Se esperaba un punto"),
    ("eje", "O", "Se esperaba un eje"),
])
def test_referencia_de_otro_tipo(campo, valor, texto):
    sesion = api.Sesion(Documento())
    _ok(sesion, "create_cylinder", radius=5, height=10)
    antes = len(sesion.doc.operaciones)
    ref = {"XY": {"tipo": "plano", "id": "XY"}, "Z": {"tipo": "eje", "id": "Z"}, "O": {"tipo": "punto", "id": "O"}}
    respuesta = _correr(sesion, _Base, **{campo: ref.get(valor, valor)})
    assert not respuesta["ok"] and texto in respuesta["mensaje"], respuesta
    assert len(sesion.doc.operaciones) == antes


def test_la_cara_de_un_cilindro_vale_como_eje():
    sesion = api.Sesion(Documento())
    _ok(sesion, "create_cylinder", radius=5, height=10)
    respuesta = _correr(sesion, _Base, eje="faces:%CYLINDER")
    assert respuesta["ok"], respuesta


def test_boceto_borrado_es_un_error_claro():
    sesion = _boceto((0, 0, 20, 30))
    ref = _perfil(sesion)
    _ok(sesion, "delete_feature", feature="Boceto1")
    respuesta = _correr(sesion, _Relieve, zonas=[ref])
    assert not respuesta["ok"] and "boceto" in respuesta["mensaje"].lower(), respuesta
    assert sesion.doc.operaciones == []


def test_contorno_cambiado_no_se_toma_otro_perfil():
    sesion = _boceto((0, 0, 20, 30))
    ref = _perfil(sesion)
    # el mismo rectángulo con un lado nuevo: el resolvedor nativo lo re-vincularía por parecido
    lado = _ok(sesion, "get_sketch")["entities"][0]
    _ok(sesion, "delete_sketch_entities", entities=[lado["id"]])
    _ok(sesion, "draw_line", start_x=0, start_y=0, end_x=20, end_y=0)
    assert len(ent.resolver(ref, sesion.doc.estado_final).boceto.perfiles) == 1
    with pytest.raises(ErrorOperacion, match="cambió"):
        sdk.resolver_perfiles(ref, sesion.doc.estado_final)
    respuesta = _correr(sesion, _Relieve, zonas=[ref])
    assert not respuesta["ok"] and "cambió" in respuesta["mensaje"], respuesta


def test_perfil_ambiguo():
    sesion = _boceto(circulos=((0, 0, 10), (10, 0, 10)))     # tres regiones con las mismas dos curvas
    ref = _perfil(sesion)
    (con_centro,) = sdk.resolver_perfiles(ref, sesion.doc.estado_final)[0]
    lente = 2 * 100 * math.acos(0.5) - 5 * math.sqrt(300)
    assert geo.area(con_centro) in (pytest.approx(lente, rel=1e-3), pytest.approx(math.pi * 100 - lente, rel=1e-3))
    sin_centro = {k: v for k, v in ref.items() if k != "centroide"}
    with pytest.raises(ErrorOperacion, match="varios perfiles iguales"):
        sdk.resolver_perfiles(sin_centro, sesion.doc.estado_final)


def test_vacio_repetido_y_mal_formado():
    sesion = _boceto((0, 0, 20, 30))
    ref = _perfil(sesion)
    estado = sesion.doc.estado_final
    for valor, texto in (([], "Elegí un perfil"), (None, "Elegí un perfil"), (["Boceto1"], "referencia")):
        with pytest.raises(ErrorOperacion, match=texto):
            sdk.resolver_seleccion(valor, estado, "perfiles")
    assert len(sdk.resolver_seleccion([ref, dict(ref)], estado, "perfiles")) == 1
    with pytest.raises(ErrorOperacion, match="Elegí solo un perfil"):
        sdk.resolver_seleccion([ref, dict(ref, centroide=None)], estado, "perfil")
    with pytest.raises(ValueError):
        sdk.resolver_seleccion(ref, estado, "longitud")


def test_describe_operation_dice_que_acepta():
    sesion = api.Sesion(Documento())
    campos = {c["name"]: c for c in _ok(sesion, "describe_operation", type=_Base.TIPO)["params"]}
    assert "un perfil o una cara plana" in campos["base"]["format"]
    assert "un eje" in campos["eje"]["format"]


def test_perfiles_de_texto():
    sesion = api.Sesion(Documento())
    _ok(sesion, "create_sketch", plane="XY")
    _ok(sesion, "add_text", text="Lo8", height=20)
    respuesta = _correr(sesion, _Relieve, zonas={"sketch": "Boceto1", "profile": "text"})
    assert respuesta["ok"], respuesta
    assert len(sesion.doc.operaciones[-1].p["zonas"]) >= 3 and _volumen(sesion) > 0
