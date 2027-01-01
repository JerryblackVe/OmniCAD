"""P-ANOTACIONES: el plugin de fábrica «Anotaciones» se instala y activa solo, dibuja con las 4 herramientas
(pincel, resaltador, flecha, texto) con color y grosor, y los trazos vuelven al reabrir el archivo (plugin.datos)."""
import json
import math
import os
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api, sdk, sdk_fabrica, sdk_proceso, sdk_vista  # noqa: E402
from omnicad.api import registro  # noqa: E402
from omnicad.nucleo import aislado  # noqa: E402
from omnicad.timeline import operaciones  # noqa: E402
from omnicad.timeline.documento import ErrorDocumento  # noqa: E402
from omnicad.timeline.operaciones import OpPrimitiva  # noqa: E402
from test_sdk_ejemplos import _llamar  # noqa: E402

NOTAS = "plugin_anotaciones__notas"
MODO = "plugin_anotaciones__modo"
PLANO = "plugin_anotaciones__plano"
VIVO = "plugin_anotaciones__vivo"
ABAJO = [0.0, 0.0, -1.0]


def _plugins_limpios(monkeypatch):
    """Estado de `sdk` como al arrancar, igual que la fixture `activar` de test_sdk_ejemplos (B-1221): cargar un
    plugin aislado en esta prueba sin que dependa de qué haya cargado otra."""
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("SIGUIENTES", {}), ("CARGADOS", {}),
                          ("ERRORES_CARGA", {}), ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.setattr(aislado, "UMBRAL_COSTO_AISLAR_S", float("inf"))   # que no vaya a un proceso sin la carpeta temporal
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)


def _sacar_plugin(nombre):
    """Quita el plugin cargado en la prueba del catálogo, de los tipos de operación y de `sys.modules`."""
    prefijo = f"plugin_{nombre}__"
    for tabla in (registro._CATALOGO, operaciones.TIPOS_OPERACION):
        for clave in [c for c in tabla if c.startswith(prefijo)]:
            del tabla[clave]
    sys.modules.pop(f"omnicad_plugin_{nombre}", None)


@pytest.fixture
def cargar(monkeypatch, tmp_path):
    """La fábrica instala y activa «anotaciones» solo; acá se carga ese plugin (aislado, como en la app)."""
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    _plugins_limpios(monkeypatch)
    monkeypatch.delenv("OMNICAD_SIN_FABRICA", raising=False)   # acá sí: se prueba que la fábrica se instala sola
    puestos = sdk_fabrica.aprovisionar()
    assert "anotaciones" in puestos and "anotaciones" in sdk.autorizados()
    assert sdk_fabrica.instalada_es_de_fabrica("anotaciones")
    sdk.guardar_autorizados(("anotaciones",))          # se carga solo este, como de paso en las pruebas
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert sdk.ERRORES_CARGA == {} and set(sdk.CARGADOS) == {"anotaciones"}
    yield tmp_path
    _sacar_plugin("anotaciones")


def _drenar():
    """Recoge lo que el plugin aislado contestó tarde (pasó `TOPE_VISTA`), como lo hace la ventana."""
    for _ in range(100):
        if not sdk_proceso.esperando():
            break
        time.sleep(0.1)


def _caja(sesion):
    sesion.doc.agregar(OpPrimitiva(sesion.doc.nuevo_id(), forma="caja", ancho="20 mm", largo="20 mm", alto="20 mm",
                                   x="-10 mm", y="-10 mm"))
    return sesion


def _eventos(*pasos):
    return [{"tipo": t, "rayo": [[x, y, 100.0], ABAJO], "boton": "izquierdo", "donde": "vista",
             "mm_por_pixel": 0.5} for t, x, y in pasos]


def _trazos(sesion):
    return sesion.doc.datos_de_plugin("anotaciones").get("trazos", [])


def _anotar(sesion, herramienta, texto, color, grosor, **extra):
    """La acción Anotar (síncrona): al entrar drena el guardado tardío del trazo anterior del proceso aislado.
    Los campos que la tarjeta no muestra (texto si no es la herramienta Texto, desplazamiento si no es modo
    plano) no se mandan: el registro los rechaza si difieren del valor de fábrica."""
    valores = {"herramienta": herramienta, "color": color, "grosor": grosor,
               "texto": texto if herramienta == "texto" else "Nota"}
    if herramienta == "texto":      # el grosor no se ve con Texto: el tamaño va en «letra»
        valores["letra"] = max(8, min(96, valores.pop("grosor") * 7))
    valores.update(extra)
    return _llamar(sesion, "plugin_anotaciones__anotar", values=valores)["result"]


