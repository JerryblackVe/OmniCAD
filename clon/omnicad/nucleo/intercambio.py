# -*- coding: utf-8 -*-
"""Lectura/escritura STEP, IGES y BREP a nivel kernel (la capa io_archivos los usa para archivos de usuario)."""
import contextlib
import ctypes
import faulthandler
import hashlib
import io
import os
import re
import sys
import tempfile
import threading



def _iniciar_opencascade():
    global BRepTools, BRep_Builder, IFSelect_RetDone, IGESControl_Reader, IGESControl_Writer
    global Interface_Static, Message, Quantity_Color, STEPCAFControl_Reader, STEPControl_AsIs
    global STEPCAFControl_Writer, STEPControl_Reader, STEPControl_Writer, Sequence_TDF_Label, TCollection_ExtendedString, TDF_Label
    global TDataStd_Name, TDocStd_Document, TopLoc_Location, TopTools_FormatVersion, TopoDS_Iterator
    global TopoDS_Shape, XCAFDoc_ColorTool, XCAFDoc_ColorType, XCAFDoc_DocumentTool, BinTools, BinTools_FormatVersion
    from OCP.BinTools import BinTools, BinTools_FormatVersion
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.IGESControl import IGESControl_Reader, IGESControl_Writer
    from OCP.Interface import Interface_Static
    from OCP.Message import Message
    from OCP.OCP.collections import Sequence_TDF_Label
    from OCP.Quantity import Quantity_Color
    from OCP.STEPCAFControl import STEPCAFControl_Reader, STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDF import TDF_Label
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS_Iterator, TopoDS_Shape
    from OCP.TopTools import TopTools_FormatVersion
    from OCP.XCAFDoc import XCAFDoc_ColorTool, XCAFDoc_ColorType, XCAFDoc_DocumentTool


_iniciar_opencascade()

from .geometria import ErrorGeometria, caras, mallar_tapas, solidos


def _silenciar_kernel():
    """OpenCascade imprime estadísticas de STEP por consola; se quitan los impresores por defecto."""
    mensajero = Message.DefaultMessenger_s()
    impresoras = mensajero.Printers()
    for i in range(impresoras.Size(), 0, -1):
        try:
            mensajero.RemovePrinter(impresoras.Value(i))
        except Exception:  # noqa: BLE001 — si la API cambia, solo queda el ruido en consola
            break


_silenciar_kernel()


def escribir_step(forma, ruta):
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    Interface_Static.SetCVal_s("write.step.schema", "AP214IS")
    w = STEPControl_Writer()
    if w.Transfer(forma, STEPControl_AsIs) != IFSelect_RetDone:
        raise ErrorGeometria("No se pudo convertir la geometría a STEP.")
    if w.Write(str(ruta)) != IFSelect_RetDone:
        raise ErrorGeometria(f"No se pudo escribir el archivo STEP: {ruta}")


def escribir_step_estructura(cuerpos, componentes, ruta, nombre="Diseño"):
    """STEP con el árbol del diseño (XCAF), como lo guarda Fusion: una raíz con los componentes (cada uno un
    ensamblaje, `padre` los anida) y los cuerpos con su nombre dentro del suyo; `leer_step_estructura` lo lee de vuelta.
    `cuerpos`: [(nombre, forma, id del componente o "")], las formas ya en el mundo; `componentes`: {id: {"nombre",
    "padre"}} (un padre desconocido o un ciclo deja el componente en la raíz). Un componente sin cuerpos, ni él ni
    sus hijos, no se escribe (un ensamblaje vacío rompe el archivo). Fusion: Archivo › Exportar › STEP."""
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    Interface_Static.SetCVal_s("write.step.schema", "AP214IS")
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    herramienta = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())

    def etiqueta(texto, forma=None):
        et = herramienta.NewShape() if forma is None else herramienta.AddShape(forma, False)
        TDataStd_Name.Set_s(et, TCollection_ExtendedString(texto))
        return et

    padres = {k: (d.get("padre") if d.get("padre") in componentes and d.get("padre") != k else "")
              for k, d in componentes.items()}
    for k in padres:                                   # corta los ciclos: el que vuelve sobre sí queda en la raíz
        vistos, a = {k}, padres[k]
        while a:
            if a in vistos:
                padres[k] = ""
                break
            vistos.add(a)
            a = padres[a]
    con_cuerpos = {c for _, _, c in cuerpos if c in componentes}
    for k in list(con_cuerpos):                        # un componente vive si él o un descendiente tiene cuerpos
        while padres[k] and padres[k] not in con_cuerpos:
            k = padres[k]
            con_cuerpos.add(k)
    raiz = etiqueta(nombre)
    de = {k: etiqueta(componentes[k].get("nombre") or k) for k in componentes if k in con_cuerpos}
    for k, et in de.items():
        herramienta.AddComponent(de.get(padres[k], raiz), et, TopLoc_Location())
    for nombre_cuerpo, forma, k in cuerpos:
        herramienta.AddComponent(de.get(k, raiz), etiqueta(nombre_cuerpo or "Cuerpo", forma), TopLoc_Location())
    herramienta.UpdateAssemblies()
    w = STEPCAFControl_Writer()
    w.SetNameMode(True)
    if not w.Transfer(doc, STEPControl_AsIs) or w.Write(str(ruta)) != IFSelect_RetDone:
        raise ErrorGeometria(f"No se pudo escribir el archivo STEP: {ruta}")


