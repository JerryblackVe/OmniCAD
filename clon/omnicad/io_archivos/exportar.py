# -*- coding: utf-8 -*-
"""
Exportación STL / OBJ / 3MF / PLY / glTF (GLB) / STEP / IGES / BREP e importación STEP (glTF: `gltf.py`).

Equivalencia con Fusion 360: `ExportManager.createSTLExportOptions / createOBJExportOptions /
createSTEPExportOptions` y `ImportManager.createSTEPImportOptions` (informe_analisis.md §3.5).
STL y OBJ son mallas (se teselan desde el B-rep); STEP conserva el B-rep exacto.
"""
import io
import math
import time
from functools import partial
from pathlib import Path

import numpy as np

from .. import sdk_formatos_archivo
from ..nucleo import geometria as geo
from ..nucleo import intercambio

FORMATOS = {"stl": "STL (malla)", "obj": "OBJ (malla)", "3mf": "3MF (malla para impresión 3D)", "ply": "PLY (malla)",
            "glb": "glTF binario (malla con colores: web y realidad aumentada)",
            "gltf": "glTF (JSON con la malla embebida)",
            "step": "STEP (sólido exacto)", "iges": "IGES (superficies exactas)", "brep": "BREP de OpenCascade"}

FORMATOS_MALLA = {"3mf": "3MF", "stl_binario": "STL (binario)", "stl_ascii": "STL (ASCII)", "obj": "OBJ"}
UNIDADES_MALLA = {"mm": "mm", "cm": "cm", "m": "m", "in": "pulgadas", "ft": "pies"}
ANGULO_MALLA = math.degrees(0.3)
EXTENSIONES_MALLA = ("stl", "obj", "3mf", "ply", "glb", "gltf")     # por defecto llevan solo lo visible (B-942)


class ErrorExportacion(RuntimeError):
    pass


def formatos():
    """{extensión sin punto: nombre} de Archivo › Exportar: los propios y los de los plugins."""
    return {**FORMATOS, **{e[1:]: n for e, n in sdk_formatos_archivo.etiquetas("exportar").items()}}


def lleva_solo_visibles(extension):
    """Las mallas (B-942) y los formatos de plugin llevan por defecto solo los cuerpos visibles."""
    return extension in EXTENSIONES_MALLA or f".{extension}" in sdk_formatos_archivo.etiquetas("exportar")


def _exportar_de_plugin(formato, cuerpos, ruta, propiedades, opciones=None, avisos=None):
    lista = _cuerpos(cuerpos)
    avisos = [] if avisos is None else avisos
    datos = [sdk_formatos_archivo.CuerpoExportado(nombre, color, None if _es_malla(c.forma) else c.forma,
                                                  partial(_indexados, c.forma,
                                                          con_huecos=partial(avisos.append, aviso_huecos(nombre))))
             for c, nombre, color in zip(lista, *_nombres_y_colores(lista, propiedades), strict=True)]
    try:
        sdk_formatos_archivo.escribir(formato, datos, ruta, opciones)
    except sdk_formatos_archivo.ErrorFormato as e:
        raise ErrorExportacion(str(e)) from e


def _cuerpos(cuerpos):
    lista = list(cuerpos)
    if not lista:
        raise ErrorExportacion("No hay cuerpos para exportar.")
    return lista


def _es_malla(forma):
    return hasattr(forma, "vertices") and hasattr(forma, "caras") and not callable(getattr(forma, "caras"))


def cuerpos_de_malla(cuerpos):
    """Los cuerpos de malla de la lista: los formatos B-rep (STEP, IGES, BREP) no los pueden guardar
    (`_forma_brep` los deja afuera); sirve para avisar cuáles quedaron omitidos (B-68)."""
    return [c for c in _cuerpos(cuerpos) if _es_malla(c.forma)]


# B-2411: (× desvío, × ángulo) a probar cuando la malla de un sólido no cierra. El desvío en mm nunca es más grueso
# que el pedido; el ángulo sí se abre (×2, ×4), que es lo que suele destrabar al mallador.
REINTENTOS_MALLA = ((1, 2), (1, 4), (0.5, 2), (0.25, 2), (0.7, 1))


def _indices_de_sopa(v):
    """Índices de triángulos sueltos (3 filas por triángulo), uniendo los puntos a 0,0001 mm."""
    q = np.round(np.asarray(v, float) * 1e4).astype(np.int64)
    orden = np.lexsort(q.T)
    ids = np.empty(len(q), np.int64)
    ids[orden] = np.r_[0, np.cumsum(np.any(q[orden][1:] != q[orden][:-1], axis=1))]
    return ids.reshape(-1, 3)


