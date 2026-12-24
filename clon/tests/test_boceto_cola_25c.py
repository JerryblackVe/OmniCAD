# -*- coding: utf-8 -*-
"""Cola 25c de Boceto (carril Reparar): B-2055, B-1914 y B-619."""

import pytest
import test_boceto_rep_pantalla as rep
from omnicad import api, sdk
from omnicad.nucleo import contorno_giro
from omnicad.restricciones import ErrorBoceto
from omnicad.timeline import entidades as ent
from omnicad.ui import boceto_plugins

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures
_boceto, _clic = rep._boceto, rep._clic

# ------------------------------------------------------------ B-2055: en Boceto 3D, las herramientas de plugins en gris
_PUNTOS, _ACTUA = "plugin_prueba__poli", "plugin_prueba__marcar"


def _casilla_3d(v, marcada):
    v.modo_boceto.paleta.checks["boceto3d"].setChecked(marcada)


@pytest.fixture
def plugins(ventana):
    """Dos comandos de boceto de plugin: uno que se dibuja con clics y otro que actúa en el acto sobre lo elegido."""
    for nombre, puntos in ((_PUNTOS, None), (_ACTUA, 0)):
        sdk.BOCETOS[nombre] = sdk.sdk_boceto.ComandoBoceto(nombre, lambda trazo, *a: trazo.circulo((0, 20), 1), (), {},
                                                           puntos, "caja", "Prueba")
    boceto_plugins.sincronizar(ventana.modo_boceto)
    yield ventana.modo_boceto
    for nombre in (_PUNTOS, _ACTUA):
        sdk.BOCETOS.pop(nombre, None)
    boceto_plugins.sincronizar(ventana.modo_boceto)


def _estado(m, h):
    a = m.acciones[f"sk_{h}"]
    return a.isEnabled(), "No disponible en Boceto 3D" in a.toolTip()


def test_b2055_en_boceto_3d_las_herramientas_de_plugins_quedan_en_gris(ventana, plugins):
    _boceto(ventana)
    antes = plugins.acciones[f"sk_{_PUNTOS}"].toolTip()
    _casilla_3d(ventana, True)
    assert _estado(plugins, _PUNTOS) == _estado(plugins, _ACTUA) == (False, True)
    _casilla_3d(ventana, False)
    assert _estado(plugins, _PUNTOS) == (True, False) and plugins.acciones[f"sk_{_PUNTOS}"].toolTip() == antes


def test_b2055_el_plugin_que_actua_sobre_lo_2d_elegido_sigue_activo(ventana, plugins):
    lz = _boceto(ventana, preparar=lambda b: b.agregar_linea((-40, -30), (-10, -29)))
    _clic(lz, -25, -29.5)
    assert lz.seleccion
    _casilla_3d(ventana, True)
    assert _estado(plugins, _ACTUA) == (True, False) and _estado(plugins, _PUNTOS) == (False, True)
    plugins.acciones[f"sk_{_ACTUA}"].trigger()              # y de verdad actúa, sin salir del Boceto 3D
    assert len(lz.b.curvas) == 2 and lz.herramienta == "seleccionar"


def test_b2055_recargar_o_quitar_el_plugin_con_boceto_3d_puesto(ventana, plugins):
    _boceto(ventana)
    _casilla_3d(ventana, True)
    boceto_plugins.sincronizar(plugins)                     # recarga: acciones nuevas
    assert _estado(plugins, _PUNTOS) == (False, True)
    del sdk.BOCETOS[_PUNTOS]
    boceto_plugins.sincronizar(plugins)
    plugins.cancelar()                                      # al salir no busca la acción que ya no está
    assert not plugins.activo


# ------------------------------------------------------------ B-1914: un perfil giratorio que cambia se rehace
def _pedir(s, herramienta, **a):
    r = api.llamar(s, herramienta, a)
    assert r["ok"], (herramienta, r)
    return r