# B-1863: con un STEP alterado el lector de OpenCascade a veces no vuelve (horas al 100 % de CPU). Lecturas válidas
# medidas: 0,23 a 0,35 s/MB (5, 42 y 175 MB); el plazo por MB deja 9 veces eso, y el mínimo cubre una pieza chica pero
# difícil (una varilla roscada de la impresora gasta ~7 s).
PLAZO_LECTURA = 60          # s
PLAZO_LECTURA_MB = 3        # s por MB


def plazo_lectura(ruta):
    """Segundos que puede tardar la lectura de `ruta` antes de darla por colgada."""
    return PLAZO_LECTURA + PLAZO_LECTURA_MB * (os.path.getsize(ruta) if os.path.isfile(ruta) else 0) / 1e6


@contextlib.contextmanager
def _con_plazo(ruta):
    """En un proceso aparte, lo termina si la lectura de `ruta` pasa su plazo: el reloj es un hilo en C, no necesita el
    GIL, y `aislado._caida` lo reconoce. En el proceso de la app no corta: ahí el ensayo ya leyó el archivo."""
    from . import aislado     # perezoso: aislado importa intercambio

    if not aislado.EN_HIJO:
        yield
        return
    # sin salida de errores no hay reloj: queda el tope de quien pidió la lectura
    with contextlib.suppress(OSError, RuntimeError, ValueError):
        faulthandler.dump_traceback_later(plazo_lectura(ruta), exit=True, file=2)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()


def _comprobar_lectura(ruta, formato):
    """Ensaya la lectura completa en el hijo antes de exponer la app a un archivo ajeno (B-160)."""
    from . import aislado     # perezoso: aislado importa intercambio

    if aislado.EN_HIJO:
        return
    try:
        aislado.correr_json("ensayar_lectura", {"ruta": os.path.abspath(ruta), "formato": formato},
                           aislado.TOPE_ENSAYO_LECTURA)
    except aislado.TareaAislada as e:
        raise ErrorGeometria(f"El archivo {formato.split('_')[0]} está dañado: {e}.") from e


def _leer_control(ruta, clase, formato):
    """Lectura STEP/IGES con el lector de control de OpenCascade (misma mecánica, cambia la clase y el formato)."""
    _comprobar_lectura(ruta, formato)
    r = clase()
    with _con_plazo(ruta):
        if r.ReadFile(str(ruta)) != IFSelect_RetDone:
            raise ErrorGeometria(f"No se pudo leer el archivo {formato}: {ruta}")
        r.TransferRoots()
        forma = r.OneShape()
    if forma is None or forma.IsNull():
        raise ErrorGeometria(f"El archivo {formato} no contiene geometría.")
    return forma


def leer_step(ruta):
    return _leer_control(ruta, STEPControl_Reader, "STEP")


def leer_step_texto(texto):
    """Lee un STEP guardado como texto (la operación de importación lo embebe en la receta)."""
    fd, ruta = tempfile.mkstemp(suffix=".step")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(texto)
        return leer_step(ruta)
    finally:
        os.remove(ruta)


def leer_iges(ruta):
    """IGES → forma (en mm: el lector de OpenCascade convierte desde la unidad del archivo)."""
    return _leer_control(ruta, IGESControl_Reader, "IGES")


def escribir_iges(forma, ruta):
    """Exportar IGES de Fusion: devuelve el resultado del escritor del kernel."""
    w = IGESControl_Writer("MM", 1)
    w.AddShape(forma)
    w.ComputeModel()
    return w.Write(str(ruta))


def escribir_brep_exportacion(forma, ruta):
    """Guardar el B-rep completo; conserva las opciones del exportador original."""
    return BRepTools.Write_s(forma, str(ruta))


def leer_iges_texto(texto):
    """Lee un IGES guardado como texto (la operación de importación lo embebe en la receta)."""
    return _desde_texto(texto, ".igs", leer_iges)


def _desde_texto(texto, sufijo, lector):
    fd, ruta = tempfile.mkstemp(suffix=sufijo)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(texto)
        return lector(ruta)
    finally:
        os.remove(ruta)


def _nombre_xcaf(etiqueta):
    attr = TDataStd_Name()
    if not etiqueta.FindAttribute(TDataStd_Name.GetID_s(), attr):
        return ""
    nombre = attr.Get().ToExtString().strip()
    return "" if nombre.startswith("=>") else nombre     # «=>[0:1:1:2]»: nombre automático de una instancia