def _balanceada(caras, n):
    """Cada arista se recorre las mismas veces en los dos sentidos (sin contar triángulos degenerados)."""
    c = caras[(caras[:, 0] != caras[:, 1]) & (caras[:, 1] != caras[:, 2]) & (caras[:, 2] != caras[:, 0])]
    a, b = c.ravel().astype(np.int64), c[:, [1, 2, 0]].ravel().astype(np.int64)
    return bool(len(c)) and np.array_equal(np.sort(a * n + b), np.sort(b * n + a))


def _cierra(v, caras):
    """La malla no tiene bordes abiertos. `caras` None = `v` son triángulos sueltos."""
    from ..nucleo import malla
    caras = _indices_de_sopa(v) if caras is None else np.asarray(caras)
    if _balanceada(caras, len(v)):
        return True
    m = malla._soldar(malla.Malla(v, caras), 1e-4)      # dos puntos casi iguales a los lados de un redondeo
    return _balanceada(m.caras, len(m.vertices))


def estanca(forma, mallar, desvio, angulo):
    """(resultado, cerró). `mallar(forma, desvio, angulo)` devuelve (resultado, vértices, caras o None). Si la malla
    de un sólido no cierra, prueba `REINTENTOS_MALLA` sobre copias y se queda con la primera que cierra y encierra el
    volumen del sólido (1 %, o área × desvío). Si ninguna, devuelve la primera con cerró = False. No toca `forma`
    más de lo que la toca mallarla."""
    from ..nucleo import malla
    primero, v, c = mallar(forma, desvio, angulo)
    if _cierra(v, c) or not geo.es_solida(forma):       # una superficie suelta tiene bordes abiertos y está bien
        return primero, True
    volumen = geo.volumen_exacto(forma)     # `volumen` yerra más de 1 % en algunas paredes de spline
    for kd, ka in REINTENTOS_MALLA:
        try:
            otro, v, c = mallar(geo.copia_sin_malla(forma), desvio * kd, angulo * ka)
        except Exception:  # noqa: BLE001 — un reintento que falla no puede romper lo que antes exportaba
            continue
        if _cierra(v, c):
            m = malla.Malla(v, _indices_de_sopa(v) if c is None else c)
            if abs(m.volumen() - volumen) <= max(0.01 * volumen, m.area() * desvio * kd):
                return otro, True
    return primero, False


def aviso_huecos(nombre):
    return f"La pieza “{nombre}” quedó con huecos en la malla"


def _indexados(forma, deflexion, con_huecos=None):
    """(vértices, índices) de un cuerpo B-rep (teselado) o de malla (tal cual). `con_huecos()`: se llama si el
    cuerpo es un sólido y ninguna malla cerró."""
    if _es_malla(forma):
        return np.asarray(forma.vertices, float), np.asarray(forma.caras, int)

    def mallar(f, d, a):
        v, i = geo.triangulos_indexados(f, d, a)
        return (v, i), v, i

    res, cerro = estanca(forma, mallar, deflexion, 0.3)
    if not cerro and con_huecos:
        con_huecos()
    from ..nucleo import malla
    limpia = malla.sanear_exportada(malla.Malla(*res))
    return limpia.vertices, limpia.caras


def _unir_mallas(mallas):
    from ..nucleo.malla import Malla
    vs, cs, gs, base = [], [], [], 0
    for k, m in enumerate(mallas):
        vs.append(m.vertices)
        cs.append(m.caras + base)
        gs.append(np.full(len(m.caras), k))
        base += len(m.vertices)
    if not base:
        raise ErrorExportacion("La malla quedó vacía.")
    return Malla(np.concatenate(vs), np.concatenate(cs), np.concatenate(gs))


def _nombres_y_colores(cuerpos, propiedades):
    """(nombres visibles, colores r, g, b 0..1 como en el visor) de los cuerpos (B-939)."""
    from ..nucleo.render_cpu import color_y_acabado
    from .gltf import _props
    props = [_props(c, propiedades) for c in cuerpos]
    return ([str(p.get("nombre") or getattr(c, "nombre", "") or getattr(c, "id", "Cuerpo")) for c, p in zip(cuerpos, props, strict=True)],
            [color_y_acabado(c, p)[0] for c, p in zip(cuerpos, props, strict=True)])


