# -*- coding: utf-8 -*-
"""
Modelo de ejemplo: usa todas las capas (parámetros, boceto con restricciones, timeline,
extrusión, revolución, primitivas, booleanos). Lo usan la app (Ayuda → Cargar ejemplo),
las pruebas automáticas y la prueba de humo.
"""
import numpy as np

from .nucleo import referencias as refs
from .restricciones import Boceto
from .timeline.documento import Documento
from .timeline.operaciones import OpBoceto, OpCombinar, OpExtrusion, OpPrimitiva, OpRevolucion
from .timeline.ops_chapa import OpPestana
from .timeline.ops_modificar import OpVaciado


def boceto_placa():
    """Rectángulo ancho × 40 con un agujero centrado. Totalmente restringido y paramétrico."""
    b = Boceto()
    lineas = b.agregar_rectangulo((0, 0), (60, 40))
    esquina = b.curvas[lineas[0]].p1
    b.agregar_restriccion("fijo", [esquina])
    b.agregar_cota("distancia", [lineas[0]], "ancho")
    b.agregar_cota("distancia", [lineas[1]], "40 mm")
    agujero = b.agregar_circulo((30, 20), 6)
    centro = b.curvas[agujero].centro
    b.agregar_cota("radio", [agujero], "radio_agujero")
    b.agregar_cota("distancia_h", [esquina, centro], "ancho / 2")
    b.agregar_cota("distancia_v", [esquina, centro], "20 mm")
    return b


def boceto_perfil_revolucion():
    """Rectángulo en el plano XZ, alejado del eje Z, para revolucionarlo y formar un aro."""
    b = Boceto()
    b.agregar_rectangulo((80, 0), (86, 12))
    return b


def crear_documento_ejemplo():
    doc = Documento()
    doc.nombre = "Ejemplo"
    doc.parametros.agregar("ancho", "60 mm", comentario="Ancho de la placa")
    doc.parametros.agregar("alto_placa", "8 mm", comentario="Espesor de la placa")
    doc.parametros.agregar("radio_agujero", "6 mm")

    sk = OpBoceto(doc.nuevo_id(), "Boceto placa", plano="XY", boceto=boceto_placa())
    doc.agregar(sk)
    anillo = max(doc.estado_final.bocetos[sk.id].perfiles, key=lambda p: p.area)
    doc.agregar(OpExtrusion(doc.nuevo_id(), "Extrusión placa", boceto=sk.id,
                            perfiles=[OpExtrusion.referencia_perfil(anillo)], distancia="alto_placa"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), "Pilar", forma="cilindro", radio="4 mm", alto="20 mm",
                            x="10 mm", y="10 mm", z="0", operacion="unir"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), "Hueco esférico", forma="esfera", radio="5 mm",
                            x="45 mm", y="30 mm", z="alto_placa", operacion="cortar"))
    sk2 = OpBoceto(doc.nuevo_id(), "Boceto aro", plano="XZ", boceto=boceto_perfil_revolucion())
    doc.agregar(sk2)
    perfil = doc.estado_final.bocetos[sk2.id].perfiles[0]
    rev = OpRevolucion(doc.nuevo_id(), "Aro", boceto=sk2.id, perfiles=[OpRevolucion.referencia_perfil(perfil)],
                       eje="v", angulo="360 deg")
    doc.agregar(rev)
    toroide = OpPrimitiva(doc.nuevo_id(), "Toroide", forma="toroide", radio_mayor="12 mm",
                          radio_menor="3 mm", x="-40 mm", y="0", z="5 mm")
    doc.agregar(toroide)
    # Por id (no por la lista de cuerpos vivos): si un paso queda con error (otro motor), la receta no cambia.
    doc.agregar(OpCombinar(doc.nuevo_id(), "Unir aro y toroide", objetivo=f"{rev.id}.c1",
                           herramientas=[f"{toroide.id}.c1"], operacion="unir"))
    doc.modificado = False
    return doc


