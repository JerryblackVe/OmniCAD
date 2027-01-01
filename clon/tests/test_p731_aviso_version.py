# -*- coding: utf-8 -*-
"""P-731 · Aviso de versión nueva. Nunca se llama a GitHub ni se ejecuta un instalador: la red son respuestas falsas o un
servidor local, y `subprocess.Popen` está reemplazado."""
import hashlib
import io
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PySide6.QtCore import QRect, QSettings
from PySide6.QtWidgets import QApplication

from omnicad import VERSION, actualizaciones as act, api
from omnicad.ui import aviso_version, temas
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

INSTALADOR = b"MZ instalador de mentira " * 40_000        # ~1 MB: varios trozos
SHA = hashlib.sha256(INSTALADOR).hexdigest()


def release(numero="9.0.0", **cambios):
    nombre = f"OmniCAD-{numero}-windows-instalador.exe"
    datos = {"tag_name": f"v{numero}", "draft": False, "prerelease": False,
             "body": "### Agregado\n- **Mover** más fácil.\n- Otra cosa.\n",
             "assets": [{"name": nombre, "size": len(INSTALADOR), "digest": f"sha256:{SHA}",
                         "browser_download_url": f"https://github.com/{act.REPO}/releases/download/v{numero}/{nombre}"}]}
    datos.update(cambios)
    return datos


class Respuesta(io.BytesIO):
    pass


@pytest.fixture
def red(monkeypatch):
    """La red falsa: red["api"] es el JSON (bytes o dict) y red["exe"] los bytes del instalador; una excepción se lanza."""
    estado = {"api": release(), "exe": INSTALADOR, "pedidos": []}

    def abrir(url, espera):
        estado["pedidos"].append(url)
        valor = estado["api" if url == act.API else "exe"]
        if isinstance(valor, Exception):
            raise valor
        return Respuesta(json.dumps(valor).encode() if isinstance(valor, dict) else valor)

    monkeypatch.setattr(act, "_abrir", abrir)
    return estado


def version():
    return act.leer_release(release())


# ---------------------------------------------------------------- sin ventana
def test_mayor_igual_menor_previa_y_borrador():
    assert version().numero == "9.0.0" and version().novedad == "Mover más fácil."
    assert act.leer_release(release(VERSION)) is None
    assert act.leer_release(release("0.0.1")) is None
    assert act.leer_release(release(prerelease=True)) is None
    assert act.leer_release(release(draft=True)) is None
    assert act.leer_release(release(tag_name="v9.0.0-rc1")) is None
    assert act.leer_release(release("0.10.0"), actual="0.9.9").numero == "0.10.0"


def test_la_novedad_es_texto_plano_y_corta():
    assert act.novedad_corta("- **Rosca:** [más](http://x) `fina`\x07") == "Rosca: más fina"
    larga = act.novedad_corta("- " + "palabra " * 50)
    assert len(larga) <= act.TOPE_NOVEDAD + 1 and larga.endswith("…")
    assert act.novedad_corta(None) == "" and act.novedad_corta("sin viñetas") == ""
    assert act.novedad_corta("- **Mirar la pieza sin tocarla:** al lado del cubo…") == "Mirar la pieza sin tocarla."
    assert act.leer_release(release(assets=5)).url == ""


