"""P-573 (SDK 1.81): anotaciones sobre la vista. Color libre, `alfa`, rótulo con letra y fondo, capas fijas, `simplificar_trazo` y
`rayo_contra_cuerpos`, con el ejemplo 24_anotar instalado de verdad (por la API y por la ventana)."""
import math
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api, sdk, sdk_vista  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.timeline.operaciones import OpPrimitiva  # noqa: E402
from omnicad.ui import vista_plugins  # noqa: E402
from test_sdk_ejemplos import _llamar, activar  # noqa: E402, F401 (activar es el fixture)

ABAJO = [0.0, 0.0, -1.0]
NOTAS, VIVO = "plugin_anotar__notas", "plugin_anotar__vivo"


def _rayo(x, y):
    return [[x, y, 100.0], ABAJO]


def _caja(doc):
    """Una caja de 20 × 20 × 20 centrada en x, y y apoyada en z = 0 (su cara de arriba está a z = 20)."""
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="20 mm", largo="20 mm", alto="20 mm", x="-10 mm", y="-10 mm"))
    return doc


# ------------------------------------------------------------ 1. color libre
def test_color_libre_ademas_de_los_del_tema():
    assert sdk.ofrece("color_libre_en_dibujos")
    for bueno in ("acento", "guia", "#FFD400", "#e53935", "#000000"):
        assert sdk_vista.validar((sdk.Marcas([(0, 0, 0)], color=bueno),))
    for malo in ("#FFF", "#GGGGGG", "FFD400", "rojo", "#FFD40000", "", 123, None):
        with pytest.raises(ValueError, match="Color desconocido"):
            sdk_vista.validar((sdk.Marcas([(0, 0, 0)], color=malo),))
    capas = vista_plugins.capas_de_visor(sdk_vista.primitivas((sdk.Marcas([(0, 0, 0)], color="#FF8000"),))[0])
    assert capas[0][2] == pytest.approx((1.0, 128 / 255, 0.0))


# ------------------------------------------------------------ 2. alfa
def test_alfa_en_lineas_marcas_flechas_y_circunferencias():
    assert sdk.ofrece("dibujos_con_alfa")
    dibujos = (sdk.Polilinea([(0, 0, 0), (1, 0, 0)], alfa=0.35), sdk.Marcas([(0, 0, 0)], alfa=0.5),
               sdk.Vector((0, 0, 0), (5, 0, 0), alfa=0.2), sdk.Circunferencia((0, 0, 0), 3, alfa=0.9),
               sdk.Polilinea([(0, 0, 0), (1, 0, 0)]))
    capas = sdk_vista.primitivas(dibujos)[0]
    assert [c[-1] for c in capas[:4]] == [0.35, 0.5, 0.2, 0.9] and len(capas[4]) == 4      # sin alfa: igual que antes
    visor = vista_plugins.capas_de_visor(capas)
    assert len(visor[0][2]) == 4 and visor[0][2][3] == 0.35 and len(visor[4][2]) == 3        # el visor lee el cuarto valor
    assert dibujos[0].a_dict()["alfa"] == 0.35
    for malo in (0, -0.1, 1.5, "x", None):
        with pytest.raises(ValueError, match="alfa"):
            sdk_vista.validar((sdk.Polilinea([(0, 0, 0), (1, 0, 0)], alfa=malo),))
    with pytest.raises(ValueError, match="alfa"):
        sdk_vista.validar((sdk.Relleno([(0, 0, 0), (1, 0, 0), (0, 1, 0)], alfa=2),))      # el tope vale para todos


