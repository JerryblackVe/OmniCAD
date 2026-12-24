"""P-540 · SDK 1.77: `sdk.a_pantalla` y `sdk.en_ventana` (de la cámara que trae el evento), y botones flotantes que crea la `vista`
del plugin cada vez que se recalcula (más de 16, uno por copia)."""
import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from omnicad import api, sdk, sdk_vista
from omnicad.ui.comandos import CATALOGO, POR_TIPO
from test_sdk_campos import _abrir, _Marca, ventana  # noqa: F401  (fixture)
from test_sdk_ejemplos import activar  # noqa: F401  (fixture)
from test_sdk_entrada import _apretar, ventana as ventana_arrastre  # noqa: F401  (fixture con un plugin que escucha el puntero)

CAMARA = {"mvp": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, -1, 0]], "ancho": 200, "alto": 100}   # mira por -Z


def test_a_pantalla_y_en_ventana_con_una_camara_a_mano():
    assert sdk.ofrece("vista_con_botones_y_pantalla")
    puntos = [(0.5, 0, -1), (-0.5, 0, -1), (0, 0, 1)]                           # el último queda detrás de la cámara
    assert sdk.a_pantalla(puntos, CAMARA) == [pytest.approx((150, 50)), pytest.approx((50, 50)), None]
    assert sdk.en_ventana(puntos, CAMARA, (100, 90), (200, 0)) == [0]           # esquinas en cualquier orden
    assert sdk.en_ventana(puntos, CAMARA, (0, 0), (200, 100)) == [0, 1]
    for mala in ({}, {**CAMARA, "mvp": [[1, 0], [0, 1]]}, {**CAMARA, "ancho": 0}, {**CAMARA, "alto": "x"}):
        with pytest.raises(ValueError, match="camara"):
            sdk.a_pantalla(puntos, mala)


def test_el_evento_trae_la_camara_y_vuelve_a_donde_se_hizo_clic(ventana_arrastre):  # noqa: F811
    visor, vistos = ventana_arrastre.visor, []
    sdk._MANEJADORES["puntero"].insert(0, ("mira", lambda doc, d: vistos.append(d)))
    clic = visor.proyectar([10, 5, 0]).toPoint()
    _apretar(visor, clic)
    d = vistos[0]
    x, y = sdk.a_pantalla([(10, 5, 0)], d["camara"])[0]
    assert (x, y) == pytest.approx((clic.x(), clic.y()), abs=1.0) and (x, y) == pytest.approx(tuple(d["pixel"]), abs=1.0)
    assert sdk.en_ventana([(10, 5, 0), (900, 900, 0)], d["camara"], (x - 5, y - 5), (x + 5, y + 5)) == [0]


def test_un_agente_manda_la_camara_en_el_evento_y_se_rechaza_la_mala():
    s = api.Sesion()
    assert api.llamar(s, "send_plugin_input", {"events": [{"tipo": "mover", "xy": [0, 0], "camara": CAMARA}]})["ok"]
    r = api.llamar(s, "send_plugin_input", {"events": [{"tipo": "mover", "xy": [0, 0], "camara": {"mvp": 1}}]})
    assert not r["ok"] and "camara" in r["mensaje"]


def _vista(n):
    def vista(valores, estado):
        return (sdk.Marcas([(i, 0, 0) for i in range(n)]),
                *[sdk.BotonVista((i * 10.0, 0, 0), f"#{i}", {"alto": i % 20 + 1}) for i in range(n)])
    return vista


@pytest.fixture
def con_vista(monkeypatch):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Marca)
    plugin.comando(_Marca, [("alto", "Alto", "deslizador", {"minimo": 1, "maximo": 20})], icono="caja", ayuda="Prueba.",
                   vista=_vista(1))
    from omnicad.timeline.operaciones import TIPOS_OPERACION
    monkeypatch.setitem(TIPOS_OPERACION, _Marca.TIPO, _Marca)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Marca.TIPO, sdk._validar_comandos(plugin)[_Marca.TIPO])
    monkeypatch.setattr(_Marca, "PARAMS", {"alto": 5})

    def usar(n):
        monkeypatch.setitem(sdk.VISTAS, _Marca.TIPO, _vista(n))
    return usar


def test_la_vista_crea_botones_flotantes_que_escriben_la_tarjeta_y_se_rehacen(ventana, monkeypatch, con_vista):  # noqa: F811
    con_vista(40)                                                   # más que los 16 controles fijos
    panel = _abrir(ventana, monkeypatch, _Marca.TIPO)
    monkeypatch.setitem(POR_TIPO, _Marca.TIPO, CATALOGO[_Marca.TIPO])
    controles = panel.comando._en_vista
    assert len(controles._dinamicos) == 40
    boton = next(w for b, caja in controles._dinamicos if b.texto == "#7" for w in caja.findChildren(QPushButton))
    boton.click()
    QApplication.processEvents()
    assert panel.valores["alto"] == 8                               # 7 % 20 + 1
    otros = [id(c) for _b, c in controles._dinamicos]
    panel.set_valor("alto", 9)                                      # los mismos botones: no se rehacen ni se pierde un clic
    QApplication.processEvents()
    assert [id(c) for _b, c in controles._dinamicos] == otros
    con_vista(3)
    panel.set_valor("alto", 10)
    QApplication.processEvents()
    assert len(controles._dinamicos) == 3


def test_botones_de_mas_o_mal_armados_dan_un_aviso_y_la_tarjeta_sigue(ventana, monkeypatch, con_vista):  # noqa: F811
    con_vista(sdk_vista.TOPE_BOTONES_DINAMICOS + 1)
    panel = _abrir(ventana, monkeypatch, _Marca.TIPO)
    assert panel.comando._en_vista._dinamicos == []
    assert panel.comando._en_vista._aviso.startswith("⚠ Vista del plugin: Demasiados botones")
    for malo, falta in ((sdk.BotonVista("alto", "x", {"alto": 1}), "flota en un punto"), (sdk.BotonVista((0, 0, 0), "", {"alto": 1}), "texto"),
                        (sdk.BotonVista((0, 0, 0), "x", {}), "poner")):
        with pytest.raises(ValueError, match=falta):
            sdk_vista.separar_botones([malo])


def test_b2122_un_texto_largo_se_corta_y_no_tira_la_vista():
    largo = sdk.BotonVista((0, 0, 0), "Una copia con un nombre muy largo de verdad", {"alto": 1})
    marca = sdk_vista.Marcas(((0, 0, 0),))
    botones, dibujos = sdk_vista.separar_botones([marca, largo])
    assert len(botones[0].texto) == 30 and botones[0].texto.endswith("…") and dibujos == (marca,)