def test_las_cuatro_herramientas_dibujan_con_color_y_grosor_y_se_guardan(cargar):
    s = _caja(api.Sesion())
    trazo = [("presionar", 0, 0)] + [("arrastrar", i / 2, math.sin(i / 3)) for i in range(1, 60)] + [("soltar", 30, 0)]
    assert _anotar(s, "pincel", "Nota", "#FF0000", 5) == {"tool": "pincel", "notes": 0, "color": "#FF0000",
                                                          "thickness": 5, "mode": "libre",
                                                           "offset_mm": 0.0, "removed": 0}
    r = _llamar(s, "send_plugin_input", events=_eventos(*trazo))
    assert all(e["claimed"] for e in r["events"]) and NOTAS in r["layers"]
    assert _anotar(s, "pincel", "Nota", "#FF0000", 5)["notes"] == 1
    assert [t["tipo"] for t in _trazos(s)] == ["pincel"]
    pincel = sdk_vista.capas(s.doc)[NOTAS][0]
    assert isinstance(pincel, sdk.Polilinea) and pincel.color == "#FF0000" and pincel.ancho == 5
    assert 2 <= len(pincel.puntos) < 60 and all(p[2] == pytest.approx(20) for p in pincel.puntos)
    esperados = 1
    for herramienta, color, grosor, texto in (("resaltador", "#00FF00", 2, "x"), ("flecha", "#0000FF", 4, "x"),
                                             ("texto", "#123456", 3, "Acá")):
        esperados += 1
        r = _anotar(s, herramienta, texto, color, grosor)
        assert r["tool"] == herramienta and r["color"] == color and r["thickness"] == grosor
        assert r["notes"] == esperados - 1 and len(_trazos(s)) == esperados - 1
        if herramienta == "texto":
            pasos = (("presionar", -5, -5), ("soltar", -5, -5))          # el texto va con un clic en su lugar
        else:
            pasos = (("presionar", -5, -5), ("arrastrar", 0, 0), ("arrastrar", 5, 5), ("soltar", 5, 5))
        _llamar(s, "send_plugin_input", events=_eventos(*pasos))
    assert _anotar(s, "pincel", "Nota", "#FF0000", 3)["notes"] == 4
    dibujos = sdk_vista.capas(s.doc)[NOTAS]
    assert len(dibujos) == 4
    resaltador, flecha, texto = dibujos[1:]
    assert isinstance(resaltador, sdk.Polilinea) and resaltador.alfa == 0.35 and resaltador.ancho == 12
    assert resaltador.color == "#00FF00"
    assert isinstance(flecha, sdk.Vector) and flecha.color == "#0000FF" and flecha.ancho == 4
    assert flecha.desde == pytest.approx((-5, -5, 20)) and flecha.hasta == pytest.approx((5, 5, 20))
    assert isinstance(texto, sdk.Rotulo) and texto.texto == "Acá" and texto.color == "#123456" and texto.letra == 21
    assert texto.punto == pytest.approx((-5, -5, 20))
    guardados = _trazos(s)
    assert [t["tipo"] for t in guardados] == ["pincel", "resaltador", "flecha", "texto"]
    assert guardados[3]["texto"] == "Acá" and guardados[1]["alfa"] == 0.35


def test_reabrir_el_archivo_devuelve_los_trazos(cargar, tmp_path):
    s = _caja(api.Sesion())
    _anotar(s, "flecha", "x", "#112233", 3)
    _llamar(s, "send_plugin_input", events=_eventos(("presionar", -5, -5), ("arrastrar", 5, 5), ("soltar", 5, 5)))
    assert _anotar(s, "texto", "Hola", "#112233", 2)["notes"] == 1
    assert [t["tipo"] for t in _trazos(s)] == ["flecha"]
    _llamar(s, "send_plugin_input", events=_eventos(("presionar", 0, 0), ("soltar", 0, 0)))
    assert _anotar(s, "pincel", "x", "#FF0000", 3)["notes"] == 2
    assert [t["tipo"] for t in _trazos(s)] == ["flecha", "texto"]
    ruta = str(tmp_path / "pieza.omnicad")
    _llamar(s, "save_document", path=ruta)
    s2 = api.Sesion()
    _llamar(s2, "open_document", path=ruta)
    _drenar()
    assert [type(d).__name__ for d in sdk_vista.capas(s2.doc)[NOTAS]] == ["Vector", "Rotulo"]   # se ven sin tocar nada
    assert [t["tipo"] for t in _trazos(s2)] == ["flecha", "texto"]       # guardados en el archivo
    assert _trazos(s2)[1]["texto"] == "Hola"
    assert _anotar(s2, "pincel", "x", "#FF0000", 3)["notes"] == 2         # y vuelven a la vista
    dibujos = sdk_vista.capas(s2.doc)[NOTAS]
    assert [type(d).__name__ for d in dibujos] == ["Vector", "Rotulo"] and dibujos[1].texto == "Hola"