def _color_xcaf(etiqueta):
    color = Quantity_Color()
    for tipo in (XCAFDoc_ColorType.XCAFDoc_ColorSurf, XCAFDoc_ColorType.XCAFDoc_ColorGen):
        if XCAFDoc_ColorTool.GetColor_s(etiqueta, tipo, color):
            return (round(color.Red(), 4), round(color.Green(), 4), round(color.Blue(), 4))
    return None


_OCURRENCIA_FUSION = re.compile(r":\d+$")
_ENTIDAD = re.compile(r"\s*#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*$", re.S)
_REF = re.compile(r"#(\d+)")
_TEXTO = re.compile(r"'((?:[^']|'')*)'")
_SOLIDOS_STEP = ("MANIFOLD_SOLID_BREP", "BREP_WITH_VOIDS", "FACETED_BREP")
_PRODUCTO_STEP = ("PRODUCT", "PRODUCT_DEFINITION_FORMATION", "PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE",
                  "PRODUCT_DEFINITION", "PRODUCT_DEFINITION_SHAPE", "SHAPE_DEFINITION_REPRESENTATION",
                  "SHAPE_REPRESENTATION_RELATIONSHIP")


def nombres_solidos_step(texto):
    """{nombre de producto: [nombres de sus sólidos, en orden]} leyendo el texto del STEP. Fusion guarda el nombre de
    cada cuerpo en su MANIFOLD_SOLID_BREP, pero OpenCascade 8 (desde Python) solo cuelga del árbol los nombres de
    los productos: un componente con varios cuerpos llega como un compuesto, con los sólidos en el mismo orden en
    que los lista su representación."""
    tipos, args = {}, {}
    # Los saltos de línea del STEP no cuentan, tampoco dentro de un texto: un nombre largo llega partido en dos líneas.
    texto = texto.replace("\r", "").replace("\n", "")
    for sentencia in texto.split(";"):
        m = _ENTIDAD.match(sentencia)
        if m is None:
            continue
        tipo = m.group(2)
        if tipo in _SOLIDOS_STEP or tipo in _PRODUCTO_STEP or tipo.endswith("SHAPE_REPRESENTATION"):
            tipos[int(m.group(1))], args[int(m.group(1))] = tipo, m.group(3)

    def refs(i):
        return [int(r) for r in _REF.findall(args.get(i, ""))]

    def texto_n(i, n=0):
        t = _TEXTO.findall(args.get(i, ""))
        return t[n].replace("''", "'") if len(t) > n else ""

    vecinos = {}
    for i, t in tipos.items():
        if t == "SHAPE_REPRESENTATION_RELATIONSHIP" and len(refs(i)) >= 2:
            a, b = refs(i)[:2]
            vecinos.setdefault(a, []).append(b)
            vecinos.setdefault(b, []).append(a)
    resultado = {}
    for i, t in tipos.items():
        if t != "SHAPE_DEFINITION_REPRESENTATION" or len(refs(i)) < 2:
            continue
        pds, rep = refs(i)[:2]
        cadena = [pds]
        for esperado in ("PRODUCT_DEFINITION_SHAPE", "PRODUCT_DEFINITION", "PRODUCT_DEFINITION_FORMATION", "PRODUCT"):
            actual = cadena[-1]
            if not tipos.get(actual, "").startswith(esperado):
                break
            if esperado != "PRODUCT":
                cadena.append((refs(actual) or [0])[0])
        producto = cadena[-1]
        if tipos.get(producto) != "PRODUCT":
            continue
        nombres, vistos, cola = [], set(), [rep]
        while cola:
            r = cola.pop(0)
            if r in vistos:
                continue
            vistos.add(r)
            if tipos.get(r, "").endswith("SHAPE_REPRESENTATION"):
                resto = _TEXTO.sub("''", args[r], count=1)          # el nombre puede tener paréntesis
                lista = resto.split("(", 1)[1].split(")", 1)[0] if "(" in resto else ""
                nombres += [texto_n(int(s)) for s in _REF.findall(lista) if tipos.get(int(s)) in _SOLIDOS_STEP]
            cola += vecinos.get(r, [])
        if nombres:
            for clave in {texto_n(producto, 0), texto_n(producto, 1)} - {""}:
                resultado.setdefault(clave, nombres)
    return resultado


