# -*- coding: utf-8 -*-
"""REN-04: la previa aparte no mata al proceso de cálculo por un dígito. La primera previa espera como las demás, el
costo de un proceso nuevo es arrancar + importar + rehacer el documento, y se corta solo si lo que le falta al cálculo
viejo (estimado con la última previa limpia del panel) supera ese costo."""
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.ui import comando
from omnicad.ui.comando import PanelComando

# El sitecustomize importa omnicad antes de que «-m» sume la carpeta actual: sin esto, en un worktree el hijo
# carga el omnicad instalado en el venv (el de main) y no el que se prueba.
CLON = os.path.dirname(os.path.dirname(os.path.dirname(aislado.__file__)))


# ------------------------------------------------------------ la regla del corte, sin ventana ni procesos
def _panel(lleva, dura=None):
    cortes, iniciadas = [], []
    hijo = SimpleNamespace(inicio=time.monotonic() - lleva, cancelar=lambda ya=False: cortes.append(ya))
    p = SimpleNamespace(_pendiente_hijo="op_nueva", _previa_cortada=False, _hijo_previa=hijo, _dura_previa=dura,
                        _cancelar_previa_hijo=lambda: None, _iniciar_previa=iniciadas.append)
    return p, cortes, iniciadas


@pytest.fixture
def costo(monkeypatch):
    monkeypatch.setattr(aislado, "costo_reinicio", lambda: 1.5)


@pytest.mark.parametrize("lleva, corta", [(0.5, False), (1.6, True)])
def test_sin_estimacion_corta_como_antes(costo, lleva, corta):
    p, cortes, iniciadas = _panel(lleva)
    PanelComando._cortar_previa_vieja(p)
    assert bool(cortes) is corta and iniciadas == (["op_nueva"] if corta else [])


def test_no_corta_al_que_termina_antes_de_lo_que_tarda_uno_nuevo(costo):
    p, cortes, _ = _panel(lleva=1.6, dura=2.5)      # le falta 0,9 s; uno nuevo tarda 1,5 s en estar listo
    PanelComando._cortar_previa_vieja(p)
    assert not cortes and not p._previa_cortada


def test_un_calculo_de_20_s_se_corta_enseguida(costo):
    p, cortes, iniciadas = _panel(lleva=0.3, dura=20.0)
    PanelComando._cortar_previa_vieja(p)
    assert cortes == [True] and iniciadas == ["op_nueva"] and p._previa_cortada
    assert p._dura_previa is None           # la estimación se borra: hasta la próxima previa limpia, la regla de FL-1


def test_si_ya_tardo_mas_que_lo_estimado_vuelve_a_la_regla_de_antes(costo):
    p, cortes, _ = _panel(lleva=1.6, dura=1.0)      # la estimación falló: se corta como hoy
    PanelComando._cortar_previa_vieja(p)
    assert cortes == [True]


def test_la_fina_se_corta_con_la_misma_regla(costo):
    p, cortes, _ = _panel(lleva=1.6)
    p._hijo_fino = True         # REN-13: la fina de una Bobina tarda 0,8 s solo de malla; 1,4 s sin el kernel guardado
    PanelComando._cortar_previa_vieja(p)
    assert cortes == [True]


def test_sin_costo_conocido_no_se_corta_aunque_falte_mucho(monkeypatch):
    monkeypatch.setattr(aislado, "costo_reinicio", lambda: float("inf"))      # FL-1: el trabajador todavía no contestó
    p, cortes, _ = _panel(lleva=0.3, dura=20.0)
    PanelComando._cortar_previa_vieja(p)
    assert not cortes


