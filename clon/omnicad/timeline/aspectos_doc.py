# -*- coding: utf-8 -*-
"""
Los aspectos de un diseño («En este diseño» del panel Aspecto de Fusion).

Cada diseño guarda su lista de aspectos en `Documento.propiedades["__aspectos__"]["lista"]` (como el navegador guarda
sus grupos en «__navegador__»): entran en deshacer y viajan con el proyecto. Un aspecto del diseño es la ficha de
`nucleo.aspectos` más un `id` («asp1»). Al asignarlo, cada cuerpo (o cara) recibe además su color y su acabado
(`apariencia`, `acabado`: lo que ya leen el visor, el render y la exportación) y el `id` del aspecto, así editar el
aspecto del diseño los pone al día a todos a la vez.

  propiedades[cuerpo] = {"apariencia": [r, g, b], "acabado": {...}, "aspecto": "asp1",
                         "caras": [{"ref": <referencia persistente de la cara>, "apariencia", "acabado", "aspecto"}]}

Las funciones de acá modifican el documento con UNA instantánea de deshacer (`Documento.set_propiedades`).
"""
import copy
from collections import ChainMap

from ..nucleo import aspectos as asp
from ..nucleo import geometria as geo
from . import entidades as ent
from .operaciones import propiedades_cuerpo

CLAVE = "__aspectos__"


def lista(doc):
    """Los aspectos del diseño, con su id (copia: modificarla no cambia el documento)."""
    datos = doc.propiedades.get(CLAVE, {}).get("lista", [])
    return copy.deepcopy(datos) if isinstance(datos, list) else []


def buscar(doc, ref):
    """El aspecto del diseño con ese id o ese nombre (sin distinguir mayúsculas), o None."""
    texto = str(ref).strip().casefold()
    todos = lista(doc)
    return next((a for a in todos if a["id"].casefold() == texto), None) or \
        next((a for a in todos if a["nombre"].casefold() == texto), None)


def usos(doc, aid):
    """({ids de cuerpos con ese aspecto}, [(id de cuerpo, referencia de cara)]) en todo el diseño."""
    cuerpos, caras = [], []
    for cid, props in doc.propiedades.items():
        if cid == CLAVE or not isinstance(props, dict):
            continue
        if props.get("aspecto") == aid:
            cuerpos.append(cid)
        caras += [(cid, c["ref"]) for c in props.get("caras", []) if isinstance(c, dict) and c.get("aspecto") == aid]
    return cuerpos, caras


def usos_seleccionables(doc, aid):
    """Usuarios actuales del aspecto: incluye cuerpos que lo heredan y omite referencias perdidas."""
    estado = doc.estado_final
    cuerpos, caras = usos(doc, aid)
    seleccion = set(cuerpos)
    for cid, cuerpo in estado.cuerpos.items():
        for origen in (cid, *getattr(cuerpo, "origen", ())):
            props = doc.propiedades.get(origen, {})
            if "apariencia" in props:
                if props.get("aspecto") == aid:
                    seleccion.add(cid)
                break
    return ([cid for cid in estado.cuerpos if cid in seleccion],
            [(cid, ref) for cid, ref in caras if cid in estado.cuerpos and cara_de(estado, ref) is not None])


def _id_nuevo(todos):
    usados = {a["id"] for a in todos}
    n = 1
    while f"asp{n}" in usados:
        n += 1
    return f"asp{n}"


def nombre_unico(todos, nombre, ignorar=None):
    """«X», o «X (1)», «X (2)»… si ya hay uno con ese nombre (como «ABS (blanco) (1)» de Fusion)."""
    usados = {a["nombre"].casefold() for a in todos if a["id"] != ignorar}
    if nombre.casefold() not in usados:
        return nombre
    n = 1
    while f"{nombre} ({n})".casefold() in usados:
        n += 1
    return f"{nombre} ({n})"


def _contenido(a):
    return {k: v for k, v in a.items() if k not in ("id", "origen")}


def _por_cuerpo(caras):
    """{id de cuerpo: [referencias de sus caras]} de una lista de (id de cuerpo, referencia)."""
    salida = {}
    for cid, ref in caras:
        salida.setdefault(cid, []).append(ref)
    return salida


def _con_aspecto(entrada):
    return {"apariencia": list(entrada["color"]), "acabado": asp.acabado_de(entrada), "aspecto": entrada["id"]}


