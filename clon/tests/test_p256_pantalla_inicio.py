# -*- coding: utf-8 -*-
"""P-256: pantalla de Inicio (ui/pantalla_inicio.py), sus datos (io_archivos/recientes.py, ejemplo.EJEMPLOS) y sus
herramientas. Contraste de cada texto en cada tema incluido (medido sobre lo dibujado), letra al 150 % en 1024×700,
señales con mouse y teclado, y tiempo de armado."""
import os
import time
import zipfile
from collections import Counter

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtGui import QPalette  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QToolButton  # noqa: E402

from omnicad import RECURSOS, api, ejemplo  # noqa: E402
from omnicad.api.sesion import Sesion  # noqa: E402
from omnicad.io_archivos import proyecto, recientes  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.ui import temas  # noqa: E402
from omnicad.ui.pantalla_inicio import PantallaInicio  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402

VOLUMENES = {"placa": 80 * 50 * 6 - 4 * 3.14159265 * 16 * 6,          # placa menos cuatro agujeros Ø8
             "caja": 60 * 40 * 30 - 56 * 36 * 28,                     # abierta arriba, pared de 2
             "brida": 3.14159265 * ((1600 - 144 - 6 * 16) * 8 + (400 - 144) * 16)}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def aislado(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))       # autoguardados «Sin título» propios
    yield
    temas.activar(temas.DEFECTO)
    temas.activar_tipografia()


@pytest.fixture
def prefs(tmp_path):
    return Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))


def _recientes(tmp_path, prefs, cuantos=10):
    """`cuantos` recientes: proyectos con miniatura, uno borrado, un STEP. El primero de la lista es «Pieza 0»."""
    png = (RECURSOS / "ejemplos" / "caja.png").read_bytes()
    base = tmp_path / "pieza.omnicad"
    proyecto.guardar(ejemplo.crear_ejemplo("caja"), base, miniatura_png=png)
    rutas = []
    for i in range(cuantos - 2):
        ruta = tmp_path / f"Pieza {i}.omnicad"
        ruta.write_bytes(base.read_bytes())
        rutas.append(ruta)
    rutas.append(tmp_path / "Engranaje de transmisión con un nombre larguísimo que no entra.step")
    rutas[-1].write_text("x")
    rutas.append(tmp_path / "Borrado.omnicad")
    for ruta in reversed(rutas):
        prefs.agregar_reciente(str(ruta))
    return rutas


def _pantalla(app, prefs, ancho=1280, alto=800):
    p = PantallaInicio(prefs)
    p.resize(ancho, alto)
    p.show()
    for _ in range(3):
        app.processEvents()
    return p


@pytest.fixture
def pantalla(app, tmp_path, prefs):
    rutas = _recientes(tmp_path, prefs)
    proyecto.autoguardar(ejemplo.crear_ejemplo("placa"))
    p = _pantalla(app, prefs)
    p.rutas = rutas
    yield p
    p.close()
    p.deleteLater()


def _tarjeta(p, nombre):
    return next(t for t in p.grilla_recientes.piezas if t.datos["nombre"] == nombre)


# ---------------------------------------------------------------- datos
def test_datos_de_recientes_y_cuerpos(tmp_path):
    ruta = tmp_path / "Caja.omnicad"
    proyecto.guardar(ejemplo.crear_ejemplo("completo"), ruta)
    d = recientes.datos(ruta)
    assert (d["nombre"], d["tipo"], d["existe"]) == ("Caja", "diseno", True) and d["modificado"]
    assert recientes.cuerpos(ruta) == 2
    assert recientes.datos(tmp_path / "no.STP") == {"ruta": str(tmp_path / "no.STP"), "nombre": "no", "tipo": "step",
                                                   "existe": False, "modificado": None}
    assert recientes.tipo_de("a.stl") == recientes.tipo_de("a.f3d") == "importado"
    roto = tmp_path / "roto.omnicad"
    roto.write_text("no es un zip")
    assert recientes.cuerpos(roto) is None
    for manifiesto in ('{"cuerpos": "muchos"}', "[1]", "[" * 100000, "{}"):        # un proyecto ajeno o dañado
        with zipfile.ZipFile(roto, "w") as z:
            z.writestr("manifiesto.json", manifiesto)
        assert recientes.cuerpos(roto) is None


def test_fecha_relativa():
    ahora = 10_000_000.0
    casos = {10: "hace un momento", 5 * 60: "hace 5 min", 3 * 3600: "hace 3 h", 30 * 3600: "ayer",
             4 * 86400: "hace 4 días", -60: "hace un momento"}
    assert {s: recientes.fecha_relativa(ahora - s, ahora) for s in casos} == casos
    assert recientes.fecha_relativa(ahora - 90 * 86400, ahora).count("/") == 2


