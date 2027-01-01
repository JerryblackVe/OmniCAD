# -*- coding: utf-8 -*-
"""B-48: transportar el cálculo del hijo como datos y BREP, sin ejecutar otra vez las operaciones.

El grafo conserva las formas y objetos compartidos entre pasos: no copia una forma por cada estado.
Solo se reconstruyen clases conocidas del modelo. No admite pickle, nombres de módulos ni código recibido.
"""
import base64
import contextlib
import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
import zlib
from functools import partial
from pathlib import Path

import numpy as np

from ..nucleo import aislado, consultas, geometria as geo, intercambio
from ..nucleo.referencias import Referencia
from ..restricciones.boceto import Boceto
from ..restricciones.boceto3d import Resultado3D
from ..restricciones.solver import ResultadoSolver
from .operaciones import BocetoResuelto, Cuerpo, EstadoModelo, OpBoceto

_TOPE_BYTES = 512 * 1024 * 1024
# REN-13: con tantas caras o más, la malla fina reusa la guardada de las caras que no cambiaron y le gana a la gruesa
CARAS_MALLA_GRUESA = 64
# B-888: formas por trozo de BREP. Leer todo el compuesto junto retenía el GIL 500 ms (sustituto de motor_impreso: 73
# versiones del mismo cuerpo); en trozos la ventana respira entre uno y otro.
FORMAS_POR_TROZO = 8
_ultima_previa = None     # REN-13: (receta, operación, índice, op, estado, avisos, ms del kernel) de la última previa
_bases_por_mallar, _bases_malladas = [], []     # B-840: (forma de partida, deflexión, angular), ver `mallar_bases`
# B-337: procesos que mallan en paralelo los cuerpos de un STEP grande (con 1 no hay nada que repartir). Tope 3 por
# memoria: con 6 el pico del Extrusor subía 1 GB (PC de 13 GB) para ganar solo 1 s.
AYUDANTES = min(3, (os.cpu_count() or 2) // 2)
TOPE_AYUDANTE = 300     # segundos; pasado eso, el trabajador malla lo que falte
_ayudantes = []         # [(proceso, carpeta)], ver `preparar_ayudantes`
_mallas_por_guardar = None     # B-914: (ruta, mallas, cuerpos) de la última apertura, ver `guardar_mallas`
_formas_sin_malla = None        # B-1045: (formas, (deflexión, ángulo)) para `mallar_leidas`
_mallar_ayudantes = None    # (deflexión, angular) de `preparar_ayudantes`
mallas_listas = {}      # {hash de la forma: [(forma, malla)]} que dejó `_leer_step_repartido` para `_empaquetar`


def _clases():
    from ..nucleo.envolver import MapaDeCara, MapaExtrusion
    from ..nucleo.perfiles import Perfil

    return {c.__name__: c for c in (EstadoModelo, Cuerpo, BocetoResuelto,
                                   geo.Plano, Perfil, ResultadoSolver, Resultado3D, MapaDeCara,
                                   MapaExtrusion)}


def _codificar(raiz, conservar=(), transporte=True, perfiles_diferidos=False):
    """Grafo JSON de `raiz`. En el trabajador (RS-X1), lo que el padre ya tiene viaja por su número: una forma con el
    mismo contenido no se vuelve a escribir y en el padre sigue siendo el mismo objeto (el visor no la vuelve a mallar);
    lo mismo las mallas, los bocetos resueltos y los planos, que los pasos comparten. Las dos puntas se quedan con lo de
    este envío y lo de los estados `conservar` (los que no viajaron porque no cambiaron): las tablas no crecen.
    Sin `transporte` (una previa, que no le deja nada al padre) esas tablas no se tocan."""
    from .documento import _igual
    from ..nucleo.perfiles import FabricaCaras

    clases = _clases()
    if transporte:
        completar_huellas()
    nodos, indices, retenidos, formas, pendientes = [], {}, [], [], []
    enviadas, huellas = aislado.formas_enviadas if transporte else None, aislado.huellas_enviadas
    vigentes, cuerpos = {}, {}
    mallas_perfiles, fin_malla = [], 0

    def compartir(v, nodo_nuevo, forma=False):
        if enviadas is None:
            return nodo_nuevo()
        numero, huella, _ = enviadas.get(id(v), (None, None, None))
        if numero is None and forma and huellas:    # FL-22: sin huellas no hay con qué comparar; se calcula después
            huella = intercambio.huella_visual(v)
            numero = huellas.get(huella)
        if numero is not None:
            vigentes[id(v)] = numero, huella, v
            return ["vieja", numero]
        numero = aislado.proxima_forma
        aislado.proxima_forma += 1
        vigentes[id(v)] = numero, huella, v
        if forma and huella is None:
            pendientes.append(id(v))
        return ["nueva", [numero, nodo_nuevo()]]

    def brep(v):
        formas.append(v)
        return ["brep", len(formas) - 1]

    def guardar(v):
        nonlocal fin_malla
        if isinstance(v, np.generic):
            v = v.item()
        if isinstance(v, float):         # también `parametros.Magnitud`: del otro lado alcanza con el número
            return float(v)
        if v is None or type(v) in (bool, int, str):
            return v
        if id(v) in indices:
            return {"ref": indices[id(v)]}
        i = indices[id(v)] = len(nodos)
        retenidos.append(v)              # impide reciclar ids de los diccionarios temporales de a_dict()
        nodos.append(None)
        if type(v) in (dict, Referencia):
            nodo = ["dict", [[guardar(k), guardar(x)] for k, x in v.items()]]
        elif type(v) in (list, tuple, set, frozenset):
            nodo = [type(v).__name__, [guardar(x) for x in v]]
        elif isinstance(v, np.ndarray):
            if v.dtype.hasobject or v.dtype.kind not in "biuf" or v.nbytes > _TOPE_BYTES:
                raise ValueError("El cálculo contiene un array no numérico o demasiado grande.")
            contenido = base64.b64encode(zlib.compress(v.tobytes(), 1)).decode("ascii")
            nodo = ["array", [v.dtype.str, list(v.shape), contenido]]
        elif consultas.es_forma(v):
            nodo = compartir(v, lambda: brep(v), forma=True)
        elif isinstance(v, Boceto):
            # La receta del boceto ya es JSON; no hace falta referenciar cada punto y restricción en el grafo.
            datos = v.a_dict()
            nodo = ["boceto_json", datos] if perfiles_diferidos else ["boceto", guardar(datos)]
        elif type(v).__module__ == "omnicad.nucleo.malla" and type(v).__name__ == "Malla":
            nodo = compartir(v, lambda: ["malla", guardar(v.a_dict())])
        elif type(v) in (BocetoResuelto, geo.Plano):
            nodo = compartir(v, lambda: [type(v).__name__, guardar(vars(v))])
        elif type(v).__name__ == "EstadoModelo":
            # Sin «operaciones»: son objetos del documento (el hijo las vuelve a poner por estado_en)
            nodo = compartir(v, lambda: ["EstadoModelo",
                                         guardar({k: x for k, x in vars(v).items() if k != "operaciones"})])
        elif perfiles_diferidos and type(v) is FabricaCaras:
            nodo = ["FabricaCaras", [guardar(v.plano), v.prims, [guardar(a) for a in v.arreglo]]]
        elif type(v) is Cuerpo and (igual := next((c for c in cuerpos.get(id(v.forma), ())
                                                   if _igual(vars(c), vars(v))), None)) is not None:
            nodo = ["copia", guardar(igual)]     # cada estado tiene su copia del cuerpo: el mismo dato no viaja mil veces
        elif clases.get(type(v).__name__) is type(v):
            if type(v).__name__ == "Perfil":
                fabrica = v._fabrica
                if (perfiles_diferidos and isinstance(fabrica, partial) and type(fabrica.func) is FabricaCaras
                        and vars(v).keys() <= {"_cara", "_fabrica", "area", "centroide_uv", "firma", "caja_uv",
                                              "plano_boceto", "_punto", "_tris_relleno"}):
                    tramo = None
                    if (tris := getattr(v, "_tris_relleno", None)) is not None:
                        tramo = (fin_malla, fin_malla + len(tris))
                        fin_malla = tramo[1]
                        mallas_perfiles.append(tris)
                    nodo = ["PerfilDiferido", [guardar(fabrica.func), fabrica.args[0], v.area, v.centroide_uv,
                                                sorted(v.firma), v.caja_uv, guardar(getattr(v, "plano_boceto", None)),
                                                guardar(getattr(v, "_punto", None)), tramo]]
                else:
                    atributos = dict(vars(v), _cara=v.cara, _fabrica=None)
                    atributos.pop("_tris_relleno", None)
                    nodo = ["Perfil", guardar(atributos)]
            else:
                if type(v) is Cuerpo:
                    cuerpos.setdefault(id(v.forma), []).append(v)
                nodo = [type(v).__name__, guardar(vars(v))]
        else:
            raise ValueError(f"El resultado aislado contiene un tipo no admitido: {type(v).__name__}.")
        nodos[i] = nodo
        return {"ref": i}

    inicio = guardar(raiz)
    grafo = {"version": 1, "raiz": inicio, "nodos": nodos,
             "brep": [_brep_binario(geo.compuesto(formas[i:i + FORMAS_POR_TROZO]))
                      for i in range(0, len(formas), FORMAS_POR_TROZO)]}
    if mallas_perfiles:
        if fin_malla * 12 > _TOPE_BYTES:
            raise ValueError("Las mallas de perfil superan el límite de memoria.")
        grafo["mallas_perfiles"] = guardar(np.concatenate(mallas_perfiles, dtype=np.float32))
    if enviadas is not None:
        for estado in conservar:
            for o in (*(c.forma for c in estado.cuerpos.values()), *estado.bocetos.values(), *estado.planos.values()):
                if id(o) in enviadas:
                    vigentes.setdefault(id(o), enviadas[id(o)])
        retiradas = {n for n, _, _ in enviadas.values()} - {n for n, _, _ in vigentes.values()}
        aislado.formas_enviadas = vigentes
        aislado.huellas_enviadas = {h: n for n, h, _ in vigentes.values() if h is not None}
        aislado.huellas_pendientes = pendientes
        aislado.marca_enviada = f"{os.getpid()}.{aislado.proxima_forma}"
        grafo.update(marca=aislado.marca_enviada, parcial=bool(enviadas), retiradas=sorted(retiradas))
    return grafo


def _brep_binario(forma):
    return intercambio.brep_a_binario(forma)


def _forma_binaria(texto):
    return intercambio.binario_a_brep(texto)


def completar_huellas():
    """FL-22: las huellas de las formas que un envío mandó sin calcularla (el 1.º del trabajador: 1450 caras, ~120 ms).
    Las calcula el trabajador en su rato libre después de contestar o, si no lo hubo, `_codificar` al empezar el próximo.
    Una entrada que ya no está en la tabla (se vació o cambió) se saltea."""
    pendientes, aislado.huellas_pendientes = aislado.huellas_pendientes, []
    tabla = aislado.formas_enviadas or {}
    for clave in pendientes:
        dato = tabla.get(clave)
        if dato is not None and dato[1] is None and consultas.es_forma(dato[2]):
            huella = intercambio.huella_visual(dato[2])
            tabla[clave] = dato[0], huella, dato[2]
            aislado.huellas_enviadas[huella] = dato[0]


def _compartibles(estados):
    """(lugar, objeto) de lo que `_codificar` puede mandar por número: los estados y sus cuerpos, bocetos y planos."""
    for i, e in enumerate(estados):
        yield (i,), e
        for k, c in e.cuerpos.items():
            yield (i, "cuerpo", k), c.forma
        for k, b in e.bocetos.items():
            yield (i, "boceto", k), b
        for k, p in e.planos.items():
            yield (i, "plano", k), p


def _marca_de_apertura(receta, estados):
    """B-1045: la marca de un documento recién abierto de la caché: los pasos de su receta, qué hay en cada lugar y
    cuántas caras tiene cada cuerpo. Sin el nombre ni el contador, que no cambian la geometría."""
    grandes, caras = aislado._textos_grandes(receta), {}
    pasos = [dict(op, params={k: hashlib.sha256(v.encode("utf-8", "surrogatepass")).hexdigest()
                              if (i, k) in grandes else v for k, v in (op.get("params") or {}).items()})
             for i, op in enumerate(receta.get("operaciones") or ())]

    def tamano(o):
        if not consultas.es_forma(o):
            return len(o.vertices) if hasattr(o, "vertices") else type(o).__name__
        if id(o) not in caras:
            caras[id(o)] = len(geo.caras(o))
        return caras[id(o)]

    datos = [[receta.get(k) for k in ("parametros", "marcador", "sin_partir")], pasos,
             [(lugar, tamano(o)) for lugar, o in _compartibles(estados)]]
    return "apertura:" + hashlib.sha256(json.dumps(datos, sort_keys=True, default=str).encode()).hexdigest()


def acordar_ventana(receta, estados):
    """B-1045: la ventana abrió de la caché y el trabajador arma lo mismo por su lado, sin haberle mandado nada: el primer
    Aceptar volvía con todos los cuerpos (paleta: 41, con 41 mallas). Anota lo suyo como ya recibido, numerado por lugar;
    el trabajador hace lo mismo (`acordar_trabajador`) solo si su marca coincide, y si no, manda todo como antes."""
    marca = _marca_de_apertura(receta, estados)
    aislado.formas_recibidas = dict(enumerate(o for _, o in _compartibles(estados)))
    aislado.estados_recibidos = list(estados)
    aislado.marca_recibida = marca


def acordar_trabajador(marca):
    """El lado del trabajador de `acordar_ventana`: con su documento en la misma `marca`, da lo de cada lugar por ya
    enviado con el mismo número."""
    doc = aislado.documento_vivo
    if doc is None or _marca_de_apertura(doc.a_dict(), doc._estados) != marca:
        return
    objetos = [o for _, o in _compartibles(doc._estados)]
    aislado.proxima_forma = max(aislado.proxima_forma, len(objetos))
    aislado.formas_enviadas = {id(o): (n, None, o) for n, o in enumerate(objetos)}    # repetido: vale su último lugar
    aislado.huellas_enviadas, aislado.huellas_pendientes = {}, []
    aislado.estados_enviados, aislado.marca_enviada = list(doc._estados), marca


def mallar_bases():
    """B-840: malla, en el rato libre del trabajador, los cuerpos de partida que cambió la última previa. La booleana de
    la previa siguiente copia la triangulación de las caras intactas y `render_cpu` reusa su malla (logo: 482 → 47
    caras, ~140 ms menos). Mallar apaga la bandera Checked; si estaba prendida en todo, se vuelve a prender: solo se
    agregó la malla y la huella de REN-15 igual compara las tolerancias. Si falla, la previa malla todo como antes."""
    global _bases_por_mallar, _bases_malladas
    from ..nucleo import render_cpu
    pendientes, _bases_por_mallar = _bases_por_mallar, []
    hechas = []
    for forma, d, angular in pendientes:
        if not any(f is forma and e == (d, angular) for f, e in _bases_malladas):
            revisada = geo._huella(forma) is not None
            render_cpu._mallas_por_cara(forma, d, angular)
            if revisada:
                geo._huella(forma, marcar=True)
        hechas.append((forma, (d, angular)))
    _bases_malladas = hechas


def pedir_mallas(cuerpos, mallar):
    """Anota para `mallar_leidas` los `cuerpos` que el trabajador tiene sin malla, con el detalle `mallar` del visor."""
    global _formas_sin_malla
    from ..nucleo.render_cpu import es_malla
    _formas_sin_malla = [c.forma for c in cuerpos if not es_malla(c.forma)], tuple(mallar)


def mallar_leidas():
    """B-1045: con la caché de apertura las mallas salen del disco y las formas del trabajador quedan sin triangulación:
    el primer Aceptar mallaba el cuerpo entero (paleta: 10,3 s contra 6,6 sin caché). Se mallan en su rato libre, con el
    mismo mallado que hace una apertura sin caché; abrir ya está contestado."""
    global _formas_sin_malla
    pendiente, _formas_sin_malla = _formas_sin_malla, None
    if pendiente is None:
        return
    formas, mallar = pendiente
    revisadas = [f for f in formas if geo._huella(f) is not None]     # como `mallar_bases`: mallar apaga Checked
    _mallar_juntos(formas, *mallar)
    for forma in formas:
        _malla(forma, *mallar)
    for forma in revisadas:
        geo._huella(forma, marcar=True)


def guardar_mallas():
    """B-914: guarda, con el padre ya contestado, las mallas que la última apertura hizo y no estaban en la caché local."""
    global _mallas_por_guardar
    pendiente, _mallas_por_guardar = _mallas_por_guardar, None
    if pendiente is not None:
        from ..io_archivos.proyecto import guardar_mallas_local
        guardar_mallas_local(*pendiente)


def _decodificar(grafo):
    if not isinstance(grafo, dict) or grafo.get("version") != 1 or not isinstance(grafo.get("nodos"), list):
        raise ValueError("El hijo no entregó un resultado de cálculo válido.")
    clases, nodos, hechos, pendientes = _clases(), grafo["nodos"], {}, set()
    if len(nodos) > 1_000_000:
        raise ValueError("El resultado del cálculo tiene demasiados objetos.")
    formas = []
    for texto in grafo.get("brep") or ():
        formas += [intercambio.convertir_forma(f) for f in consultas.hijos_compuesto(_forma_binaria(texto))]
        time.sleep(0)           # B-888: suelta el GIL entre trozos (cada lectura de OCC lo retiene); FL-22: sin espera fija, con 182 trozos 0,001 s sumaba 0,2–4 s
    vigentes = {}

    def leer(v):
        if v is None or type(v) in (bool, int, float, str):
            return v
        if not isinstance(v, dict) or set(v) != {"ref"}:
            raise ValueError("Referencia inválida en el resultado del cálculo.")
        i = v["ref"]
        if type(i) is not int or not 0 <= i < len(nodos) or i in pendientes:
            raise ValueError("Referencia circular o fuera del resultado del cálculo.")
        if i in hechos:
            return hechos[i]
        pendientes.add(i)
        salida = construir(*nodos[i])
        hechos[i] = salida
        pendientes.remove(i)
        return salida

    def construir(tipo, datos):
        if tipo == "dict":
            salida = {leer(k): leer(x) for k, x in datos}
        elif tipo in ("list", "tuple", "set", "frozenset"):
            salida = {"list": list, "tuple": tuple, "set": set, "frozenset": frozenset}[tipo](leer(x) for x in datos)
        elif tipo == "array":
            nombre, forma, contenido = datos
            dtype = np.dtype(nombre)
            if (dtype.hasobject or dtype.kind not in "biuf" or len(forma) > 32
                    or any(type(n) is not int or n < 0 for n in forma)):
                raise ValueError("Array inválido en el resultado del cálculo.")
            cantidad = math.prod(forma) * dtype.itemsize
            if cantidad > _TOPE_BYTES:
                raise ValueError("El array del cálculo supera el límite de memoria.")
            descompresor = zlib.decompressobj()
            bruto = descompresor.decompress(base64.b64decode(contenido, validate=True), cantidad + 1)
            if len(bruto) != cantidad or not descompresor.eof:
                raise ValueError("El array del cálculo está incompleto o supera el tamaño declarado.")
            salida = np.frombuffer(bruto, dtype).copy().reshape(forma)
        elif tipo == "brep":
            if type(datos) is not int or not 0 <= datos < len(formas):
                raise ValueError("Forma fuera del BREP del cálculo.")
            salida = formas[datos]
        elif tipo == "vieja":
            if datos not in aislado.formas_recibidas:
                raise ValueError("El resultado del cálculo nombra un objeto que este proceso no tiene.")
            salida = vigentes[datos] = aislado.formas_recibidas[datos]
        elif tipo == "nueva":
            salida = vigentes[datos[0]] = construir(*datos[1])
        elif tipo == "copia":
            salida = leer(datos).copia()
        elif tipo == "boceto":
            salida = Boceto.desde_dict(leer(datos))
        elif tipo == "boceto_json":
            salida = Boceto.desde_dict(datos)
        elif tipo == "malla":
            from ..nucleo.malla import Malla
            salida = Malla.desde_dict(leer(datos))
        elif tipo == "FabricaCaras":
            from ..nucleo.perfiles import FabricaCaras
            plano, prims, arreglo = datos
            salida = FabricaCaras(leer(plano), aislado._tuplas(prims), tuple(map(leer, arreglo)), recibida=True)
        elif tipo == "PerfilDiferido":
            from ..nucleo.perfiles import FabricaCaras
            fabrica, i, area, centro, firma, caja, plano, punto, tramo = datos
            fabrica = leer(fabrica)
            if not isinstance(fabrica, FabricaCaras) or type(i) is not int or not 0 <= i < len(fabrica.arreglo[3]) - 1:
                raise ValueError("El cálculo contiene un perfil diferido inválido.")
            centro, firma = tuple(centro), frozenset(firma)
            salida = clases["Perfil"](None, area, centro, firma, partial(fabrica, i, firma, centro), tuple(caja))
            salida.plano_boceto, salida._punto = leer(plano), leer(punto)
            if tramo is not None and mallas_perfiles is not None:
                a, b = tramo
                if type(a) is int and type(b) is int and 0 <= a < b <= len(mallas_perfiles) and (b - a) % 3 == 0:
                    salida._tris_visor = mallas_perfiles[a:b]
        elif tipo in clases:
            salida = clases[tipo].__new__(clases[tipo])
            vars(salida).update(leer(datos))
        else:
            raise ValueError(f"Tipo no admitido en el resultado del cálculo: {tipo}.")
        return salida

    mallas_perfiles = leer(grafo.get("mallas_perfiles"))
    if mallas_perfiles is not None and (not isinstance(mallas_perfiles, np.ndarray)
                                        or mallas_perfiles.dtype != np.float32 or mallas_perfiles.shape[1:] != (3,)):
        mallas_perfiles = None                       # la malla no es necesaria para reconstruir la cara
    raiz = leer(grafo["raiz"])
    if "marca" in grafo:
        tabla = dict(aislado.formas_recibidas) if grafo["parcial"] else {}
        for numero in grafo["retiradas"]:
            tabla.pop(numero, None)
        tabla.update(vigentes)
        aislado.formas_recibidas, aislado.marca_recibida = tabla, grafo["marca"]
    return raiz


def _empaquetar(doc, previa=None, mallar=None, perfiles_diferidos=False, mallas_en=None):
    """El cálculo de `doc` para el padre. En el trabajador no viajan los estados del principio que no cambiaron desde
    la respuesta anterior: una edición cuesta por los pasos que siguen, no por todo el historial. `mallar` ((deflexión,
    ángulo) del visor, ver `aislado.MALLAR`): también la malla de los cuerpos finales que el padre todavía no tiene.
    `mallas_en` (B-914, al abrir): la caché local de esas mallas; se usa la que hay y la que falte se guarda después."""
    global _mallas_por_guardar
    estados, iguales = doc._estados, 0
    if aislado.formas_enviadas:                  # vacía: el padre no tiene la respuesta anterior
        previos = aislado.estados_enviados
        while iguales < min(len(previos), len(estados)) and previos[iguales] is estados[iguales]:
            iguales += 1
    datos = {"estados": estados[iguales:], "iguales": iguales,
             "resultados": [(r.estado, r.mensaje) for r in doc.resultados], "usados": doc._usados,
             "valores": doc._valores, "duraciones": doc._duraciones,
             "efectos_boceto": [(o.rehechas, o.perdidas, o._textos_parametricos) if isinstance(o, OpBoceto) else None
                                for o in doc.operaciones],
             "dependencias": [o._usados for o in doc.operaciones], "previa": previa}
    if mallar is not None and previa is None:   # B-337: OCC no suelta el GIL; mallar un cuerpo de un STEP trababa 28 s
        from ..nucleo.render_cpu import es_malla
        tiene = aislado.formas_enviadas or {}
        formas = {cid: c.forma for cid, c in doc.estado_final.cuerpos.items()
                  if id(c.forma) not in tiene and not es_malla(c.forma)}
        hechas = {}
        if mallas_en is not None:
            from ..io_archivos.proyecto import leer_mallas_local
            hechas = leer_mallas_local(mallas_en, formas)
        faltan = {cid: f for cid, f in formas.items() if cid not in hechas}
        if hechas:
            pedir_mallas([c for cid, c in doc.estado_final.cuerpos.items() if cid in hechas], mallar)
        datos["mallas"] = hechas | {cid: m for cid, f in faltan.items() if (m := _malla_lista(f)) is not None}
        datos["mallas"].update(_mallas_repartidas({cid: f for cid, f in faltan.items() if cid not in datos["mallas"]},
                                                  mallar))
        # B-979: una malla vacía de la vía rápida (ayudante o caché) dejaba el cuerpo invisible: la hace el trabajador
        resto = {cid: f for cid, f in formas.items() if not len(datos["mallas"].get(cid, ((),))[0])}
        _mallar_juntos(resto.values(), *mallar)
        datos["mallas"].update((cid, _malla(f, *mallar)) for cid, f in resto.items())
        if mallas_en is not None and (faltan or resto):
            _mallas_por_guardar = mallas_en, datos["mallas"], dict(doc.estado_final.cuerpos)
    try:
        calculo = _codificar(datos, estados[:iguales], perfiles_diferidos=perfiles_diferidos)
    except (TypeError, ValueError):
        if not perfiles_diferidos:
            raise
        calculo = _codificar(datos, estados[:iguales])          # volver al BREP si no se pudo armar el mensaje
    receta = doc.a_dict()
    # P-233: sin los parámetros de los pasos, que el padre ya tiene y no lee de acá. Con un STEP importado su texto era
    # 58 de los 68 MB, y el `json.loads` del padre retiene el GIL: la ventana quedaba 0,2 s sin pulso.
    receta["operaciones"] = [{k: v for k, v in op.items() if k != "params"} for op in receta["operaciones"]]
    salida = {"errores": sum(r.estado == "error" for r in doc.resultados), "pasos": len(doc.operaciones),
              "cuerpos": len(doc.estado_final.cuerpos), "receta": receta,
              "calculo": calculo}
    if aislado.formas_enviadas is not None:
        aislado.estados_enviados = list(estados)
    return salida


def _mallar_juntos(formas, deflexion, angular):
    """B-337: OCC reparte en hilos solo las caras de UNA llamada; de a un cuerpo, los 257 del brazo se mallaban en serie
    (3,9 → 2,2 s). Malla juntos los de igual deflexión y `_malla` encuentra la malla hecha (la misma). Quedan para
    `_malla`: los tubos largos (`geo._tubo_largo`: B-516 y P-226 mallan una copia propia; P-227: los demás de pocas
    caras, 118 del brazo, eran 2,7 s de malla en serie), los de aristas de miles de polos (P-246: la varilla roscada
    de un STEP, con malla propia) y los que comparten una cara con uno ya puesto (dos hilos no escriben la misma). Si
    falla, `_malla` malla como antes."""
    from ..nucleo import render_cpu
    grupos, puestas = {}, set()
    for forma in formas:
        lista = geo.caras(forma)
        caras = {intercambio.clave_sin_ubicacion(c) for c in lista}
        try:            # P-232b: los demás B-spline de pocas caras (6 del Brazo) se mallaban de a uno en serie
            tubo = geo._tubo_largo(forma, geo.RAZON_TUBO_LISO) is not None or geo._aristas_largas(forma)
        except Exception:  # noqa: BLE001 — una vía rápida (B-453): si no se puede clasificar, lo malla `_malla`
            tubo = True
        if not tubo and puestas.isdisjoint(caras):
            puestas |= caras
            d = render_cpu.deflexion_automatica(forma) if deflexion is None else deflexion
            grupos.setdefault(d, []).append(forma)
    for d, grupo in grupos.items():
        if len(grupo) > 1:
            try:
                intercambio.mallar_en_hilos(geo.compuesto(grupo), d, angular)
            except Exception:  # noqa: BLE001 — una vía rápida: `_malla` malla cada cuerpo por el camino de siempre
                pass


def preparar_ayudantes(mallar):
    """B-337: arranca los procesos que traducen y mallan en paralelo. Cargan OCP (~1,6 s) mientras el trabajador parte
    el STEP; los usa el primer STEP que se lea (`_leer_step_repartido`) o, si no, `_mallas_repartidas`. Si uno no
    arranca, todo sigue por el camino de siempre."""
    global _mallar_ayudantes
    _mallar_ayudantes = tuple(mallar)
    intercambio.lector_repartido = _leer_step_repartido
    while AYUDANTES > 1 and len(_ayudantes) < AYUDANTES:
        carpeta = Path(tempfile.mkdtemp(prefix="omnicad_mallas_"))
        try:
            hijo = subprocess.Popen(aislado._comando("mallar", carpeta), cwd=aislado._RAIZ, stdin=subprocess.PIPE,
                                    stdout=aislado.SALIDA_VIDA, stderr=subprocess.DEVNULL,
                                    creationflags=aislado._SIN_VENTANA, env=aislado._entorno_hijo())
        except OSError:
            shutil.rmtree(carpeta, ignore_errors=True)
            return
        _ayudantes.append((hijo, carpeta))


def soltar_ayudantes():
    """Cierra los ayudantes que queden (sin la entrada estándar salen solos) y borra sus carpetas."""
    intercambio.lector_repartido = None
    while _ayudantes:
        hijo, carpeta = _ayudantes.pop()
        hijo.kill()
        hijo.wait()
        with contextlib.suppress(OSError):
            aislado._cerrar_tuberias(hijo)
        shutil.rmtree(carpeta, ignore_errors=True)


def _mallas_repartidas(formas, mallar):
    """{id: malla} de `formas` ({id: forma}) hecha por los ayudantes de `preparar_ayudantes`, repartidas por caras.
    Las copias de una misma pieza van al mismo ayudante: comparten la malla. Falta lo de un ayudante que falló o
    tardó más de TOPE_AYUDANTE: `_empaquetar` lo malla acá. Sin ayudantes preparados, {}."""
    hechas = {}
    try:
        if not _ayudantes or len(formas) < 2:
            return hechas
        piezas = {}
        for cid, f in formas.items():
            piezas.setdefault(intercambio.clave_sin_ubicacion(f), []).append(cid)
        grupos, carga = [[] for _ in _ayudantes], [0] * len(_ayudantes)
        for peso, ids in sorted(((len(geo.caras(formas[ids[0]])) + 20, ids) for ids in piezas.values()), reverse=True):
            k = carga.index(min(carga))
            grupos[k] += ids
            carga[k] += peso
        for (hijo, carpeta), ids in zip(_ayudantes, grupos, strict=True):
            brep = _brep_binario(geo.compuesto([formas[cid] for cid in ids])) if ids else ""
            (carpeta / "args.json").write_text(json.dumps({"brep": brep, "mallar": list(mallar)}), encoding="utf-8")
            with contextlib.suppress(OSError):      # un ayudante que ya cayó: lo suyo lo malla el trabajador
                hijo.stdin.write(b"\n")
                hijo.stdin.flush()
        limite = time.monotonic() + TOPE_AYUDANTE
        for (hijo, carpeta), ids in zip(_ayudantes, grupos, strict=True):
            try:
                if ids and hijo.wait(max(0.0, limite - time.monotonic())) == 0:
                    with np.load(carpeta / "mallas.npz") as z:
                        hechas.update((cid, (z[f"v{i}"], z[f"n{i}"], z[f"a{i}"])) for i, cid in enumerate(ids))
            except Exception:  # noqa: BLE001 — una vía rápida: lo de este ayudante lo malla el trabajador
                pass
        return hechas
    except Exception:  # noqa: BLE001 — lo mismo si no se pudo repartir: todo por el camino de siempre
        return hechas
    finally:
        soltar_ayudantes()


def _malla_lista(forma):
    return next((m for f, m in mallas_listas.get(hash(forma), ()) if f.IsEqual(forma)), None)


def _leer_step_repartido(texto):
    """B-337: `intercambio.leer_step_estructura` de un STEP con los ayudantes: cada uno traduce y malla su parte
    (`intercambio.partir_step`) mientras el trabajador lee el esqueleto (árbol, nombres, colores y ubicaciones) y
    después traduce y malla la última parte, la más chica; cada esfera del esqueleto se cambia por su sólido y la malla
    queda en `mallas_listas`. Devuelve None si algo no cuadra: el trabajador lo lee entero."""
    ayudantes = list(_ayudantes)
    intercambio.lector_repartido = None         # los ayudantes sirven para un solo STEP
    try:
        partes = intercambio.partir_step(texto.encode("utf-8"), len(ayudantes) + 1)
        if partes is None:
            return None
        esqueleto, trozos = partes
        for (hijo, carpeta), (parte, reps) in zip(ayudantes, trozos, strict=False):
            (carpeta / "parte.step").write_bytes(parte)
            (carpeta / "args.json").write_text(json.dumps({"reps": reps, "mallar": list(_mallar_ayudantes)}),
                                               encoding="utf-8")
            _avisar(hijo)
        ruta = ayudantes[0][1] / "esqueleto.step"
        ruta.write_bytes(esqueleto)
        datos = intercambio.leer_step_estructura(str(ruta))
        donde = {s: (k, i) for k, (_, reps) in enumerate(trozos) for i, s in enumerate(s for r in reps for s in r)}
        copias, destinos, vistos = [[] for _ in trozos], [], set()
        for c in datos["cuerpos"]:
            s = intercambio.numero_marcador(c["forma"]) if c["tipo"] == "solido" else None
            if s is not None:
                vistos.add(s)
                k, i = donde[s]
                t = c["forma"].Location().Transformation()
                copias[k].append([i, [t.Value(f, col) for f in (1, 2, 3) for col in (1, 2, 3, 4)],
                                  int(c["forma"].Orientation())])
                destinos.append((c, k, i, len(copias[k]) - 1))
        if vistos != set(donde):        # una esfera que no se leyó quedaría en lugar de su sólido
            return None
        for (hijo, carpeta), lista in zip(ayudantes, copias, strict=False):
            (carpeta / "copias.json").write_text(json.dumps(lista), encoding="utf-8")
            _avisar(hijo)
        ruta.write_bytes(trozos[-1][0])
        propios = _traducir_parte(ruta, trozos[-1][1])
        if propios is None:
            return None
        mios = [(c, i) for c, k, i, _ in destinos if k == len(ayudantes)]
        for c, i in mios:
            c["forma"] = propios[i].Located(c["forma"].Location()).Oriented(c["forma"].Orientation())
        mallas = [[] for _ in ayudantes] + [_mallas_de([c["forma"] for c, _ in mios], _mallar_ayudantes)]
        limite, solidos = time.monotonic() + TOPE_AYUDANTE, []
        for k, (hijo, carpeta) in enumerate(ayudantes):
            try:
                if hijo.wait(max(0.0, limite - time.monotonic())) != 0:
                    raise OSError("el ayudante terminó con error")
                propios_k = list(consultas.hijos_compuesto(_forma_binaria((carpeta / "formas.bin").read_text())))
                with np.load(carpeta / "mallas.npz") as z:
                    mallas_k = [(z[f"v{j}"], z[f"n{j}"], z[f"a{j}"]) for j in range(len(copias[k]))]
            except Exception:  # noqa: BLE001 — un ayudante caído (sin memoria, cortado): su parte la hace el trabajador
                hijo.kill()
                hecha = _parte_propia(carpeta / "parte.step", trozos[k][1], copias[k])
                if hecha is None:
                    return None
                propios_k, mallas_k = hecha
            solidos.append(propios_k)
            mallas[k] = mallas_k
        for c, k, i, j in destinos:
            if k < len(ayudantes):
                marcador = c["forma"]
                c["forma"] = solidos[k][i].Located(marcador.Location()).Oriented(marcador.Orientation())
            mallas_listas.setdefault(hash(c["forma"]), []).append((c["forma"], mallas[k][j]))
        return datos
    except Exception:  # noqa: BLE001 — una vía rápida: cualquier cosa que no cuadre, el STEP se lee entero
        mallas_listas.clear()
        return None
    finally:
        soltar_ayudantes()


def _avisar(hijo):
    """La señal de `hijo` (una línea en su entrada). Un ayudante que ya cayó no la recibe: su parte la hace
    `_parte_propia`."""
    try:
        hijo.stdin.write(b"\n")
        hijo.stdin.flush()
    except OSError:
        pass


def _parte_propia(ruta, reps, copias):
    """B-337: lo que hace un ayudante con su parte (`_ayudante_step`), hecho por el trabajador cuando ese ayudante
    cayó: (sólidos, mallas de cada copia) o None. Así un ayudante sin memoria no tira lo de los demás."""
    propios = _traducir_parte(ruta, reps)
    if propios is None:
        return None
    cuerpos = [intercambio.ubicada(propios[i], valores, orientacion) for i, valores, orientacion in copias]
    return propios, _mallas_de(cuerpos, _mallar_ayudantes)


def _traducir_parte(ruta, reps):
    return intercambio.traducir_parte_step(ruta, reps)


def _mallas_de(cuerpos, mallar):
    """Las mallas de `cuerpos` como las hace `_empaquetar`. B-337: la copia de una pieza ya mallada toma esa malla
    movida (`_malla_movida`): las dos varillas roscadas de la impresora se mallaban cada una (1,2 s)."""
    _mallar_juntos(cuerpos, *mallar)
    hechas, mallas = {}, []
    for c in cuerpos:
        try:
            clave = intercambio.clave_orientada(c)
            m = next((m for m in (_malla_movida(o, mo, c, mallar) for o, mo in hechas.get(clave, ())) if m), None)
        except Exception:  # noqa: BLE001 — una vía rápida (B-453): si no se puede mover, se malla como siempre
            clave, m = None, None
        if m is None:
            m = _malla(c, *mallar)
            if clave is not None:
                hechas.setdefault(clave, []).append((c, m))
        mallas.append(m)
    return mallas


def _malla_movida(origen, malla, destino, mallar):
    """La malla de `origen` (la misma forma) llevada a `destino`, o None si no es una copia rígida (espejo o escala) o si
    el detalle automático le daría otra deflexión."""
    from ..nucleo import render_cpu
    if not origen.IsPartner(destino):
        return None
    if mallar[0] is None and render_cpu.deflexion_automatica(origen) != render_cpu.deflexion_automatica(destino):
        return None
    t = destino.Location().Transformation().Multiplied(origen.Location().Transformation().Inverted())
    if t.IsNegative() or abs(t.ScaleFactor() - 1) > 1e-9:
        return None
    r = np.array([[t.Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)])
    d = np.array([t.Value(i, 4) for i in (1, 2, 3)])
    v, n, a = malla
    return ((v @ r.T + d).astype(np.float32), (n @ r.T).astype(np.float32), (a @ r.T + d).astype(np.float32))


def _ayudante_step(carpeta, args, pedidos):
    """En el ayudante: traduce su parte del STEP (`_traducir_parte`), la deja en formas.bin y, con las ubicaciones de
    cada copia (copias.json), la malla como `_empaquetar`."""
    solidos = _traducir_parte(carpeta / "parte.step", args["reps"])
    if solidos is None:
        return 1
    (carpeta / "formas.bin").write_text(_brep_binario(geo.compuesto(solidos)), encoding="ascii")
    next(pedidos)
    cuerpos = []
    for i, valores, orientacion in json.loads(aislado.reintentar((carpeta / "copias.json").read_text, encoding="utf-8")):
        cuerpos.append(intercambio.ubicada(solidos[i], valores, orientacion))
    np.savez(carpeta / "mallas.npz", **{f"{x}{j}": a for j, m in enumerate(_mallas_de(cuerpos, tuple(args["mallar"])))
                                        for x, a in zip("vna", m, strict=True)})
    return 0


def ayudante_mallas(carpeta):
    """En el proceso ayudante: espera la señal, malla los cuerpos de `args.json` como el trabajador y deja mallas.npz
    (o traduce y malla su parte de un STEP: `_ayudante_step`)."""
    pedidos = aislado.pedidos_del_padre()
    next(pedidos)
    args = json.loads(aislado.reintentar((carpeta / "args.json").read_text, encoding="utf-8"))
    if "reps" in args:
        return _ayudante_step(carpeta, args, pedidos)
    if not args["brep"]:
        return 0
    formas, mallar = list(consultas.hijos_compuesto(_forma_binaria(args["brep"]))), tuple(args["mallar"])
    _mallar_juntos(formas, *mallar)
    arrays = {}
    for i, forma in enumerate(formas):
        arrays[f"v{i}"], arrays[f"n{i}"], arrays[f"a{i}"] = _malla(forma, *mallar)
    np.savez(carpeta / "mallas.npz", **arrays)
    return 0


def _malla(forma, deflexion, angular, gruesa=False):
    """(vértices, normales, aristas) de un cuerpo como los arma el visor (`Visor3D.datos_cuerpo`), hechos en el hijo.
    `gruesa`: la malla del arrastre de un asa (REN-13), sobre una copia: la forma queda sin la triangulación gruesa."""
    from ..nucleo import render_cpu
    # FL-9: con el detalle «Automático» (None) malla como el visor; 0,05 mm fijos tardaban 5 s en un barrido con guía
    d = render_cpu.deflexion_automatica(forma) if deflexion is None else deflexion
    v, n = (render_cpu._malla_arrastre if gruesa else render_cpu.malla_suave)(forma, d, angular)
    # B-432: un cuerpo de malla no tiene aristas OCC (el visor dibuja las suyas al aceptar)
    pares = [] if render_cpu.es_malla(forma) else [np.repeat(p, 2, axis=0)[1:-1] for p in geo.polilineas_aristas(forma, finas=True) if len(p) >= 2]
    return v, n, np.concatenate(pares).astype(np.float32) if pares else np.zeros((0, 3), np.float32)


def previa_visual(receta, operacion, indice, deflexion, angular, formas=False, gruesa=False):
    """Previa exacta y su malla dentro del hijo; al padre viajan solo arrays de los cuerpos cambiados. `formas`: también
    su B-Rep, para el comando que resalta caras sobre la previa (P-78 con P-145: las crestas de la rosca). `gruesa`
    (REN-13): los cuerpos de pocas caras van con la malla del arrastre; la ventana pide la fina al quedar quieta, y esa
    reusa el cálculo del kernel de esta misma previa."""
    global _ultima_previa
    from ..nucleo import render_cpu
    from .operaciones import operacion_desde_dict

    t_ini, t_perf = time.time(), time.perf_counter()
    doc = aislado._documento(receta)
    entrada = doc.estado_en(doc.marcador if indice is None else indice)
    inicio = time.perf_counter()
    if _ultima_previa is not None and _ultima_previa[:3] == (receta, operacion, indice):
        op, estado, avisos, ms_kernel = _ultima_previa[3:]
        gruesa = False      # la misma forma otra vez: su malla fina ya está guardada o es la que falta (la copia gruesa tardaría más)
    else:
        _ultima_previa = None
        op = operacion_desde_dict(operacion)
        if formas and op.TIPO == "extrusion" and op.p["operacion"] == "cortar":
            # La booleana ya arma la herramienta; la ventana solo necesita sus triángulos.
            op._guardar_herramienta_previa = True
        if getattr(op, "previa_barras", False):
            try:
                from .operaciones import Contexto
                from ..nucleo.voronoi import malla_previa
                dibujo = op.datos_previa(entrada, Contexto(doc.parametros.valores()))
                tris = malla_previa(dibujo["aristas"], dibujo["espesor"])
                normales = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
                longitudes = np.linalg.norm(normales, axis=1)
                if not np.isfinite(tris).all() or not np.isfinite(longitudes).all() or (longitudes <= 0).any():
                    raise ValueError("Malla de previa degenerada")
                normales /= longitudes[:, None]
                malla = (tris.reshape(-1, 3).astype(np.float32),
                         np.repeat(normales, 3, axis=0).astype(np.float32), np.zeros((0, 3), np.float32))
                ms = (time.perf_counter() - inicio) * 1000
                return _codificar({"mallas": {op.p["cuerpo"]: malla}, "nuevos": {},
                                    "avisos": ["Previa aproximada de las barras." if dibujo["admite_solido"]
                                              else "Demasiadas barras; reducí los puntos."],
                                   "cuerpos": list(entrada.cuerpos), "formas": {}, "ms": ms,
                                   "voronoi_previa": dibujo, "etapas": {"t_ini": t_ini, "t_fin": time.time(),
                                   "recalculo_ms": (inicio - t_perf) * 1000, "kernel_ms": ms, "malla_ms": 0}},
                                  transporte=False)
            except Exception:  # noqa: BLE001 — si falla la vía rápida, va a la exacta
                pass
        aislado.EN_PREVIA = True
        try:
            estado, avisos = doc.previsualizar(op, indice, en_vivo=True, aproximada=True)
        finally:
            aislado.EN_PREVIA, doc._previa = False, None     # B-644: Aceptar no reusa una forma solo para dibujar
        ms_kernel = (time.perf_counter() - inicio) * 1000
        _ultima_previa = receta, operacion, indice, op, estado, avisos, ms_kernel
    fin_kernel = time.perf_counter()
    mallas, nuevos, enviar, gruesas = {}, {}, {}, []
    for cid, c in estado.cuerpos.items():
        anterior = entrada.cuerpos.get(cid)
        if anterior is not None and c.forma is anterior.forma:
            continue
        if anterior is None:       # un patrón o una copia: el padre arma el cuerpo con sus datos y esta malla
            nuevos[cid] = [c.nombre, c.op_id, c.tipo, c.apariencia, c.material, c.componente, list(c.origen)]
        g = gruesa and not render_cpu.es_malla(c.forma) and len(geo.caras(c.forma)) < CARAS_MALLA_GRUESA
        mallas[cid] = _malla(c.forma, deflexion, angular, g)
        if g:
            gruesas.append(cid)
        elif anterior is not None and consultas.es_forma(anterior.forma) and not render_cpu.es_malla(anterior.forma):
            d = render_cpu.deflexion_automatica(c.forma) if deflexion is None else deflexion
            _bases_por_mallar.append((anterior.forma, d, angular))
        if formas:
            enviar[cid] = c.forma
    tris_corte = None
    herramienta = getattr(op, "_herramienta_previa", None)
    if herramienta is not None:
        try:
            tris = geo.teselar(herramienta, 0.1)[0]
            if 0 < tris.nbytes <= _TOPE_BYTES:
                tris_corte = tris
        except Exception:  # noqa: BLE001 — el dibujo extra no invalida la previa exacta
            pass
    calcomanias = None
    if any(d.get("calcomania") for d in estado.lienzos.values()):
        # B-2382: a la ventana no llegan la pose de los cuerpos ni las matrices de componente: las calcomanías se ubican
        # acá, como al Aceptar. La imagen y la forma no viajan (la ventana ya las tiene).
        from .ops_insertar import calcomanias_vigentes
        calcomanias = [(k, {c: x for c, x in d.items() if c not in ("imagen", "forma", "ancla")}
                        if d.get("calcomania") else {}) for k, d in calcomanias_vigentes(doc, estado)]
    # FL-1: lo que costaría en la ventana (kernel y malla), sin rehacer el documento. FL-1b: mallar un barrido tarda 0,4 s
    ms_malla = (time.perf_counter() - fin_kernel) * 1000
    ms = ms_kernel + ms_malla       # con el kernel reusado (REN-13), lo que costó al calcularlo
    # `etapas`: el padre las suma al evento «previa_lista» del registro de uso (de quién es cada parte de la espera)
    etapas = {"t_ini": t_ini, "t_fin": time.time(), "recalculo_ms": (inicio - t_perf) * 1000,
              "kernel_ms": (fin_kernel - inicio) * 1000, "malla_ms": ms_malla}
    return _codificar({"mallas": mallas, "nuevos": nuevos, "avisos": list(avisos), "cuerpos": list(estado.cuerpos),
                       "formas": enviar, "ms": ms, "tris_corte": tris_corte, "etapas": etapas, "gruesas": gruesas,
                       "calcomanias": calcomanias, "roscas": estado.roscas},
                      transporte=False)


def solape_herramienta(receta, operacion, indice, cuerpos):
    """¿El cuerpo nuevo de `operacion` comparte volumen con alguno de `cuerpos`? Para cuerpos pesados (B-117)."""
    from ..nucleo import geometria as geo
    from .operaciones import operacion_desde_dict

    doc = aislado._documento(receta)
    entrada = doc.estado_en(doc.marcador if indice is None else indice)
    estado, _ = doc.previsualizar(operacion_desde_dict(operacion), indice, en_vivo=True)
    formas = [c.forma for k, c in estado.cuerpos.items() if k not in entrada.cuerpos]
    return {"solapa": any(geo.solapan(f, entrada.cuerpos[c].forma) for f in formas for c in cuerpos)}


def leer_previa_visual(salida, entrada):
    """Estado efímero de dibujo: ninguna malla entra en el timeline ni en la memoria de aceptación."""
    from ..nucleo.malla import Malla
    datos = _decodificar(salida)
    estado = entrada.copia()
    for cid, (nombre, op_id, tipo, apariencia, material, componente, origen) in datos["nuevos"].items():
        estado.cuerpos[cid] = Cuerpo(cid, nombre, None, op_id, tipo, apariencia, material, componente, origen)
    estado.cuerpos = {cid: estado.cuerpos[cid] for cid in datos["cuerpos"]}
    estado.roscas = datos.get("roscas", {})
    preparadas, formas = {}, datos.get("formas") or {}
    for cid, (v, n, seg) in datos["mallas"].items():
        c = estado.cuerpos[cid]
        c.forma = formas[cid] if cid in formas else Malla(v, np.arange(len(v)).reshape(-1, 3))
        preparadas[cid] = v, n, seg
    estado._mallas_previa = preparadas
    estado._calcomanias_previa = datos.get("calcomanias")
    estado._origen_previa = entrada
    estado._ms_previa = datos.get("ms", math.inf)
    estado._tris_corte = datos.get("tris_corte")
    estado._etapas = datos.get("etapas")
    estado._mallas_gruesas = frozenset(datos.get("gruesas", ()))    # REN-13: Aceptar no las reusa
    estado._voronoi_previa = datos.get("voronoi_previa")
    return estado, datos["avisos"]


def _leer_calculo(salida):
    try:
        datos = _decodificar(salida["calculo"])
        datos["receta"], datos["parcial"] = salida["receta"], salida["calculo"].get("parcial", False)
        datos["estados"] = aislado.estados_recibidos[:datos["iguales"]] + datos["estados"]
        if "marca" in salida["calculo"]:
            aislado.estados_recibidos = list(datos["estados"])    # B-503: el documento adopta esa lista y la recorta al recalcular
        n = len(datos["receta"]["operaciones"])
        if any(len(datos[k]) != n for k in ("estados", "resultados", "usados", "duraciones", "dependencias", "efectos_boceto")):
            raise ValueError("El cálculo recibido tiene pasos incompletos.")
        for op, efectos in zip(datos["receta"]["operaciones"], datos["efectos_boceto"], strict=True):
            if op["tipo"] == OpBoceto.TIPO and (not isinstance(efectos, tuple)
                                              or tuple(type(v) for v in efectos) != (dict, list, dict)
                                              or not all(isinstance(k, int) and isinstance(v, tuple) and len(v) == 2
                                                         for k, v in efectos[0].items())):
                raise ValueError("El cálculo recibido tiene atributos de boceto inválidos.")
        if not all(isinstance(e, EstadoModelo) for e in datos["estados"]):
            raise ValueError("El cálculo recibido tiene estados inválidos.")
        if any(r[0] not in ("ok", "aviso", "error", "suprimida", "retrocedida") for r in datos["resultados"]):
            raise ValueError("El cálculo recibido tiene resultados inválidos.")
        marcador = datos["receta"].get("marcador", n)
        if datos.get("mallas") and marcador:     # B-337: las hizo el hijo; la ventana no malla (`Visor3D.datos_cuerpo`)
            datos["estados"][marcador - 1]._mallas_hijo = datos["mallas"]
        return datos
    except (KeyError, IndexError, TypeError, AttributeError, zlib.error, RecursionError) as e:
        raise ValueError(f"El hijo no entregó un resultado de cálculo completo ({e}).") from e