def _mallas_por_cuerpo(cuerpos, deflexion, propiedades=None, avisos=None):
    """(cuerpos, mallas) de los cuerpos que tienen triángulos."""
    from ..nucleo.malla import Malla
    con, mallas, huecos = [], [], []
    for c in _cuerpos(cuerpos):
        v, i = _indexados(c.forma, deflexion, partial(huecos.append, c))
        if len(i):
            con.append(c)
            mallas.append(Malla(v, i))
    if not mallas:
        raise ErrorExportacion("La malla quedó vacía.")
    _avisar_huecos(huecos, propiedades, avisos)
    return con, mallas


def _avisar_huecos(huecos, propiedades, avisos):
    if huecos and avisos is not None:
        avisos.extend(map(aviso_huecos, _nombres_y_colores(huecos, propiedades)[0]))


def exportar_stl(cuerpos, ruta, deflexion=0.02, binario=True, propiedades=None, avisos=None):
    """STL de todos los cuerpos, con sus nombres (`malla.escribir_stl`). deflexion = desvío máximo de la malla
    respecto del sólido (mm). `avisos`: lista donde se anota cada sólido cuya malla quedó con huecos."""
    from ..nucleo import malla
    con, mallas = _mallas_por_cuerpo(cuerpos, deflexion, propiedades, avisos)
    return malla.escribir_stl(mallas, ruta, binario=binario, nombres=_nombres_y_colores(con, propiedades)[0])


def exportar_obj(cuerpos, ruta, deflexion=0.02, propiedades=None, avisos=None):
    """OBJ con un objeto por cuerpo, con su nombre y su color (`.mtl` al lado)."""
    from ..nucleo import malla
    con, mallas = _mallas_por_cuerpo(cuerpos, deflexion, propiedades, avisos)
    nombres, colores = _nombres_y_colores(con, propiedades)
    return malla.escribir_obj(mallas, ruta, nombres=nombres, colores=colores)


def archivos_de_malla(destino):
    """Archivos que se escriben al guardar en `destino`: un OBJ lleva además su `.mtl`."""
    destino = Path(destino)
    return [destino, destino.with_suffix(".mtl")] if destino.suffix.lower() == ".obj" else [destino]


def _forma_brep(cuerpos):
    formas = [c.forma for c in _cuerpos(cuerpos) if not _es_malla(c.forma)]
    if not formas:
        raise ErrorExportacion("Los cuerpos de malla no se pueden guardar en un formato B-rep: convertilos antes.")
    return formas[0] if len(formas) == 1 else geo.compuesto(formas)


def exportar_step(cuerpos, ruta, componentes=None):
    """STEP. Con `componentes` (los del documento, `{id: {"nombre", "padre"}}`, vacío si no tiene) lleva el árbol y el
    nombre de cada cuerpo (ASM-22, como Fusion); sin él, un compuesto plano."""
    if componentes is None:
        return intercambio.escribir_step(_forma_brep(cuerpos), ruta)
    lista = [c for c in _cuerpos(cuerpos) if not _es_malla(c.forma)]
    if not lista:
        raise ErrorExportacion("Los cuerpos de malla no se pueden guardar en un formato B-rep: convertilos antes.")
    intercambio.escribir_step_estructura(
        [(getattr(c, "nombre", ""), c.forma, getattr(c, "componente", "")) for c in lista], componentes, ruta)


def exportar_iges(cuerpos, ruta):
    if not intercambio.escribir_iges(_forma_brep(cuerpos), ruta):
        raise ErrorExportacion(f"No se pudo escribir el IGES: {ruta}")


def exportar_brep(cuerpos, ruta):
    if not intercambio.escribir_brep_exportacion(_forma_brep(cuerpos), ruta):
        raise ErrorExportacion(f"No se pudo escribir el BREP: {ruta}")