def test_borrar_todo_y_deshacer_lo_trae_de_vuelta(cargar):
    s = _caja(api.Sesion())
    _anotar(s, "flecha", "x", "#FF0000", 3)
    for _ in (1, 2, 3):
        _llamar(s, "send_plugin_input", events=_eventos(("presionar", -5, 0), ("arrastrar", 5, 0), ("soltar", 5, 0)))
    r = _anotar(s, "flecha", "x", "#FF0000", 3, boton="borrar")
    assert (r["removed"], r["notes"], r["tool"]) == (3, 0, "flecha") and _trazos(s) == []
    assert s.doc.datos_de_plugin("anotaciones") == {} and NOTAS not in sdk_vista.capas(s.doc)
    pasos = len(s.doc._deshacer)
    assert _anotar(s, "flecha", "x", "#00FF00", 8, boton="borrar")["removed"] == 0
    assert len(s.doc._deshacer) == pasos                     # sin trazos (o cambiando el color) no deja paso
    s.doc.deshacer()
    assert _anotar(s, "flecha", "x", "#FF0000", 3)["notes"] == 3 and len(sdk_vista.capas(s.doc)[NOTAS]) == 3
    _llamar(s, "send_plugin_input", events=_eventos(("presionar", -5, 0), ("arrastrar", 5, 0), ("soltar", 5, 0)))
    assert _anotar(s, "flecha", "x", "#FF0000", 3)["notes"] == 4     # después de borrar y volver se sigue dibujando


def test_borrar_y_deshacer_guardan_sin_un_gesto_en_el_medio(cargar, tmp_path):
    """SDK 1.82: abrir un archivo (`documento_abierto`) o Ctrl+Z (`cambio_deshecho`) y después una acción que guarda: el
    último evento no puede heredarse a la acción (antes fallaba con INTERNAL_ERROR)."""
    s = _caja(api.Sesion())
    _anotar(s, "flecha", "x", "#112233", 3)
    for _ in (1, 2):
        _llamar(s, "send_plugin_input", events=_eventos(("presionar", -5, -5), ("arrastrar", 5, 5), ("soltar", 5, 5)))
    ruta = str(tmp_path / "pieza.omnicad")
    _llamar(s, "save_document", path=ruta)
    _llamar(s, "undo")                                                    # cambio_deshecho
    r = _anotar(s, "flecha", "x", "#112233", 3, boton="borrar")
    assert (r["removed"], r["notes"]) == (1, 0)
    s2 = api.Sesion()
    _llamar(s2, "open_document", path=ruta)                               # documento_abierto
    assert _anotar(s2, "flecha", "x", "#112233", 3, boton="borrar")["removed"] == 2 and _trazos(s2) == []


def test_un_archivo_con_trazos_rotos_carga_solo_los_validos(cargar):
    s = _caja(api.Sesion())
    s.doc.fijar_datos_de_plugin("anotaciones", {"trazos": [
        {"tipo": "pincel", "puntos": [[0, 0, 20], [5, 5, 20]], "ancho": 999, "color": "#FF0000"},      # ancho imposible
        {"tipo": "flecha", "desde": [0, 0, 20], "hasta": [5, 5, 20], "ancho": 3, "color": "#112233"},  # válido
        {"tipo": "texto", "punto": [0, 0, "x"], "texto": "Hola", "letra": 20, "color": "#112233"},     # punto roto
    ]})
    assert _anotar(s, "pincel", "x", "#FF0000", 3)["notes"] == 1
    assert [type(d).__name__ for d in sdk_vista.capas(s.doc)[NOTAS]] == ["Vector"]


def test_ctrl_z_quita_el_trazo_de_la_vista_y_del_archivo(cargar):
    s = _caja(api.Sesion())
    _anotar(s, "flecha", "x", "#112233", 3)
    _llamar(s, "send_plugin_input", events=_eventos(("presionar", -5, -5), ("arrastrar", 5, 5), ("soltar", 5, 5)))
    assert _anotar(s, "pincel", "x", "#FF0000", 3)["notes"] == 1
    s.doc.deshacer()                                        # el guardado del trazo es un paso de deshacer
    assert _anotar(s, "pincel", "x", "#FF0000", 3)["notes"] == 0
    assert _trazos(s) == [] and NOTAS not in sdk_vista.capas(s.doc)