def test_la_respuesta_aparte_fija_la_espera_de_la_siguiente_previa(monkeypatch):
    """REN-04b: lanzar la previa aparte tarda ~0 ms, así que la espera entre previas sale de lo que tardó el cálculo
    aparte (`_ms_previa[1]`) al recibir la respuesta. Sin esa llamada el intervalo queda en el de la previa anterior."""
    ms = comando.PREVIA_ESPERA_MAX_MS / 2
    assert ms >= comando.PREVIA_CUADRO_MS          # el intervalo debe salir de la respuesta, no del 0 de «previa liviana»
    intervalos = []
    op = SimpleNamespace(a_dict=lambda: {"op": 1})
    p = SimpleNamespace(
        _hijo_previa=SimpleNamespace(sondear=lambda: "salida", inicio_calculo=0), _previa_limpia=False,
        _pendiente_hijo=None, _op_hijo=op, ctx=SimpleNamespace(estado=None), _ms_previa=None, _previa_aislada=False,
        _previa_ok=False, ultima_op=None, manipuladores=None, _previa_cortada=True, _hijo_fino=False,
        _t_hijo=SimpleNamespace(stop=lambda: None), _t_previa=SimpleNamespace(setInterval=intervalos.append),
        _mostrar=lambda *a, **k: None, _previa_lista=lambda estado: None, _registrar_previa_lista=lambda *a: None)
    p._poner_intervalo_previa = lambda x: PanelComando._poner_intervalo_previa(p, x)
    estado = SimpleNamespace(_ms_previa=ms, _etapas=[], _tris_corte=None)
    monkeypatch.setattr("omnicad.timeline.calculo_aislado.leer_previa_visual", lambda salida, e: (estado, []))
    monkeypatch.setattr(comando, "_firma_previa", lambda o: "firma")
    monkeypatch.setattr(comando, "_magnitud_previa", lambda ctx, o: 1)
    PanelComando._recibir_previa(p)
    assert intervalos == [int(ms)]


# ------------------------------------------------------------ el costo real, con un proceso de verdad
LENTA = """
import sys
import time
sys.path.insert(0, {raiz!r})        # el mismo omnicad que el test, no el que instaló el venv
from omnicad.nucleo import aislado

_previa = aislado._TAREAS_JSON["previa_visual"]

def _lenta(**args):
    salida = _previa(**args)      # sincroniza el documento y calcula; lo lento va después, como un cálculo pesado
    time.sleep({segundos})
    return salida

aislado._TAREAS_JSON["previa_visual"] = _lenta
"""


def _previa_lenta(tmp_path, monkeypatch, segundos):
    """Los trabajadores que se abran desde ahora tardan `segundos` más en cada previa, después de rehacer el documento."""
    texto = LENTA.format(raiz=str(Path(aislado.__file__).parents[2]), segundos=segundos)
    (tmp_path / "sitecustomize.py").write_text(texto, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, (str(tmp_path), CLON, os.environ.get("PYTHONPATH")))))
    aislado.cerrar_trabajador()


def test_el_costo_de_reiniciar_no_cuenta_el_calculo_del_primer_pedido(tmp_path, monkeypatch):
    """Sobre un cuerpo ya movido por un paso anterior: el primer pedido del trabajador nuevo es una previa de 2 s."""
    _previa_lenta(tmp_path, monkeypatch, 2.0)
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 10, "height": 20})["ok"]
    assert api.llamar(s, "move_body", {"body": "op1.c1", "translate": [5, 0, 0]})["ok"]
    from omnicad.timeline.operaciones import OpPrimitiva
    op = OpPrimitiva("op9", forma="caja", largo="4 mm", ancho="4 mm", alto="4 mm")
    try:
        inicio = time.monotonic()
        salida = aislado.correr_json("previa_visual", {"receta": s.doc.a_dict(), "operacion": op.a_dict(),
                                                       "indice": None, "deflexion": 0.05, "angular": 0.3}, 120)
        total = time.monotonic() - inicio
        assert salida is not None and total > 2.0
        assert aislado.costo_reinicio() < total - 1.5     # antes contaba también los 2 s del cálculo
    finally:
        aislado.cerrar_trabajador()


# ------------------------------------------------------------ teclear «30» en la ventana: sin reiniciar el proceso
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "prueba_ui"))
_excepthook = sys.excepthook
import arnes as A  # noqa: E402  (instala un gancho de excepciones propio: se devuelve el de pytest)

sys.excepthook = _excepthook


def _campo(p, clave):
    w = p.widgets[clave]
    return w if isinstance(w, QLineEdit) else next(c for c in w.findChildren(QLineEdit) if c.isVisible())


def _teclear(p, clave, texto, pausa=0):
    """`pausa`: ms entre teclas, como una persona (el reloj de la previa corre entre «3» y «0»)."""
    campo = _campo(p, clave)
    QTest.mouseClick(campo, Qt.LeftButton)
    QTest.keyClick(campo, Qt.Key_A, Qt.ControlModifier)
    for letra in texto if pausa else [texto]:
        QTest.keyClicks(campo, letra)
        QTest.qWait(pausa)
    QTest.keyClick(campo, Qt.Key_Tab)