def entrada_para(doc, aspecto, origen=None, todos=None):
    """(lista nueva, entrada) para usar `aspecto` en este diseño: si ya está (mismo nombre y mismo contenido) se
    reusa; si no, se suma con un id nuevo y un nombre que no choque. `todos`: la lista en curso, si se piden varios."""
    todos = lista(doc) if todos is None else todos
    a = asp.normalizar(aspecto)
    for existente in todos:
        if existente["nombre"] == a["nombre"] and _contenido(existente) == _contenido(a):
            return todos, existente
    entrada = dict(a, id=_id_nuevo(todos), nombre=nombre_unico(todos, a["nombre"]))
    if origen:
        entrada["origen"] = origen
    todos.append(entrada)
    return todos, entrada


def _cambios_de_cuerpo(doc, cid):
    return doc.propiedades.get(cid, {})


def _sin_caras(quitar_caras):
    """Al pintar un cuerpo, Fusion deja conservar o quitar los aspectos propios de sus caras (H-73)."""
    return {"caras": None} if quitar_caras else {}


def caras_pintadas_de(doc, cuerpos, caras=()):
    """{id: cantidad de caras con aspecto propio que no están elegidas}."""
    elegidas = _por_cuerpo(caras)
    return {cid: n for cid in cuerpos if (n := sum(ref not in elegidas.get(cid, ())
                                                   for ref, _ in caras_propias(doc.propiedades.get(cid, {}))))}


def traer(doc, otro, nuevos):
    """ASM-23: el color, el acabado, el aspecto del diseño y los aspectos por cara que `otro` (un Documento insertado)
    tiene en sus propiedades, puestos en `doc` sobre los cuerpos `nuevos` ({id en `otro`: id en `doc`}). Los aspectos
    del diseño se reusan si ya están (mismo nombre y contenido) o se suman con id nuevo. Escribe directo en
    `doc.propiedades` (lo llama `Documento.agregar` dentro de su propio paso de deshacer)."""
    if not otro.propiedades:
        return
    todos, vistos, cambios = lista(doc), {}, {}

    def entrada_de(p):
        """Las claves de aspecto de `p` vistas desde `doc` (el aspecto del diseño con su id de acá)."""
        a = buscar(otro, p["aspecto"]) if p.get("aspecto") else None
        if a is not None:
            if a["id"] not in vistos:
                vistos[a["id"]] = entrada_para(doc, a, a.get("origen"), todos)[1]
            return _con_aspecto(vistos[a["id"]])
        return {k: p[k] for k in ("apariencia", "acabado") if p.get(k) is not None}

    for cid, nuevo in nuevos.items():
        cuerpo = otro.estado_final.cuerpos.get(cid)
        props = propiedades_cuerpo(otro.propiedades, cuerpo) if cuerpo is not None else {}
        cambio = entrada_de(props)
        caras = [dict(entrada_de(c), ref=dict(c["ref"], cuerpo=nuevo)) for c in props.get("caras") or ()
                 if isinstance(c, dict) and isinstance(c.get("ref"), dict)]
        if caras:
            cambio["caras"] = caras
        if cambio:
            cambios[nuevo] = cambio
    if cambios:
        for cid, c in cambios.items():
            doc.propiedades.setdefault(cid, {}).update(c)
        doc.propiedades[CLAVE] = dict(doc.propiedades.get(CLAVE, {}), lista=todos)


def asignar(doc, aspecto, cuerpos=(), caras=(), origen=None, quitar_caras=False):
    """Pone `aspecto` (un dict de `nucleo.aspectos`, o el de «En este diseño») en los cuerpos y en las caras
    (lista de (id de cuerpo, referencia de cara)). `quitar_caras`: los cuerpos pierden además los aspectos propios de
    sus caras. Devuelve la entrada del diseño."""
    todos, entrada = entrada_para(doc, aspecto, origen)
    cambios = {CLAVE: {"lista": todos}}
    for cid in cuerpos:
        cambios.setdefault(cid, {}).update(_con_aspecto(entrada), **_sin_caras(quitar_caras))
    for cid, refs in _por_cuerpo(caras).items():
        actuales = _caras_restantes(doc, cid, refs, quitar_caras and cid in cuerpos)
        cambios.setdefault(cid, {})["caras"] = actuales + [dict(_con_aspecto(entrada), ref=ref) for ref in refs]
    doc.set_propiedades(cambios)
    return entrada