def test_al_llegar_al_tope_el_trazo_no_entra_y_avisa_en_un_renglon(cargar):
    s = _caja(api.Sesion())
    flecha = {"tipo": "flecha", "desde": [0, 0, 20], "hasta": [5, 5, 20], "ancho": 3, "color": "#112233"}
    s.doc.fijar_datos_de_plugin("anotaciones", {"trazos": [flecha] * sdk_vista.TOPE_DIBUJOS})
    assert _anotar(s, "flecha", "x", "#112233", 3)["notes"] == sdk_vista.TOPE_DIBUJOS
    _llamar(s, "send_plugin_input", events=_eventos(("presionar", -5, -5), ("arrastrar", 5, 5), ("soltar", 5, 5)))
    assert len(_trazos(s)) == sdk_vista.TOPE_DIBUJOS                      # el de más no se guardó
    aviso = sdk_vista.capas(s.doc)["plugin_anotaciones__vivo"]
    assert len(aviso) == 1 and aviso[0].texto == "Tope de anotaciones: borrá alguna" and aviso[0].pantalla
    assert len(aviso[0].texto) <= 45                                      # 1 renglón


def test_un_trazo_que_pasa_el_tope_de_datos_del_archivo_no_entra_y_avisa(cargar):
    """El archivo guarda hasta 1 MiB de JSON por plugin: un trazo que ya no cabe se rechaza con el aviso (si no, el
    guardado fallaba y el trazo se perdía al reabrir)."""
    s = _caja(api.Sesion())
    n = 20000
    for paso in (500, 50, 1):             # se acerca al tope sin pasarlo: la flecha de abajo ya no cabe
        while len(json.dumps({"trazos": [_pincel(n + paso)]})) < (1 << 20) - 60:
            n += paso
    n += 1
    assert (1 << 20) - 200 < len(json.dumps({"trazos": [_pincel(n)]})) <= 1 << 20
    s.doc.fijar_datos_de_plugin("anotaciones", {"trazos": [_pincel(n)]})
    assert _anotar(s, "flecha", "x", "#112233", 3)["notes"] == 1
    _llamar(s, "send_plugin_input", events=_eventos(("presionar", -5, -5), ("arrastrar", 5, 5), ("soltar", 5, 5)))
    _drenar()      # con 1 MiB de datos la respuesta puede llegar tarde
    assert len(_trazos(s)) == 1
    assert sdk_vista.capas(s.doc)["plugin_anotaciones__vivo"][0].texto == "Tope de anotaciones: borrá alguna"


def test_si_el_guardado_falla_el_trazo_no_queda_en_memoria(cargar, monkeypatch):
    """Primero el archivo, después la memoria: un guardado que falla no deja un trazo «fantasma» que el próximo
    guardado escribiría de golpe."""
    s = _caja(api.Sesion())
    assert _anotar(s, "flecha", "x", "#112233", 3)["notes"] == 0
    original = s.doc.fijar_datos_de_plugin

    def falla(*a, **k):
        raise ErrorDocumento("no se pudo guardar")

    monkeypatch.setattr(s.doc, "fijar_datos_de_plugin", falla)
    _llamar(s, "send_plugin_input", events=_eventos(("presionar", -5, -5), ("arrastrar", 5, 5), ("soltar", 5, 5)))
    monkeypatch.setattr(s.doc, "fijar_datos_de_plugin", original)
    assert _anotar(s, "flecha", "x", "#112233", 3)["notes"] == 0 and _trazos(s) == []


def test_si_el_guardado_falla_borrar_no_cambia_la_memoria(cargar, monkeypatch):
    """Archivo primero, memoria después, también al borrar (si no, quedaba notes=0 con el trazo en el archivo)."""
    s = _caja(api.Sesion())
    s.doc.fijar_datos_de_plugin("anotaciones", {"trazos": [{"tipo": "flecha", "desde": [0, 0, 20], "hasta": [5, 5, 20],
                                                           "ancho": 3, "color": "#112233"}]})
    assert _anotar(s, "flecha", "x", "#112233", 3)["notes"] == 1
    original = s.doc.fijar_datos_de_plugin
    monkeypatch.setattr(s.doc, "fijar_datos_de_plugin", lambda *a, **k: (_ for _ in ()).throw(ErrorDocumento("no")))
    valores = {"herramienta": "flecha", "boton": "borrar"}
    assert api.llamar(s, "plugin_anotaciones__anotar", {"values": valores})["ok"] is False
    monkeypatch.setattr(s.doc, "fijar_datos_de_plugin", original)
    assert _anotar(s, "flecha", "x", "#112233", 3)["notes"] == 1 and len(_trazos(s)) == 1


def _pincel(n):
    return {"tipo": "pincel", "ancho": 3, "color": "#112233",
            "puntos": [[i * 0.123456789012, i * 0.987654321098, 20.0] for i in range(n)]}


def test_sin_herramienta_el_mouse_no_se_roba(cargar):
    s = _caja(api.Sesion())
    r = _llamar(s, "send_plugin_input", events=_eventos(("presionar", 0, 0)))
    assert r["events"][0]["claimed"] is False and NOTAS not in r["layers"]