def leer_step_estructura(ruta):
    """STEP con su árbol (XCAF): nombres de piezas, colores y componentes (ensamblajes), como los guarda Fusion.
    Devuelve {"componentes": [{"id", "nombre", "padre"}], "cuerpos": [{"nombre", "forma", "color", "componente"}]}
    con las formas ya ubicadas en el mundo, en mm; `color` es (r, g, b) 0..1 o None y `componente` el id
    del componente que la contiene ("" = raíz). Si el archivo tiene un solo ensamblaje raíz, ese es el diseño:
    sus hijos quedan en la raíz (como en Fusion, el componente raíz no es un componente más)."""
    _comprobar_lectura(ruta, "STEP_ESTRUCTURA")
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    r.SetColorMode(True)
    with _con_plazo(ruta):
        if r.ReadFile(str(ruta)) != IFSelect_RetDone or not r.Transfer(doc):
            raise ErrorGeometria(f"No se pudo leer el archivo STEP: {ruta}")
    herramienta = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    try:
        with open(ruta, encoding="utf-8", errors="replace") as f:
            nombres_cuerpos = nombres_solidos_step(f.read())
    except OSError:
        nombres_cuerpos = {}
    componentes, cuerpos = [], []

    def recorrer(etiqueta, ubicacion, nombre, color, componente):
        color = _color_xcaf(etiqueta) or color
        if herramienta.IsAssembly_s(etiqueta):
            if componente is not None:            # None = raíz del diseño: sus hijos van a la raíz
                componentes.append({"id": f"k{len(componentes) + 1}", "nombre": nombre or f"Componente{len(componentes) + 1}",
                                    "padre": componente})
                componente = componentes[-1]["id"]
            hijos = Sequence_TDF_Label()
            herramienta.GetComponents_s(etiqueta, hijos, False)
            for i in range(1, hijos.Length() + 1):
                instancia, referida = hijos.Value(i), TDF_Label()
                herramienta.GetReferredShape_s(instancia, referida)
                recorrer(referida, ubicacion.Multiplied(herramienta.GetLocation_s(instancia)),
                         _nombre_xcaf(instancia) or _nombre_xcaf(referida), _color_xcaf(instancia) or color,
                         componente or "")
            return
        forma = herramienta.GetShape_s(etiqueta)
        if forma.IsNull():
            return
        forma = forma.Moved(ubicacion)
        if componente is not None and _OCURRENCIA_FUSION.search(nombre or ""):
            # Fusion exporta cada componente como una ocurrencia «Nombre:N»: aunque solo tenga cuerpos, es un componente.
            componentes.append({"id": f"k{len(componentes) + 1}", "nombre": nombre, "padre": componente})
            componente = componentes[-1]["id"]
        # Un producto sin geometría (en Fusion, un componente cuyos cuerpos están ocultos) no crea un cuerpo vacío.
        partes = [(s, "solido") for s in solidos(forma)] or ([(forma, "superficie")] if caras(forma) else [])
        propios = nombres_cuerpos.get(_nombre_xcaf(etiqueta), [])
        if len(propios) != len(partes) or not all(propios):
            propios = [(nombre + (f" ({k})" if len(partes) > 1 else "")) if nombre else "" for k in range(1, len(partes) + 1)]
        for (parte, tipo), nombre_cuerpo in zip(partes, propios, strict=True):
            cuerpos.append({"nombre": nombre_cuerpo, "forma": parte, "tipo": tipo, "color": color,
                            "componente": componente or ""})

    libres = Sequence_TDF_Label()
    herramienta.GetFreeShapes(libres)
    raiz_unica = libres.Length() == 1 and herramienta.IsAssembly_s(libres.Value(1))
    for i in range(1, libres.Length() + 1):
        etiqueta = libres.Value(i)
        recorrer(etiqueta, TopLoc_Location(), _nombre_xcaf(etiqueta), None, None if raiz_unica else "")
    if not cuerpos:
        raise ErrorGeometria("El archivo STEP no contiene geometría.")
    return {"componentes": componentes, "cuerpos": cuerpos}


lector_repartido = None     # B-337: el trabajador con ayudantes listos (`calculo_aislado`): texto → datos o None


def leer_step_estructura_texto(texto):
    if lector_repartido is not None:
        datos = lector_repartido(texto)
        if datos is not None:
            return datos
    return _desde_texto(texto, ".step", leer_step_estructura)


_TIPO_STEP = re.compile(rb"=\s*([A-Z0-9_]*SHAPE_REPRESENTATION|MANIFOLD_SOLID_BREP|BREP_WITH_VOIDS)(?![A-Z0-9_])")


def _es_cabeza(texto, inicio, tipo):
    """Si el tipo que empieza en `tipo` es el de la entidad que empieza en `inicio` («#n = TIPO»)."""
    return re.fullmatch(rb"#\d+\s*=\s*", texto[inicio:tipo]) is not None


