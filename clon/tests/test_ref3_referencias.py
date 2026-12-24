# -*- coding: utf-8 -*-
"""REF-3 (B-2022): las referencias de un diseño viejo se completan antes del primer cambio y dejan de avisar de más.

«Viejo» acá es un archivo sin «entorno», guardado DESPUÉS de editarlo: sus firmas ya no coinciden exacto."""
import json
import math
import zipfile

import pytest

from omnicad import api
from omnicad.api.sesion import Sesion
from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado, geometria as geo, referencias as refs
from omnicad.restricciones.boceto import Boceto
from omnicad.timeline import documento as modulo_documento, operaciones as ops

from test_vel28_referencias_viejas import _editar, _en_su_lugar, _guardar

_DUDA = "puede haber tomado"


def _refs(x):
    if isinstance(x, dict):
        if x.get("tipo") in ("cara", "arista") and "firma" in x:
            yield x
            return
        x = list(x.values())
    if isinstance(x, list):
        for v in x:
            yield from _refs(v)


def _todas(doc):
    return [r for o in doc.operaciones for r in _refs(o.p)]


def _viejo(tmp_path, monkeypatch=None, cache=False):
    """Diseño sin «entorno», editado y vuelto a guardar como lo guardaba la versión anterior."""
    ruta = tmp_path / "viejo.omnicad"
    _guardar(ruta)
    with zipfile.ZipFile(ruta) as z:
        partes = {n: z.read(n) for n in z.namelist()}
    receta = json.loads(partes["receta.json"])
    for op in receta["operaciones"]:
        for r in _refs(op["params"]):
            del r["entorno"]
    partes["receta.json"] = json.dumps(receta).encode()
    with zipfile.ZipFile(ruta, "w") as z:
        for nombre, datos in partes.items():
            z.writestr(nombre, datos)
    doc = proyecto.abrir(ruta)
    doc._origen = {}                 # como la versión anterior: edita sin completar
    _editar(doc, "extrusion", distancia="14 mm")
    if cache:
        monkeypatch.setattr(modulo_documento, "_SEGUNDOS_CACHE", 0)
    proyecto.guardar(doc, ruta, incluir_cache=cache)
    with zipfile.ZipFile(ruta) as z:          # la versión anterior no anotaba los avisos en el manifiesto (B-2075)
        partes = {n: z.read(n) for n in z.namelist()}
    manifiesto = json.loads(partes["manifiesto.json"])
    manifiesto.pop("dudas", None)
    partes["manifiesto.json"] = json.dumps(manifiesto).encode()
    with zipfile.ZipFile(ruta, "w") as z:
        for nombre, datos in partes.items():
            z.writestr(nombre, datos)
    return ruta


def _sin_dudas(doc):
    assert not [r.mensaje for r in doc.resultados if _DUDA in r.mensaje]


def test_abrir_no_completa_y_el_primer_cambio_no_avisa(tmp_path):
    doc = proyecto.abrir(_viejo(tmp_path))
    _sin_dudas(doc)
    assert not any("completada" in r for r in _todas(doc))
    _editar(doc, "extrusion", distancia="9 mm")
    _sin_dudas(doc)
    _en_su_lugar(doc)
    assert [bool(r["completada"]) for r in _todas(doc)] == [True, True]
    assert not any("entorno" in r for r in _todas(doc))          # la referencia guardada queda como estaba


def test_sin_completar_ese_mismo_cambio_avisaba(tmp_path):
    doc = proyecto.abrir(_viejo(tmp_path))
    doc._origen = {}
    _editar(doc, "extrusion", distancia="9 mm")
    assert any(_DUDA in r.mensaje for r in doc.resultados)


def test_completar_no_vuelve_a_calcular_lo_que_no_cambio(tmp_path):
    doc = proyecto.abrir(_viejo(tmp_path))
    corridos = []
    doc.al_calcular = lambda op: corridos.append(op.TIPO)
    _editar(doc, "agujero", diametro="3 mm")
    assert corridos == ["agujero"]
    _sin_dudas(doc)