# ------------------------------------------------------------ P-580: modos de dibujo, rótulo de modo y quitar
def test_en_un_plano_el_trazo_queda_en_el_plano_y_se_ven_el_plano_y_el_rotulo(cargar):
    s = _caja(api.Sesion())
    _anotar(s, "pincel", "x", "#FF0000", 3)
    assert sdk_vista.capas(s.doc)[MODO][0].texto == "Anotando: Pincel · Libre"
    assert PLANO not in sdk_vista.capas(s.doc)
    r = _anotar(s, "pincel", "x", "#FF0000", 3, dibujar_en="xy", desplazamiento=5)
    assert (r["mode"], r["offset_mm"]) == ("xy", 5.0)
    capas = sdk_vista.capas(s.doc)
    rotulo = capas[MODO][0]
    assert rotulo.texto == "Anotando: Pincel · En el piso" and rotulo.pantalla and len(rotulo.texto) <= 60
    relleno, *lineas = capas[PLANO]
    assert len(lineas) == 3        # borde y cruz: que se lea como plano
    assert isinstance(relleno, sdk.Relleno) and all(p[2] == pytest.approx(5) for p in relleno.vertices)
    _llamar(s, "send_plugin_input", events=_eventos(("presionar", 0, 0), ("arrastrar", 5, 0), ("soltar", 5, 0)))
    assert _anotar(s, "pincel", "x", "#FF0000", 3)["notes"] == 1     # drena el guardado y cuenta el trazo
    assert all(p[2] == pytest.approx(5) for p in _trazos(s)[0]["puntos"])      # z = 5 (el plano), no z = 20 (la caja)
    _anotar(s, "flecha", "x", "#0000FF", 3, dibujar_en="xz", desplazamiento=3)
    eventos = [{"tipo": t, "rayo": [[x, -100.0, 7.0], [0.0, 1.0, 0.0]], "boton": "izquierdo", "donde": "vista",
                "mm_por_pixel": 0.5} for t, x in (("presionar", 0), ("arrastrar", 5), ("soltar", 5))]
    _llamar(s, "send_plugin_input", events=eventos)
    assert _anotar(s, "pincel", "x", "#FF0000", 3)["notes"] == 2
    assert _trazos(s)[1]["desde"] == pytest.approx([0, 3, 7]) and _trazos(s)[1]["hasta"] == pytest.approx([5, 3, 7])
    _anotar(s, "flecha", "x", "#0000FF", 3, dibujar_en="yz", desplazamiento=-4)
    assert all(p[0] == pytest.approx(-4) for p in sdk_vista.capas(s.doc)[PLANO][0].vertices)
    eventos = [{"tipo": t, "rayo": [[-100.0, y, z], [1.0, 0.0, 0.0]], "boton": "izquierdo", "donde": "vista",
                "mm_por_pixel": 0.5} for t, y, z in (("presionar", 5, 7), ("arrastrar", 5, 9), ("soltar", 5, 9))]
    _llamar(s, "send_plugin_input", events=eventos)
    assert _anotar(s, "pincel", "x", "#FF0000", 3)["notes"] == 3
    assert _trazos(s)[2]["desde"] == pytest.approx([-4, 5, 7]) and _trazos(s)[2]["hasta"] == pytest.approx([-4, 5, 9])


def test_en_una_cara_el_trazo_se_proyecta_en_el_plano_de_esa_cara(cargar):
    s = _caja(api.Sesion())
    _anotar(s, "pincel", "x", "#FF0000", 3, dibujar_en="cara")
    assert sdk_vista.capas(s.doc)[MODO][0].texto == "Anotando: Pincel · En una cara"
    oblicuo = [[50.0, 0.0, 80.0], [-1.0, 0.0, -1.0]]      # cruza el plano z = 20 de la cara de arriba en (−10, 0, 20)
    eventos = [{"tipo": t, "rayo": r, "boton": "izquierdo", "donde": "vista", "mm_por_pixel": 0.5}
               for t, r in (("presionar", [[0, 0, 100.0], ABAJO]), ("arrastrar", oblicuo), ("soltar", oblicuo))]
    _llamar(s, "send_plugin_input", events=eventos)
    assert _anotar(s, "pincel", "x", "#FF0000", 3)["notes"] == 1
    puntos = _trazos(s)[0]["puntos"]
    assert puntos[0] == pytest.approx([0, 0, 20]) and all(p[2] == pytest.approx(20) for p in puntos)
    assert puntos[-1][0] == pytest.approx(-10)