# ------------------------------------------------------------ 3. rótulo con letra y fondo
def test_rotulo_con_letra_y_fondo():
    assert sdk.ofrece("rotulo_con_letra_y_fondo")
    simple = sdk_vista.primitivas((sdk.Rotulo((1, 2, 3), "hola"),))[1]
    assert simple == [((1.0, 2.0, 3.0), "hola")]                                       # como siempre
    con = sdk_vista.primitivas((sdk.Rotulo((1, 2, 3), "hola", letra=24, fondo="#112233", color="#FF0000"),))[1][0]
    assert con[2] == {"color": "#FF0000", "letra": 24, "fondo": "#112233"}
    qss = vista_plugins._qss_rotulo(con[2])
    assert "color: #FF0000" in qss and "font-size: 24px" in qss and "background: #112233" in qss
    assert "background: transparent" in vista_plugins._qss_rotulo({"color": "ok", "letra": 0, "fondo": "ninguno"})
    for malo in ({"letra": 7}, {"letra": 97}, {"letra": "x"}, {"fondo": "rojo"}, {"fondo": 5}):
        with pytest.raises(ValueError, match="letra|fondo"):
            sdk_vista.validar((sdk.Rotulo((0, 0, 0), "x", **malo),))
    sdk_vista.validar((sdk.Rotulo((10, -10), "x", pantalla=True, letra=12, fondo="aviso"),))


def test_el_rotulo_se_ve_con_su_letra_y_su_fondo_en_la_vista_y_en_la_pantalla():
    from PySide6.QtWidgets import QApplication, QLabel
    from omnicad.ui.visor3d import Visor3D
    app = QApplication.instance() or QApplication([])
    visor = Visor3D()
    visor.resize(400, 300)
    vista_plugins.pintar(visor, "a", (sdk.Rotulo((0, 0, 0), "nota", letra=30, fondo="ninguno", color="#00FF00"),
                                      sdk.Rotulo((0, 0, 0), "normal"),
                                      sdk.Rotulo((20, 20), "fija", pantalla=True, letra=18, fondo="#101010")))
    etiquetas = {e.text(): e for _p, e in visor._etiquetas["a"]}
    assert "font-size: 30px" in etiquetas["nota"].styleSheet() and "background: transparent" in etiquetas["nota"].styleSheet()
    assert "font-size" not in etiquetas["normal"].styleSheet()
    visor.refrescar_apariencia()                                                        # al cambiar el tema conserva el estilo
    assert "font-size: 30px" in etiquetas["nota"].styleSheet()
    fija = next(e for e in visor._vidrio_plugins.findChildren(QLabel) if e.text() == "fija")
    assert "font-size: 18px" in fija.styleSheet() and "background: #101010" in fija.styleSheet()
    vista_plugins.pintar(visor, "a", ())
    visor.deleteLater()
    app.processEvents()


# ------------------------------------------------------------ 4. capas fijas, tope y trazo simplificado
def test_una_capa_fija_sobrevive_al_cambio_de_diseno_y_la_normal_no():
    assert sdk.ofrece("capas_fijas") and sdk.ofrece("trazo_simplificado")
    doc = Documento()
    dibujos = (sdk.Marcas([(0, 0, 0)]),)
    sdk_vista.poner_capa(doc, "viva", dibujos, fija=True)
    sdk_vista.poner_capa(doc, "normal", dibujos)
    _caja(doc)                                                                          # cambia el diseño
    assert set(sdk_vista.capas(doc)) == {"viva"}
    sdk_vista.poner_capa(doc, "viva", dibujos)                                          # puesta sin `fija`: vuelve a seguir al diseño
    _caja(doc)
    assert not sdk_vista.capas(doc)
    sdk_vista.poner_capa(doc, "viva", dibujos, fija=True)
    sdk_vista.poner_capa(doc, "normal", dibujos)
    assert sdk_vista.quitar_capas(doc, fijas=False) == 1 and set(sdk_vista.capas(doc)) == {"viva"}   # «Quitar dibujos» no la toca
    assert sdk_vista.quitar_capas(doc) == 1 and not sdk_vista.capas(doc)


def test_el_tope_de_puntos_sube_y_sigue_habiendo_tope():
    assert sdk_vista.TOPE_PUNTOS == 50000
    largo = [(float(i), math.sin(i / 50) * 10, 0.0) for i in range(sdk_vista.TOPE_PUNTOS)]
    t = time.perf_counter()
    capas = sdk_vista.primitivas((sdk.Polilinea(largo, ancho=3),))[0]
    assert len(capas[0][1]) == 2 * (len(largo) - 1) and time.perf_counter() - t < 2.0
    with pytest.raises(ValueError, match="Demasiados puntos"):
        sdk_vista.validar((sdk.Polilinea(largo + largo[:2]),))