def test_el_proceso_aparte_no_completa_por_su_cuenta(tmp_path, monkeypatch):
    doc = proyecto.abrir(_viejo(tmp_path))
    monkeypatch.setattr(aislado, "EN_HIJO", True)
    doc.recalcular(0)
    assert not any("completada" in r for r in _todas(doc))
    # Tampoco al aplicar el cambio ensayado: completaba uno recién nacido y la duda se callaba según la carga.
    _editar(doc, "extrusion", distancia="9 mm")
    assert not any("completada" in r for r in _todas(doc))
    # Para ponerse igual que el padre (`aislado._documento`) sí completa.
    doc.completar_referencias(len(doc.operaciones), *doc.operaciones, del_padre=True)
    assert any(r.get("completada") for r in _todas(doc))


def test_una_herramienta_de_la_api_completa_y_deshacer_no_avisa(tmp_path):
    sesion = Sesion()
    sesion.doc = proyecto.abrir(_viejo(tmp_path))
    paso = next(o for o in sesion.doc.operaciones if o.TIPO == "extrusion")
    assert api.llamar(sesion, "edit_feature", {"feature": paso.id, "params": {"distancia": "9 mm"}})["ok"]
    assert api.llamar(sesion, "undo", {})["ok"]
    _sin_dudas(sesion.doc)


def test_deshacer_pegar_guardar_y_reabrir(tmp_path):
    ruta = _viejo(tmp_path)
    doc = proyecto.abrir(ruta)
    volumen = geo.volumen(next(iter(doc.estado_final.cuerpos.values())).forma)
    _editar(doc, "extrusion", distancia="9 mm")
    doc.deshacer()
    _sin_dudas(doc)
    assert geo.volumen(next(iter(doc.estado_final.cuerpos.values())).forma) == pytest.approx(volumen)
    doc.rehacer()
    _sin_dudas(doc)
    agujero = doc.operaciones[-1]
    doc.pegar(agujero.a_dict())
    _sin_dudas(doc)
    assert all(r["completada"] for r in _refs(doc.operaciones[-1].p))
    doc.eliminar(doc.operaciones[-1].id)
    proyecto.guardar(doc, ruta, incluir_cache=False)
    otro = proyecto.abrir(ruta)
    _editar(otro, "extrusion", distancia="3 mm")
    _sin_dudas(otro)
    _en_su_lugar(otro)


def test_la_tarjeta_abierta_antes_de_completar_no_pierde_lo_completado(tmp_path):
    doc = proyecto.abrir(_viejo(tmp_path))
    op = next(o for o in doc.operaciones if o.TIPO == "empalme")
    nueva = type(op)(op.id, **{**op.p, "radio": "2 mm"})          # con las referencias de antes de completar
    _estado, avisos = doc.previsualizar(nueva, doc.indice(op.id), en_vivo=True)
    doc.completar_referencias()
    doc.reemplazar(op.id, type(op)(op.id, **{**nueva.p, "aristas": [
        {k: v for k, v in r.items() if k != "completada"} for r in nueva.p["aristas"]]}))
    assert doc.operaciones[doc.indice(op.id)].p["aristas"][0]["completada"]
    _sin_dudas(doc)


@pytest.mark.parametrize("cache, aparte", [(True, False), (False, True), (True, True)],
                         ids=["de_cache", "trabajador", "cache_y_trabajador"])
def test_de_cache_y_con_el_trabajador_da_lo_mismo_que_recalcular(tmp_path, monkeypatch, cache, aparte):
    referencia = proyecto.abrir(_viejo(tmp_path))
    _editar(referencia, "extrusion", distancia="9 mm")

    ruta = _viejo(tmp_path, monkeypatch, cache)
    with zipfile.ZipFile(ruta) as z:
        assert any(n.startswith("cache/") for n in z.namelist()) == cache
    pedidos, correr = [], aislado.correr_json
    monkeypatch.setattr(aislado, "correr_json", lambda tarea, *a: (pedidos.append(tarea), correr(tarea, *a))[1])
    if aparte:
        monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)
    doc = proyecto.abrir(ruta)
    _editar(doc, "extrusion", distancia="9 mm")
    assert ("prevuelo_cambio" in pedidos) == aparte
    _sin_dudas(doc)
    _en_su_lugar(doc)
    for hecha, otra in zip(_todas(doc), _todas(referencia), strict=True):
        hecha, otra = hecha["completada"], otra["completada"]
        assert (hecha["entorno"], hecha["indice"], hecha["de"]) == (otra["entorno"], otra["indice"], otra["de"])
        assert hecha["firma"]["rel"] == pytest.approx(otra["firma"]["rel"])