def test_en_una_cara_sin_tocar_ninguna_avisa_y_no_dibuja(cargar):
    s = _caja(api.Sesion())
    _anotar(s, "pincel", "x", "#FF0000", 3, dibujar_en="cara")
    r = _llamar(s, "send_plugin_input", events=_eventos(("presionar", 50, 50)))     # al lado de la caja: no toca cara
    assert r["events"][0]["claimed"] is True
    vivo = sdk_vista.capas(s.doc)[VIVO]
    assert [d.texto for d in vivo] == ["Apuntá a una cara"] and vivo[0].pantalla
    _llamar(s, "send_plugin_input", events=_eventos(("soltar", 50, 50)))
    assert _trazos(s) == []


def _guardado_que_falla(monkeypatch, doc):
    original = doc.fijar_datos_de_plugin
    monkeypatch.setattr(doc, "fijar_datos_de_plugin",
                        lambda *a, **k: (_ for _ in ()).throw(ErrorDocumento("no se pudo guardar")))
    return original


_FLECHA = (("presionar", -5, -5), ("arrastrar", 5, 5), ("soltar", 5, 5))


def test_si_el_guardado_falla_se_ve_el_rotulo_en_vivo_y_no_queda_el_trazo(cargar, monkeypatch):
    """«vivo» muestra «No se pudo guardar el trazo» y no el trazo. El primer error del plugin aislado importa el núcleo y
    pasa `TOPE_VISTA`: se recoge igual que en la ventana, con `sdk_proceso.esperando()`."""
    s = _caja(api.Sesion())
    assert _anotar(s, "flecha", "x", "#112233", 3)["notes"] == 0
    _guardado_que_falla(monkeypatch, s.doc)
    _llamar(s, "send_plugin_input", events=_eventos(*_FLECHA))
    _drenar()
    vivo = sdk_vista.capas(s.doc).get(VIVO, ())
    assert len(vivo) == 1 and vivo[0].texto == "No se pudo guardar el trazo" and vivo[0].pantalla


def test_si_el_guardado_falla_no_queda_trazo_en_archivo_ni_memoria_y_vivo_se_limpia_al_drenar(cargar, monkeypatch):
    """Lo que sí vale hoy (3 intentos P-580): el trazo no entra ni al archivo ni a la memoria, y la capa «vivo»
    deja de mostrarlo recién en la próxima acción (al drenar el guardado tardío, `_anotar` repinta)."""
    s = _caja(api.Sesion())
    assert _anotar(s, "flecha", "x", "#112233", 3)["notes"] == 0
    original = _guardado_que_falla(monkeypatch, s.doc)
    _llamar(s, "send_plugin_input", events=_eventos(*_FLECHA))
    assert _trazos(s) == [] and not sdk_vista.capas(s.doc).get(NOTAS)
    monkeypatch.setattr(s.doc, "fijar_datos_de_plugin", original)
    assert _anotar(s, "flecha", "x", "#112233", 3)["notes"] == 0
    assert _trazos(s) == [] and not sdk_vista.capas(s.doc).get(VIVO)


@pytest.mark.parametrize("rayo", [[[0.0, 0.0, 100.0], [1.0, 0.0, 0.0]],          # paralelo al plano
                                  [[0.0, 0.0, 100.0], [0.0, 0.0, 1.0]],          # el plano queda detrás
                                  [[0.0, 0.0, 100.0], [1.0, 0.0, -5e-5]]])       # casi de canto: cruza a más de 1e6 mm
def test_en_un_plano_un_rayo_que_no_lo_alcanza_no_dibuja_y_avisa(cargar, rayo):
    s = _caja(api.Sesion())
    _anotar(s, "flecha", "x", "#0000FF", 3, dibujar_en="xy")
    eventos = [{"tipo": t, "rayo": rayo, "boton": "izquierdo", "donde": "vista", "mm_por_pixel": 0.5}
               for t in ("presionar", "arrastrar", "soltar")]
    _llamar(s, "send_plugin_input", events=eventos)
    assert "no se ve" in sdk_vista.capas(s.doc)[VIVO][0].texto
    assert _anotar(s, "flecha", "x", "#0000FF", 3, dibujar_en="xy")["notes"] == 0 and _trazos(s) == []


def test_la_tarjeta_recuerda_herramienta_modo_color_y_grosor(cargar):
    s = _caja(api.Sesion())
    _anotar(s, "flecha", "x", "#112233", 7, dibujar_en="cara")
    prefs = sdk.preferencias_de("anotaciones")
    assert (prefs["herramienta"], prefs["dibujar_en"], prefs["color"], prefs["grosor"]) == ("flecha", "cara", "#112233", 7)