@pytest.mark.parametrize("cambio", [
    {"digest": None}, {"digest": "sha256:123"}, {"digest": "md5:" + "a" * 32}, {"size": 0}, {"size": "10"},
    {"size": act.TOPE_INSTALADOR + 1}, {"name": "..\\..\\mal.exe"},
    {"browser_download_url": "https://github.com/otro/repo/releases/download/v9.0.0/OmniCAD-9.0.0-windows-instalador.exe"},
    {"browser_download_url": "http://github.com/JerryblackVe/OmniCAD/releases/download/v9.0.0/x.exe"},
])
def test_sin_instalador_comprobable_no_hay_descarga(cambio, tmp_path):
    datos = release()
    datos["assets"][0].update(cambio)
    v = act.leer_release(datos)
    assert v.numero == "9.0.0" and v.url == ""
    with pytest.raises(act.ErrorActualizacion):
        act.descargar(v, tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("respuesta", [b"{roto", b"[]", b"{}", b"x" * (act.TOPE_JSON + 1), b"[" * 100_000,
                                       urllib.error.URLError("sin red"), TimeoutError("lento")],
                         ids=["rota", "lista", "vacia", "enorme", "anidada", "sin_red", "lenta"])   # cortos: Windows corta en 32 767
def test_respuesta_rara_o_sin_red(red, respuesta):
    red["api"] = respuesta
    with pytest.raises(act.ErrorActualizacion):
        act.consultar()


def test_solo_https_de_github():
    assert act.permitida("https://github.com/a") and act.permitida("https://release-assets.githubusercontent.com/a?t=1")
    for mala in ("http://github.com/a", "https://github.com.malo.com/a", "https://malo.com/github.com",
                 "https://x@github.com/a", "https://github.com:8443/a", "file:///etc/passwd", "https://[roto"):
        assert not act.permitida(mala), mala


class _Servidor(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/fuera":
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/exe")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", "1000")
        self.end_headers()
        try:
            for _ in range(100 if self.path == "/lento" else 1):
                self.wfile.write(b"x" * (1 if self.path == "/lento" else 1000))
                self.wfile.flush()
                if self.path == "/lento":
                    time.sleep(0.05)
        except OSError:
            pass


@pytest.fixture
def servidor(monkeypatch):
    s = ThreadingHTTPServer(("127.0.0.1", 0), _Servidor)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{s.server_port}"
    monkeypatch.delenv("OMNICAD_SIN_AVISO_VERSION", raising=False)
    monkeypatch.setattr(act, "permitida", lambda url: url.startswith(base + "/"))   # solo este host, como GitHub
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    yield base
    s.shutdown()
    s.server_close()


def test_redireccion_a_otro_dominio_se_corta(servidor):
    with pytest.raises(urllib.error.URLError, match="fuera de GitHub"):
        act._abrir(servidor + "/fuera", 5)


def test_un_servidor_que_gotea_no_cuelga_la_consulta(servidor, monkeypatch):
    monkeypatch.setattr(act, "API", servidor + "/lento")
    monkeypatch.setattr(act, "ESPERA_CONSULTA", 0.3)
    antes = time.monotonic()
    with pytest.raises(act.ErrorActualizacion):
        act.consultar()
    assert time.monotonic() - antes < 3


def test_descarga_comprobada(red, tmp_path):
    avances = []
    ruta = act.descargar(version(), tmp_path, progreso=avances.append)
    assert ruta.name == "OmniCAD-9.0.0-windows-instalador.exe" and ruta.read_bytes() == INSTALADOR
    assert avances[-1] == 100 and [p.name for p in tmp_path.iterdir()] == [ruta.name]
    assert act.descargar(version(), tmp_path) == ruta and len(red["pedidos"]) == 1       # no se baja de nuevo


@pytest.mark.parametrize("bajado", [b"X" + INSTALADOR[1:], INSTALADOR[:-5], INSTALADOR + b"de mas",
                                    OSError(28, "disco lleno"), urllib.error.URLError("sin red")],
                         ids=["cambiado", "corto", "largo", "lleno", "sin_red"])
def test_descarga_mala_no_deja_nada(red, tmp_path, bajado):
    red["exe"] = bajado
    with pytest.raises(act.ErrorActualizacion) as e:
        act.descargar(version(), tmp_path)
    assert not list(tmp_path.iterdir())
    if getattr(bajado, "errno", None) == 28:
        assert "lugar en el disco" in str(e.value)
    assert len(str(e.value)) <= 60


def test_cancelar_a_mitad(red, tmp_path):
    avances = []
    assert act.descargar(version(), tmp_path, progreso=avances.append, cancelado=lambda: bool(avances)) is None
    assert avances and avances[-1] < 100 and not list(tmp_path.iterdir())


def test_limpiar_borra_lo_propio_y_viejo(tmp_path):
    for nombre in ("a.parcial", "OmniCAD-0.0.1-windows-instalador.exe", "OmniCAD-9.0.0-windows-instalador.exe", "nota.txt"):
        (tmp_path / nombre).write_text("x")
    act.limpiar(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["OmniCAD-9.0.0-windows-instalador.exe", "nota.txt"]


def test_herramienta_para_agentes(red):
    s = api.Sesion()
    r = api.llamar(s, "check_for_update", {})
    assert r["ok"] and json.dumps(r).count("9.0.0") >= 2
    red["api"] = urllib.error.URLError("sin red")
    assert api.llamar(s, "check_for_update", {})["error_kind"] == "UPDATE_CHECK_FAILED"


# ---------------------------------------------------------------- la tarjeta
@pytest.fixture
def ventana(tmp_path, monkeypatch, red):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(act, "carpeta", lambda: tmp_path / "actualizaciones")
    prefs = Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))
    v = VentanaPrincipal(prefs=prefs)
    v.resize(1366, 728)
    v.show()
    lanzados = []
    monkeypatch.setattr(aviso_version.subprocess, "Popen", lambda args, **k: lanzados.append((args, k)))
    monkeypatch.setattr(v.aviso_version, "_avisar", lambda texto: lanzados.append(texto))
    v.aviso_version.instalable = True
    v.lanzados = lanzados
    yield v
    v.doc.modificado = False
    v.close()