def asignar_color(doc, rgb, cuerpos=(), caras=(), quitar_caras=False):
    """Un color suelto (sin aspecto del diseño): los cuerpos y caras toman el color y pierden su acabado."""
    suelto = {"apariencia": list(rgb), "acabado": None, "aspecto": None}
    cambios = {cid: dict(suelto, **_sin_caras(quitar_caras)) for cid in cuerpos}
    for cid, refs in _por_cuerpo(caras).items():
        actuales = _caras_restantes(doc, cid, refs, quitar_caras and cid in cuerpos)
        cambios.setdefault(cid, {})["caras"] = actuales + [dict(suelto, ref=ref) for ref in refs]
    doc.set_propiedades(cambios)


def quitar(doc, cuerpos=(), caras=(), quitar_caras=False):
    """Saca el aspecto de los cuerpos (queda el color de su material) y de las caras (vuelven al del cuerpo).
    Delega en `_limpiar_usos` para no duplicar la lógica de «Quitar y suprimir» (H-103): un arreglo en uno
    llega al otro. `quitar_caras`: los cuerpos pierden además los aspectos propios de sus caras (H-73)."""
    cambios = {}
    _limpiar_usos(doc, cambios, cuerpos, caras)
    if quitar_caras:
        for cid in cuerpos:
            cambios.setdefault(cid, {})["caras"] = None
    if cambios:
        doc.set_propiedades(cambios)


def sin_aspecto_propio(propiedades, cuerpos):
    """Propiedades para la previa de quitar: se omite el aspecto propio, no el color heredado."""
    if not cuerpos:
        return propiedades
    sin_aspecto = {cid: {k: v for k, v in propiedades.get(cid, {}).items()
                         if k not in ("apariencia", "acabado", "aspecto")} for cid in cuerpos}
    return ChainMap(sin_aspecto, propiedades)


def _repartir(doc, entradas):
    """Cambios de propiedades que ponen al día a quienes usan alguna de las `entradas` (cuerpos y caras), en una sola
    pasada: un cuerpo con caras de dos aspectos editados recibe las dos novedades juntas."""
    por_id = {e["id"]: e for e in entradas}
    cambios = {}
    for cid, props in doc.propiedades.items():
        if cid == CLAVE or not isinstance(props, dict):
            continue
        if props.get("aspecto") in por_id:
            cambios[cid] = _con_aspecto(por_id[props["aspecto"]])
        caras = props.get("caras")
        if caras and any(c.get("aspecto") in por_id for c in caras):
            cambios.setdefault(cid, {})["caras"] = [
                dict(c, **_con_aspecto(por_id[c["aspecto"]])) if c.get("aspecto") in por_id else c for c in caras]
    return cambios


def editar(doc, ref, cambios_aspecto):
    """Cambia propiedades de un aspecto del diseño; todos los cuerpos y caras que lo usan se ven con el cambio."""
    todos = lista(doc)
    anterior = buscar(doc, ref)
    if anterior is None:
        raise geo.ErrorGeometria(f"El diseño no tiene un aspecto «{ref}».")
    entrada = dict(asp.normalizar(asp.mezclar(anterior, cambios_aspecto)), id=anterior["id"])
    if "origen" in anterior:
        entrada["origen"] = anterior["origen"]
    entrada["nombre"] = nombre_unico(todos, entrada["nombre"], ignorar=anterior["id"])
    nueva = [entrada if a["id"] == entrada["id"] else a for a in todos]
    cambios = {CLAVE: {"lista": nueva}, **_repartir(doc, [entrada])}
    doc.set_propiedades(cambios)
    return entrada


def agregar(doc, aspecto, origen=None):
    """Suma `aspecto` al diseño con un id nuevo y un nombre libre, sin asignarlo a nada. Devuelve la entrada."""
    todos = lista(doc)
    entrada = dict(asp.normalizar(aspecto), id=_id_nuevo(todos))
    entrada["nombre"] = nombre_unico(todos, entrada["nombre"])
    if origen:
        entrada["origen"] = origen
    todos.append(entrada)
    doc.set_propiedades({CLAVE: {"lista": todos}})
    return entrada