def test_el_boton_anotar_esta_en_la_cinta_en_modo_simple(cargar, monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QToolButton

    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication([])
    # la interfaz registra al importarse los plugins que haya; si otro test la importó antes, falta el de esta prueba
    tipo = "plugin_anotaciones__anotar"
    monkeypatch.setitem(CATALOGO, tipo, crear_comando(tipo, sdk.COMANDOS_VISUALES[tipo]))
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    app.processEvents()
    assert v.cinta.simple
    accion = v.acciones["plugin_anotaciones__anotar"]
    assert any(b.defaultAction() is accion for b in v.cinta.findChildren(QToolButton))
    from omnicad.api import cinta_personal as cp
    seccion, tipo = "UTILIDADES/COMPLEMENTOS", "plugin_anotaciones__anotar"
    for botones in (cp.SECCIONES[seccion], [*cp.SECCIONES[seccion], tipo]):     # B-2117: la 2.ª, ya lo trae la sección
        monkeypatch.setitem(cp.SECCIONES, seccion, botones)
        v.cinta.simple = False
        rapidos = v.cinta._efectivos("UTILIDADES", [("COMPLEMENTOS", [], [])])[0][1]
        assert rapidos.count(tipo) == 1


def test_la_tarjeta_no_se_corta_con_letra_grande(cargar, monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication([])
    tipo = "plugin_anotaciones__anotar"
    monkeypatch.setitem(CATALOGO, tipo, crear_comando(tipo, sdk.COMANDOS_VISUALES[tipo]))
    ini = QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)
    ini.setValue("interfaz/tamano_pct", 150)
    v = VentanaPrincipal(prefs=Preferencias(ini))
    v.show()
    v.acciones[tipo].trigger()
    for _ in range(10):
        app.processEvents()
    tarjetas = [w for w in app.allWidgets() if getattr(w, "desplazador", None) is not None and w.isVisible()]
    assert tarjetas and tarjetas[0].desplazador.horizontalScrollBar().maximum() == 0
    v.close()


def test_un_texto_de_mas_de_60_letras_se_avisa_y_no_toca_nada(cargar):
    s = _caja(api.Sesion())
    r = api.llamar(s, "plugin_anotaciones__anotar", {"values": {"herramienta": "texto", "texto": "a" * 61}})
    assert not r["ok"] and "60 letras" in r["mensaje"]
    assert api.llamar(s, "plugin_anotaciones__anotar", {"values": {"herramienta": "texto", "texto": "a" * 60}})["ok"]


def test_el_plano_se_dibuja_a_la_medida_de_la_pieza(cargar):
    s = _caja(api.Sesion())
    _anotar(s, "pincel", "x", "#FF0000", 3, dibujar_en="xy")
    vertices = sdk_vista.capas(s.doc)[PLANO][0].vertices
    assert max(abs(c) for p in vertices for c in p[:2]) < 60      # antes: 150 mm fijos


def test_con_las_preferencias_ilegibles_anotar_sigue_andando_y_no_pisa_el_archivo(cargar):
    s = _caja(api.Sesion())
    archivo = sdk.carpeta_datos() / sdk._PREFERENCIAS
    archivo.write_text('{"otro": {"clave": "secre', encoding="utf-8")
    r = _anotar(s, "flecha", "x", "#112233", 3)
    assert r["tool"] == "flecha" and archivo.read_text(encoding="utf-8").endswith("secre")


def test_esc_deja_de_anotar(cargar):
    s = _caja(api.Sesion())
    _anotar(s, "pincel", "x", "#FF0000", 3, dibujar_en="xy")
    esc = lambda: _llamar(s, "send_plugin_input", events=[{"tecla": "Esc", "donde": "vista"}])["events"][0]["claimed"]  # noqa: E731
    assert esc() is True
    r = _llamar(s, "send_plugin_input", events=_eventos(("presionar", 0, 0)))
    assert r["events"][0]["claimed"] is False and PLANO not in sdk_vista.capas(s.doc) and _trazos(s) == []
    assert esc() is False      # ya no anota: Esc vuelve a ser de OmniCAD


def test_texto_vacio_se_avisa(cargar):
    s = _caja(api.Sesion())
    r = api.llamar(s, "plugin_anotaciones__anotar", {"values": {"herramienta": "texto", "texto": "  "}})
    assert not r["ok"] and "Escribí el texto" in r["mensaje"]
    r = _llamar(s, "send_plugin_input", events=_eventos(("presionar", 0, 0), ("soltar", 0, 0)))
    assert r["events"][0]["claimed"] is True and sdk_vista.capas(s.doc)[VIVO][0].texto == "Escribí el texto"
    assert _trazos(s) == []


def test_la_tarjeta_queda_abierta_y_cerrar_no_borra(cargar, monkeypatch, tmp_path):
    """P-603: como una persona. Se abre, ya se dibuja; el color cambia sin cerrar; «Borrar» y «Deshacer» al momento;
    Enter no cierra; «Cerrar» y Esc dejan los trazos y devuelven el mouse a OmniCAD."""
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPushButton

    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication([])
    tipo = "plugin_anotaciones__anotar"
    monkeypatch.setitem(CATALOGO, tipo, crear_comando(tipo, sdk.COMANDOS_VISUALES[tipo]))
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    s = api.Sesion(v.doc)

    def esperar():
        QTest.qWait(600)
        _drenar()
        app.processEvents()

    def abrir():
        v.acciones[tipo].trigger()
        esperar()
        return v.panel

    def trazo():
        r = _llamar(s, "send_plugin_input", events=_eventos(*_FLECHA))
        esperar()
        return r["events"][0]["claimed"]

    try:
        panel = abrir()
        assert panel.boton_ok.text() == "Cerrar" and panel.boton_cancelar.isHidden() and "quitar" not in panel.widgets
        deshacer, borrar = (panel.findChild(QPushButton, f"boton_viva_{c}") for c in ("deshacer", "borrar"))
        assert trazo() and len(_trazos(s)) == 1
        panel.set_valor("color", "#0000FF")
        panel.set_valor("grosor", 8)
        esperar()
        for _ in (2, 3):
            assert trazo()
        assert v.panel is panel and len(_trazos(s)) == 3
        assert [(d["color"], d["ancho"]) for d in _trazos(s)] == [("#E53935", 3), ("#0000FF", 8), ("#0000FF", 8)]
        borrar.click()
        esperar()
        assert _trazos(s) == []
        deshacer.click()
        esperar()
        assert len(_trazos(s)) == 3 and v.panel is panel
        QTest.keyClick(panel, Qt.Key_Return)
        esperar()
        assert v.panel is panel
        panel.boton_ok.click()
        esperar()
        assert v.panel is None and len(_trazos(s)) == 3 and trazo() is False
        assert len(sdk_vista.capas(v.doc)[NOTAS]) == 3 and MODO not in sdk_vista.capas(v.doc)      # se siguen viendo
        panel = abrir()
        assert panel.boton_ok.toolTip() == "Cerrar (Esc)"
        deshacer = panel.findChild(QPushButton, "boton_viva_deshacer")
        assert deshacer.isEnabled()      # B-2573: lo anotado antes de cerrar se puede deshacer al volver a abrir
        deshacer.click()
        esperar()
        assert len(_trazos(s)) == 2
        assert trazo() and len(_trazos(s)) == 3
        assert trazo() and len(_trazos(s)) == 4
        QTest.keyClick(panel, Qt.Key_Escape)
        esperar()
        assert v.panel is None and len(_trazos(s)) == 4 and trazo() is False
        assert len(sdk_vista.capas(v.doc)[NOTAS]) == 4
    finally:
        v.doc.modificado = False      # sin el cartel de «¿guardar?»
        v.close()


def test_si_no_se_puede_leer_el_diseno_dibujar_en_se_aplica_igual_y_se_recupera(cargar, monkeypatch):
    """B-2137: si el proceso aparte no puede leer las piezas, «Dibujar en» vale igual (plano de medida fija) y el próximo
    cambio de la tarjeta vuelve a medir la pieza, sin reabrirla."""
    s = _caja(api.Sesion())
    _anotar(s, "pincel", "x", "#FF0000", 3)
    original = type(s.doc).estado_final

    def falla(doc):
        if sys._getframe(1).f_code.co_filename.endswith("sdk_proceso.py"):      # solo lo que pide el plugin
            raise ErrorDocumento("Una forma nombrada ya no está: mandala de nuevo")
        return original.fget(doc)

    lado = lambda: max(abs(c) for p in sdk_vista.capas(s.doc)[PLANO][0].vertices for c in p[:2])  # noqa: E731
    with monkeypatch.context() as m:
        m.setattr(type(s.doc), "estado_final", property(falla))
        assert _anotar(s, "pincel", "x", "#FF0000", 3, dibujar_en="xy")["mode"] == "xy"
        assert lado() == pytest.approx(50)                       # sin pieza que medir: la medida fija
    _anotar(s, "pincel", "x", "#00FF00", 3, dibujar_en="xy")
    assert lado() < 40                                           # vuelve a medir la caja de 20 mm


def test_p699_la_separacion_admite_decimales_y_unidades(cargar):
    s = api.Sesion()
    _caja(s)
    for escrito, mm in (("2,5", 2.5), ("1 cm", 10.0), (-4, -4.0)):
        assert _anotar(s, "pincel", "x", "#FF0000", 3, dibujar_en="xy", desplazamiento=escrito)["offset_mm"] == mm
    r = api.llamar(s, "plugin_anotaciones__anotar", {"values": {"dibujar_en": "xy", "desplazamiento": "hola"}})
    assert not r["ok"] and "Separación" in r["mensaje"], r