@pytest.mark.parametrize("clave", list(ejemplo.EJEMPLOS))
def test_cada_ejemplo_se_arma_sin_errores_y_tiene_miniatura(clave):
    doc = ejemplo.crear_ejemplo(clave)
    assert not doc.modificado and doc.nombre == ejemplo.EJEMPLOS[clave][0]
    assert [r.estado for r in doc.resultados] == ["ok"] * len(doc.operaciones)
    formas = [c.forma for c in doc.estado_final.cuerpos.values()]
    assert formas and all(geo.es_valida(f) for f in formas)
    if clave in VOLUMENES:
        assert len(formas) == 1 and geo.volumen(formas[0]) == pytest.approx(VOLUMENES[clave], rel=1e-4)
    assert (RECURSOS / "ejemplos" / f"{clave}.png").is_file()
    assert 4 <= len(ejemplo.EJEMPLOS) <= 6


# ---------------------------------------------------------------- la pantalla
def test_muestra_ultimo_recientes_recuperar_y_ejemplos(pantalla):
    p = pantalla
    textos = {e.completo if hasattr(e, "completo") else e.text() for e in p.findChildren(QLabel) if e.isVisible()}
    assert {"Pieza 0", "1 cuerpo", "⚠ No está · Buscar…", "⚠ 1 documento sin guardar",
            "Aprendé con ejemplos"} <= textos
    assert len(p.grilla_recientes.piezas) == 10 and len(p.grilla_ejemplos.piezas) == len(ejemplo.EJEMPLOS)
    assert "Borrado.omnicad" in _tarjeta(p, "Borrado").toolTip()
    assert p.tarjeta_nuevo.toolTip() == "Nuevo diseño (Ctrl+N)" and p.tarjeta_abrir.toolTip() == "Abrir (Ctrl+O)"
    p.prefs["atajos/teclas"] = '{"nuevo": "Ctrl+Shift+N"}'
    p.recargar()
    assert p.tarjeta_nuevo.toolTip() == "Nuevo diseño (Ctrl+Shift+N)"


def test_las_senales_salen_con_mouse_y_teclado(app, pantalla):
    p, dichas = pantalla, []
    for nombre in ("nuevo", "abrir", "importar", "abrir_ruta", "continuar", "recuperar", "abrir_ejemplo"):
        getattr(p, nombre).connect(lambda *a, n=nombre: dichas.append((n, *a)))

    def clic(w):
        QTest.mouseClick(w, Qt.LeftButton)

    clic(p.tarjeta_nuevo)
    clic(p.botones_unidad["in"])                 # elegir la unidad no crea nada
    assert dichas == [("nuevo", "mm")]
    QTest.keyClick(p.tarjeta_nuevo, Qt.Key_Return)
    QTest.keyClick(p.tarjeta_abrir, Qt.Key_Space)
    clic(p.tarjeta_importar)
    clic(_tarjeta(p, "Pieza 1"))
    clic(_tarjeta(p, "Borrado"))                 # «Buscar…» = elegir un archivo
    clic(p.boton_continuar)
    clic(p.boton_recuperar)
    clic(p.grilla_ejemplos.piezas[1])
    QTest.mouseClick(p.tarjeta_nuevo, Qt.RightButton)
    assert dichas[1:] == [("nuevo", "in"), ("abrir",), ("importar",), ("abrir_ruta", str(p.rutas[1])), ("abrir",),
                          ("continuar", str(p.rutas[0])), ("recuperar",), ("abrir_ejemplo", "placa")]


def test_buscar_filtrar_y_quitar_de_la_lista(app, pantalla, prefs):
    p = pantalla

    def visibles():
        return [t.datos["nombre"] for t in p.grilla_recientes.visibles]

    p.buscar.setText("TRANSMISION")                 # sin acento ni minúsculas
    assert visibles() == [p.rutas[-2].stem] and not p.sin_recientes.isVisible()
    p.buscar.setText("zzz")
    assert not visibles() and p.sin_recientes.text() == "Nada coincide con lo que buscás."
    p.buscar.clear()
    QTest.mouseClick(p.botones_filtro["step"], Qt.LeftButton)
    assert visibles() == [p.rutas[-2].stem]
    QTest.mouseClick(p.botones_filtro["diseno"], Qt.LeftButton)
    assert len(visibles()) == 9
    avisos = []
    p.recientes_cambiados.connect(lambda: avisos.append(1))
    p._menu_reciente(_tarjeta(p, "Borrado"), str(p.rutas[-1])).actions()[0].trigger()
    assert avisos == [1]
    app.processEvents()
    assert str(p.rutas[-1]) not in prefs.recientes() and len(p.grilla_recientes.piezas) == 9
    assert p.filtro == "diseno" and len(visibles()) == 8     # el filtro elegido se conserva