def duplicar(doc, ref, nombre=None):
    todos = lista(doc)
    anterior = buscar(doc, ref)
    if anterior is None:
        raise geo.ErrorGeometria(f"El diseño no tiene un aspecto «{ref}».")
    entrada = dict(anterior, id=_id_nuevo(todos), nombre=nombre_unico(todos, nombre or anterior["nombre"]))
    todos.append(entrada)
    doc.set_propiedades({CLAVE: {"lista": todos}})
    return entrada


def suprimir(doc, ref, quitar_usos=False):
    """Saca un aspecto del diseño. Si lo usan cuerpos o caras, falla salvo `quitar_usos` (se los saca también)."""
    anterior = buscar(doc, ref)
    if anterior is None:
        raise geo.ErrorGeometria(f"El diseño no tiene un aspecto «{ref}».")
    cuerpos, caras = usos(doc, anterior["id"])
    if (cuerpos or caras) and not quitar_usos:
        raise geo.ErrorGeometria(f"«{anterior['nombre']}»: {len(cuerpos)} cuerpos y {len(caras)} caras.")
    cambios = {CLAVE: {"lista": [a for a in lista(doc) if a["id"] != anterior["id"]]}}
    doc.set_propiedades(cambios)
    if cuerpos or caras:
        quitar(doc, cuerpos, caras)
    return anterior, cuerpos, caras


def _limpiar_usos(doc, cambios, cuerpos, caras):
    """Suma a `cambios` lo que devuelve a los cuerpos y a las caras a su aspecto anterior («Quitar y suprimir»)."""
    for cid in cuerpos:
        cambios.setdefault(cid, {}).update({"apariencia": None, "acabado": None, "aspecto": None})
    for cid, refs in _por_cuerpo(caras).items():
        actuales = cambios.get(cid, {}).get("caras", _cambios_de_cuerpo(doc, cid).get("caras"))
        resto = [c for c in actuales or () if c["ref"] not in refs]
        cambios.setdefault(cid, {})["caras"] = resto or None


def _caras_restantes(doc, cid, refs, quitar_todas):
    if quitar_todas:
        return []
    return [c for c in _cambios_de_cuerpo(doc, cid).get("caras", []) if c["ref"] not in refs]


def reemplazar_lista(doc, nueva, quitar_usos=()):
    """Escribe la lista de «En este diseño» que armó el panel Aspecto: los aspectos nuevos (id «nuevoN», duplicados) reciben
    su id definitivo, los que cambiaron ponen al día a sus cuerpos y caras, y uno que se sacó y todavía se usa es un
    error, salvo que su id esté en `quitar_usos` («Quitar y suprimir»: se los saca también). Devuelve
    {id provisorio: id definitivo}."""
    actual = lista(doc)
    conocidos = {a["id"]: a for a in actual}
    destino, mapa = [], {}
    for a in nueva:
        entrada = dict(asp.normalizar(a), id=a["id"])
        if "origen" in a:
            entrada["origen"] = a["origen"]
        if entrada["id"] not in conocidos:
            mapa[entrada["id"]] = entrada["id"] = _id_nuevo(actual + destino)
        destino.append(entrada)
    cambiaron = [e for e in destino if e["id"] in conocidos and _contenido(conocidos[e["id"]]) != _contenido(e)]
    cambios = _repartir(doc, cambiaron)
    quedan = {e["id"] for e in destino}
    for anterior in actual:
        if anterior["id"] in quedan:
            continue
        cuerpos, caras = usos(doc, anterior["id"])
        if not (cuerpos or caras):
            continue
        if anterior["id"] not in quitar_usos:
            raise geo.ErrorGeometria(f"«{anterior['nombre']}» todavía se usa.")
        _limpiar_usos(doc, cambios, cuerpos, caras)
    doc.set_propiedades({CLAVE: {"lista": destino}, **cambios})
    return mapa


def renombrar(doc, ref, nombre):
    return editar(doc, ref, {"nombre": nombre})