# ---------------------------------------------------------------- giros: un cuerpo simétrico girado es idéntico a otro
def _llamar(sesion, herramienta, **args):
    r = api.llamar(sesion, herramienta, args)
    assert r["ok"], (herramienta, r["mensaje"])
    return r["result"]


def _placa_con_chaflan(*antes):
    """Placa 100x60x8 con dos agujeros, un giro en 0 (parámetro «g») y un chaflán en la esquina (x-, y-)."""
    s = Sesion()
    _llamar(s, "create_box", length=100, width=60, height=8)
    for x, y in ((-38, -18), (38, 18)):
        _llamar(s, "create_cylinder", radius=3, height=60, x=x, y=y, z=-10, operation="cut")
    for herramienta, args in antes:
        _llamar(s, herramienta, **args)
    _llamar(s, "create_parameter", name="g", expression="0 deg")
    _llamar(s, "move_body", body="Cuerpo1", translate=[0, 0, 0], rotate=[0, 0, "g"], pivot="origin")
    _llamar(s, "chamfer", edges="|Z and <X and <Y", distance=3)
    return s


def _avisados(sesion):
    return [o.TIPO for o, r in zip(sesion.doc.operaciones, sesion.doc.resultados, strict=True) if _DUDA in r.mensaje]


@pytest.mark.parametrize("cambio", [None, ("suppress_feature", True), ("suppress_feature", False)],
                         ids=["solo_giro", "suprimir_y_girar", "activar_y_girar"])
def test_girar_un_cuerpo_con_referencias_avisa(cambio):
    s = _placa_con_chaflan()
    paso = s.doc.operaciones[2].id
    if cambio:
        if not cambio[1]:
            _llamar(s, "suppress_feature", feature=paso)
        _llamar(s, "suppress_feature", feature=paso, suppressed=cambio[1])
    assert not _avisados(s)
    _llamar(s, "set_parameter", name="g", expression="180 deg")
    assert _avisados(s) == ["chaflan"]


def test_insertar_el_giro_antes_de_un_vaciado_avisa():
    s = Sesion()
    _llamar(s, "create_box", length=80, width=50, height=20)
    _llamar(s, "shell", body="Cuerpo1", faces="<X", thickness=2)
    _llamar(s, "move_body", body="Cuerpo1", rotate=[0, 0, 180], translate=[0, 0, 0], pivot="origin")
    _llamar(s, "move_feature", feature=s.doc.operaciones[-1].id, index=1)
    assert _avisados(s) == ["vaciado"]


def test_elegida_con_el_cuerpo_ya_girado_no_avisa_hasta_que_cambia_el_giro(tmp_path):
    s = Sesion()
    _llamar(s, "create_box", length=80, width=50, height=20)
    _llamar(s, "create_parameter", name="g", expression="90 deg")
    _llamar(s, "move_body", body="Cuerpo1", translate=[0, 0, 0], rotate=[0, 0, "g"], pivot="origin")
    _llamar(s, "chamfer", edges=">Y and >Z", distance=2)
    assert s.doc.operaciones[-1].p["aristas"][0]["historia"]["giros"] == [[s.doc.operaciones[1].id, 0.0, 0.0, 90.0]]
    ruta = tmp_path / "girado.omnicad"
    proyecto.guardar(s.doc, ruta, incluir_cache=False)
    s.doc = proyecto.abrir(ruta)
    _llamar(s, "edit_feature", feature=s.doc.operaciones[-1].id, params={"distancia": "3 mm"})
    assert not _avisados(s)
    _llamar(s, "set_parameter", name="g", expression="270 deg")
    assert _avisados(s) == ["chaflan"]
    paso = s.doc.operaciones[-1]                 # volver a elegir la arista con el cuerpo ya girado quita el aviso
    (cid, cuerpo), = s.doc.estado_en(s.doc.indice(paso.id)).cuerpos.items()
    r = paso.p["aristas"][0]
    nueva = refs.referencia(cid, refs.resolver(cuerpo.forma, r), cuerpo.forma)
    s.doc.reemplazar(paso.id, type(paso)(paso.id, **{**paso.p, "aristas": [nueva]}))
    assert not _avisados(s)