def test_sin_nada_no_hay_ultimo_ni_recuperar(app, prefs):
    p = _pantalla(app, prefs)
    assert not p.seccion_ultimo.isVisible() and not p.tarjeta_recuperar.isVisible()
    assert p.sin_recientes.isVisible() and "Todavía no hay recientes" in p.sin_recientes.text()
    p.close()


def test_el_autoguardado_de_un_documento_abierto_no_se_ofrece(app, prefs):
    copia = proyecto.autoguardar(ejemplo.crear_ejemplo("placa"))
    p = _pantalla(app, prefs)
    assert p.tarjeta_recuperar.isVisible()
    p.recargar(en_uso=[copia])
    assert not p.tarjeta_recuperar.isVisible()
    p.hide()
    p.show()                                      # al volver a mostrarse recarga y respeta `en_uso`
    assert not p.tarjeta_recuperar.isVisible()
    p.close()


def test_en_ventana_angosta_recuperar_sube_arriba(app, pantalla):
    p = pantalla
    assert p.contenido.lateral.isAncestorOf(p.tarjeta_recuperar)
    p.resize(700, 700)
    app.processEvents()
    assert p.contenido.principal.layout().indexOf(p.tarjeta_recuperar) == 0 and p.tarjeta_recuperar.isVisible()
    p.resize(1400, 800)
    app.processEvents()
    assert p.contenido.lateral.isAncestorOf(p.tarjeta_recuperar)


def test_se_arma_en_0_3_s_con_10_recientes(app, tmp_path, prefs):
    _recientes(tmp_path, prefs)
    _pantalla(app, prefs).close()                 # la primera paga las importaciones y los íconos
    tiempos = []
    for _ in range(3):
        antes = time.perf_counter()
        p = _pantalla(app, prefs)
        p.grab()
        tiempos.append(time.perf_counter() - antes)
        p.close()
        p.deleteLater()
    assert min(tiempos) <= 0.3, tiempos


# ---------------------------------------------------------------- contraste y letra grande
def _textos(p):
    return [w for tipo in (QLabel, QPushButton, QToolButton, QLineEdit) for w in p.contenido.findChildren(tipo)
            if w.isVisible() and (w.placeholderText() if isinstance(w, QLineEdit) else w.text())]


def _contraste_dibujado(p, w):
    """(razón, color del texto, fondo): el color con que Qt escribe ese widget contra el fondo que de verdad se dibujó
    debajo (el color más repetido dentro de su rectángulo). En un botón marcado la paleta no dice el color de la
    regla «:checked»: se toma el punto dibujado que más contrasta."""
    rol = QPalette.PlaceholderText if isinstance(w, QLineEdit) else w.foregroundRole()
    texto = w.palette().color(rol)
    assert texto.alpha() == 255, f"texto translúcido en {w.objectName()}"
    imagen = w.window().grab().toImage()
    origen = w.mapTo(w.window(), w.rect().topLeft())
    puntos = Counter(imagen.pixelColor(origen.x() + x, origen.y() + y).name()
                     for x in range(3, w.width() - 3) for y in range(3, w.height() - 3)
                     if imagen.rect().contains(origen.x() + x, origen.y() + y))
    fondo = puntos.most_common(1)[0][0]
    color = texto.name()
    if isinstance(w, QToolButton) and w.isChecked():
        color = max(puntos, key=lambda c: temas.razon_contraste(c, fondo))
    return temas.razon_contraste(color, fondo), color, fondo


