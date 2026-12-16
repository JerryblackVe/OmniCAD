"""P-391 · SDK 3.0: perfiles, curvas, planos, ejes y puntos en tarjetas de plugin, varios tipos en un campo y
resolvedor público. Una referencia borrada, cambiada o ambigua es un error: nunca se toma otra."""
import math

import pytest

from omnicad import api, sdk
from omnicad.api.herramientas_avanzado import traducir_referencias
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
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


def test_campo_de_seleccion_opcional():
    from omnicad.ui.comando import ContextoComando, ErrorComando, hit_desde_ref
    from omnicad.ui.comandos.plugins import crear_comando
    opcional = {"opcional": True}
    sdk._validar_campo(_Base, ("plano", "Plano", "plano", opcional))
    for campo in (("zonas", "Zonas", "perfiles", {"opcional": "sí"}), ("alto", "Alto", "longitud", opcional)):
        with pytest.raises(ValueError, match="«opcional»"):
            sdk._validar_campo(_Relieve, campo)
    sesion = _boceto((0, 0, 20, 30))
    perfil = hit_desde_ref(_perfil(sesion), sesion.doc.estado_final)
    campos = (("base", "Base", "perfil"), ("plano", "Plano", "plano", opcional))
    comando = crear_comando(_Base.TIPO, (_Base, campos, "caja", "Prueba."))()
    campos_ui = {c.clave: c for c in comando.campos(ContextoComando(sesion.doc))}
    assert campos_ui["base"].minimo == 1 and campos_ui["plano"].minimo == 0   # el panel no exige el opcional
    op = comando.construir({"base": [perfil], "plano": []}, ContextoComando(sesion.doc))
    assert op.p["plano"] is None
    with pytest.raises(ErrorComando, match="Elegí"):      # sin la marca, el campo sigue siendo obligatorio
        comando.construir({"base": [], "plano": []}, ContextoComando(sesion.doc))
    op.p["plano"] = {"tipo": "plano", "id": "XY"}      # al editar, quitar lo elegido lo deja vacío
    assert comando.construir({"base": [perfil], "plano": []}, ContextoComando(sesion.doc, op)).p["plano"] is None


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


# ------------------------------------------------------------ borrada y ambigua, tipo por tipo

def _caja():
    sesion = api.Sesion(Documento())
    _ok(sesion, "create_box", length=40, width=30, height=10, anchor="corner", name="Caja1")
    return sesion


def _cortar(sesion, x, y, z, largo, ancho, alto):
    _ok(sesion, "create_box", length=largo, width=ancho, height=alto, x=x, y=y, z=z, anchor="corner", operation="cut")


def _sub(sesion, tipo, donde):
    """La referencia que arma el visor para la cara, arista o vértice cuyo centro está en `donde`."""
    cid, cuerpo = next(iter(sesion.doc.estado_final.cuerpos.items()))
    clave = {"cara": "centro", "arista": "medio", "vertice": "punto"}[tipo]
    sub = min(refs.subformas(cuerpo.forma, tipo), key=lambda s: math.dist(refs.firma(s)[clave], donde))
    assert math.dist(refs.firma(sub)[clave], donde) < 1e-6
    return refs.referencia(cid, sub, cuerpo.forma)


def _falla(sesion, ref, tipo, texto):
    with pytest.raises(ErrorOperacion, match=texto):
        sdk.resolver_seleccion(ref, sesion.doc.estado_final, tipo)


@pytest.mark.parametrize("crear, args, campo", [
    ("create_construction_plane", {"plane": "XY", "offset": 5}, "plano"),
    ("create_construction_axis", {"type": "cilindro", "references": ["faces:%CYLINDER"]}, "eje"),
    ("create_construction_point", {"type": "centro", "references": ["edges:>Z"]}, "punto"),
])
def test_construccion_borrada_no_se_cambia_por_otra(crear, args, campo):
    sesion = api.Sesion(Documento())
    _ok(sesion, "create_cylinder", radius=5, height=10)
    _ok(sesion, crear, name="Guia", **args)
    assert _correr(sesion, _Base, **{campo: "Guia"})["ok"]
    ref = sesion.doc.operaciones[-1].p[campo]
    _ok(sesion, "undo")
    _ok(sesion, "delete_feature", feature="Guia")
    _ok(sesion, crear, name="Nueva", **args)      # una igual en el mismo lugar: igual no se toma
    _falla(sesion, ref, campo, "no está disponible")