def _proyectar(s, modo):
    if modo == "giro":
        return _pedir(s, "project_spun_profile", axis="Z", bodies=["Cuerpo1"], sketch="S")
    return _pedir(s, "project_to_sketch", bodies=["Cuerpo1"], sketch="S")


def _escalonado(modo, otro_cuerpo=False):
    """Dos cilindros apilados (radios `r` y `d / 2`) proyectados en XZ: con r=10 y d=20 el contorno no tiene escalón."""
    s = api.Sesion()
    _pedir(s, "create_parameter", name="r", expression=10)
    _pedir(s, "create_parameter", name="d", expression=20)
    _pedir(s, "create_cylinder", height=10, radius="r")
    _pedir(s, "create_cylinder", height=10, diameter="d", z=10, operation="join")
    if otro_cuerpo:
        _pedir(s, "create_sphere", radius=4, z=40)                          # otra forma: su perfil es un arco
    _pedir(s, "create_sketch", name="S", plane="XZ")
    _proyectar(s, modo)
    return s


def _boceto_s(s):
    return _pedir(s, "get_sketch", sketch="S")["result"]


def _rectas(s):
    return {e["id"]: (e["start"], e["end"]) for e in _boceto_s(s)["entities"] if e["type"] == "line"}


def _recta(s, eje, valor, desde=0.0):
    """La recta proyectada con la coordenada `eje` (0 = x, 1 = y) en `valor`, del lado positivo (o desde `desde`)."""
    return next(i for i, (a, b) in _rectas(s).items()
                if abs(a[eje] - valor) < 1e-6 and abs(b[eje] - valor) < 1e-6 and max(a[1 - eje], b[1 - eje]) > desde)


def _acotar(s, recta, x, y):
    """Un círculo propio acotado contra `recta`; devuelve el id del círculo."""
    _pedir(s, "draw_circle", sketch="S", center_x=x, center_y=y, radius=1)
    circulo = max(e["id"] for e in _boceto_s(s)["entities"] if e["type"] == "circle")
    _pedir(s, "add_dimension", sketch="S", type="distance", entities=[recta, circulo])
    return circulo


def _cotas(s):
    return {d["entities"][1]: (d["entities"][0], d["value"]) for d in _boceto_s(s)["dimensions"]}


def _perdidas(s):
    return [p for p in _boceto_s(s)["projections"] if p["lost"]]


@pytest.mark.parametrize("modo", ["giro", "silueta"])
def test_b1914_la_proyeccion_que_cambia_se_rehace_y_las_cotas_siguen_en_su_recta(modo):
    s = _escalonado(modo)
    antes = _rectas(s)
    costado = _acotar(s, _recta(s, 0, 10), 40, 5)          # el costado y la tapa siguen estando con el escalón
    tapa = _acotar(s, _recta(s, 1, 20), 40, 32)
    valores = {c: v for c, (_r, v) in _cotas(s).items()}
    r = _pedir(s, "set_parameter", name="d", expression=12)
    assert not _perdidas(s) and not any("quitadas" in a for a in r["avisos"])
    assert _recta(s, 0, 6, desde=10)                        # el escalón nuevo
    cotas = _cotas(s)
    assert {c: v for c, (_r, v) in cotas.items()} == pytest.approx(valores)
    assert cotas[costado][0] == _recta(s, 0, 10) and cotas[tapa][0] == _recta(s, 1, 20)     # no al tramo en escuadra
    _pedir(s, "set_parameter", name="d", expression=20)
    assert _rectas(s).keys() >= antes.keys() and not _perdidas(s)


@pytest.mark.parametrize("modo", ["giro", "silueta"])
def test_b1914_la_cota_cuyo_tramo_ya_no_esta_se_quita_y_avisa_en_un_renglon(modo):
    s = _escalonado(modo)
    _acotar(s, _recta(s, 0, 10), 40, 5)
    _pedir(s, "set_parameter", name="r", expression=14)         # el costado de x=10 desaparece: ahora va en x=14
    r = _pedir(s, "set_parameter", name="d", expression=12)
    assert not _perdidas(s) and not _boceto_s(s)["dimensions"]
    assert any("cotas o restricciones quitadas: 1." in a for a in r["avisos"]), r["avisos"]


