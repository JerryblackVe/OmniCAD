# -*- coding: utf-8 -*-
"""P-255: pestañas de documento. Cada pestaña guarda su documento, su deshacer, su cámara y su selección; cambiar de
pestaña no recalcula; el trabajador de previas y el autoguardado siguen al documento correcto. La barra se lee en todos
los temas incluidos (Gerardo pidió cuidar los claros)."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.api import protocolo_puente as proto  # noqa: E402
from omnicad.io_archivos import proyecto  # noqa: E402
from omnicad.nucleo import aislado  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.timeline.operaciones import OpPrimitiva  # noqa: E402
from omnicad.ui import comando, temas  # noqa: E402
from omnicad.ui.pestanas_documentos import PARES_CONTRASTE  # noqa: E402

META_CAMBIO_S = 0.3


@pytest.mark.parametrize("clave", sorted(temas.INCLUIDOS))
def test_todo_texto_de_la_barra_se_lee_en_cada_tema(clave):
    c = temas.INCLUIDOS[clave]["colores"]
    for texto, fondo, minimo in PARES_CONTRASTE:
        razon = temas.razon_contraste(c[texto], c[fondo])
        assert razon >= (minimo or temas.MIN_CONTRASTE), (clave, texto, fondo, round(razon, 2))


def test_el_qss_pinta_la_activa_con_el_acento_y_el_punto_con_contorno():
    qss = temas.generar_qss(temas.INCLUIDOS["minimalista"]["colores"])
    acento = temas.INCLUIDOS["minimalista"]["colores"]["acento"]
    assert f"border-bottom-color: {acento}" in qss.split("QTabBar#pestanas_docs::tab:selected")[1].split("}")[0]
    punto = qss.split('#punto_sin_guardar[visible_punto="true"]')[1].split("}")[0]
    assert acento in punto and "border: 1px solid" in punto      # el contorno da el contraste que el acento no tiene


@pytest.fixture(scope="module")
def ventana(tmp_path_factory):
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    carpeta = tmp_path_factory.mktemp("pestanas")
    os.environ[proto.VARIABLE_CARPETA] = str(carpeta)
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(carpeta / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    QTest.qWait(1)
    yield v
    for p in v._pestanas:
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(1)


@pytest.fixture
def v(ventana, tmp_path, monkeypatch):
    """Una sola pestaña vacía al empezar; las preguntas se contestan con lo que diga `respuestas`."""
    monkeypatch.setattr(proyecto, "carpeta_autoguardado", lambda: tmp_path)
    while len(ventana._pestanas) > 1:
        ventana.cerrar_pestana(len(ventana._pestanas) - 1, descartar=True)
    ventana.set_documento(Documento())
    ventana.respuestas = []
    monkeypatch.setattr(ventana, "_preguntar", lambda *a, **k: ventana.respuestas.pop(0))
    return ventana


def _doc(nombre, cajas=1):
    """Documento ya modificado por pasos anteriores (B-453: la vía rápida se prueba sobre algo ya cambiado)."""
    d = Documento()
    d.nombre = nombre
    for i in range(cajas):
        d.agregar(OpPrimitiva(d.nuevo_id(), forma="caja", ancho=10 + i, largo=10, alto=10))
    return d


def _tres(v):
    docs = [_doc("A", 2), _doc("B", 1), _doc("C", 3)]
    for d in docs:
        v.abrir_en_pestana(d)
    QApplication.processEvents()
    return docs


def test_tres_documentos_cambian_en_menos_de_03_s_sin_recalcular(v, monkeypatch):
    a, b, c = _tres(v)
    assert v.pestanas.cantidad() == 3 and v.doc is c         # el «Sin título» vacío dejó su lugar
    finales = {id(d): d.estado_final for d in (a, b, c)}
    recalculos = []
    for d in (a, b, c):
        monkeypatch.setattr(d, "recalcular", lambda *x, **k: recalculos.append(1), raising=False)
    peor = 0.0
    for i in (0, 1, 2, 0, 2, 1):
        t = time.perf_counter()
        v.pestanas.barra.setCurrentIndex(i + 1)              # clic en la pestaña
        QApplication.processEvents()
        peor = max(peor, time.perf_counter() - t)
        assert v.doc is (a, b, c)[i] and v.pestanas.actual() == i
    assert peor <= META_CAMBIO_S, peor
    assert not recalculos and all(d.estado_final is finales[id(d)] for d in (a, b, c))
    print(f"\nP-255 peor cambio de pestaña: {peor * 1000:.0f} ms")


def test_deshacer_es_de_cada_pestana(v):
    a, b, _ = _tres(v)
    v.cambiar_pestana(0)
    v.acciones["deshacer"].trigger()
    QApplication.processEvents()
    assert len(a.operaciones) == 1 and len(b.operaciones) == 1
    v.cambiar_pestana(1)
    assert v.acciones["deshacer"].isEnabled()
    v.acciones["deshacer"].trigger()
    QApplication.processEvents()
    assert len(b.operaciones) == 0 and len(a.operaciones) == 1
    v.cambiar_pestana(0)
    v.acciones["rehacer"].trigger()
    QApplication.processEvents()
    assert len(a.operaciones) == 2 and len(b.operaciones) == 0


def test_cada_pestana_vuelve_con_su_camara_y_su_seleccion(v):
    a, b, _ = _tres(v)
    v.cambiar_pestana(0)
    v.visor.distancia = 777.0
    cuerpo = next(iter(a.estado_final.cuerpos))
    v.seleccionar_cuerpos([cuerpo])
    elegido = list(v.seleccion)
    assert elegido
    v.cambiar_pestana(1)
    QApplication.processEvents()                             # B se encuadra (nunca se había mostrado)
    assert v.seleccion == [] and v.visor.distancia != 777.0
    v.cambiar_pestana(0)
    assert v.visor.distancia == 777.0 and v.seleccion == elegido


def test_el_trabajador_recibe_el_documento_de_la_pestana(v, monkeypatch):
    a, b, _ = _tres(v)
    recibidas = []
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)
    monkeypatch.setattr(aislado, "precalentar", lambda receta=None, doc=None, archivo=None: recibidas.append((receta, doc)))
    v.cambiar_pestana(1)
    v.cambiar_pestana(0)
    assert [d for _, d in recibidas] == [b, a]
    assert recibidas[-1][0] == a.a_dict()                    # la receta del modificado, con sus 2 pasos


def test_el_autoguardado_guarda_cada_pestana_con_cambios(v, tmp_path):
    a, b, c = _tres(v)
    b.modificado = False
    v.autoguardar()
    proyecto.esperar_autoguardado()
    QApplication.processEvents()
    assert proyecto.ruta_autoguardado(a).exists() and proyecto.ruta_autoguardado(c).exists()
    assert not proyecto.ruta_autoguardado(b).exists()
    proyecto.ruta_autoguardado(a).unlink()
    v.autoguardar()                                          # las de atrás no cambiaron: solo la de la vista
    proyecto.esperar_autoguardado()
    assert not proyecto.ruta_autoguardado(a).exists() and proyecto.ruta_autoguardado(c).exists()


def test_punto_sin_guardar_y_cerrar_con_cambios_pregunta(v):
    a, b, _ = _tres(v)
    assert all(v.pestanas.tiene_punto(i) for i in range(3))
    b.modificado = False
    v.cambiar_pestana(1)
    assert not v.pestanas.tiene_punto(1)
    v.respuestas = [2]                                       # Cancelar: queda abierta
    assert not v.cerrar_pestana(0) and v.pestanas.cantidad() == 3 and v.doc is a
    v.respuestas = [1]                                       # No guardar: se cierra
    assert v.cerrar_pestana(0) and v.pestanas.cantidad() == 2 and a not in [p.doc for p in v._pestanas]
    assert v.cerrar_pestana(0) and v.pestanas.texto(0) == "C"   # sin cambios: no pregunta
    v.respuestas = [1]
    v.acciones["cerrar_pestana"].trigger()                   # Ctrl+W en la última: queda un diseño nuevo
    assert v.pestanas.cantidad() == 1 and not v.doc.operaciones and not v.respuestas


def test_mas_abre_un_diseno_nuevo_aunque_el_actual_este_vacio(v):
    v.pestanas.mas.click()
    v.acciones["nuevo"].trigger()
    assert v.pestanas.cantidad() == 3
    v.acciones["pestana_anterior"].trigger()
    assert v.pestanas.actual() == 1
    v.acciones["pestana_siguiente"].trigger()
    v.acciones["pestana_siguiente"].trigger()
    assert v.pestanas.actual() == 0


def test_abrir_un_archivo_ya_abierto_va_a_su_pestana(v, tmp_path):
    ruta = tmp_path / "pieza.omnicad"
    proyecto.guardar(_doc("pieza"), ruta)
    v.abrir_ruta(str(ruta))
    _tres(v)
    v.abrir_ruta(str(ruta))
    assert v.pestanas.cantidad() == 4 and v.pestanas.actual() == 0 and v.doc.nombre == "pieza"


def _en_inicio(v):
    v.pestanas.barra.setCurrentIndex(0)                      # clic en la casa
    assert v.paginas.currentWidget() is v.pagina_inicio and v.pestanas.actual() == -1
    return v.inicio


def _en_el_diseno(v):
    return v.paginas.currentWidget() is v.trabajo and v.pestanas.actual() == v._indice_doc


def test_la_pista_del_timeline_ocupa_el_medio_y_el_estado_abraza_su_texto(v):
    v.resize(1600, 900)
    QApplication.instance().processEvents()
    assert v.timeline.lista.width() > 500        # la pista de pasos ocupa el medio
    v._mostrar_estado("0 cuerpo(s) · 0 paso(s)")
    QApplication.instance().processEvents()
    assert v.timeline.estado.text() == "0 cuerpo(s) · 0 paso(s)"   # el texto se lee entero...
    assert v.timeline.estado.alignment() & Qt.AlignRight            # ... pegado al engranaje, sin hueco visible
    assert v.timeline.height() == 30 and v.timeline.lista.height() == 30
    for w in (v.timeline.unidades, v.timeline.estado, v.timeline.engranaje):
        assert abs(w.y() + w.height() / 2 - 15) <= 2                # todo alineado al centro de la fila de 30 px


def test_la_casa_muestra_inicio_y_nuevo_y_ejemplo_van_a_su_pestana(v):
    assert v.pestanas.barra.isTabEnabled(0)
    avisos = []
    v.inicio_mostrado.connect(lambda: avisos.append(1))
    inicio = _en_inicio(v)
    assert avisos and inicio.isVisible()
    antes = v.pestanas.cantidad()
    inicio.nuevo.emit("in")
    assert _en_el_diseno(v) and v.pestanas.cantidad() == antes + 1
    assert v.doc.unidades["longitud"] == "in" and not v.doc.modificado
    assert _en_inicio(v) is inicio                           # se arma una sola vez
    inicio.nuevo.emit("mm")
    assert v.doc.unidades["longitud"] == "mm" and v.pestanas.cantidad() == antes + 2
    from omnicad.ejemplo import crear_ejemplo
    if v._salir_de_boceto():       # mismo camino que tenía «Abrir ejemplo» de Inicio, ya sin sección de ejemplos
        v.abrir_en_pestana(crear_ejemplo("placa"))
    assert _en_el_diseno(v) and v.doc.operaciones and not v.doc.modificado


@pytest.mark.parametrize("senal", ["abrir", "importar", "abrir_ruta", "continuar"])
def test_lo_que_se_abre_desde_inicio_queda_en_su_pestana(v, tmp_path, monkeypatch, senal):
    from omnicad.ui import ventana as modulo
    ruta = tmp_path / f"{senal}.omnicad"
    proyecto.guardar(_doc(senal), ruta)
    elegido = [""]
    monkeypatch.setattr(modulo.QFileDialog, "getOpenFileName", lambda *a: (elegido[0], ""))
    inicio = _en_inicio(v)
    if senal in ("abrir", "importar"):
        getattr(inicio, senal).emit()
        assert v.paginas.currentWidget() is v.pagina_inicio  # canceló: se queda en Inicio
        elegido[0] = str(ruta)
        getattr(inicio, senal).emit()
    else:
        getattr(inicio, senal).emit(str(ruta))
    limite = time.monotonic() + 30
    while v.doc.nombre != senal and time.monotonic() < limite:
        QTest.qWait(20)
    assert v.doc.nombre == senal and _en_el_diseno(v)
    _en_inicio(v)                                            # el recién abierto queda en Recientes
    assert str(ruta.resolve()) in v.prefs.recientes()


def test_un_atajo_apretado_en_inicio_vuelve_antes_al_diseno(v):
    _en_inicio(v)
    v.acciones["panel_datos"].trigger()                      # no toca el diseño: Inicio sigue
    v.acciones["panel_datos"].trigger()
    assert v.paginas.currentWidget() is v.pagina_inicio
    v.acciones["deshacer"].setEnabled(True)
    v.acciones["deshacer"].trigger()
    assert _en_el_diseno(v)


def test_recuperar_y_quitar_de_recientes_desde_inicio(v, monkeypatch):
    llamadas = []
    monkeypatch.setattr(v, "verificar_autoguardado_huerfano", lambda: llamadas.append("recuperar"))
    monkeypatch.setattr(v.panel_datos, "recargar", lambda: llamadas.append("panel"))
    inicio = _en_inicio(v)
    inicio.recuperar.emit()
    inicio.recientes_cambiados.emit()
    assert llamadas == ["recuperar", "panel"] and v.paginas.currentWidget() is v.pagina_inicio


def test_herramientas_de_pestanas_para_agentes(v, tmp_path):
    s = api.Sesion(v.doc)
    for nombre in ("listar_pestanas", "abrir_pestana", "cambiar_pestana", "cerrar_pestana", "mostrar_inicio"):
        setattr(s, nombre, getattr(v, nombre))               # lo que hace el puente en vivo
    ruta = tmp_path / "agente.omnicad"
    proyecto.guardar(_doc("agente", 2), ruta)
    r = api.llamar(s, "open_document_tab", {"path": str(ruta)})
    assert r["ok"] and r["result"]["tabs"][0]["steps"] == 2, r
    r = api.llamar(s, "open_document_tab", {})
    assert r["ok"] and len(r["result"]["tabs"]) == 2 and r["result"]["tabs"][1]["active"]
    assert api.llamar(s, "switch_document_tab", {"tab": 0})["result"]["tabs"][0]["active"]
    assert api.llamar(s, "switch_document_tab", {"tab": 5})["error_kind"] == "NOT_FOUND"
    s.motivo_ocupado = lambda: "hay un boceto abierto"     # el puente lo pone: no se tira lo que hace la persona
    assert api.llamar(s, "switch_document_tab", {"tab": 1})["error_kind"] == "APP_BUSY"
    s.motivo_ocupado = lambda: None
    v.doc.modificado = True
    assert api.llamar(s, "close_document_tab", {})["error_kind"] == "UNSAVED_CHANGES"
    r = api.llamar(s, "close_document_tab", {"discard": True})
    assert r["ok"] and [t["name"] for t in r["result"]["tabs"]] == ["Sin título"]
    assert api.llamar(s, "open_document_tab", {"path": str(tmp_path / "no.omnicad")})["error_kind"] == "FILE_NOT_FOUND"
    assert api.llamar(api.Sesion(), "list_document_tabs", {})["error_kind"] == "APP_NOT_RUNNING"


def test_la_ventana_deja_la_recoleccion_automatica_al_hilo_de_la_ventana(ventana):
    """B-1373: un GC automático en un hilo de trabajo recorría los objetos de Qt sin el GIL del bucle de eventos (segfault)."""
    import gc

    from omnicad.ui import basura
    assert not gc.isenabled() and basura.reloj.isActive()