def test_curva_y_punto_de_boceto_borrados_no_se_cambian_por_otros():
    sesion = api.Sesion(Documento())
    _ok(sesion, "create_sketch", plane="XY")
    _ok(sesion, "draw_line", start_x=0, start_y=0, end_x=20, end_y=0)
    _ok(sesion, "draw_point", x=5, y=5)
    dibujo = _ok(sesion, "get_sketch")
    boceto = sesion.doc.operaciones[-1].id
    br = sesion.doc.estado_final.bocetos[boceto]
    linea = dibujo["entities"][0]["id"]
    punto = next(p for p in br.boceto.puntos if br.boceto.coords(p) == (5, 5))
    curva = {"tipo": "curva_boceto", "boceto": boceto, "curva": linea}
    suelto = {"tipo": "punto_boceto", "boceto": boceto, "punto": punto}
    assert sdk.resolver_seleccion(curva, sesion.doc.estado_final, "curva_boceto")
    assert sdk.resolver_seleccion(suelto, sesion.doc.estado_final, "punto")
    _ok(sesion, "delete_sketch_entities", entities=[linea, punto])
    _ok(sesion, "draw_line", start_x=0, start_y=0, end_x=20, end_y=0)
    _ok(sesion, "draw_point", x=5, y=5)
    _falla(sesion, curva, "curva_boceto", "ya no existe")
    _falla(sesion, curva, "eje", "ya no existe")
    _falla(sesion, suelto, "punto", "ya no existe")


@pytest.mark.parametrize("tipo, donde, campo", [
    ("cara", (20, 15, 10), "cara_plana"), ("cara", (20, 15, 10), "plano"),
    ("arista", (20, 0, 10), "eje"), ("vertice", (0, 0, 10), "punto"),
])
def test_cuerpo_borrado_es_un_error_claro(tipo, donde, campo):
    sesion = _caja()
    ref = _sub(sesion, tipo, donde)
    _ok(sesion, "delete_feature", feature=sesion.doc.operaciones[0].id)
    _falla(sesion, ref, campo, "ya no existe")


@pytest.mark.parametrize("campo", ["cara_plana", "plano"])
def test_cara_borrada_no_se_toma_la_de_al_lado(campo):
    sesion = _caja()
    _ok(sesion, "create_cylinder", radius=5, height=2, x=20, y=15, z=10, operation="join")
    taco = sesion.doc.operaciones[-1].id
    ref = _sub(sesion, "cara", (20, 15, 12))
    assert sdk.resolver_seleccion(ref, sesion.doc.estado_final, campo)
    _ok(sesion, "delete_feature", feature=taco)      # queda la tapa de la caja, 2 mm abajo y parecida
    _falla(sesion, ref, campo, "volvé a elegir|Se perdió")


@pytest.mark.parametrize("tipo, donde, campo, corte", [
    ("cara", (20, 15, 10), "cara_plana", (18, 0, 7, 4, 30, 3)),     # una ranura parte la tapa en dos iguales
    ("cara", (20, 15, 10), "plano", (18, 0, 7, 4, 30, 3)),
    ("arista", (20, 0, 10), "eje", (18, 0, 7, 4, 3, 3)),            # una muesca parte la arista en dos iguales
    ("vertice", (0, 0, 10), "punto", (0, 0, 7, 3, 3, 3)),           # sin la esquina quedan tres vértices iguales
])
def test_referencia_ambigua_es_un_error(tipo, donde, campo, corte):
    sesion = _caja()
    ref = _sub(sesion, tipo, donde)
    _cortar(sesion, *corte)
    _falla(sesion, ref, campo, "volvé a elegir|Se perdió")


@pytest.mark.parametrize("tipo, donde, campo", [
    ("cara", (20, 15, 10), "cara_plana"), ("arista", (20, 0, 10), "eje"), ("vertice", (0, 0, 10), "punto"),
])
def test_cambiar_una_medida_o_agujerear_aparte_sigue_valiendo(tipo, donde, campo):
    sesion = _caja()
    ref = _sub(sesion, tipo, donde)
    _ok(sesion, "edit_feature", feature=sesion.doc.operaciones[0].id, params={"alto": 14})
    (elegida,) = sdk.resolver_seleccion(ref, sesion.doc.estado_final, campo)
    assert geo.caja_envolvente(elegida.forma)[1][2] == pytest.approx(14, abs=1e-3)
    _ok(sesion, "edit_feature", feature=sesion.doc.operaciones[0].id, params={"alto": 10})
    _ok(sesion, "create_cylinder", radius=3, height=10, x=30, y=20, operation="cut")
    (elegida,) = sdk.resolver_seleccion(ref, sesion.doc.estado_final, campo)
    assert geo.caja_envolvente(elegida.forma)[1][2] == pytest.approx(10, abs=1e-3)


def test_mover_la_pieza_entera_sigue_valiendo():
    sesion = _caja()
    _ok(sesion, "create_cylinder", radius=5, height=2, x=20, y=15, z=10, operation="join")
    tapa_taco = _sub(sesion, "cara", (20, 15, 12))
    estado = sesion.doc.estado_final
    _ok(sesion, "move_body", body=[next(iter(estado.cuerpos))], translate=[500, 0, 0])
    (elegida,) = sdk.resolver_seleccion(tapa_taco, sesion.doc.estado_final, "cara_plana")
    assert geo.area(elegida.forma) == pytest.approx(math.pi * 25)


