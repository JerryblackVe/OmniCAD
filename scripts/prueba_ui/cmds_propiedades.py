# -*- coding: utf-8 -*-
"""INSPECCIONAR › Propiedades (PRUEBA-CMDS): sin selección avisa, con un cuerpo abre su tabla, con dos muestra el total.
Eventos simulados (se dispara la acción de la cinta); nunca el cursor real."""
import arnes as A
from omnicad import api
from PySide6.QtWidgets import QTableWidget

AR = "CMDS·PROPIEDADES"
s = api.Sesion()
for nombre, x in (("A", 0), ("B", 60)):
    r = api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10, "x": x, "y": 0, "z": 0, "name": nombre})
    assert r["ok"], r
app, v = A.iniciar(s.doc)


def prueba():
    cuerpos = list(v.doc.estado_final.cuerpos)
    A.reg(AR, "el documento tiene 2 cuerpos", len(cuerpos) == 2, cuerpos)
    # 1) sin nada elegido
    v.seleccion = []
    v.acciones["propiedades"].trigger()
    A.esperar(200)
    A.reg(AR, "sin selección: no abre tabla y no rompe", getattr(v, "_dialogo_propiedades", None) is None, "")
    # 2) un cuerpo
    v.seleccionar_cuerpos([cuerpos[0]])
    A.esperar(200)
    v.acciones["propiedades"].trigger()
    A.esperar(300)
    d = getattr(v, "_dialogo_propiedades", None)
    tabla = d.findChild(QTableWidget) if d is not None else None
    A.reg(AR, "un cuerpo: abre la tabla de propiedades", d is not None and d.isVisible() and tabla is not None and tabla.rowCount() > 3,
          tabla.rowCount() if tabla is not None else None)
    texto = " ".join(tabla.item(i, 0).text() for i in range(tabla.rowCount())).lower() if tabla is not None else ""
    A.reg(AR, "la tabla dice volumen, área y masa", all(p in texto for p in ("volumen", "área", "masa")), texto[:120])
    A.foto(v, "cmds_propiedades")
    if d is not None:
        d.close()
        A.esperar(150)
    # 3) dos cuerpos: el total
    v.seleccionar_cuerpos(cuerpos)
    A.esperar(200)
    v.acciones["propiedades"].trigger()
    A.esperar(300)
    A.reg(AR, "dos cuerpos: sin excepciones en slots de Qt", not A.ERRORES, A.ERRORES[:1])


A.correr(AR, prueba)
A.guardar_registro("cmds_propiedades")
print("ERRORES", A.ERRORES)