def test_b1914_relink_a_algo_que_no_proyecta_nada_no_borra_el_perfil():
    s = _escalonado("giro")
    b = next(o for o in s.doc.operaciones if o.nombre == "S").boceto.copia()
    antes = b.a_dict()
    with pytest.raises(ErrorBoceto, match="rompé el vínculo"):
        b.revincular(b.proyecciones[0]["id"], [{"tipo": "eje", "id": "Z"}], [], [])
    assert b.a_dict() == antes


def test_b1914_relink_de_un_perfil_giratorio_con_otra_forma_lo_rehace():
    s = _escalonado("giro", otro_cuerpo=True)
    _acotar(s, _recta(s, 0, 10), 40, 5)
    pid = _boceto_s(s)["projections"][0]["id"]
    r = _pedir(s, "manage_lost_projections", action="relink", projection=pid, bodies=["Cuerpo2"], sketch="S")
    assert any("quitadas: 1." in a for a in r["avisos"]), r["avisos"]
    assert not _perdidas(s) and not _boceto_s(s)["dimensions"]


def test_b1914_sin_margen_en_los_perfiles_nuevos_y_el_de_siempre_en_los_guardados(tmp_path):
    s = api.Sesion()
    _pedir(s, "create_sphere", radius=10, x=20)
    _pedir(s, "create_sketch", name="S", plane="XZ")
    _pedir(s, "project_spun_profile", axis="Z", bodies=["Cuerpo1"], sketch="S", outer_contour=False, tolerance=0.003)
    op = next(o for o in s.doc.operaciones if o.nombre == "S")
    registro, forma = op.boceto.proyecciones[0], ent.resolver(op.boceto.proyecciones[0]["refs"][0], s.doc.estado_final)
    assert registro["margen"] == 1.0
    plano = s.doc.estado_final.bocetos[op.id].plano
    giro = {"eje": ((0, 0, 0), (0, 0, 1)), "tolerancia": 0.003, "invertir": False}
    guardado, nuevo = (len(ent.proyectar_entidad(forma, plano, "giro", g)[0]) for g in (giro, {**giro, "margen": 1.0}))
    assert nuevo > guardado and len(registro["ids"]) == nuevo      # el margen cambia los tramos: hay que respetarlo
    antes = _rectas(s)
    _pedir(s, "save_document", path=str(tmp_path / "s.omnicad"))
    _pedir(s, "open_document", path=str(tmp_path / "s.omnicad"))
    assert _rectas(s) == antes and not _perdidas(s)


def test_b1914_un_perfil_guardado_antes_de_los_arcos_no_se_rehace_si_el_cuerpo_no_cambio(tmp_path, monkeypatch):
    s = api.Sesion()
    _pedir(s, "create_parameter", name="r", expression=10)
    _pedir(s, "create_sphere", radius="r", x=20)
    _pedir(s, "create_sketch", name="S", plane="XZ")
    with monkeypatch.context() as m:                                # el código de antes: rectas donde hoy hay arcos
        m.setattr(contorno_giro, "_a_arcos", lambda lineas, tol: lineas)
        _pedir(s, "project_spun_profile", axis="Z", bodies=["Cuerpo1"], sketch="S")
    del next(o for o in s.doc.operaciones if o.nombre == "S").boceto.proyecciones[0]["margen"]
    antes = _rectas(s)
    assert len(antes) > 8
    _pedir(s, "save_document", path=str(tmp_path / "s.omnicad"))
    _pedir(s, "open_document", path=str(tmp_path / "s.omnicad"))
    assert _rectas(s) == antes and _perdidas(s)                     # 0 mm y con el aviso de siempre, como en main
    _pedir(s, "set_parameter", name="r", expression=7)              # ahora sí cambió el cuerpo: se rehace
    assert not _rectas(s) and not _perdidas(s)
    assert [e["type"] for e in _boceto_s(s)["entities"]] in (["circle"], ["arc"])