# ---------------------------------------------------------------- un paso insertado antes
@pytest.mark.parametrize("comando", ["fillet", "chamfer"])
@pytest.mark.parametrize("como", ["activar", "insertar"])
def test_un_agujero_lejos_no_le_quita_la_arista_a_la_que_sigue_en_su_lugar(comando, como):
    """Media pieza reflejada y unida: el agujero cambiaba la vecindad y el empalme saltaba a la arista del taco."""
    s = Sesion()
    _llamar(s, "create_box", length=60, width=40, height=10, x=0, y=-20, anchor="corner")
    _llamar(s, "create_box", length=12, width=16, height=15, x=20, y=0, z=9, operation="join")
    _llamar(s, "mirror", bodies=["Cuerpo1"], plane="YZ", combine=True)
    indice = len(s.doc.operaciones)
    agujero = dict(radius=4, height=60, x=0, y=5, z=-10, operation="cut")
    if como == "activar":
        _llamar(s, "create_cylinder", **agujero)
        paso = s.doc.operaciones[-1].id
        _llamar(s, "suppress_feature", feature=paso)
    arista = next(e for e in _llamar(s, "find_edges", selector="|X")["edges"]
                  if abs(e["center"][1] - 20) < .1 and abs(e["center"][2] - 10) < .1)
    _llamar(s, comando, edges=[arista["id"]], **({"radius": 1} if comando == "fillet" else {"distance": 1}))
    if como == "activar":
        _llamar(s, "suppress_feature", feature=paso, suppressed=False)
    else:
        _llamar(s, "create_cylinder", **agujero)
        _llamar(s, "move_feature", feature=s.doc.operaciones[-1].id, index=indice)
    assert [r.estado for r in s.doc.resultados] == ["ok"] * len(s.doc.operaciones)
    caja = geo.caja_envolvente(next(iter(s.doc.estado_final.cuerpos.values())).forma)
    assert caja[1][2] == pytest.approx(24)          # el taco sigue entero: lo redondeado es la arista larga
    largas = [e for e in _llamar(s, "find_edges", selector="|X")["edges"]
              if abs(e["center"][1] - 19) < .1 and abs(e["center"][2] - 10) < .1]
    assert largas


@pytest.mark.parametrize("comando", ["fillet", "chamfer"])
def test_un_corte_insertado_antes_que_borra_la_arista_elegida_avisa(comando):
    s = Sesion()
    _llamar(s, "create_box", length=80, width=50, height=20)
    _llamar(s, comando, edges=">Y and >Z", **({"radius": 2} if comando == "fillet" else {"distance": 2}))
    _llamar(s, "create_box", length=200, width=30, height=80, x=0, y=30, z=-20, operation="cut")
    _llamar(s, "move_feature", feature=s.doc.operaciones[-1].id, index=1)
    assert _avisados(s) == [s.doc.operaciones[-1].TIPO]


def test_la_dudosa_al_abrir_no_se_completa_y_no_se_reintenta():
    forma = geo.caja(20, 20, 10)
    arista = next(a for a in refs.subformas(forma, "arista") if refs.firma(a)["extremos"][0][2]
                  != refs.firma(a)["extremos"][1][2])
    ref = dict(refs.referencia("c", arista, forma))
    del ref["entorno"]
    medio = [10.0, 10.0, 5.0]        # el eje de la caja: igual de cerca de las cuatro verticales y sobre ninguna
    ref["firma"] = {**ref["firma"], "medio": medio, "extremos": [[10, 10, 0], [10, 10, 10]], "rel": [0.5, 0.5, 0.5]}
    del ref["indice"], ref["de"]
    hecha = refs.completar(forma, ref)
    assert hecha["completada"] is None
    assert not refs.es_vieja(hecha)