# ---------------------------------------------------------------- ejemplos simples de la pantalla de Inicio (P-256)
def _extruir_dibujo(doc, nombre, boceto, distancia):
    """Boceto en XY + extrusión del perfil más grande (con sus agujeros). Cuerpos que se tocan quedan unidos."""
    sk = OpBoceto(doc.nuevo_id(), f"Boceto {nombre}", plano="XY", boceto=boceto)
    doc.agregar(sk)
    perfil = max(doc.estado_final.bocetos[sk.id].perfiles, key=lambda p: p.area)
    op = OpExtrusion(doc.nuevo_id(), nombre, boceto=sk.id, perfiles=[OpExtrusion.referencia_perfil(perfil)],
                     distancia=distancia, operacion="unir" if doc.estado_final.cuerpos else "nuevo")
    doc.agregar(op)
    return op


def crear_placa():
    doc = Documento()
    doc.parametros.agregar("espesor", "6 mm", comentario="Espesor de la placa")
    b = Boceto()
    b.agregar_rectangulo((0, 0), (80, 50))
    for x in (10, 70):
        for y in (10, 40):
            b.agregar_circulo((x, y), 4)
    _extruir_dibujo(doc, "Placa", b, "espesor")
    return doc


def crear_caja():
    doc = Documento()
    caja = OpPrimitiva(doc.nuevo_id(), "Caja", forma="caja", largo="60 mm", ancho="40 mm", alto="30 mm")
    doc.agregar(caja)
    cid = f"{caja.id}.c1"
    forma = doc.estado_final.cuerpos[cid].forma
    arriba = max(refs.subformas(forma, "cara"), key=lambda cara: refs.firma(cara)["centro"][2])
    doc.agregar(OpVaciado(doc.nuevo_id(), "Vaciado", caras=[refs.referencia(cid, arriba, forma)],
                          espesor_interior="2 mm"))
    return doc


def crear_brida():
    doc = Documento()
    disco = Boceto()
    disco.agregar_circulo((0, 0), 40)
    disco.agregar_circulo((0, 0), 12)
    for a in np.radians(range(0, 360, 60)):
        disco.agregar_circulo((float(30 * np.cos(a)), float(30 * np.sin(a))), 4)
    _extruir_dibujo(doc, "Disco", disco, "8 mm")
    cuello = Boceto()
    cuello.agregar_circulo((0, 0), 20)
    cuello.agregar_circulo((0, 0), 12)
    _extruir_dibujo(doc, "Cuello", cuello, "24 mm")
    return doc


def crear_escuadra():
    doc = Documento()
    b = Boceto()
    lineas = [b.agregar_linea((0, 40), (0, 0)), b.agregar_linea((0, 0), (60, 0))]
    sk = OpBoceto(doc.nuevo_id(), "Boceto perfil", plano="XZ", boceto=b)
    doc.agregar(sk)
    doc.agregar(OpPestana(doc.nuevo_id(), "Escuadra", tipo="contorno", distancia="30 mm",
                          curvas=[{"tipo": "curva_boceto", "boceto": sk.id, "curva": i} for i in lineas]))
    return doc


# clave → (nombre, una línea, función que arma el documento). Las miniaturas: recursos/ejemplos/<clave>.png
# (scripts/miniaturas_ejemplos.py las rehace).
EJEMPLOS = {
    "completo": ("Modelo completo", "Placa, pilar y aro con medidas que se cambian.", crear_documento_ejemplo),
    "placa": ("Placa con agujeros", "Un dibujo y se le da espesor.", crear_placa),
    "caja": ("Caja vaciada", "Un bloque hueco con pared de 2 mm.", crear_caja),
    "brida": ("Brida", "Disco, cuello y seis agujeros.", crear_brida),
    "escuadra": ("Escuadra de chapa", "Una chapa doblada en L.", crear_escuadra),
}


def crear_ejemplo(clave):
    """El documento del ejemplo `clave` de `EJEMPLOS` (KeyError si no existe), sin cambios pendientes."""
    nombre, _linea, crear = EJEMPLOS[clave]
    doc = crear()
    doc.nombre = nombre
    doc.modificado = False
    return doc