def esperar(condicion, segundos=5):
    limite = time.monotonic() + segundos
    while not condicion():
        QApplication.processEvents()
        assert time.monotonic() < limite, "no pasó a tiempo"
        time.sleep(0.005)


def boton(v, rotulo):
    return v.aviso_version.tarjeta.botones[rotulo]


def buscar(v):
    hilo = v.aviso_version.buscar()
    if hilo is not None:
        hilo.join(5)
    QApplication.processEvents()
    return hilo


def test_no_busca_sola_al_armar_la_ventana(ventana, red):
    assert red["pedidos"] == [] and ventana.aviso_version.tarjeta.isHidden()


def test_una_vez_por_dia(ventana, red):
    assert buscar(ventana) is not None
    assert not ventana.aviso_version.tarjeta.isHidden()
    assert ventana.aviso_version.tarjeta.texto.text() == "OmniCAD 9.0.0 · Mover más fácil."
    boton(ventana, "Después").click()
    assert ventana.aviso_version.tarjeta.isHidden()
    assert buscar(ventana) is None and len(red["pedidos"]) == 1
    ventana.prefs.q.setValue("actualizaciones/ultima", "2000-01-01")        # al día siguiente vuelve a avisar
    assert buscar(ventana) is not None and not ventana.aviso_version.tarjeta.isHidden()
    assert ventana.prefs.q.value("actualizaciones/ultima") == date.today().isoformat()


def test_apagado_en_preferencias(ventana, red):
    ventana.prefs["general/avisar_versiones"] = False
    assert buscar(ventana) is None and red["pedidos"] == []


@pytest.mark.parametrize("respuesta", [urllib.error.URLError("sin red"), b"{roto", release(VERSION)])
def test_sin_novedad_o_con_error_no_se_ve_nada(ventana, red, respuesta):
    red["api"] = respuesta
    buscar(ventana)
    assert ventana.aviso_version.tarjeta.isHidden() and ventana.lanzados == []


def bajar(v):
    buscar(v)
    boton(v, "Actualizar").click()
    esperar(lambda: "Instalar ahora" in v.aviso_version.tarjeta.botones)


def test_instalar_ahora_con_cambios_y_cancelar_no_instala(ventana, monkeypatch):
    bajar(ventana)
    assert ventana.lanzados == []                                 # bajar no instala
    ventana.doc.modificado = True
    preguntas = []
    monkeypatch.setattr(ventana, "_preguntar", lambda *a, **k: preguntas.append(a) or 2)    # Cancelar
    boton(ventana, "Instalar ahora").click()
    assert preguntas and ventana.isVisible() and ventana.lanzados == [] and ventana.doc.modificado
    ventana.close()                                               # tampoco al cerrar después, sin haberlo pedido
    assert ventana.lanzados == []


def test_instalar_ahora_guardado_o_descartado_abre_el_instalador_sin_shell(ventana, monkeypatch):
    bajar(ventana)
    ventana.doc.modificado = True
    monkeypatch.setattr(ventana, "_preguntar", lambda *a, **k: 1)       # No guardar
    boton(ventana, "Instalar ahora").click()
    assert not ventana.isVisible()
    (args, opciones), = ventana.lanzados
    assert args == [str(ventana.aviso_version.ruta)] and not opciones.get("shell")


def test_al_cerrar(ventana):
    bajar(ventana)
    boton(ventana, "Al cerrar").click()
    assert ventana.aviso_version.tarjeta.isHidden() and ventana.lanzados == [] and ventana.isVisible()
    ventana.close()
    assert len(ventana.lanzados) == 1


def test_si_el_archivo_cambio_no_se_ejecuta(ventana):
    bajar(ventana)
    ruta = ventana.aviso_version.ruta
    ruta.write_bytes(b"X" + INSTALADOR[1:])
    boton(ventana, "Instalar ahora").click()
    assert ventana.lanzados == ["La descarga no coincide. No se instaló nada."] and not ruta.exists()


def test_sha_malo_muestra_el_error_y_no_ofrece_instalar(ventana, red):
    red["exe"] = b"X" + INSTALADOR[1:]
    buscar(ventana)
    boton(ventana, "Actualizar").click()
    esperar(lambda: "Reintentar" in ventana.aviso_version.tarjeta.botones)
    assert "Instalar ahora" not in ventana.aviso_version.tarjeta.botones and ventana.aviso_version.ruta is None


def test_cancelar_en_la_tarjeta(ventana, monkeypatch):
    seguir = threading.Event()
    canceladas = []

    def lenta(v, progreso, cancelado):
        progreso(60)
        seguir.wait(5)
        canceladas.append(cancelado())
        return None

    monkeypatch.setattr(act, "descargar", lenta)
    buscar(ventana)
    boton(ventana, "Actualizar").click()
    t = ventana.aviso_version.tarjeta
    esperar(lambda: t.titulo.text() == "Bajando… 60 %")
    assert t.barra.value() == 60 and not t.barra.isHidden()
    boton(ventana, "Cancelar").click()
    seguir.set()
    esperar(lambda: canceladas == [True])
    assert t.titulo.text() == "Hay una versión nueva" and t.barra.isHidden()