def _combo(w, dato):
    w.setCurrentIndex(w.findData(dato))


def _quieto(p, segundos=90):
    limite = time.monotonic() + segundos
    while (p._t_previa.isActive() or p._hijo_previa is not None or p._t_fina.isActive()) and time.monotonic() < limite:
        QTest.qWait(20)
    assert not A.ERRORES, A.ERRORES[-1]


def _base(s):
    api.llamar(s, "sketch_from_spec", {"name": "Perfil", "entities": [{"type": "circle", "center": [0, 0], "radius": 3}]})
    api.llamar(s, "create_construction_plane", {"plane": "XY", "offset": 40, "name": "Arriba"})
    api.llamar(s, "sketch_from_spec", {"name": "Seccion", "plane": "Arriba",
                                       "entities": [{"type": "circle", "center": [0, 0], "radius": 7}]})


def _bobina(s, v):
    p = A.abrir(v, "bobina")
    A.elegir(p, "plano", A.hit_plano(v, "XY"))
    # sección de 0,5 mm: con altura «3» (paso 1 mm) la bobina ya vale, así «3» también sale a calcular
    for clave, valor in (("diametro", "20"), ("revoluciones", "3"), ("tamano", "0.5")):
        _teclear(p, clave, valor)
    _combo(p.widgets["operacion"], "nuevo")
    return p, "altura"


def _solevacion(s, v):
    p = A.abrir(v, "solevacion")
    A.elegir(p, "secciones", A.hit_perfil(v, s, "Perfil"), A.hit_perfil(v, s, "Seccion"))
    tabla = p.widgets["secciones"].tabla
    QTest.mouseClick(tabla.viewport(), Qt.LeftButton, pos=tabla.visualItemRect(tabla.item(0, 0)).center())
    _combo(tabla.cellWidget(0, 1), "direccion")
    _combo(p.widgets["operacion"], "nuevo")
    return p, "angulo_inicio"


def _rosca(s, v):
    cid = next(iter(v.doc.estado_final.cuerpos))
    p = A.abrir(v, "rosca")
    A.elegir(p, "caras", A.hit_cara(v, cid))
    if p.seccion is not None:
        QTest.mouseClick(p.seccion.boton, Qt.LeftButton)
    p.widgets["modelada"].setChecked(True)
    _combo(p.widgets["tam_iso_metrica"], "M20")
    _quieto(p)
    p.widgets["largo_completo"].setChecked(False)
    _quieto(p)
    return p, "longitud"


def _cilindro_movido(s):
    api.llamar(s, "create_cylinder", {"radius": 10, "height": 60})
    api.llamar(s, "move_body", {"body": "op1.c1", "translate": [0, 0, 5]})     # el cuerpo ya lo modificó otro paso


@pytest.mark.parametrize("armar, abrir", [(_base, _bobina), (_base, _solevacion), (_cilindro_movido, _rosca)],
                         ids=["bobina", "solevacion", "rosca"])
def test_teclear_30_no_reinicia_el_proceso_de_calculo(tmp_path, monkeypatch, armar, abrir):
    """Con cada previa 3 s más lenta (más que lo que cuesta un trabajador nuevo, también en la base): la que saliera
    antes del último dígito seguiría en curso y se cortaría."""
    procesos = []
    original = aislado._Trabajador.__init__

    def contar(self, *a, **k):
        original(self, *a, **k)
        procesos.append(self.proceso.pid)

    monkeypatch.setattr(comando, "PREVIA_APARTE", True)      # los tests la calculan en la ventana (conftest)
    _previa_lenta(tmp_path, monkeypatch, 3.0)
    s = api.Sesion()
    armar(s)
    app, v = A.iniciar(s.doc)
    try:
        aislado.correr_json("recalcular_documento", {"receta": s.doc.a_dict()}, 120)     # trabajador que ya contestó
        assert aislado.costo_reinicio() < float("inf")
        p, clave = abrir(s, v)
        _quieto(p)              # lo elegido ya se ve (con 3 s más por previa, FL-1 puede reiniciar acá: no es el tecleo)
        monkeypatch.setattr(aislado._Trabajador, "__init__", contar)
        pedidos, crear = [], aislado.CalculoPendiente.__init__

        def anotar(self, tarea, datos, *a, **k):
            if tarea == "previa_visual" and datos.get("gruesa", True):     # la fina (REN-13) no es un pedido nuevo
                pedidos.append(p.widgets[clave].text().split()[0])    # la op se arma de los campos en ese instante
            crear(self, tarea, datos, *a, **k)

        monkeypatch.setattr(aislado.CalculoPendiente, "__init__", anotar)
        _teclear(p, clave, "30", pausa=60)                  # 60 ms entre teclas: menos que la espera de la previa
        _quieto(p)
        assert p._previa_ok, p.mensaje.text()
        assert p._previa_aparte                             # si no, no prueba el proceso aparte
        # lo que queda a la vista (_previa_ok: la previa mostrada es ultima_op) es el último valor tecleado
        assert str(p.comando.desde_op(p.ultima_op, p.ctx)[clave]).split()[0] == "30"
        assert procesos == [] and pedidos == ["30"]          # «3» no sale a calcular: la base lo mandaba y esperaba
        p.cancelar()
    finally:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
        aislado.cerrar_trabajador()