def preparar_mallas(cuerpos, *, refinamiento="personalizado", desviacion=0.02, angulo=ANGULO_MALLA,
                    longitud_maxima=0.0, relacion_aspecto=0.0, huecos=None):
    """Mallas por cuerpo para Guardar como malla y su recuento; nunca modifica la geometría del documento.
    `huecos`: lista donde se anotan los cuerpos sólidos cuya malla no se pudo cerrar."""
    from ..nucleo import malla
    if refinamiento not in ("bajo", "medio", "alto", "personalizado"):
        raise ErrorExportacion(f"Refinamiento desconocido: {refinamiento}")
    opciones = {"refinamiento": refinamiento, "longitud_maxima": longitud_maxima,
                "relacion_aspecto": relacion_aspecto}
    if refinamiento == "personalizado":
        opciones.update(desviacion=desviacion, angulo=angulo)
    else:
        opciones.update(longitud_maxima=0.0, relacion_aspecto=0.0)
    resultado = []
    for c in _cuerpos(cuerpos):
        if _es_malla(c.forma):
            m = malla.refinar_triangulos(c.forma, longitud_maxima=opciones["longitud_maxima"],
                                         relacion_aspecto=opciones["relacion_aspecto"])
        else:
            m, cerro = _desde_brep_estanca(c.forma, opciones)
            m = malla.sanear_exportada(m)
            if not cerro and huecos is not None:
                huecos.append(c)
        if not len(m.caras):
            raise ErrorExportacion("La malla quedó vacía.")
        resultado.append(m)
    return resultado


def _desde_brep_estanca(forma, opciones):
    """`malla.desde_brep` con las mismas opciones; si la de un sólido no cierra, ver `estanca`."""
    from ..nucleo import malla
    pedida = malla.desde_brep(forma, **opciones)
    if _cierra(pedida.vertices, pedida.caras):
        return pedida, True
    caja = geo.caja_envolvente(forma)
    frac, angulo = malla._REFINAMIENTO.get(opciones["refinamiento"], malla._REFINAMIENTO["medio"])
    desvio, angulo = opciones.get("desviacion"), opciones.get("angulo") or angulo      # como `desde_brep`
    if desvio is None:
        desvio = frac * float(np.linalg.norm(np.subtract(caja[1], caja[0])))

    def mallar(f, d, a):
        m = pedida if f is forma else malla.desde_brep(f, **{**opciones, "refinamiento": "personalizado",
                                                             "desviacion": d, "angulo": a})
        return m, m.vertices, m.caras

    return estanca(forma, mallar, float(desvio), float(angulo))


def rutas_malla(cuerpos, ruta, *, formato=None, estructura="un_archivo"):
    """Destinos de Guardar como malla, con nombres seguros y únicos aun con cuerpos homónimos."""
    lista, ruta = _cuerpos(cuerpos), Path(ruta)
    formato = formato or {"stl": "stl_binario"}.get(ruta.suffix[1:].lower(), ruta.suffix[1:].lower())
    if formato not in (*FORMATOS_MALLA, "ply"):
        raise ErrorExportacion(f"Formato no soportado: {formato}")
    extension = ".stl" if formato.startswith("stl_") else f".{formato}"
    if ruta.suffix.lower() != extension:
        raise ErrorExportacion(f"El formato {formato} necesita la extensión {extension}.")
    if estructura == "un_archivo":
        return [ruta]
    if estructura != "uno_por_cuerpo":
        raise ErrorExportacion(f"Estructura desconocida: {estructura}")
    return [ruta.with_name(f"{ruta.stem}_{i}_{''.join(ch if ch.isalnum() else '_' for ch in c.nombre)[:80]}{extension}")
            for i, c in enumerate(lista, 1)]


TOPE_MINIATURA_S = 3.0            # pasado este tiempo, el 3MF sale sin miniatura
TOPE_MINIATURA_TRIANGULOS = 1_500_000     # ~3,5 s solo en dibujar: ni se intenta


def _miniatura_3mf(mallas, colores, limite, lado=256):
    """PNG de las piezas vistas en isométrica, con fondo transparente, o None si tarda demasiado o falla: la
    miniatura nunca frena ni rompe la exportación."""
    try:
        if time.monotonic() >= limite or sum(len(m.caras) for m in mallas) > TOPE_MINIATURA_TRIANGULOS:
            return None
        from PIL import Image

        from ..api.herramientas_inspeccion import _camara, _esquinas
        from ..nucleo import render_cpu as rc
        objetos, cajas = [], []
        for m, color in zip(mallas, colores or [None] * len(mallas), strict=True):
            tris = m.vertices[m.caras]
            if not len(tris):
                continue
            n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])   # planas: las suaves rayan los cilindros
            n = np.repeat(n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None], 3, axis=0)
            objetos.append({"v": tris.reshape(-1, 3), "n": n, "color": color or rc.ACERO, "acabado": {"metalico": 0.0, "rugosidad": 0.7}})   # mate: se lee
            cajas.append((tris.min((0, 1)), tris.max((0, 1))))
        if not objetos:
            return None
        escena = rc.escena_normalizada({"sombras": False, "oclusion": False, "reflejos": False, "suelo": False,
                                        "exposicion": -1.2})
        cam, _ = _camara((1.0, -1.0, 1.0), _esquinas(cajas), 1.0, rc.focal_a_fov(escena["focal"]))
        rgba = rc.renderizar(objetos, cam, escena, lado, lado, 2, fondo_transparente=True, mosaico=256,
                             progreso=lambda _f: time.monotonic() < limite)
        buf = io.BytesIO()
        Image.fromarray(rgba).save(buf, "PNG")
        return buf.getvalue()
    except Exception:   # RenderCancelado, MemoryError o lo que sea: se exporta igual
        return None