def test_completar_no_depende_de_que_se_este_abriendo():
    forma = geo.caja(20, 20, 10)
    ref = dict(refs.referencia("c", refs.subformas(forma, "arista")[0], forma))
    del ref["entorno"]
    ref["firma"] = {**ref["firma"], "medio": [10.0, 10.0, 5.0], "extremos": [[10, 10, 0], [10, 10, 10]],
                    "rel": [0.5, 0.5, 0.5]}
    del ref["indice"], ref["de"]
    with refs.sin_dudas():
        assert refs.completar(forma, ref)["completada"] is None


def test_soporte_alargada_corrida_o_en_otro_lado():
    base = {"geom": "linea", "medio": [2, 2, 5], "extremos": [[2, 2, 4], [2, 2, 6]]}
    assert refs._mismo_soporte(base, {**base, "medio": [2, 2, 11], "extremos": [[2, 2, 4], [2, 2, 18]]})
    assert not refs._mismo_soporte(base, {**base, "medio": [3, 2, 5], "extremos": [[3, 2, 4], [3, 2, 6]]})
    cara = {"geom": "plano", "centro": [1, 1, 6], "normal": [0, 0, 1], "area": 400}
    assert refs._mismo_soporte(cara, {**cara, "centro": [1, 1, 18]})
    assert not refs._mismo_soporte(cara, {**cara, "centro": [1, 1, 18], "area": 300})
    assert not refs._mismo_soporte(cara, {**cara, "centro": [9, 1, 6]})
    tubo = {"geom": "cilindro", "centro": [0, 0, 5], "eje": [0, 0, 1], "radio": 3}
    assert refs._mismo_soporte(tubo, {**tubo, "centro": [0, 0, 9]})
    assert not refs._mismo_soporte(tubo, {**tubo, "radio": math.pi})


def test_las_proyecciones_de_un_boceto_tambien_se_completan():
    boceto = Boceto()
    op = ops.OpBoceto("op1", "b", boceto=boceto)
    forma = geo.caja(20, 20, 10)
    ref = dict(refs.referencia("c", refs.subformas(forma, "arista")[0], forma))
    del ref["entorno"]
    boceto.proyecciones = [{"id": 1, "refs": [ref]}]
    assert modulo_documento._tiene_viejas(op)
    assert modulo_documento._cambiar_refs_del_paso(op, lambda r: refs.completar(forma, r))
    assert op.boceto.proyecciones[0]["refs"][0]["completada"]
    assert "completada" not in ref and "completada" not in boceto.proyecciones[0]["refs"][0]


def test_una_completada_mal_formada_del_archivo_no_pasa(tmp_path):
    ruta = _viejo(tmp_path)
    doc = proyecto.abrir(ruta)
    _todas(doc)[0]["completada"] = {"firma": {"geom": "linea"}}
    doc.recalcular(0)
    assert any(r.estado == "error" and "firma" in r.mensaje for r in doc.resultados)


# ---------------------------------------------------------------- cuándo hay duda de verdad
def _agujereada(posiciones):
    forma = geo.caja(100, 40, 6, (-50, -20, -3))
    for x, y in posiciones:
        forma = geo.booleano(forma, geo.cilindro(3, 20, (x, y, -10)), "cortar")
    return forma


def _borde_en(forma, x, y, z=3.0):
    for a in refs.subformas(forma, "arista"):
        f = refs.firma(a)
        if f["geom"] == "circulo" and math.dist(f["centro"], (x, y, z)) < 1e-6:
            return a
    raise AssertionError(f"no hay agujero en {x}, {y}")


def _resolver_con(forma, ref, patrones=(), cortes=()):
    """(subforma, avisos) como en un paso cuya historia de hoy es la dada."""
    avisos = []
    hoy = {"giros": [], "cortes": list(cortes), "patrones": list(patrones)}
    with refs.anotar_dudas(avisos, "p", lambda cuerpo: hoy):
        return refs.resolver(forma, ref), avisos