def test_simplificar_trazo():
    recta = [(float(i), 0.0) for i in range(100)]
    assert sdk.simplificar_trazo(recta, 0.5) == [(0.0, 0.0), (99.0, 0.0)]               # sobran todos menos las puntas
    esquina = [(0, 0), (5, 0), (10, 0), (10, 5), (10, 10)]
    assert sdk.simplificar_trazo(esquina, 0.1) == [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]   # la esquina se conserva
    ruido = [(float(i), 0.2 * (-1) ** i) for i in range(50)]
    assert len(sdk.simplificar_trazo(ruido, 0.5)) == 2 and len(sdk.simplificar_trazo(ruido, 0.05)) == 50
    assert sdk.simplificar_trazo([(1, 2, 3), (4, 5, 6)], 1) == [(1.0, 2.0, 3.0), (4.0, 5.0, 6.0)]
    assert sdk.simplificar_trazo([(1, 2)], 1) == [(1.0, 2.0)]
    circulo = [(math.cos(t / 20), math.sin(t / 20), t / 50) for t in range(300)]        # 3D; sin puntos repetidos al cerrar
    simple = sdk.simplificar_trazo(circulo, 0.05)
    assert 8 < len(simple) < 150 and simple[0] == tuple(circulo[0]) and simple[-1] == tuple(circulo[-1])
    vuelta = [(0, 0), (4, 0), (0, 0)]                                                   # extremos iguales: no divide por cero
    assert sdk.simplificar_trazo(vuelta, 1) == [(0.0, 0.0), (4.0, 0.0), (0.0, 0.0)]
    for malo in ([], [(0, 0, 0, 0)], [(0, float("nan"))], "xy", None):
        with pytest.raises(ValueError, match="simplificar_trazo"):
            sdk.simplificar_trazo(malo, 1)
    for tolerancia in (-1, float("inf"), "x"):
        with pytest.raises(ValueError, match="simplificar_trazo"):
            sdk.simplificar_trazo([(0, 0), (1, 1)], tolerancia)


def test_simplificar_trazo_tope_de_puntos_corta_el_peor_caso():
    """Informe Fable 4, S1: una sierra de amplitud creciente con tolerancia 0 pela un punto por corte (cuadrático): 100 000
    puntos colgaban 159 s. Pasado el tope se rechaza al toque; en el tope, el peor caso queda en pocos segundos."""
    n = sdk_vista.TOPE_PUNTOS_TRAZO
    sierra = [[float(i), float(i) * (-1) ** i] for i in range(10 * n)]
    t0 = time.perf_counter()
    with pytest.raises(ValueError, match="simplificar_trazo.*10000"):
        sdk.simplificar_trazo(sierra, 0)
    r = api.llamar(api.Sesion(), "simplify_stroke", {"points": sierra, "tolerance": 0})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"
    assert time.perf_counter() - t0 < 2
    t0 = time.perf_counter()
    assert len(sdk.simplificar_trazo(sierra[:n], 0)) == n                    # en el tope entra, y es el peor caso
    assert time.perf_counter() - t0 < 6


# ------------------------------------------------------------ 5. rayo contra cuerpos
def test_rayo_contra_cuerpos():
    assert sdk.ofrece("rayo_contra_cuerpos")
    doc = _caja(Documento())
    cuerpo = next(iter(doc.estado_final.cuerpos))
    golpe = sdk.rayo_contra_cuerpos(doc, _rayo(0, 0))
    assert golpe["cuerpo"] == cuerpo and golpe["punto"] == pytest.approx([0, 0, 20]) and golpe["distancia"] == pytest.approx(80)
    lateral = sdk.rayo_contra_cuerpos(doc, [[-100, 0, 10], [5, 0, 0]])                  # la dirección no hace falta unitaria
    assert lateral["punto"] == pytest.approx([-10, 0, 10]) and lateral["distancia"] == pytest.approx(90)
    assert sdk.rayo_contra_cuerpos(doc, _rayo(50, 50)) is None                          # al lado de la caja
    assert sdk.rayo_contra_cuerpos(Documento(), _rayo(0, 0)) is None                    # sin cuerpos
    for malo in (None, [[0, 0, 0]], [[0, 0, 0], [0, 0, 0]], [[0, 0, 0], [float("nan"), 0, 1]], [[0, 0], [0, 1]]):
        with pytest.raises(ValueError, match="rayo_contra_cuerpos"):
            sdk.rayo_contra_cuerpos(doc, malo)


