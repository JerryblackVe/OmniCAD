"""B-2611: en modo en vivo el avance llega al cliente MCP por el puente, y las versiones con y sin avance se entienden."""
import asyncio
import threading
import time
from types import SimpleNamespace

from mcp.client import Client
from PySide6.QtTest import QTest
from test_puente import Cliente, _cliente, app_qt, puente, ventana  # noqa: F401
from test_puente_mcp import PuenteFalso, archivo  # noqa: F401

from omnicad import api
from omnicad.api import protocolo_puente as proto
from omnicad.servidor_mcp import crear_servidor
from omnicad.servidor_mcp.puente_cliente import ClientePuente


def _animacion(sesion):
    assert api.llamar(sesion, "create_box", {"length": 5, "width": 5, "height": 5})["ok"]
    assert api.llamar(sesion, "create_storyboard", {"name": "Video"})["ok"]
    cid = next(iter(sesion.doc.estado_final.cuerpos))
    assert api.llamar(sesion, "add_animation_action", {"storyboard": "Video", "bodies": [cid],
                                                       "translation": [20, 0, 0], "start": 0, "duration": 2})["ok"]


def _en_hilo(funcion):
    """Corre el cliente en otro hilo mientras este atiende la ventana."""
    salida = []
    hilo = threading.Thread(target=lambda: salida.append(funcion()), daemon=True)
    hilo.start()
    limite = time.time() + 60
    while hilo.is_alive():
        assert time.time() < limite, "el cliente no terminó"
        QTest.qWait(5)
    return salida[0]


def test_el_avance_de_la_ventana_llega_al_cliente_mcp(puente, ventana, tmp_path):  # noqa: F811
    _animacion(api.Sesion(ventana.doc))
    avances = []

    async def anotar(progreso, total, mensaje):
        avances.append((progreso, total))

    servidor = crear_servidor(api.Sesion(), modo="vivo", cliente=ClientePuente())

    async def caso():
        async with Client(servidor) as c:
            return await c.call_tool("export_animation_video", {"path": str(tmp_path / "a.gif"), "width": 32,
                                                                "height": 24, "fps": 1}, progress_callback=anotar)

    r = _en_hilo(lambda: asyncio.run(caso()))
    servidor.cerrar()
    assert not r.is_error, r.content[0].text
    assert avances == [(1, 4), (2, 4), (3, 4), (4, 4)] and puente.sesion.al_avanzar is None


def test_un_cliente_sin_avance_contra_la_app_con_avance_recibe_una_sola_linea(puente, ventana, tmp_path):  # noqa: F811
    _animacion(api.Sesion(ventana.doc))
    c = _cliente(puente)                        # el pedido de antes: sin "progress"
    assert isinstance(c, Cliente)
    r = c.pedir("export_animation_video", {"path": str(tmp_path / "a.gif"), "width": 32, "height": 24, "fps": 1})
    assert r["ok"], r
    QTest.qWait(50)
    assert not c.buffer and not bytes(c.s.readAll())


def test_un_cliente_con_avance_contra_una_app_sin_avance(archivo):  # noqa: F811
    falso = PuenteFalso(archivo)                # contesta una línea y no mira "progress", como la app de antes
    try:
        avances = []
        c = ClientePuente(archivo)
        assert c.llamar("motion_study", {}, avance=lambda *a: avances.append(a))["ok"]
        assert c.llamar("create_box", {})["ok"] and avances == []
        assert falso.pedidos[0]["progress"] is True and "progress" not in falso.pedidos[1]
        c.cerrar()
    finally:
        falso.apagar()


def test_la_app_no_encola_avances_a_quien_no_lee(puente):  # noqa: F811
    escrito = []
    socket = SimpleNamespace(bytesToWrite=lambda: 10**6, write=escrito.append, flush=lambda: None)
    puente._avance(socket, 1)(1, 2, "x")
    assert escrito == []
    socket.bytesToWrite = lambda: 0
    puente._avance(socket, 1)(1, 2, "x")
    assert escrito == [proto.linea({"id": 1, "progress": [1, 2, "x"]})]


def test_un_cliente_mcp_que_deja_de_leer_no_frena_cada_aviso():
    enviados = []

    async def nunca_sale(*args):
        enviados.append(args)
        await asyncio.Event().wait()

    sesion = api.Sesion()
    servidor = crear_servidor(sesion)

    def herramienta_larga(nombre, args):
        for i in range(200):
            sesion.informar_avance(i + 1, 200, "paso")
        return {"ok": True}

    servidor.despachar = herramienta_larga

    async def caso():
        inicio = time.monotonic()
        await servidor.en_hilo(servidor._despachar_con_avance, "x", {}, SimpleNamespace(report_progress=nunca_sale),
                               asyncio.get_running_loop())
        return time.monotonic() - inicio

    assert asyncio.run(caso()) < 2 and len(enviados) == 1
    servidor.cerrar()