@pytest.mark.parametrize("patrones,avisa", [([], False), ([["patron1", 3, 1, 2]], True)],
                         ids=["lo_borro_un_corte", "lo_saco_el_patron"])
def test_la_que_sigue_en_su_lugar_avisa_solo_si_el_patron_cambio_de_cantidad(patrones, avisa):
    cuatro = [(-20, -10), (20, -10), (-20, 10), (20, 10)]
    antes, despues = _agujereada(cuatro), _agujereada(cuatro[1:])
    ref = refs.referencia("c", _borde_en(antes, -20, 10), antes)
    ref["historia"] = {"giros": [], "cortes": [], "patrones": [["patron1", 3, 1, 4]] if avisa else []}
    sub, avisos = _resolver_con(despues, ref, patrones)
    assert sub.IsSame(_borde_en(despues, -20, 10)) and bool(avisos) is avisa


@pytest.mark.parametrize("largo,avisa", [(100, False), (60, True)], ids=["sigue_habiendo_material", "lugar_quitado"])
def test_con_un_corte_nuevo_la_que_se_movio_avisa_solo_si_su_lugar_quedo_fuera(largo, avisa):
    antes, despues = geo.caja(80, 50, 20, (-40, -25, 0)), geo.caja(largo, 50, 20, (-largo / 2, -25, 0))

    def arista(forma, x):
        return next(a for a in refs.subformas(forma, "arista") if math.dist(refs.firma(a)["medio"], (x, 0, 20)) < 1e-6)

    ref = refs.referencia("c", arista(antes, -40), antes)
    sub, avisos = _resolver_con(despues, ref, cortes=["corte1"])
    assert sub.IsSame(arista(despues, -largo / 2)) and bool(avisos) is avisa


def test_el_numero_de_orden_no_pasa_por_encima_de_una_arista_de_otra_forma():
    """Media pieza reflejada con un corte en la esquina: la arista larga se acorta y su vecindad solo coincide al
    nivel más pobre, donde el número de orden señalaba la arista corta de un taco."""
    s = Sesion()
    _llamar(s, "create_box", length=60, width=40, height=10, x=0, y=-20, anchor="corner")
    _llamar(s, "create_box", length=12, width=16, height=15, x=20, y=0, z=9, operation="join")
    _llamar(s, "create_cylinder", radius=4, height=60, x=48, y=0, z=-10, operation="cut")
    _llamar(s, "mirror", bodies=["Cuerpo1"], plane="YZ", combine=True)
    indice = len(s.doc.operaciones)
    larga = next(e for e in _llamar(s, "find_edges", selector="|X")["edges"]
                 if abs(e["center"][1] - 20) < .1 and abs(e["center"][2] - 10) < .1)
    _llamar(s, "chamfer", edges=[larga["id"]], distance=1)
    _llamar(s, "create_box", length=20, width=10, height=60, x=60, y=20, z=-10, operation="cut")
    _llamar(s, "move_feature", feature=s.doc.operaciones[-1].id, index=indice)
    assert [r.estado for r in s.doc.resultados if r.estado == "error"] == []
    chaflan = s.doc.operaciones[-1]
    cuerpo, = s.doc.estado_en(s.doc.indice(chaflan.id)).cuerpos.values()
    elegida = refs.firma(refs.resolver(cuerpo.forma, chaflan.p["aristas"][0]))
    assert elegida["medio"][1] == pytest.approx(20) and elegida["largo"] > 90


def _disco(radio, circulo):
    """Disco con un agujero central y otros cuatro iguales en círculo, el primero en +x."""
    forma = geo.cilindro(radio, 8, (0, 0, 0))
    for k in range(4):       # con cos/sin como un patrón circular: esos 1e-15 cambian el orden de las caras
        giro = math.pi * k / 2
        forma = geo.booleano(forma, geo.cilindro(4, 60, (circulo * math.cos(giro), circulo * math.sin(giro), -10)), "cortar")
    return geo.booleano(forma, geo.cilindro(8, 60, (0, 0, -10)), "cortar")