def propiedades_con(doc, nueva, quitar_usos=()):
    """Las propiedades del documento como quedarían al escribir `nueva` («En este diseño» editado en un panel): la vista
    previa de Render, que muestra los cambios sin tocar el documento. `quitar_usos`: ids que se sacan además de los
    cuerpos y caras que los usan («Quitar y suprimir»). Sin cambios devuelve las propiedades tal cual."""
    actual = {a["id"]: a for a in lista(doc)}
    cambiaron = [dict(asp.normalizar(a), id=a["id"]) for a in nueva
                 if a["id"] in actual and _contenido(actual[a["id"]]) != _contenido(a)]
    quedan = {a["id"] for a in nueva}
    limpieza = {}
    for aid in quitar_usos:
        if aid not in quedan:
            _limpiar_usos(doc, limpieza, *usos(doc, aid))
    if not cambiaron and not limpieza:
        return doc.propiedades
    salida = {k: dict(v) if isinstance(v, dict) else v for k, v in doc.propiedades.items()}
    for cid, claves in _repartir(doc, cambiaron).items():
        salida.setdefault(cid, {}).update(claves)
    for cid, claves in limpieza.items():
        salida.setdefault(cid, {}).update(claves)
    return salida


def aplicar_panel(doc, diseno, elegido=None, cuerpos=(), caras=(), rgb=None, quitar_usos=(), *, quitar_caras=True):
    """Lo que escribe el panel Aspecto al aplicar (Aceptar en Diseño, aplicar en Render): la lista editada de «En este
    diseño» (`diseno`, None = sin tocarla) y después el color suelto `rgb` o el aspecto `elegido` en los cuerpos y las
    caras. `quitar_usos`: ids que «Quitar y suprimir» saca además de sus usuarios. Diseño y Render pintan el cuerpo entero.
    Devuelve
    {id provisorio: id definitivo} de los aspectos nuevos. Pensada para correr en una transacción."""
    mapa = reemplazar_lista(doc, diseno, quitar_usos) if diseno is not None and diseno != lista(doc) else {}
    if rgb is not None:
        asignar_color(doc, rgb, cuerpos, caras, quitar_caras=quitar_caras)
    elif elegido is not None:
        origen = None if "id" in elegido else ("mis" if elegido["nombre"] in asp.cargar_usuario()["mis"] else "biblioteca")
        asignar(doc, elegido, cuerpos, caras, origen, quitar_caras=quitar_caras)
    return mapa


def cara_de(estado, ref):
    """La cara OCC a la que apunta `ref`, o None si ya no existe (la geometría cambió demasiado)."""
    try:
        return ent.resolver(ref, estado).forma
    except ent.ErrorReferencia:
        return None


def ref_cara_propia(doc, cid, ref):
    """Reusa la referencia pintada si todavía apunta a la misma cara, aunque hayan cambiado sus cotas."""
    propias = caras_propias(doc.propiedades.get(cid, {}))
    if not propias or any(r == ref for r, _ in propias):
        return ref
    estado = doc.estado_final
    cara = cara_de(estado, ref)
    if cara is not None:
        return next((r for r, _ in propias if (f := cara_de(estado, r)) is not None and f.IsSame(cara)), ref)
    return ref


def caras_propias(props):
    """[(referencia, propiedades)] de las caras con aspecto propio de un cuerpo (`props`: sus propiedades en el documento)."""
    return [(c["ref"], c) for c in props.get("caras") or [] if isinstance(c, dict) and c.get("ref") and c.get("apariencia")]


def caras_con_aspecto(doc, estado):
    """[(id de cuerpo, referencia de cara, color [r, g, b])] de las caras pintadas de los cuerpos que existen."""
    salida = []
    for cid, props in doc.propiedades.items():
        if cid == CLAVE or cid not in estado.cuerpos or not isinstance(props, dict):
            continue
        for c in props.get("caras", []):
            if isinstance(c, dict) and c.get("ref") and c.get("apariencia"):
                salida.append((cid, c["ref"], list(c["apariencia"])))
    return salida


# Colores de los componentes, suaves para que el ícono de la muestra se siga viendo; se repiten si hay más componentes.
PALETA_COMPONENTES = ((141, 196, 255), (255, 183, 120), (168, 225, 148), (214, 170, 240), (255, 165, 175), (130, 220, 215),
                      (240, 220, 120), (190, 190, 200))


def colores_componentes(doc, estado=None):
    """{id de componente: (r, g, b) 0..255}: el color sigue el orden en que se crearon y `ciclo_color` (Color del componente
    de ciclo) lo corre en la paleta."""
    estado = estado or doc.estado_final
    return {k: PALETA_COMPONENTES[(i + int(doc.propiedades.get(k, {}).get("ciclo_color", 0))) % len(PALETA_COMPONENTES)]
            for i, k in enumerate(estado.componentes)}