@pytest.mark.parametrize("tema", list(temas.INCLUIDOS))
def test_todo_texto_se_lee_en_todos_los_temas(app, tmp_path, prefs, tema):
    _recientes(tmp_path, prefs, 4)
    proyecto.autoguardar(ejemplo.crear_ejemplo("placa"))
    antes = app.styleSheet(), app.palette()
    temas.activar(tema)
    temas.aplicar_a_app(app)
    try:
        p = _pantalla(app, prefs, 1280, 1500)      # entra todo sin desplazar: se mide cada texto
        assert p.scroll.verticalScrollBar().maximum() == 0
        malos = []
        textos = _textos(p)
        assert len(textos) > 30
        for w in textos:
            razon, color, fondo = _contraste_dibujado(p, w)
            if razon < temas.MIN_CONTRASTE:
                malos.append((w.objectName() or type(w).__name__, getattr(w, "completo", None) or
                              (w.placeholderText() if isinstance(w, QLineEdit) else w.text()), color, fondo, razon))
        p.close()
        p.deleteLater()
        assert not malos, malos
        c = temas.activo()
        # al pasar el ratón: la tarjeta principal y sus unidades cambian de fondo
        assert temas.razon_contraste(c["boton_primario_texto"], c["boton_primario_hover"]) >= temas.MIN_CONTRASTE
        assert temas.razon_contraste(c["texto"], c["hover"]) >= temas.MIN_CONTRASTE
        # marcados (filtro y unidad): sus reglas «:checked», que la medición de arriba no puede leer de la paleta
        assert temas.razon_contraste(c["seleccion_texto"], c["seleccion"]) >= temas.MIN_CONTRASTE
        assert temas.razon_contraste(c["texto"], c["tarjeta"]) >= temas.MIN_CONTRASTE
    finally:
        app.setStyleSheet(antes[0])
        app.setPalette(antes[1])


@pytest.mark.parametrize("tema", ["claro_moderno", "oscuro_moderno"])
def test_letra_al_150_en_ventana_chica_sin_cortes(app, tmp_path, prefs, tema):
    _recientes(tmp_path, prefs)
    proyecto.autoguardar(ejemplo.crear_ejemplo("placa"))
    antes = app.styleSheet(), app.palette()
    temas.activar(tema)
    temas.activar_tipografia({"tamano_pct": 150})
    temas.aplicar_a_app(app)
    try:
        p = _pantalla(app, prefs, 1024, 700)
        assert p.contenido.width() <= p.scroll.viewport().width()          # nada queda fuera a lo ancho
        cortados = []
        for w in _textos(p):
            if hasattr(w, "completo") or isinstance(w, QLineEdit):
                continue                                                    # se recorta a propósito (con «…»)
            alto = w.heightForWidth(w.width()) if isinstance(w, QLabel) and w.wordWrap() else w.sizeHint().height()
            ancho = w.minimumSizeHint().width()
            if w.height() < alto or w.width() < ancho:
                cortados.append((w.text(), w.width(), w.height(), ancho, alto))
            padre = w.parentWidget()
            if not padre.rect().contains(w.geometry()):
                cortados.append((w.text(), "fuera de su tarjeta", w.geometry(), padre.rect()))
        p.close()
        assert not cortados, cortados
    finally:
        app.setStyleSheet(antes[0])
        app.setPalette(antes[1])


# ---------------------------------------------------------------- MCP y CLI
def _ok(respuesta):
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def test_api_recientes_con_tipo_si_faltan_y_quitar(tmp_path, monkeypatch, prefs):
    rutas = _recientes(tmp_path, prefs, 4)
    prefs.q.sync()
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", prefs.q.fileName())
    s = Sesion()
    docs = _ok(api.llamar(s, "list_recent_documents", {"include_missing": True}))["documents"]
    assert [(d["kind"], d["exists"], d["bodies"]) for d in docs] == [
        ("design", True, 1), ("design", True, 1), ("step", True, None), ("design", False, None)]
    assert len(_ok(api.llamar(s, "list_recent_documents", {}))["documents"]) == 3
    assert _ok(api.llamar(s, "forget_recent_document", {"path": str(rutas[-1])}))["remaining"] == 3
    assert api.llamar(s, "forget_recent_document", {"path": str(rutas[-1])})["error_kind"] == "INVALID_ARGUMENTS"


def test_api_listar_y_abrir_ejemplos():
    s = Sesion()
    lista = _ok(api.llamar(s, "list_examples", {}))["examples"]
    assert [e["example"] for e in lista] == list(ejemplo.EJEMPLOS)
    assert _ok(api.llamar(s, "open_example", {"example": "brida"})) == {"example": "brida", "name": "Brida",
                                                                         "bodies": 1}
    s.doc.parametros.agregar("x", "1 mm")
    s.doc.modificado = True
    assert api.llamar(s, "open_example", {"example": "placa"})["error_kind"] == "UNSAVED_CHANGES"
    _ok(api.llamar(s, "open_example", {"example": "placa", "discard": True}))
    assert api.llamar(s, "open_example", {"example": "nada"})["error_kind"] == "INVALID_ARGUMENTS"