def partir_step(texto, partes):
    """B-337: reparte la geometría de un STEP (bytes) para traducirla en `partes` procesos. Devuelve (esqueleto,
    [(texto de la parte, [[S, ...] por representación])]) o None si no se puede.
    El esqueleto es el archivo sin la geometría de los sólidos y con cada sólido S cambiado por una esfera chica
    centrada en (S, 1, 0), en la unidad del archivo: traducirlo da el árbol, los nombres, los colores y las ubicaciones
    (extrusor: Transfer 11 → 0,2 s); `numero_marcador` lee S de la esfera. Cada parte lleva sus sólidos con todo lo
    que nombran, primero una representación por contexto (la unidad y la tolerancia del archivo) que los lista en
    orden: `STEPControl_Reader.TransferOne(i)` la traduce como el lector completo. La última parte es para quien lee el
    esqueleto: lleva menos.
    shortcut: dos sólidos que comparten caras quedan con caras propias si caen en partes distintas (la geometría es
    la misma); juntarlos si algún día importa la topología compartida."""
    import numpy as np
    try:
        ini = texto.index(b"\nDATA;") + 6
        fin = texto.index(b"ENDSEC;", ini)
    except ValueError:
        return None
    # B-337: entidades y referencias salen de los bytes enteros con numpy, todas a la vez, en lugar de un Match por
    # entidad (impresora: 2,9 → 0,9 s)
    b = np.frombuffer(texto, dtype=np.uint8)
    lugares = np.flatnonzero(b[ini:fin] == 35) + ini
    lugares = lugares[(b[lugares + 1] >= 48) & (b[lugares + 1] <= 57)]      # «#» sin número (en un texto) no cuenta
    numeros, sigue = np.zeros(len(lugares), dtype=np.int64), np.ones(len(lugares), dtype=bool)
    despues = lugares + 1
    for k in range(1, 19):      # un dígito por vuelta, en todos los «#n» a la vez
        d = b[np.minimum(lugares + k, len(b) - 1)].astype(np.int64) - 48
        sigue &= (d >= 0) & (d <= 9)
        if not sigue.any():
            break
        numeros = np.where(sigue, numeros * 10 + d, numeros)
        despues += sigue
    else:
        return None             # un número que no entra en 64 bits
    es = b[lugares - 1] == 10   # una entidad: «#n», espacios, «=» al empezar el renglón
    blancos = np.frombuffer(b" \t\r\n\f\v", dtype=np.uint8)     # los de «\s»
    while (blanco := es & np.isin(b[despues], blancos)).any():
        despues += blanco
    es &= b[despues] == 61
    inicios, ids = lugares[es], numeros[es]
    if not len(ids):
        return None
    finales = np.append(inicios[1:], fin).tolist()
    pos = np.full(int(ids.max()) + 1, -1, dtype=np.int64)
    pos[ids] = np.arange(len(ids))
    if np.count_nonzero(pos >= 0) != len(ids):     # un número repetido
        return None
    numeros, duenio = numeros[~es], np.searchsorted(inicios, lugares[~es], "right") - 1
    destino = np.where(numeros < len(pos), pos[np.minimum(numeros, len(pos) - 1)], -1)
    if (destino < 0).any():     # dos entidades en un renglón o una que falta: una parte quedaría sin ella
        return None
    destino, desde = destino.tolist(), np.searchsorted(duenio, np.arange(len(ids) + 1)).tolist()
    # el tipo solo hace falta para los sólidos y las representaciones: los que no empiezan su entidad no cuentan
    cabeza = {int(i): m.group(1) for m in _TIPO_STEP.finditer(texto, ini, fin)
              if (i := np.searchsorted(inicios, m.start(), "right") - 1) >= 0 and _es_cabeza(texto, inicios[i], m.start(1))}
    inicios = inicios.tolist()

    def refs(j):
        return destino[desde[j]:desde[j + 1]]

    def cierre(k):
        vistos, cola = {k}, [k]
        while cola:
            for p in refs(cola.pop()):
                if p not in vistos:
                    vistos.add(p)
                    cola.append(p)
        return vistos

    solidos_ = sorted(k for k, t in cabeza.items() if t in (b"MANIFOLD_SOLID_BREP", b"BREP_WITH_VOIDS"))
    contexto = {}
    for j, t in sorted(cabeza.items()):
        if t.endswith(b"SHAPE_REPRESENTATION") and len(r := refs(j)) > 1:
            for item in r[:-1]:
                contexto.setdefault(item, set()).add(r[-1])
    if not solidos_ or any(len(contexto.get(k, ())) != 1 for k in solidos_):
        return None
    cierres = {k: cierre(k) for k in solidos_}
    marcas = set(solidos_)
    esqueleto = set(range(len(ids))) - set().union(*cierres.values()) | marcas
    cola = [j for j in esqueleto if j not in marcas]
    while cola:             # lo que nombra algo del esqueleto (el estilo de una cara, un eje compartido) vuelve
        for p in refs(cola.pop()):
            if p not in esqueleto:
                esqueleto.add(p)
                cola.append(p)
    contextos = {c: cierre(c) for k in solidos_ for c in contexto[k]}
    grupos, carga = [[] for _ in range(partes)], [0] * partes
    carga[-1] = len(esqueleto)      # la última parte es de quien lee el esqueleto: empieza después
    for k in sorted(solidos_, key=lambda k: -len(cierres[k])):
        g = carga.index(min(carga))
        grupos[g].append(k)
        carga[g] += len(cierres[k])
    nuevo = int(ids.max()) + 1
    trozos = []
    for ks in grupos:
        por_contexto = {}
        for k in ks:
            por_contexto.setdefault(next(iter(contexto[k])), []).append(k)
        reps, usadas = [], set()
        for c, lista in por_contexto.items():
            reps.append(b"#%d=ADVANCED_BREP_SHAPE_REPRESENTATION('',(%s),#%d);\n"
                        % (nuevo, b",".join(b"#%d" % ids[k] for k in lista), ids[c]))
            nuevo += 1
            usadas |= contextos[c].union(*(cierres[k] for k in lista))
        cuerpo = b"".join(texto[inicios[j]:finales[j]] for j in sorted(usadas))
        trozos.append((texto[:ini] + b"\n" + b"".join(reps) + cuerpo + b"ENDSEC;\nEND-ISO-10303-21;\n",
                       [[int(ids[k]) for k in lista] for lista in por_contexto.values()]))
    piezas = [texto[:inicios[0]]]
    for k in sorted(esqueleto):
        if k not in marcas:
            piezas.append(texto[inicios[k]:finales[k]])
            continue
        s, cs, af, fb, vl, v, pv, sf, ax, p0, dz = int(ids[k]), *range(nuevo, nuevo + 10)
        nuevo += 10
        nombre = _TEXTO.search(texto[inicios[k]:finales[k]].decode("latin-1"))
        piezas.append((
            f"#{s}=MANIFOLD_SOLID_BREP('{nombre.group(1) if nombre else ''}',#{cs});\n"
            f"#{cs}=CLOSED_SHELL('',(#{af}));\n#{af}=ADVANCED_FACE('',(#{fb}),#{sf},.T.);\n"
            f"#{fb}=FACE_BOUND('',#{vl},.T.);\n#{vl}=VERTEX_LOOP('',#{v});\n#{v}=VERTEX_POINT('',#{pv});\n"
            f"#{pv}=CARTESIAN_POINT('',({s}.,1.,-0.25));\n#{sf}=SPHERICAL_SURFACE('',#{ax},0.25);\n"
            f"#{ax}=AXIS2_PLACEMENT_3D('',#{p0},#{dz},$);\n#{p0}=CARTESIAN_POINT('',({s}.,1.,0.));\n"
            f"#{dz}=DIRECTION('',(0.,0.,1.));\n").encode("latin-1"))
    return b"".join(piezas) + texto[fin:], trozos