def exportar_malla(cuerpos, ruta, deflexion=0.02, *, formato=None, unidades="mm", estructura="un_archivo",
                   refinamiento="personalizado", desviacion=None, angulo=ANGULO_MALLA,
                   longitud_maxima=0.0, relacion_aspecto=0.0, sobrescribir=True, propiedades=None, avisos=None):
    """Guardar como malla: 3MF, STL binario/ASCII u OBJ; conserva PLY para los llamadores anteriores.
    Devuelve los triángulos escritos; unidades mm/cm/m/in/ft. 0 desactiva arista/aspecto.
    Por defecto conserva 0,02 mm, 0,3 radianes y un archivo; 3MF y OBJ llevan un objeto por cuerpo con su nombre y
    color (`propiedades`: las del documento); STL ASCII, un `solid` con nombre por cuerpo."""
    from ..nucleo import malla
    lista = _cuerpos(cuerpos)
    rutas = rutas_malla(lista, ruta, formato=formato, estructura=estructura)
    if unidades not in UNIDADES_MALLA:
        raise ErrorExportacion(f"Unidad desconocida: {unidades}")
    for destino in [a for r in rutas for a in archivos_de_malla(r)]:
        if destino.is_dir():
            raise ErrorExportacion(f"El destino es una carpeta: {destino}")
        if destino.exists() and not sobrescribir:
            raise FileExistsError(f"Ya existe el archivo: {destino}")
    huecos = []
    mallas = preparar_mallas(lista, refinamiento=refinamiento,
                            desviacion=deflexion if desviacion is None else desviacion, angulo=angulo,
                            longitud_maxima=longitud_maxima, relacion_aspecto=relacion_aspecto, huecos=huecos)
    _avisar_huecos(huecos, propiedades, avisos)
    datos = list(zip(mallas, *_nombres_y_colores(lista, propiedades), strict=True))
    lotes = [[d] for d in datos] if estructura == "uno_por_cuerpo" else [datos]
    limite = time.monotonic() + TOPE_MINIATURA_S       # uno solo para todos los archivos de esta exportación
    for destino, lote in zip(rutas, lotes, strict=True):
        partes, nombres, colores = (list(x) for x in zip(*lote, strict=True))
        opciones = {"unidades": UNIDADES_MALLA[unidades]}
        extension = destino.suffix.lower()
        if extension == ".3mf":
            malla.escribir_3mf(partes, destino, nombres=nombres, colores=colores,
                               miniatura_png=_miniatura_3mf(partes, colores, limite), **opciones)
        elif extension == ".obj":
            malla.escribir_obj(partes, destino, nombres=nombres, colores=colores, **opciones)
        elif extension == ".stl":
            malla.escribir_stl(partes, destino, nombres=nombres, binario=formato != "stl_ascii", **opciones)
        else:
            malla.escribir(_unir_mallas(partes), destino, **opciones)
    return sum(len(m.caras) for m in mallas)


# Utilidades de impresión que Fusion también detecta: nombre → rutas relativas (con comodines) bajo las carpetas de programas.
UTILIDADES_IMPRESION = {
    "OrcaSlicer": ("OrcaSlicer/orca-slicer.exe",),
    "PrusaSlicer": ("Prusa3D/PrusaSlicer*/prusa-slicer.exe",),
    "Bambu Studio": ("Bambu Studio/bambu-studio.exe",),
    "UltiMaker Cura": ("UltiMaker Cura*/UltiMaker-Cura.exe", "Ultimaker Cura*/Cura.exe"),
    "Creality Print": ("Creality Print*/CrealityPrint.exe",),
}


