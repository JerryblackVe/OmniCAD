# -*- coding: utf-8 -*-
"""B-546: con el llavero (17 perfiles) Extruir no traba la ventana al abrir ni al teclear la distancia. Cortar la previa
vieja ya no espera en el hilo principal a que muera su trabajador (~200 ms), y un perfil sobre una cara del sólido no
arma el clasificador de puntos (~70 ms con 414 caras)."""
import threading
from types import SimpleNamespace

from omnicad.nucleo import aislado
from omnicad.ui.comandos import comunes
from test_p99_perfil_apoyado import _apoyado, escena  # noqa: F401 — fixture
from test_ren05_repuesto import _documento_movido, _esperar, _memoria_sobrada, _previa  # noqa: F401 — fixture


def test_b546_cortar_la_previa_no_espera_al_trabajador_en_el_hilo_principal():
    _, datos = _documento_movido()
    aislado.cerrar_trabajador()
    _previa(datos)
    trabajador = aislado._trabajador
    carpeta, original, hilos = trabajador.carpeta, trabajador.proceso.wait, []
    trabajador.proceso.wait = lambda *a, **k: hilos.append(threading.get_ident()) or original(*a, **k)
    calculo = aislado.CalculoPendiente("previa_visual", datos)
    assert calculo.trabajador is trabajador
    calculo.cancelar(ya=True)                       # un valor nuevo corta la previa en curso (REN-04)
    assert aislado._trabajador is None
    _esperar(lambda: hilos and not carpeta.exists(), 10)
    assert threading.main_thread().ident not in hilos
    assert trabajador.proceso.poll() is not None    # muerto y recogido: no queda un zombi
    aislado.cerrar_trabajador()


def test_b546_al_cerrar_el_documento_se_espera_como_siempre():
    _, datos = _documento_movido()
    aislado.cerrar_trabajador()
    _previa(datos)
    trabajador = aislado._trabajador
    aislado.cerrar_trabajador()
    assert trabajador.proceso.poll() is not None and not trabajador.carpeta.exists()


def test_b546_cerrar_no_pierde_el_trabajador_que_otro_hilo_abre_mientras_tanto(monkeypatch):
    nuevo = SimpleNamespace(cerrar=lambda *a, **k: None)     # el cierre entre pruebas lo cierra

    class Viejo:
        def cerrar(self):                           # mientras espera al muerto, deshacer abre otro desde su hilo
            monkeypatch.setattr(aislado, "_trabajador", nuevo)

    monkeypatch.setattr(aislado, "_trabajador", Viejo())
    aislado.cerrar_trabajador(repuesto=False)
    assert aislado._trabajador is nuevo             # sin referencia quedaba vivo y sin cerrar


def test_b546_perfil_sobre_una_cara_no_arma_el_clasificador(escena, monkeypatch):  # noqa: F811
    ctx, hits = escena
    armados = []
    monkeypatch.setattr(comunes.geo, "clasificadores", lambda forma: armados.append(forma) or [])
    assert _apoyado(ctx, [hits["sobre la cara de B"]])
    assert armados == []