def test_la_primera_previa_liviana_no_espera(monkeypatch):
    """Empalme de una caja se calcula en la ventana: su 1.ª previa sale sin los 220 ms de la aparte."""
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)
    s = api.Sesion()
    cid = api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["result"]["bodies_created"][0]["id"]
    app, v = A.iniciar(s.doc)
    try:
        p = A.abrir(v, "empalme_3d")
        A.elegir(p, "aristas", A.hit_arista(v, cid))
        assert p._t_previa.isActive() and p._t_previa.interval() == 0
        _quieto(p)
        assert p._previa_ok and not p._previa_aparte and p._primera_aparte
        p.cancelar()
    finally:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()


def _hasta(condicion, segundos=60):
    limite = time.monotonic() + segundos
    while not condicion() and time.monotonic() < limite:
        QTest.qWait(10)
    assert condicion()


def _cerrar(app, v):
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def test_tras_un_corte_la_siguiente_no_se_corta_por_una_estimacion_inflada(monkeypatch):
    """La previa en frío que sigue a un corte (arranque + cálculo) no queda como estimación: con ella se cortaba cada
    cambio de valor y cada corte dejaba otra previa en frío (v2). El corte borra la estimación del panel."""
    # Lo que se protege es no pagar un arranque en frío al teclear: se cuentan los trabajadores nuevos que abre el pedido,
    # no los cortes ni los repuestos de REN-05 (abiertos tras una respuesta; pasarse a uno despierto no arranca nada).
    frios = []
    original = aislado._trabajador_vivo

    def contar():
        antes = aislado._trabajador, getattr(aislado, "_repuesto", None)
        t = original()
        if t not in antes:
            frios.append(t)
        return t

    monkeypatch.setattr(comando, "PREVIA_APARTE", True)
    s = api.Sesion()
    _base(s)
    app, v = A.iniciar(s.doc)
    try:
        aislado.correr_json("recalcular_documento", {"receta": s.doc.a_dict()}, 120)     # trabajador que ya contestó
        monkeypatch.setattr(aislado, "_trabajador_vivo", contar)
        p, clave = _solevacion(s, v)
        _quieto(p)
        _teclear(p, clave, "30")
        _quieto(p)
        p._t_fina.setInterval(10**6)        # sin la fina de 31 en el medio: se corta la gruesa que sigue en curso
        assert p._dura_previa is not None and frios == []      # limpia: trabajador listo, sin cola ni corte
        costo = aislado.costo_reinicio
        monkeypatch.setattr(aislado, "costo_reinicio", lambda: 0.0)      # el valor nuevo corta lo que esté en curso
        # REN-13: la gruesa de 31 termina antes de que llegue 32; se retiene su respuesta para que siga en curso
        sondear = aislado.CalculoPendiente.sondear
        monkeypatch.setattr(aislado.CalculoPendiente, "sondear", lambda self: None)
        campo = _campo(p, clave)
        campo.setText("31")
        _hasta(lambda: p._hijo_previa is not None)
        campo.setText("32")
        _hasta(lambda: p._previa_cortada)
        monkeypatch.setattr(aislado.CalculoPendiente, "sondear", sondear)
        monkeypatch.setattr(aislado, "costo_reinicio", costo)
        _quieto(p)
        assert len(frios) <= 1 and p._dura_previa is None      # la de después del corte no estima nada
        tras_corte = len(frios)
        campo.setText("33")
        _hasta(lambda: p._hijo_previa is not None)
        campo.setText("34")
        _quieto(p)
        assert len(frios) == tras_corte, "se cortó la previa con una estimación inflada"
        assert p._previa_ok and str(p.comando.desde_op(p.ultima_op, p.ctx)[clave]).split()[0] == "34"
        p.cancelar()
    finally:
        _cerrar(app, v)