def test_dos_cuerpos_gana_el_mas_cercano():
    doc = _caja(Documento())
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10 mm", largo="10 mm", alto="10 mm", x="-5 mm", y="-5 mm",
                            z="40 mm"))
    ids = list(doc.estado_final.cuerpos)
    assert len(ids) == 2
    golpe = sdk.rayo_contra_cuerpos(doc, _rayo(0, 0))
    assert golpe["cuerpo"] == ids[1] and golpe["punto"][2] == pytest.approx(50) and golpe["distancia"] == pytest.approx(50)
    assert sdk.rayo_contra_cuerpos(doc, _rayo(8, 0))["cuerpo"] == ids[0]                # afuera de la caja de arriba


# ------------------------------------------------------------ MCP y CLI
def test_herramientas_de_agente():
    s = api.Sesion()
    s.doc = _caja(s.doc)
    r = api.llamar(s, "ray_hit_bodies", {"origin": [0, 0, 100], "direction": [0, 0, -2]})["result"]
    assert r["hit"] and r["point"] == pytest.approx([0, 0, 20]) and r["distance"] == pytest.approx(80) and r["body"]
    assert api.llamar(s, "ray_hit_bodies", {"origin": [90, 0, 100], "direction": [0, 0, -1]})["result"] == {"hit": False}
    malo = api.llamar(s, "ray_hit_bodies", {"origin": [0, 0, 100], "direction": [0, 0, 0]})
    assert not malo["ok"] and malo["error_kind"] == "INVALID_ARGUMENTS" and "rayo_contra_cuerpos" in malo["mensaje"]
    r = api.llamar(s, "simplify_stroke", {"points": [[i, 0] for i in range(10)], "tolerance": 0.1})["result"]
    assert r == {"points": [[0.0, 0.0], [9.0, 0.0]], "before": 10, "after": 2}
    assert not api.llamar(s, "simplify_stroke", {"points": [], "tolerance": 1})["ok"]
    caps = api.llamar(s, "get_plugin_capabilities", {})["result"]
    assert "rayo_contra_cuerpos" in str(caps)


# ------------------------------------------------------------ el ejemplo, de punta a punta
def _eventos(*pasos):
    return [{"tipo": t, "rayo": _rayo(x, y), "boton": "izquierdo", "donde": "vista", "mm_por_pixel": 0.5} for t, x, y in pasos]