def _linea_cruzada():
    """Boceto con una línea de (0,0) a (20,0) que dos líneas cruzan en x=7 y x=13."""
    sesion = api.Sesion(Documento())
    _ok(sesion, "create_sketch", plane="XY")
    for x1, y1, x2, y2 in ((0, 0, 20, 0), (7, -5, 7, 5), (13, -5, 13, 5)):
        _ok(sesion, "draw_line", start_x=x1, start_y=y1, end_x=x2, end_y=y2)
    boceto = sesion.doc.operaciones[-1].id
    linea = _ok(sesion, "get_sketch")["entities"][0]["id"]
    return sesion, {"tipo": "curva_boceto", "boceto": boceto, "curva": linea}


@pytest.mark.parametrize("herramienta, clave, punto", [("split_sketch_curve", "curve", {"point": [10, 0]}),
                                                        ("trim_sketch_curve", "entity", {"x": 10, "y": 0})])
def test_curva_partida_despues_de_elegirla_se_pide_de_nuevo(herramienta, clave, punto):
    """Partir, o recortar el medio, deja el número en un tramo: no es lo elegido y no se toma en silencio."""
    sesion, ref = _linea_cruzada()
    elegida = sdk.sellar_curvas(ref, sesion.doc.estado_final)
    sdk.resolver_seleccion(elegida, sesion.doc.estado_final, "curva_boceto")
    _ok(sesion, herramienta, **{clave: ref["curva"]}, **punto)
    _falla(sesion, elegida, "curva_boceto", "se partió")
    assert sdk.curvas_para_editar([elegida], sesion.doc.estado_final) == []
    # elegida de nuevo, ya partida, vale (y la anotación viaja con el boceto guardado)
    otra = sdk.sellar_curvas(ref, sesion.doc.estado_final)
    sdk.resolver_seleccion(otra, sesion.doc.estado_final, "curva_boceto")
    assert sdk.curvas_para_editar([otra], sesion.doc.estado_final) == [ref]


def test_curva_acortada_sigue_valiendo():
    sesion, ref = _linea_cruzada()
    elegida = sdk.sellar_curvas(ref, sesion.doc.estado_final)
    _ok(sesion, "trim_sketch_curve", entity=ref["curva"], x=18, y=0)
    (tramo,) = sdk.resolver_seleccion(elegida, sesion.doc.estado_final, "curva_boceto")
    assert geo.caja_envolvente(tramo.forma)[1][0] == pytest.approx(13, abs=1e-3)


@pytest.mark.parametrize("tipo, donde, campo", [("vertice", (0, 0, 20), "punto"), ("arista", (0, 15, 20), "eje")])
def test_pared_borrada_no_pasa_al_borde_de_abajo(tipo, donde, campo):
    """El de abajo queda en el mismo lugar RELATIVO a la pieza (que se achicó): igual es otro."""
    sesion = _caja()
    _ok(sesion, "create_box", length=5, width=30, height=10, z=10, anchor="corner", operation="join")
    pared = sesion.doc.operaciones[-1].id
    ref = _sub(sesion, tipo, donde)
    _ok(sesion, "delete_feature", feature=pared)
    _falla(sesion, ref, campo, "volvé a elegir|Se perdió")


def test_cara_de_una_pieza_movida_por_una_union():
    """La firma se toma donde se modeló y la unión movió el componente: se reconoce igual, sin pedir de nuevo."""
    sesion = api.Sesion(Documento())
    base = _ok(sesion, "create_box", length=40, width=40, height=10)["bodies_created"][0]["id"]
    bloque = _ok(sesion, "create_box", length=10, width=10, height=10, x=100, y=50)["bodies_created"][0]["id"]
    sub = refs.subformas(sesion.doc.estado_final.cuerpos[bloque].forma, "cara")[0]
    ref = refs.referencia(bloque, sub, sesion.doc.estado_final.cuerpos[bloque].forma)
    _ok(sesion, "create_component", bodies=[base], name="Base", grounded=True)
    _ok(sesion, "create_component", bodies=[bloque], name="Bloque")
    _ok(sesion, "create_joint", origin1="<Z", body1=bloque, origin2=">Z", body2="Base")
    estado = sesion.doc.estado_final
    (cara,) = sdk.resolver_seleccion(ref, estado, "cara_plana")
    assert cara.forma.IsSame(refs.subformas(estado.cuerpos[bloque].forma, "cara")[0])


def test_las_herramientas_anotan_la_curva_elegida(monkeypatch):
    """Por MCP o CLI vale lo mismo que en la tarjeta: la forma corta queda anotada y partir después es un error."""
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Base.TIPO, (_Base, (("base", "Base", "curva_boceto"),), "caja", "P."))
    sesion, ref = _linea_cruzada()
    params, _ = traducir_referencias(sesion, _Base, {"base": {"sketch": ref["boceto"], "curve": ref["curva"]}})
    assert params["base"]["partida"] == 0
    _ok(sesion, "split_sketch_curve", curve=ref["curva"], point=[10, 0])
    _falla(sesion, params["base"], "curva_boceto", "se partió")
