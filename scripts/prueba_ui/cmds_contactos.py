# -*- coding: utf-8 -*-
"""ENSAMBLAR › contactos (PRUEBA-CMDS-2, tanda 4): con componentes de verdad (no con un boceto abierto, que es lo que ya probaba
grupo_b_boceto.py). Nuevo conjunto (panel: elegir 2 cuerpos, Enter), Activar conjuntos / todos / Desactivar todos. Eventos simulados; nunca el cursor real."""
import arnes as A
from omnicad import api

AR = "CMDS·CONTACTOS"
s = api.Sesion()


def L(nombre, **a):
    r = api.llamar(s, nombre, a)
    assert r["ok"], (nombre, a, r)
    return r["result"]


def caja(x):
    return L("create_box", length=20, width=20, height=20, x=x)["bodies_created"][0]["id"]


b1, b2, b3 = caja(0), caja(60), caja(120)
L("create_component", bodies=[b1], name="CA", grounded=True)
L("create_component", bodies=[b2], name="CB")
L("create_component", bodies=[b3], name="CC")
app, v = A.iniciar(s.doc)
MS = []
_m = v.mensaje
v.mensaje = lambda texto, ms=5000: (MS.append(texto), _m(texto, ms))[1]


def info():
    return L("get_contact_sets")


def prueba():
    A.reg(AR, "arranca sin conjuntos y apagado", info()["mode"] == "none" and not info()["sets"], info())
    # Nuevo conjunto: el panel pide 2 cuerpos de componentes distintos
    p = A.abrir(v, "contactos_nuevo")
    A.reg(AR, "Nuevo conjunto: abre el panel", p is not None, "")
    p.aceptar()
    A.esperar(250)
    A.reg(AR, "Aceptar sin elegir no crea nada y avisa", not _conjuntos() and p.mensaje.isVisible(), p.mensaje.text() if p.mensaje.isVisible() else "")
    A.elegir(p, "cuerpos", A.hit_cuerpo(v, b1), A.hit_cuerpo(v, b2))
    p.aceptar()
    A.esperar(400)
    A.reg(AR, "Nuevo conjunto: con CA y CB crea un conjunto", len(_conjuntos()) == 1, _conjuntos())
    A.foto(v, "cmds_contactos_conjunto")
    # los tres modos
    for clave, modo, texto in (("contactos_activar", "sets", "conjuntos"), ("contactos_todos", "all", "todos"),
                               ("contactos_desactivar", "none", "desactivados")):
        MS.clear()
        v.acciones[clave].trigger()
        A.esperar(250)
        A.reg(AR, f"{clave}: el modo queda en «{modo}» y lo dice", info()["mode"] == modo and any(texto in m for m in MS), (info()["mode"], MS[-1:]))
    A.reg(AR, "sin excepciones en slots de Qt", not A.ERRORES, A.ERRORES[:1])


def _conjuntos():
    return info()["sets"]


A.correr(AR, prueba)
A.guardar_registro("cmds_contactos")
print("ERRORES", A.ERRORES)