def test_el_ejemplo_dibuja_pincel_resaltador_flecha_y_texto(activar):  # noqa: F811
    activar("24_anotar")
    s = api.Sesion()
    s.doc = _caja(s.doc)
    antes = len(s.doc.operaciones)
    _llamar(s, "plugin_anotar__anotar", values={"herramienta": "pincel", "texto": "Nota"})
    trazo = [("presionar", 0, 0)] + [("arrastrar", i / 2, math.sin(i / 3)) for i in range(1, 60)] + [("soltar", 30, 0)]
    r = _llamar(s, "send_plugin_input", events=_eventos(*trazo))
    assert all(e["claimed"] for e in r["events"]) and NOTAS in r["layers"]
    pincel = sdk_vista.capas(s.doc)[NOTAS][0]
    assert pincel.color == "#E53935" and 2 <= len(pincel.puntos) < 60                   # simplificado
    assert all(p[2] == pytest.approx(20) for p in pincel.puntos)                        # apoyado en la cara de arriba de la caja
    for herramienta, texto in (("resaltador", "x"), ("flecha", "x"), ("texto", "Aca")):
        _llamar(s, "plugin_anotar__anotar", values={"herramienta": herramienta, "texto": texto})
        _llamar(s, "send_plugin_input", events=_eventos(("presionar", -5, -5), ("arrastrar", 0, 0), ("arrastrar", 5, 5),
                                                         ("soltar", 5, 5)))
    resaltador, flecha, texto = sdk_vista.capas(s.doc)[NOTAS][1:]
    assert isinstance(resaltador, sdk.Polilinea) and resaltador.alfa == 0.35 and resaltador.color == "#FFD400"
    assert isinstance(flecha, sdk.Vector) and flecha.color == "#1E88E5" and flecha.desde == pytest.approx((-5, -5, 20))
    assert isinstance(texto, sdk.Rotulo) and texto.texto == "Aca" and texto.letra == 20 and texto.fondo == "ninguno"
    overlays = _llamar(s, "get_plugin_overlays")["layers"]
    assert [d["tipo"] for d in next(c for c in overlays if c["name"] == NOTAS)["drawings"]] == [
        "Polilinea", "Polilinea", "Vector", "Rotulo"]
    # fija: un paso nuevo del diseño no las quita; borrar las quita
    s.doc.agregar(OpPrimitiva(s.doc.nuevo_id(), forma="caja", ancho="5 mm", largo="5 mm", alto="5 mm"))
    assert len(s.doc.operaciones) == antes + 1 and len(sdk_vista.capas(s.doc)[NOTAS]) == 4
    _llamar(s, "plugin_anotar__borrar")
    assert NOTAS not in sdk_vista.capas(s.doc) and VIVO not in sdk_vista.capas(s.doc)


def test_el_ejemplo_sin_cuerpo_bajo_el_mouse_usa_la_ultima_profundidad_y_esc_cancela(activar):  # noqa: F811
    activar("24_anotar")
    s = api.Sesion()
    _llamar(s, "plugin_anotar__anotar", values={"herramienta": "flecha", "texto": "x"})
    r = _llamar(s, "send_plugin_input", events=_eventos(("presionar", 0, 0), ("arrastrar", 10, 0), ("soltar", 10, 0)))
    flecha = sdk_vista.capas(s.doc)[NOTAS][0]
    assert flecha.desde == pytest.approx((0, 0, 100 - 200)) and flecha.hasta == pytest.approx((10, 0, -100))   # 200 mm de la cámara
    assert all(e["claimed"] for e in r["events"])
    r = _llamar(s, "send_plugin_input", events=_eventos(("presionar", 0, 0), ("arrastrar", 10, 10)) + [{"tecla": "Esc"}])
    assert len(sdk_vista.capas(s.doc)[NOTAS]) == 1 and VIVO not in sdk_vista.capas(s.doc)
    _llamar(s, "plugin_anotar__borrar")
    r = _llamar(s, "send_plugin_input", events=_eventos(("presionar", 0, 0)))
    assert r["events"][0]["claimed"] is False                                           # sin herramienta, el mouse es de OmniCAD


# ------------------------------------------------- plugin aislado: el puente lleva `fija` y el rayo
def test_el_puente_del_plugin_aislado_pasa_fija_y_corta_el_rayo(tmp_path):
    from omnicad import sdk_proceso
    anfitrion = sdk_proceso.Anfitrion("x", tmp_path, ("lee",))
    doc = _caja(Documento())
    anfitrion.asas[1] = doc
    pedidos = []
    anfitrion.plugin = type("P", (), {"mostrar": lambda self, d, nombre, dibujos, fija=False: pedidos.append((nombre, fija))})()
    anfitrion._servir("mostrar", {"h": 1, "nombre": "notas", "d": [], "fija": True})
    anfitrion._servir("mostrar", {"h": 1, "nombre": "otra", "d": []})
    assert pedidos == [("notas", True), ("otra", False)]
    golpe = anfitrion._servir("rayo", {"h": 1, "r": _rayo(0, 0)})
    assert golpe["distancia"] == pytest.approx(80.0) and golpe["punto"][2] == pytest.approx(20.0)
    sin_permiso = sdk_proceso.Anfitrion("y", tmp_path, ())
    sin_permiso.asas[1] = doc
    with pytest.raises(sdk_proceso.PermisoDenegado):
        sin_permiso._servir("rayo", {"h": 1, "r": _rayo(0, 0)})