def test_abrir_el_panel_y_aceptar_no_esperan(monkeypatch):
    """La espera de 220 ms es solo del tecleo: editar una bobina la calcula ya, y Aceptar tampoco espera."""
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)
    s = api.Sesion()
    assert api.llamar(s, "create_coil", {"diameter": 20, "revolutions": 3, "height": 30, "section_size": 2})["ok"]
    app, v = A.iniciar(s.doc)
    try:
        v.editar_operacion(next(o.id for o in v.doc.operaciones if o.TIPO == "bobina"))
        p = v.panel
        QTest.qWait(100)                                    # menos que la espera de la previa
        assert p._primera_aparte and (p._hijo_previa is not None or p._previa_ok)   # en curso o ya entregada
        _quieto(p)
        _teclear(p, "altura", "40", pausa=60)               # la 1.ª tecleada espera: Aceptar llega en medio
        inicio = time.monotonic()
        p.aceptar()
        assert time.monotonic() - inicio < comando.PREVIA_ESPERA_MAX_MS / 1000 and not p._t_previa.isActive()
        _hasta(lambda: v.panel is None)
        bobina = next(o for o in v.doc.operaciones if o.TIPO == "bobina")
        assert str(bobina.p["altura"]).split()[0] == "40"
    finally:
        _cerrar(app, v)


# ------------------------------------------------------------ REN-04b: lo que REN-04 dejó anotado
def test_un_campo_que_no_es_de_texto_tambien_espera_en_la_primera_aparte():
    """Enteros con flechas, listas y casillas pasan por `_cambiar` igual que el texto: cada clic no lanza un cálculo."""
    pedidos = []
    p = SimpleNamespace(valores={}, widgets={"n": object()}, _uso_cambios=0, _registrar_uso=lambda *a: None,
                        _actualizar_visibles=lambda: None, _tras_cambio=lambda clave: None,
                        _programar=lambda tecleo=False: pedidos.append(tecleo))
    PanelComando._cambiar(p, "n", 4)
    assert pedidos == [True]


class _Reloj:
    def __init__(self, intervalo=77):
        self.ms = intervalo

    def interval(self):
        return self.ms

    def setInterval(self, ms):
        self.ms = ms

    def start(self, ms=None):
        self.ms = self.ms if ms is None else ms


def test_lanzar_la_aparte_no_pisa_la_espera_con_los_ms_de_la_ventana():
    """Lanzar el cálculo aparte tarda ~0 ms: con eso el intervalo caía a 0 y las previas siguientes no esperaban."""
    p = SimpleNamespace(_sobre_hit=None, activa=None, valores={}, _t_previa=_Reloj(150), manipuladores=None,
                        _previa_aparte=False, _previa_ok=False)
    p._poner_intervalo_previa = lambda ms: PanelComando._poner_intervalo_previa(p, ms)
    p._calcular_previa_ahora = lambda en_ventana=False: setattr(p, "_previa_aparte", True)    # la manda aparte
    PanelComando._calcular_previa(p)
    assert p._t_previa.interval() == 150


@pytest.mark.parametrize("ms, intervalo", [(3, 0), (100, 100), (380, comando.PREVIA_ESPERA_MAX_MS), (float("inf"), comando.PREVIA_ESPERA_MAX_MS)])
def test_el_intervalo_sale_del_calculo_y_aguanta_un_valor_infinito(ms, intervalo):
    p = SimpleNamespace(_t_previa=_Reloj())
    PanelComando._poner_intervalo_previa(p, ms)
    assert p._t_previa.interval() == intervalo