@pytest.mark.parametrize("lejos", [refs._LEJOS, math.inf], ids=["regla", "sin_regla"])
def test_el_numero_de_orden_no_manda_a_una_gemela_lejana(monkeypatch, lejos):
    """Al agrandar el disco OpenCascade entrega las caras en otro orden y el número de orden señalaba el agujero de
    enfrente."""
    monkeypatch.setattr(refs, "_LEJOS", lejos)
    antes, despues = _disco(40, 28), _disco(60, 45)
    sub, avisos = _resolver_con(despues, refs.referencia("c", _borde_en(antes, 28, 0, 8), antes))
    assert sub.IsSame(_borde_en(despues, 45 if lejos != math.inf else -45, 0, 8)) and avisos


@pytest.mark.parametrize("con_historia", [True, False])
def test_un_cambio_de_medidas_con_todo_de_acuerdo_no_avisa(con_historia):
    """Agrandar la caja corre la arista de atrás: la vecindad, el número de orden y la firma señalan la misma y la
    historia no trae nada raro. Sin historia no se sabe, y el aviso queda."""
    def pieza(ancho, alto):
        forma = geo.caja(80, ancho, alto, (-40, -ancho / 2, 0))
        forma = geo.booleano(forma, geo.cilindro(4, 60, (22, 6, -10)), "cortar")
        return geo.booleano(forma, geo.caja(20, 12, 10, (-10, -ancho / 2, alto - 6)), "cortar")

    def arista(forma, y):
        return next(a for a in refs.subformas(forma, "arista") if math.dist(refs.firma(a)["medio"], (0, y, 0)) < 1e-6)

    antes, despues, avisos = pieza(50, 20), pieza(200, 200), []
    ref = refs.referencia("c", arista(antes, 25), antes)
    with refs.anotar_dudas(avisos, "p", (lambda cuerpo: {"giros": [], "cortes": [], "patrones": []}) if con_historia else None):
        sub = refs.resolver(despues, ref)
    assert sub.IsSame(arista(despues, 100)) and bool(avisos) is not con_historia


def _documento(*pasos):
    """Un documento armado por la API, más una función para seguir agregando pasos."""
    s = Sesion()

    def paso(nombre, **argumentos):
        r = api.llamar(s, nombre, argumentos)
        assert r["ok"], r
        return s.doc.operaciones[-1].id if s.doc.operaciones else None

    for nombre, argumentos in pasos:
        paso(nombre, **argumentos)
    return s, paso


def test_al_cambiar_la_cantidad_la_instancia_que_cae_en_su_lugar_avisa():
    """De 4 a 8 agujeros, en el lugar del segundo (a 90°) cae otro: se lo toma, pero con aviso."""
    s, paso = _documento(("create_cylinder", dict(radius=40, height=8)))
    hoyo = paso("create_cylinder", radius=4, height=60, x=28, y=0, z=-10, operation="cut")
    patron = paso("circular_pattern", features=[hoyo], count=4)
    paso("create_cylinder", radius=8, height=60, z=-10, operation="cut")
    paso("create_box", length=20, width=10, height=60, x=0, y=40, z=-10, operation="cut")
    cuerpo, = s.doc.estado_final.cuerpos.values()
    paso("fillet", edges=f"{cuerpo.nombre}/E24", radius=1, tangent_chain=False)
    paso("edit_feature", feature=patron, params={"n": 8})
    assert "Revisá" in s.doc.resultados[-1].mensaje


