"""REN-08: abrir Preferencias no repite trabajo que no cambia (la lectura de las fuentes) ni espera al PATH en el hilo de la ventana."""
import gc
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _dialogos_destruidos_en_este_hilo():
    """Un diálogo de Preferencias SIN ventana madre (los de estas pruebas; la app siempre le pone una) queda en un ciclo:
    si lo recoge la basura desde otro hilo, Qt se cae con un segmentation fault en una prueba cualquiera de después."""
    yield
    gc.collect()


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_la_lectura_de_fuentes_se_hace_una_vez_por_familia(app, monkeypatch):
    from omnicad.ui import preferencias as pref
    llamadas = []
    monkeypatch.setattr(pref.QFontDatabase, "writingSystems", staticmethod(lambda f: llamadas.append(f) or []))
    pref._se_lee_en_latin.cache_clear()
    for _ in range(3):
        pref._se_lee_en_latin("Familia X")
    assert llamadas == ["Familia X"]          # sin la caché serían 3 llamadas (370 familias × 2 listas por apertura)
    pref._se_lee_en_latin.cache_clear()


def test_buscar_el_cli_no_corre_en_el_hilo_de_la_ventana(app, monkeypatch, tmp_path):
    from omnicad.asistente import config as config_asistente
    from omnicad.ui import preferencias as pref
    hilos = []
    monkeypatch.setattr(pref, "ejecutable", lambda tipo: hilos.append(threading.current_thread()) or f"/bin/{tipo}")
    monkeypatch.setattr(pref, "_ULTIMAS_RUTAS_CLI", None)
    from PySide6.QtCore import QSettings
    dlg = pref.DialogoPreferencias(pref.Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.Format.IniFormat)))
    dlg._ir(dlg._items["asistente"])           # la página del asistente se arma al mostrarla y ahí arranca la búsqueda
    for _ in range(100):                       # el hilo termina solo; se espera procesando eventos
        app.processEvents()
        if len(hilos) >= len(config_asistente.AGENTES_LOCALES) and dlg._rutas is not None:
            break
        threading.Event().wait(0.02)
    assert hilos and all(h is not threading.main_thread() for h in hilos)
    assert dlg._rutas and next(iter(dlg._rutas.values())).startswith("/bin/")


def _dialogo(tmp_path, inicial="general"):
    from PySide6.QtCore import QSettings
    from omnicad.ui import preferencias as pref
    prefs = pref.Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.Format.IniFormat))
    return prefs, pref.DialogoPreferencias(prefs, None, inicial)


def test_solo_se_arma_la_pagina_que_se_ve(app, tmp_path):
    from omnicad.ui import preferencias as pref
    _prefs, dlg = _dialogo(tmp_path)
    assert len(dlg._pendientes) == len(pref.PAGINAS) - 1       # sin la caché de páginas se arman todas al abrir
    assert "interfaz/fuente" not in dict.keys(dlg.controles)      # Apariencia (la de las 370 fuentes) sigue sin armar


def test_una_pagina_sin_armar_se_arma_al_pedir_su_control_o_al_mostrarla(app, tmp_path):
    _prefs, dlg = _dialogo(tmp_path)
    assert dlg.controles["interfaz/fuente"] is not None            # pedir el control arma su página
    assert "interfaz/fuente" in dict.keys(dlg.controles)
    dlg._ir(dlg._items["registro"])                                # mostrarla también
    assert "registro/detallado" in dict.keys(dlg.controles)
    assert dlg.pila.currentWidget().layout() is not None


def test_valores_y_aceptar_cubren_las_paginas_sin_armar(app, tmp_path):
    from omnicad.ui import preferencias as pref
    prefs, dlg = _dialogo(tmp_path)
    valores = dlg.valores()                                        # el público arma todo
    assert not dlg._pendientes
    assert set(pref.CLAVES_GRAFICOS) | set(pref.CLAVES_APARIENCIA) | set(pref.CLAVES_ASAS) <= set(valores)
    dlg.controles["graficos/preset"]                               # una página armada después sigue aplicando
    prefs["interfaz/tamano_pct"] = 120                             # una pref de página sin armar no se pierde
    _prefs2, dlg2 = _dialogo(tmp_path)
    assert dlg2._aplicar()
    assert prefs["interfaz/tamano_pct"] == 120