@pytest.mark.parametrize("instalable,digest", [(False, True), (True, False)])
def test_sin_instalador_se_abre_la_pagina(ventana, red, monkeypatch, instalable, digest):
    abiertas = []
    monkeypatch.setattr(aviso_version.QDesktopServices, "openUrl", lambda u: abiertas.append(u.toString()))
    if not digest:
        red["api"]["assets"][0]["digest"] = None
    ventana.aviso_version.instalable = instalable
    buscar(ventana)
    boton(ventana, "Actualizar").click()
    assert abiertas == [f"https://github.com/{act.REPO}/releases/tag/v9.0.0"] and len(red["pedidos"]) == 1


def test_no_roba_el_foco_ni_tapa_otra_tarjeta(ventana):
    ventana.paginas.setCurrentWidget(ventana.trabajo)
    QApplication.processEvents()
    ventana.visor.setFocus()
    foco = QApplication.focusWidget()
    buscar(ventana)
    QApplication.processEvents()
    t = ventana.aviso_version.tarjeta
    assert QApplication.focusWidget() is foco

    def rect(w):
        return QRect(w.mapTo(ventana, w.rect().topLeft()), w.size())

    otras = [w for w in (*ventana.area.abajo_izq, *ventana.area.arriba_izq, ventana.area.barra) if w.isVisible()]
    assert otras and all(not rect(w).intersects(rect(t)) for w in otras)
    assert rect(ventana).contains(rect(t)) and rect(t).center().x() < ventana.width() / 2
    assert rect(t).center().y() > ventana.height() / 2


def sin_recortes(v):
    """Cada renglón y botón entra entero en la tarjeta, en todos sus estados."""
    QApplication.processEvents()
    t = v.aviso_version.tarjeta
    piezas = [t.signo, t.titulo, t.texto, *t.botones.values()]
    assert all(t.rect().contains(w.geometry()) and w.height() >= w.minimumSizeHint().height() for w in piezas), \
        [(w.geometry(), w.minimumSizeHint()) for w in piezas]
    assert t.height() >= t.layout().totalHeightForWidth(t.width())


@pytest.mark.parametrize("letra", [100, 150])
def test_entra_entera_en_cada_estado_y_no_tapa_nada(ventana, letra):
    ventana.prefs["interfaz/tamano_pct"] = letra
    ventana.aplicar_preferencias()
    ventana.paginas.setCurrentWidget(ventana.trabajo)
    av = ventana.aviso_version
    av.mostrar(version())
    t = av.tarjeta

    def rect(w):
        return QRect(w.mapTo(ventana, w.rect().topLeft()), w.size())

    av._descarga += 1
    for estado in (lambda: None, lambda: av._terminar(av._descarga, "No hay lugar en el disco."),
                   lambda: av._terminar(av._descarga, aviso_version.act.carpeta() / "x.exe")):
        estado()
        sin_recortes(ventana)
        esperar(lambda: not any(rect(w).intersects(rect(t)) for w in
                                (*ventana.area.abajo_izq, *ventana.area.arriba_izq, ventana.area.barra) if w.isVisible()))
    ventana.mostrar_inicio()
    esperar(lambda: t.y() + t.height() > ventana.paginas.height() / 2)
    sin_recortes(ventana)


def test_al_entrar_a_un_boceto_no_tapa_sus_barras(ventana):
    from omnicad.nucleo import geometria as g
    from omnicad.restricciones import Boceto

    buscar(ventana)
    ventana.modo_boceto.iniciar(Boceto(), g.Plano("XY"), {"op": None, "plano": "XY"})
    t = ventana.aviso_version.tarjeta
    area = ventana.area

    def rect(w):
        return QRect(w.mapTo(ventana, w.rect().topLeft()), w.size())

    otras = lambda: [w for w in (area.barra_boceto, area.paleta, area.barra, *area.abajo_izq, *area.arriba_izq)  # noqa: E731
                     if w is not None and w.isVisible()]
    esperar(lambda: area.barra_boceto is not None and area.barra_boceto.isVisible()
            and not any(rect(w).intersects(rect(t)) for w in otras()))
    ventana.modo_boceto.cancelar()
    QApplication.processEvents()


def test_se_lee_en_todos_los_temas():
    for clave, tema in temas.INCLUIDOS.items():
        c = tema["colores"]
        for texto, fondo in (("enlace", "flotante"), ("texto", "flotante"), ("boton_primario_texto", "boton_primario")):
            assert temas.razon_contraste(c[texto], c[fondo]) >= 3, (clave, texto)