def test_la_cara_exacta_en_su_posicion_no_se_pierde_por_la_vecindad():
    """Al acercar el taco al centro las caras vienen en otro orden y la vecindad señalaba otra: el agujero que no se
    movió sigue siendo el del vaciado."""
    s, paso = _documento(("create_parameter", dict(name="D", expression="20 mm")),
                         ("create_box", dict(length=60, width=40, height=10, x=0, y=-20, anchor="corner")),
                         ("create_box", dict(length=12, width=16, height=15, x="D", y=0, z=9, operation="join")),
                         ("create_cylinder", dict(radius=4, height=60, x=48, y=0, z=-10, operation="cut")))
    cuerpo, = s.doc.estado_final.cuerpos.values()
    paso("mirror", bodies=[cuerpo.nombre], plane="YZ", combine=True)
    paso("create_cylinder", radius=4, height=60, x=0, y=5, z=-10, operation="cut")
    paso("create_box", length=20, width=10, height=60, x=60, y=20, z=-10, operation="cut")
    paso("shell", body=cuerpo.nombre, faces=[f"{cuerpo.nombre}/F19"], thickness=1, tangent_chain=False)
    paso("set_parameter", name="D", expression="10 mm")
    assert s.doc.resultados[-1].estado != "error", s.doc.resultados[-1].mensaje


def _viejo_girado():
    """Placa con chaflán guardada «vieja» (sin entorno ni historia) y girada: el paso queda con «Revisá»."""
    s = _placa_con_chaflan()
    chaflan = s.doc.operaciones[-1]
    for r in _refs(chaflan.p):
        dict.pop(r, "entorno", None)
        dict.pop(r, "historia", None)
    _llamar(s, "set_parameter", name="g", expression="90 deg")
    return s, chaflan.id


def test_cambiar_un_valor_por_la_api_no_confirma_y_repite_el_aviso():
    """REF-4B: por la API nadie vio lo elegido: cambiar un valor deja el «Revisá» y la respuesta lo trae. Una arista
    elegida de nuevo sí vale sin aviso."""
    s, paso = _viejo_girado()
    dudas = lambda: _DUDA in s.doc.resultados[s.doc.indice(paso)].mensaje
    assert dudas()
    r = api.llamar(s, "edit_feature", {"feature": paso, "params": {"distancia": "2 mm"}})
    assert r["ok"] and dudas() and _DUDA in json.dumps(r, ensure_ascii=False)
    op = ops.operacion_desde_dict(s.doc.operaciones[s.doc.indice(paso)].a_dict())
    cuerpo, = s.doc.estado_en(s.doc.indice(paso)).cuerpos.values()
    op.p["aristas"] = [refs.referencia(op.p["aristas"][0]["cuerpo"], refs.subformas(cuerpo.forma, "arista")[0], cuerpo.forma)]
    s.doc.reemplazar(paso, op)
    assert not dudas()


@pytest.mark.parametrize("cual", ["tarjeta", "boceto"])
def test_aceptar_por_la_ventana_un_paso_con_aviso_lo_quita(tmp_path, monkeypatch, cual):
    """REF-4: Aceptar la tarjeta, o terminar el boceto sin cambiar nada, confirma lo que se ve: el aviso no vuelve."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    if cual == "tarjeta":
        s, paso = _viejo_girado()
    else:
        s = _placa_con_chaflan()
        cara = max(_llamar(s, "find_faces")["faces"], key=lambda f: f.get("normal", (-9,))[0])
        _llamar(s, "create_sketch", plane=cara["id"])
        paso = s.doc.operaciones[-1].id
        _llamar(s, "set_parameter", name="g", expression="90 deg")
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.doc = s.doc
        dudas = lambda: _DUDA in s.doc.resultados[s.doc.indice(paso)].mensaje
        assert dudas()
        v.editar_operacion(paso)
        app.processEvents()
        if cual == "tarjeta":
            v.panel.aceptar()
            app.processEvents()
        else:
            assert v.modo_boceto.terminar()
        assert not dudas()
        ruta = tmp_path / "aceptado.omnicad"
        proyecto.guardar(s.doc, ruta)
        doc = proyecto.abrir(ruta)
        doc.recalcular(0)
        assert _DUDA not in doc.resultados[doc.indice(paso)].mensaje
        s.doc = doc
        _llamar(s, "set_parameter", name="g", expression="180 deg")     # la pieza cambia: vuelve a avisar
        assert _DUDA in doc.resultados[doc.indice(paso)].mensaje
    finally:
        v.doc.modificado = False
        v.close()