def test_la_espera_de_las_siguientes_sale_del_calculo_aparte(monkeypatch):
    """La gruesa fija la espera; la fina que llega después no debe cambiarla (REN-13)."""
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)
    s = api.Sesion()
    _base(s)
    app, v = A.iniciar(s.doc)
    try:
        p, clave = _bobina(s, v)
        _quieto(p)
        medidas = {}
        previa_lista = p._previa_lista

        def registrar(estado):
            medidas[p._hijo_fino] = estado._ms_previa
            previa_lista(estado)

        monkeypatch.setattr(p, "_previa_lista", registrar)
        _teclear(p, clave, "30")
        _quieto(p)
        assert p._previa_aparte and medidas.keys() == {False, True}
        assert medidas[False] > comando.PREVIA_CUADRO_MS
        assert p._t_previa.interval() == int(min(medidas[False], comando.PREVIA_ESPERA_MAX_MS))
        p.cancelar()
    finally:
        _cerrar(app, v)


@pytest.mark.parametrize("con_cache, ahorro, esperado", [(True, None, float("inf")), (True, 20.0, 22.0), (False, None, 2.0)])
def test_costo_reinicio_con_cache(monkeypatch, con_cache, ahorro, esperado):
    """El vivo armó su documento con la caché de la ventana; uno nuevo tras un corte arranca sin ella y rehace los pasos
    cacheados (FL-18: su duración se suma; sin ella no se sabe y no se corta)."""
    vivo = SimpleNamespace(arranque=2.0, sincronizar=0.1, con_cache=con_cache, ahorro_cache=ahorro, cerrar=lambda: None)
    monkeypatch.setattr(aislado, "_trabajador", vivo)
    monkeypatch.setattr(aislado, "_repuesto", None)
    assert aislado.costo_reinicio() == esperado


def test_precalentar_guarda_lo_que_la_cache_le_ahorra(monkeypatch, tmp_path):
    vivo = SimpleNamespace(con_cache=False, ahorro_cache=None, cerrar=lambda: None)
    monkeypatch.setattr(aislado, "_previa_en_curso", None)
    monkeypatch.setattr(aislado, "_trabajador_vivo", lambda: vivo)
    monkeypatch.setattr(aislado, "_abrir_repuesto", lambda: None)
    monkeypatch.setattr(aislado, "_cache_para_trabajador",
                        lambda doc: {"carpeta": str(tmp_path), "pasos": [{"duracion": 1.5}, {"duracion": 2.0}]})
    monkeypatch.setattr(aislado, "CalculoPendiente", lambda *a, **k: SimpleNamespace(trabajador=vivo, limite=None))
    aislado.precalentar({"x": 1}, object())
    assert vivo.ahorro_cache == 3.5
    # otro documento armado al abrir en el mismo trabajador: el ahorro del anterior no vale, vuelve a "no se sabe"
    vivo.armo_abierto = True
    monkeypatch.setattr(aislado, "_trabajador", vivo)
    aislado.precalentar({"x": 2}, object())
    assert vivo.con_cache is True and vivo.ahorro_cache is None


def test_precalentar_con_cache_marca_al_trabajador(monkeypatch, tmp_path):
    vivo = SimpleNamespace(con_cache=False, ahorro_cache=None, cerrar=lambda: None)
    monkeypatch.setattr(aislado, "_previa_en_curso", None)
    monkeypatch.setattr(aislado, "_trabajador_vivo", lambda: vivo)
    monkeypatch.setattr(aislado, "_abrir_repuesto", lambda: None)
    monkeypatch.setattr(aislado, "_cache_para_trabajador", lambda doc: {"carpeta": str(tmp_path), "pasos": [{}]})
    monkeypatch.setattr(aislado, "CalculoPendiente", lambda *a, **k: SimpleNamespace(trabajador=vivo, limite=None))
    aislado.precalentar({"x": 1}, object())
    assert vivo.con_cache is True


def test_el_reintento_de_b418_no_cuenta_lo_perdido_como_duracion(monkeypatch):
    """Un pedido perdido y reenviado dejaba la duración de los dos intentos como estimación de la próxima previa."""
    c = object.__new__(aislado.CalculoPendiente)
    c.inicio = c.inicio_calculo = time.monotonic() - 100
    c.tope, c.reintentada, c.proceso = 1e9, False, object()
    c.trabajador = SimpleNamespace(perdido=lambda: True, motivo_perdido=lambda: None)
    c._termino = lambda: False
    monkeypatch.setattr(aislado, "_previa_en_curso", c)
    monkeypatch.setattr(aislado, "cerrar_trabajador", lambda **k: None)
    assert c.sondear() is None and c.reintentada
    assert time.monotonic() - c.inicio_calculo < 5 < time.monotonic() - c.inicio