def utilidades_impresion():
    """Utilidades de impresión instaladas: {nombre: Path del ejecutable} (Windows; en otros sistemas, por PATH)."""
    import os
    import shutil
    carpetas = [Path(p) for v in ("ProgramFiles", "ProgramFiles(x86)") if (p := os.environ.get(v))]
    if local := os.environ.get("LOCALAPPDATA"):
        carpetas.append(Path(local) / "Programs")
    encontradas = {}
    for nombre, patrones in UTILIDADES_IMPRESION.items():
        for patron in patrones:
            exe = next((e for c in carpetas for e in sorted(c.glob(patron))), None) \
                or ((w := shutil.which(Path(patron).stem.lower())) and Path(w))
            if exe:
                encontradas[nombre] = exe
                break
    return encontradas


def resolver_utilidad(aplicacion):
    """Ejecutable de la utilidad de impresión: '' = la primera instalada (o None si no hay), un nombre de
    `utilidades_impresion()` o la ruta de un archivo existente (Personalizada)."""
    instaladas = utilidades_impresion()
    if not aplicacion:
        return next(iter(instaladas.values()), None)
    if aplicacion in instaladas:
        return instaladas[aplicacion]
    if Path(aplicacion).is_file():
        return Path(aplicacion)
    raise ErrorExportacion(f"No se encontró la utilidad de impresión: {aplicacion}")


def abrir_en_utilidad(ejecutable, rutas):
    """Abre los archivos exportados en la utilidad de impresión (proceso aparte, sin shell)."""
    import subprocess
    try:
        subprocess.Popen([str(ejecutable), *map(str, rutas)])
    except OSError as e:
        raise ErrorExportacion(f"No se pudo abrir {Path(ejecutable).name}: {e}") from e


def exportar_gltf(cuerpos, ruta, propiedades=None, avisos=None):
    """glTF 2.0 (.glb binario o .gltf con el búfer embebido), con el color y el acabado de cada cuerpo."""
    from .gltf import escribir_gltf
    return escribir_gltf(_cuerpos(cuerpos), ruta, propiedades=propiedades, avisos=avisos)


from ..registro_uso.ganchos import archivo as _registrar_archivo


@_registrar_archivo("exportar")
def exportar(cuerpos, ruta, propiedades=None, componentes=None, opciones=None, avisos=None):
    """Elige el formato por la extensión del archivo. `propiedades` (las del documento: aspecto, acabado, opacidad y
    nombre de cada cuerpo) las usan las mallas: glTF (materiales), 3MF y OBJ (nombre y color) y STL (nombre).
    `componentes` (los del documento) los usa STEP: el árbol de componentes y los nombres de los cuerpos.
    `opciones` (P-511): las que declara un formato de plugin (`opciones_exportar`); los demás formatos no tienen.
    `avisos`: lista donde las mallas anotan cada sólido que quedó con huecos (B-2411)."""
    if formato := sdk_formatos_archivo.de(ruta, "exportar"):
        return _exportar_de_plugin(formato, cuerpos, ruta, propiedades, opciones, avisos)
    if opciones:
        raise ErrorExportacion("Formato no soportado con opciones: solo los formatos de plugin que las declaran las tienen.")
    ext = Path(ruta).suffix.lower().lstrip(".")
    ext = {"stp": "step", "igs": "iges", "brp": "brep"}.get(ext, ext)
    funciones = {"stl": exportar_stl, "obj": exportar_obj, "step": exportar_step, "3mf": exportar_malla,
                 "ply": exportar_malla, "iges": exportar_iges, "brep": exportar_brep}
    if ext in ("glb", "gltf"):
        return exportar_gltf(cuerpos, ruta, propiedades, avisos)
    if ext not in funciones:
        raise ErrorExportacion(f"Formato no soportado: .{ext} (usá {', '.join('.' + f for f in formatos())})")
    if ext in ("stl", "obj", "3mf", "ply"):
        return funciones[ext](cuerpos, ruta, propiedades=propiedades, avisos=avisos)
    if ext == "step" and componentes is not None:
        return exportar_step(cuerpos, ruta, componentes)
    return funciones[ext](cuerpos, ruta)


def leer_texto_step(ruta, validar=True):
    """Contenido de un STEP para embeberlo en la operación de importación (valida que se pueda leer). `validar=False`:
    solo la cabecera; la lectura completa (que no suelta el GIL) la hace después el proceso aparte (B-337)."""
    texto = Path(ruta).read_text(encoding="utf-8", errors="replace")
    if "ISO-10303-21" not in texto[:200]:
        raise ErrorExportacion("El archivo no parece un STEP (falta la cabecera ISO-10303-21).")
    if validar:
        intercambio.leer_step_texto(texto)
    return texto