def numero_marcador(forma):
    """B-337: el S de una esfera de `partir_step` (None si `forma` no es una): el centro (S, 1, 0) escalado por la
    unidad del archivo, leído sin las ubicaciones del árbol."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Sphere
    from OCP.TopoDS import TopoDS
    lista = caras(forma)
    if len(lista) != 1:
        return None
    superficie = BRepAdaptor_Surface(TopoDS.Face(lista[0].Located(TopLoc_Location())))
    if superficie.GetType() != GeomAbs_Sphere:
        return None
    c = superficie.Sphere().Location()
    if c.Y() <= 0 or abs(c.Z()) > 1e-9 * c.Y():
        return None
    s = c.X() / c.Y()
    return round(s) if abs(s - round(s)) < 1e-6 else None


def escribir_brep(forma, ruta):
    """Forma → archivo BREP (texto, el formato de siempre). Sin la malla de pantalla de las caras: el visor la rehace
    al mostrar y duplicaba el tamaño de la caché del proyecto. OCC guarda igual la triangulación de las caras que no
    tienen superficie (las que son solo malla), así que no se pierde geometría."""
    if not BRepTools.Write_s(forma, str(ruta), False, False, TopTools_FormatVersion.TopTools_FormatVersion_VERSION_1):
        raise ErrorGeometria(f"No se pudo escribir el BREP: {ruta}")


def huella_visual(forma):
    """Contenido exacto para la caché del visor de Fusion: incluye ubicación y orientación, sin la malla."""
    memoria = io.BytesIO()
    BRepTools.Write_s(forma, memoria, False, False, TopTools_FormatVersion.TopTools_FormatVersion_VERSION_1)
    bruto = memoria.getvalue()
    geometria, formas = bruto.split(b"\nTShapes ", 1)
    # TopTools_ShapeSet::Write: Free/Modified/Checked son flags de edición; el transporte los cambia.
    # No cambian la malla. Se conservan los otros flags y toda la geometría/topología del BREP.
    formas = re.sub(rb"(?m)^[01]{3}([01]{4})\n(?=(?:[+ie-]\d+ \d+ ){0,10}(?:\*|\n))",
                    rb"000\1\n", formas)
    return hashlib.sha256(geometria + b"\nTShapes " + formas).digest()


_CERROJO_STDOUT = threading.Lock()    # dos hilos a la vez guardarían /dev/null como «el descriptor original»


@contextlib.contextmanager
def _sin_stdout_nativo():
    """P-289: OCC escribe sus diagnósticos con `std::cout` (p. ej. «File was not written with this version of the
    topology»), directo al descriptor 1: rompía el JSON de la CLI. Solo durante este bloque el descriptor 1 va a
    /dev/null; el resto de los errores de otras operaciones no se toca. shortcut: el descriptor es del proceso, así
    que un hilo que imprima justo en ese instante pierde la línea (las lecturas entre sí van con cerrojo); Windows sin probar (ucrtbase)."""
    with _CERROJO_STDOUT:
        guardado = None
        try:
            sys.stdout.flush()
            guardado = os.dup(1)
            nulo = os.open(os.devnull, os.O_WRONLY)
        except (OSError, ValueError, AttributeError):       # sin descriptor 1 (pythonw, stdout cerrado) o sin NUL (B-1333)
            if guardado is not None:
                os.close(guardado)
            yield
            return
        try:
            os.dup2(nulo, 1)
            yield
        finally:
            try:        # lo que OCC dejó en el búfer de C se vacía todavía hacia /dev/null, no hacia el tubo real
                ctypes.CDLL("ucrtbase" if os.name == "nt" else None).fflush(None)
            except (OSError, AttributeError):
                pass
            os.dup2(guardado, 1)
            os.close(guardado)
            os.close(nulo)


def leer_brep(ruta):
    """BREP de texto o binario, según el encabezado (B-2059: lo nuestro va binario; los proyectos viejos traen texto)."""
    try:
        with open(ruta, "rb") as f:
            binario = f.read(64).startswith(b"\nOpen CASCADE Topology")
    except OSError as e:
        raise ErrorGeometria(f"No se pudo leer el BREP: {ruta}") from e
    if binario:
        return leer_brep_binario(ruta)
    forma = TopoDS_Shape()
    with _sin_stdout_nativo():
        leido = BRepTools.Read_s(forma, str(ruta), BRep_Builder())
    if not leido:
        raise ErrorGeometria(f"No se pudo leer el BREP: {ruta}")
    return forma


def brep_binario(forma):
    """Forma → bytes del BREP binario de OCC (`BinTools`), sin la malla de pantalla. B-914: se lee en la mitad de tiempo
    que el de texto; solo para la caché local de apertura, que escribe y lee esta misma OmniCAD."""
    memoria = io.BytesIO()
    BinTools.Write_s(forma, memoria, False, False, BinTools_FormatVersion.BinTools_FormatVersion_CURRENT)
    return memoria.getvalue()


def leer_brep_binario(ruta):
    forma = TopoDS_Shape()
    try:
        BinTools.Read_s(forma, str(ruta))
    except Exception as e:  # noqa: BLE001 — OCC levanta Standard_Failure con un binario dañado
        raise ErrorGeometria(f"No se pudo leer el BREP: {ruta}") from e
    if forma.IsNull():
        raise ErrorGeometria(f"No se pudo leer el BREP: {ruta}")
    return forma


def partes_de_brep(ruta, binario=None):
    """Las formas de un BREP que guardó un compuesto (`escribir_brep(geo.compuesto(formas), ruta)`), en el mismo
    orden en que entraron. `binario`: en lugar de `ruta`, los bytes de `brep_binario`."""
    if binario is None:
        compuesto = leer_brep(ruta)       # vivo mientras se recorre: el iterador no retiene la forma que recorre
    else:
        compuesto = TopoDS_Shape()
        try:
            BinTools.Read_s(compuesto, io.BytesIO(binario))
        except Exception as e:  # noqa: BLE001 — OCC levanta Standard_Failure con un binario dañado
            raise ErrorGeometria("No se pudo leer el BREP binario.") from e
    it, partes = TopoDS_Iterator(compuesto), []
    while it.More():
        partes.append(it.Value())
        it.Next()
    return partes


def brep_a_texto(forma, nivel=6):
    """Forma OCC → texto BREP comprimido (zlib + base64) para guardarla dentro de la receta. `nivel`: el de zlib."""
    import base64
    import zlib
    # FL-22: en memoria, sin archivo temporal (abrirlo costaba ~1,5 ms por llamada en Windows). El encabezado es el
    # que agrega la escritura a archivo: el texto sale igual byte a byte que antes (recetas y claves de caché).
    memoria = io.BytesIO()
    BRepTools.Write_s(forma, memoria, False, False, TopTools_FormatVersion.TopTools_FormatVersion_VERSION_1)
    return base64.b64encode(zlib.compress(b"DBRep_DrawableShape\n" + memoria.getvalue(), nivel)).decode("ascii")


def forma_de_texto(texto):
    import base64
    import zlib
    forma = TopoDS_Shape()     # FL-22: en memoria, como `brep_a_texto`; lee el texto con o sin el encabezado
    BRepTools.Read_s(forma, io.BytesIO(zlib.decompress(base64.b64decode(texto))), BRep_Builder())
    if forma.IsNull():
        raise ErrorGeometria("No se pudo leer el BREP de la receta")
    return forma


def convertir_forma(forma):
    """La forma con su clase concreta de OpenCascade (Solid, Face…): un hijo de un compuesto llega como TopoDS_Shape."""
    from OCP.TopAbs import (TopAbs_COMPOUND, TopAbs_COMPSOLID, TopAbs_EDGE, TopAbs_FACE,
                            TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX, TopAbs_WIRE)
    from OCP.TopoDS import TopoDS

    convertir = {TopAbs_COMPOUND: TopoDS.Compound, TopAbs_COMPSOLID: TopoDS.CompSolid,
                 TopAbs_SOLID: TopoDS.Solid, TopAbs_SHELL: TopoDS.Shell, TopAbs_FACE: TopoDS.Face,
                 TopAbs_WIRE: TopoDS.Wire, TopAbs_EDGE: TopoDS.Edge, TopAbs_VERTEX: TopoDS.Vertex}
    return convertir[forma.ShapeType()](forma)


# ---------------------------------------------------------------- B-959: lo del kernel que usa `timeline.calculo_aislado`
def brep_a_binario(forma):
    """B-337: el BREP de un envío en el formato binario de OCC (zlib + base64). Como texto tardaba 4 veces más en
    escribirse (STEP de 284 cuerpos: 1,4 → 0,3 s) y 2 en leerse (0,55 → 0,24 s). Las dos puntas usan el mismo OCC y
    nada lo guarda: las recetas y la caché siguen en texto (`brep_a_texto`)."""
    import base64
    import zlib
    memoria = io.BytesIO()
    BinTools.Write_s(forma, memoria, False, False, BinTools_FormatVersion.BinTools_FormatVersion_CURRENT)
    return base64.b64encode(zlib.compress(memoria.getvalue(), 1)).decode("ascii")


def binario_a_brep(texto):
    """La forma de `brep_a_binario`; ValueError si viene vacía."""
    import base64
    import zlib
    forma = TopoDS_Shape()
    BinTools.Read_s(forma, io.BytesIO(zlib.decompress(base64.b64decode(texto, validate=True))))
    if forma.IsNull():
        raise ValueError("El BREP del cálculo está vacío.")
    return forma


def escribir_brep_binario(forma, ruta):
    """El BREP binario de OCC en el archivo `ruta`, sin comprimir. Es el formato para pasar formas entre procesos y
    guardar la caché: el de texto pierde precisión y volvía inválidos sólidos válidos (B-2037, B-2059)."""
    if not BinTools.Write_s(forma, str(ruta), False, False, BinTools_FormatVersion.BinTools_FormatVersion_CURRENT):
        raise ErrorGeometria(f"No se pudo escribir el BREP: {ruta}")


def clave_sin_ubicacion(forma):
    """Hash de `forma` sin ubicación y hacia adelante: las copias de una misma pieza dan la misma clave."""
    from OCP.TopAbs import TopAbs_FORWARD
    return hash(forma.Located(TopLoc_Location()).Oriented(TopAbs_FORWARD))


def clave_orientada(forma):
    """(hash de `forma` sin ubicación, orientación): dos copias de una pieza que pueden compartir malla."""
    return hash(forma.Located(TopLoc_Location())), int(forma.Orientation())


def mallar_en_hilos(forma, deflexion, angular):
    """Malla de OCC de `forma` (deflexión absoluta, en paralelo por caras)."""
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    mallar_tapas(forma, deflexion, angular)
    BRepMesh_IncrementalMesh(forma, deflexion, False, angular, True)


def ubicada(forma, valores, orientacion):
    """`forma` con la transformación de los 12 `valores` (gp_Trsf.SetValues) y la orientación `orientacion` (int)."""
    from OCP.gp import gp_Trsf
    from OCP.TopAbs import TopAbs_Orientation
    t = gp_Trsf()
    t.SetValues(*valores)
    return forma.Located(TopLoc_Location(t)).Oriented(TopAbs_Orientation(orientacion))


def traducir_parte_step(ruta, reps):
    """Los sólidos de una parte de `partir_step`, traducidos como el lector completo, o None."""
    lector, propios_todos = STEPControl_Reader(), []
    with _con_plazo(ruta):
        if lector.ReadFile(str(ruta)) != IFSelect_RetDone:
            return None
        for i, lista in enumerate(reps, 1):
            antes = lector.NbShapes()
            if not lector.TransferOne(i) or lector.NbShapes() != antes + 1:
                return None
            propios = solidos(lector.Shape(lector.NbShapes()))
            if len(propios) != len(lista) or not all(s.Location().IsIdentity() for s in propios):
                return None
            propios_todos += propios
    return propios_todos
