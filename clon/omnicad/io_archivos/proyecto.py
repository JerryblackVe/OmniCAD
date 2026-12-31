# -*- coding: utf-8 -*-
"""
Formato de proyecto propio `.omnicad` + autoguardado.

Inspiración (informe_analisis.md §4): el `.f3d` de Fusion es un ZIP que guarda por separado
la receta/historial (segmentos de diseño), la geometría cacheada (B-rep `.smb`) y una miniatura.
`.omnicad` sigue la MISMA idea con contenido propio y abierto (no copia el formato de Autodesk):

    proyecto.omnicad (ZIP, deflate)
    ├── manifiesto.json      formato, versión, app, fechas y los avisos de referencia dudosa de cada paso
    ├── receta.json          parámetros + timeline (la fuente de verdad)
    ├── cache/cuerpos.brep   compuesto B-rep (opcional): primero los sólidos y superficies al final del timeline
    │                        (sin las mallas; sirve a otras herramientas), después las formas de los pasos lentos
    ├── cache/pasos.json     resultado de los pasos lentos (opcional): huella de la receta, cuántas formas del
    │                        BREP son las finales y, por paso, qué cuerpos dejó y en qué forma del BREP están
    └── miniatura.png        captura del visor (opcional)

Al abrir, los pasos lentos se toman de la caché en vez de recalcularlos (un agujero roscado modelado tarda
segundos); el resto se calcula desde `receta.json`. La caché vale solo si la huella dice que es de la misma receta,
byte a byte: si no, o si está dañada, se recalcula todo. B-2470: si la calculó otra versión u otro código también se
usa (como Fusion, se muestra lo guardado), el documento lo sabe (`Documento.calculado_con`) y el primer cambio que
recalcule algo rehace TODO. B-914: tras recalcular al abrir, se guarda la caché en el perfil local sin cambiar el proyecto.
La escritura es atómica (archivo temporal + reemplazo).
"""
import datetime
import functools
import hashlib
import json
import logging
import os
import re
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

from .. import NOMBRE_APP, VERSION, carpeta_datos, sdk
from ..nucleo import geometria as geo
from ..nucleo import intercambio
from ..nucleo import referencias as refs
from ..reintentos import reintentar
from ..timeline.documento import Documento, ErrorDocumento
from ..timeline.operaciones import ErrorOperacion
from ..timeline.parametros import ErrorExpresion

EXTENSION = ".omnicad"
FORMATO = "OmniCAD-proyecto"
# Proyectos guardados cuando el programa se llamaba FusionClone (antes del 2026-10-09): se abren y se guardan igual.
EXTENSIONES = (EXTENSION, ".fclone")
FORMATOS_LEGIBLES = (FORMATO, "FusionClone-proyecto")
VERSION_FORMATO = 2
VERSION_CACHE = 1
# Tope de cada miembro del ZIP al abrir un proyecto (512 MB): un .omnicad es un archivo de OTRO (o
# directamente hostil) y un miembro declarado gigante no puede quedarse con toda la memoria (zip bomb).
TOPE_MIEMBRO_ZIP = 512 * 1024 * 1024
TOPE_TOTAL_ZIP = 1024 * 1024 * 1024   # entre todos los miembros leídos de una misma apertura
# Tope de la miniatura (16 MB): una captura PNG del visor pesa mucho menos que eso, así que un proyecto
# hostil no necesita el tope general para fallar. `leer_miniatura` la lee sin abrir el proyecto (panel de
# datos recientes), y sin tope llenaría la memoria igual que cualquier otro miembro.
TOPE_MINIATURA = 16 * 1024 * 1024
TOPE_CACHE_LOCAL = 64 * 1024 * 1024  # por entrada, tanto en disco como descomprimida
TOPE_TOTAL_CACHE_LOCAL = 256 * 1024 * 1024
TOPE_MALLAS_LOCAL = 128 * 1024 * 1024  # B-914: las mallas del visor del Brazo (734 mil triángulos) pesan ~60 MB
VIDA_CACHE_LOCAL = 30 * 24 * 60 * 60

log = logging.getLogger(__name__)


class ErrorProyecto(RuntimeError):
    pass


def _leer_miembro(z, nombre, tope=None):
    """Lee un miembro del ZIP con tope de tamaño (`TOPE_MIEMBRO_ZIP`, u otro más chico pasado por `tope`):
    un proyecto hostil (zip bomb) falla con un error claro en vez de quedarse con la memoria."""
    if tope is None:
        tope = TOPE_MIEMBRO_ZIP
    if z.getinfo(nombre).file_size > tope:
        raise ErrorProyecto(f"El miembro «{nombre}» del proyecto pesa {z.getinfo(nombre).file_size} bytes "
                            f"descomprimidos, más que el tope de {tope}: parece dañado o hostil.")
    datos = z.read(nombre)
    total = len(datos) + getattr(z, "_total_miembros", 0)
    if total > TOPE_TOTAL_ZIP:
        raise ErrorProyecto(f"El proyecto suma más de {TOPE_TOTAL_ZIP} bytes descomprimidos entre sus "
                            "miembros: parece dañado o hostil.")
    z._total_miembros = total
    return datos


def _ahora():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _huella(receta, version=None):
    """Huella de la caché: la receta tal cual está en el ZIP (bytes) y la versión de la app que la calculó."""
    return hashlib.sha256(receta + (version or VERSION).encode("utf-8")).hexdigest()


@functools.cache
def _huella_codigo():
    """B-909: huella del código que calcula la geometría (nucleo, timeline, restricciones, io_archivos): corriendo desde
    el código, un arreglo del núcleo sin cambio de VERSION no invalidaba la caché y el proyecto abría con la geometría
    vieja. None si no hay .py que leer (app empaquetada) o falla la lectura: la caché vale como antes, solo por VERSION."""
    raiz = Path(__file__).resolve().parent.parent
    h = hashlib.sha256()
    try:
        archivos = sorted(p for d in ("nucleo", "timeline", "restricciones", "io_archivos") for p in (raiz / d).rglob("*.py"))
        for ruta in archivos:
            h.update(ruta.relative_to(raiz).as_posix().encode("utf-8"))
            h.update(ruta.read_bytes().replace(b"\r\n", b"\n"))      # el mismo código en Windows y Linux da la misma huella
    except OSError:
        return None
    return h.hexdigest() if archivos else None


def _calculo_de(z, receta, meta):
    """(versión, huella del código) con que se calculó la caché `meta`, si es de esta misma receta; si no, None. Las
    cachés de antes de B-2470 no dicen la versión: es la del manifiesto."""
    version = meta.get("calculado_con")
    if version is None:
        version = json.loads(_leer_miembro(z, "manifiesto.json")).get("version_aplicacion")
    # la versión es texto de un archivo ajeno que se muestra en el aviso: solo con forma de versión
    if (isinstance(version, str) and re.fullmatch(r"[\w.+-]{1,40}", version)
            and meta.get("huella") == _huella(receta, version)):
        codigo = meta.get("codigo")
        return version, codigo if isinstance(codigo, str) else None
    return None


def _sello_cache(doc, receta):
    """Lo que dice de dónde salió la caché que se guarda: de esta versión, o de la que calculó lo que se está viendo
    (B-2470: guardar sin recalcular no puede hacer pasar geometría vieja por actual)."""
    version, codigo = doc.calculado_con or (VERSION, _huella_codigo())
    return {"huella": _huella(receta, version), "codigo": codigo, "calculado_con": version}


def _indexar_pasos(doc, formas, minimo=None):
    """Los pasos lentos de `doc` (`minimo`: el de `pasos_para_cache`) con sus formas indexadas en `formas` (que ya trae las
    finales, y crece con las propias de cada paso, sin repetir las que comparten): [{datos del paso, "formas": [posiciones
    en `formas`]}]."""
    indice = {id(f): k for k, f in enumerate(formas)}
    pasos = []
    for datos, propias in doc.pasos_para_cache(minimo):
        for f in propias:
            if id(f) not in indice:
                indice[id(f)] = len(formas)
                formas.append(f)
        pasos.append(dict(datos, formas=[indice[id(f)] for f in propias]))
    return pasos


def cache_a_carpeta(doc, carpeta):
    """La caché de pasos lentos de `doc` en `carpeta/cuerpos.brep`, para que otro proceso (el trabajador de previas) arme
    la misma receta sin recalcularlos (`cache_de_carpeta`). Devuelve los pasos (JSON) o [] si no hay ninguno que valga."""
    formas = []
    pasos = _indexar_pasos(doc, formas)
    if pasos:
        intercambio.escribir_brep_binario(geo.compuesto(formas), Path(carpeta) / "cuerpos.brep")
    return pasos


def _cache_de_partes(pasos, partes):
    """{índice de paso: (datos, formas)} desde los pasos de `_indexar_pasos` y las formas ya leídas."""
    cache = {}
    for datos in pasos:
        ks = datos["formas"]
        if not all(isinstance(k, int) and 0 <= k < len(partes) for k in ks):
            raise ValueError(f"forma fuera del BREP en el paso {datos.get('op')}")
        cache[int(datos["indice"])] = (datos, [partes[k] for k in ks])
    return cache


def cache_de_carpeta(carpeta, pasos):
    """Lo inverso de `cache_a_carpeta`, para `Documento.desde_dict`. None si algo no cuadra: se recalcula todo."""
    try:
        return _cache_de_partes(pasos, intercambio.partes_de_brep(Path(carpeta) / "cuerpos.brep")) if pasos else None
    except (KeyError, IndexError, TypeError, ValueError, OSError, geo.ErrorGeometria):
        return None


def _escribir_cache_teselados(z, doc, receta):
    pasos = [dict(datos, mallas=[m.a_dict() for m in formas])
             for datos, formas in doc.pasos_para_cache(solo_teselados=True)]
    if pasos:
        z.writestr("cache/teselados.json", _json_bytes(_sello_cache(doc, receta) | {"pasos": pasos}))


def _leer_cache_teselados(z, receta):
    """({índice: (datos, mallas)}, (versión, código) si no son los de ahora)."""
    from ..nucleo.malla import Malla
    if "cache/teselados.json" not in z.namelist():
        return {}, None
    try:
        meta = json.loads(_leer_miembro(z, "cache/teselados.json"))
        de = _calculo_de(z, receta, meta)
        if de is None:
            return {}, None
        pasos = {int(p["indice"]): (p, [Malla.desde_dict(m) for m in p["mallas"]]) for p in meta["pasos"]}
        return pasos, None if de == (VERSION, _huella_codigo()) else de
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, OSError, zlib.error,
            zipfile.BadZipFile, ErrorProyecto, geo.ErrorGeometria, RecursionError):
        return {}, None


def _escribir_cache(z, doc, receta, *, solo_pasos=False):
    """cache/cuerpos.brep (cuerpos finales + formas de los pasos lentos, en un solo compuesto: comparten caras y
    no ocupan dos veces) y cache/pasos.json. Los teselados se conservan aparte en precisión completa. `solo_pasos` (la
    caché local de apertura): sin los finales, con TODOS los pasos y en cache/cuerpos.bin (B-914: el Brazo rehacía 327
    pasos rápidos al reabrir, 0,45 s, y el BREP de texto se lee en el doble de tiempo)."""
    _escribir_cache_teselados(z, doc, receta)
    formas = [] if solo_pasos else [
        c.forma for c in doc.estado_final.cuerpos.values() if getattr(c, "tipo", "solido") != "malla"]
    finales = len(formas)
    pasos = _indexar_pasos(doc, formas, 0 if solo_pasos else None)
    if not formas:
        return
    if solo_pasos:
        z.writestr("cache/cuerpos.bin", intercambio.brep_binario(geo.compuesto(formas)))
    else:
        fd, brep = tempfile.mkstemp(suffix=".brep")
        os.close(fd)
        try:
            intercambio.escribir_brep_binario(geo.compuesto(formas), brep)
            z.write(brep, "cache/cuerpos.brep")
        finally:
            os.remove(brep)
    if pasos or finales:      # B-2470: sin pasos lentos también: los finales sirven para saber si algo cambió al abrir
        z.writestr("cache/pasos.json", json.dumps({"version": VERSION_CACHE} | _sello_cache(doc, receta)
                                                  | {"finales": finales, "pasos": pasos}, ensure_ascii=False))


def _partes_cache(z, local=False):
    """Las formas de cache/cuerpos.brep, en el orden en que se guardaron (las `finales` primero). `local`: la caché local
    de apertura, que las trae en cache/cuerpos.bin (el binario solo se lee de lo que escribió esta OmniCAD)."""
    if local and "cache/cuerpos.bin" in z.namelist():
        return intercambio.partes_de_brep(None, _leer_miembro(z, "cache/cuerpos.bin"))
    fd, brep = tempfile.mkstemp(suffix=".brep")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(_leer_miembro(z, "cache/cuerpos.brep"))
        return intercambio.partes_de_brep(brep)
    finally:
        os.remove(brep)


def _leer_cache(z, receta, local=False):
    """(caché, otra, finales). Caché: {índice de paso: (datos, formas)} para `Documento.desde_dict`, o None si no hay, es
    de otra receta o formato o está dañada: entonces se recalcula todo, como en los proyectos viejos. B-2470: `otra` es
    (versión, código) si la calculó otra versión u otro código (vale igual, el documento queda marcado) y `finales`, en
    ese caso, los cuerpos que se guardaron, para avisar si lo que se ve no es eso."""
    teselados, otra = _leer_cache_teselados(z, receta)
    solo_teselados = teselados or None, otra, ()
    if "cache/pasos.json" not in z.namelist():
        return solo_teselados
    try:
        meta = json.loads(_leer_miembro(z, "cache/pasos.json"))
        de = _calculo_de(z, receta, meta) if meta.get("version") == VERSION_CACHE else None
        if de is None:
            log.info("La caché del proyecto no es de esta receta o formato: se recalcula todo.")
            return solo_teselados
        partes = _partes_cache(z, local)
        cache = _cache_de_partes(meta["pasos"], partes) | teselados
        if de != (VERSION, _huella_codigo()):
            return cache or None, de, partes[:max(0, int(meta.get("finales", 0)))]
        return cache or None, otra, ()
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, OSError, zipfile.BadZipFile, zlib.error,
            NotImplementedError, geo.ErrorGeometria, RecursionError) as e:
        log.warning("La caché del proyecto está dañada (%s): se recalcula todo.", e)
        return solo_teselados


def _piezas_distintas(doc, finales):
    """B-2470: cuántos cuerpos de `doc` no son los que se guardaron (`finales`): un paso rápido no va en la caché, se
    calcula con el código de ahora y puede dar otra cosa; se avisa en vez de cambiar callado."""
    formas = [c.forma for c in doc.estado_final.cuerpos.values() if getattr(c, "tipo", "solido") != "malla"]
    distintas = abs(len(formas) - len(finales))
    for a, b in zip(formas, finales, strict=False):
        if a.IsSame(b):       # salió de la caché: es la misma
            continue
        try:
            igual = geo.misma_pieza(a, b)
        except Exception:  # noqa: BLE001 — comparar es un aviso de más: nunca impide abrir
            igual = False
        distintas += not igual
    return distintas


def _ruta_cache_local(archivo):
    """Identifica exactamente el ZIP abierto y el código que lo calcula (VERSION si no hay fuentes)."""
    try:
        archivo.seek(0)
        huella = hashlib.file_digest(archivo, "sha256")
        huella.update(VERSION.encode("utf-8"))
        huella.update((_huella_codigo() or "").encode("utf-8"))
        return carpeta_datos() / "cache" / "apertura" / (huella.hexdigest() + ".zip")
    except OSError:
        return None


def _cache_local_cabe(z):
    return sum(m.file_size for m in z.infolist()) <= TOPE_CACHE_LOCAL


def _leer_cache_local(ruta, receta):
    try:
        with ruta.open("rb") as archivo:
            if os.fstat(archivo.fileno()).st_size <= TOPE_CACHE_LOCAL:
                with zipfile.ZipFile(archivo) as z:
                    if _cache_local_cabe(z):
                        cache, otra, _ = _leer_cache(z, receta, local=True)
                        return None if otra else cache
    except FileNotFoundError:
        pass
    except Exception:  # noqa: BLE001 — la caché local nunca debe impedir abrir el proyecto
        log.debug("No se pudo leer la caché local de apertura.", exc_info=True)
    return None


def _limpiar_cache_local(carpeta, conservar=None):
    vencimiento = time.time() - VIDA_CACHE_LOCAL
    entradas = []
    for ruta in carpeta.glob("*"):
        if re.fullmatch(r"[0-9a-f]{64}(?:\.zip|-m[0-9a-f]{8}\.npz)", ruta.name):
            try:
                datos = ruta.stat()
                entradas.append((datos.st_mtime, datos.st_size, ruta))
            except OSError:
                continue
    total = sum(tamano for _, tamano, _ in entradas)
    for fecha, tamano, ruta in sorted(entradas):
        if fecha >= vencimiento and total <= TOPE_TOTAL_CACHE_LOCAL:
            break
        if ruta == conservar:      # B-1070: la recién guardada nunca se borra (con fecha igual o futura otra iba detrás)
            continue
        try:
            ruta.unlink(missing_ok=True)
            total -= tamano
        except OSError:
            pass  # otra apertura o el antivirus pueden tener la entrada en uso


def _guardar_cache_local(ruta, doc, receta):
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ruta.parent) as carpeta:
            temporal = Path(carpeta) / "cache.zip"
            with zipfile.ZipFile(temporal, "w", zipfile.ZIP_DEFLATED) as z:
                _escribir_cache(z, doc, receta, solo_pasos=True)
                if not z.namelist() or not _cache_local_cabe(z):
                    return
            if temporal.stat().st_size <= TOPE_CACHE_LOCAL:
                os.replace(temporal, ruta)
                _limpiar_cache_local(ruta.parent, ruta)
    except Exception:  # noqa: BLE001 — abrir es válido aunque no se pueda guardar la caché
        log.debug("No se pudo guardar la caché local de apertura.", exc_info=True)


def ruta_mallas_local(ruta, mallar):
    """B-914: la caché local de las mallas del visor de este archivo, al lado de la de pasos (mismo hash del archivo y del
    código), con el detalle `mallar` ((deflexión, angular) de `aislado.MALLAR`) en el nombre. None si no se puede."""
    try:
        with Path(ruta).open("rb") as archivo:
            base = _ruta_cache_local(archivo)
    except OSError:
        return None
    if base is None:
        return None
    detalle = hashlib.sha256(json.dumps(list(mallar)).encode("ascii")).hexdigest()[:8]
    return base.with_name(f"{base.stem}-m{detalle}.npz")


def leer_mallas_local(ruta, formas):
    """{id de cuerpo: (vértices, normales, aristas)} de `guardar_mallas_local`, solo los de `formas` ({id: forma})
    con la misma cantidad de caras. {} si no hay o no se puede leer: se malla."""
    import numpy as np
    try:
        if ruta is None or ruta.stat().st_size > TOPE_MALLAS_LOCAL:
            return {}
        with np.load(ruta, allow_pickle=False) as z:
            cuerpos, cortes = json.loads(z["cuerpos"].tobytes()), z["cortes"]
            v, n, a = z["v"], z["n"], z["a"]
        if (cortes.shape != (len(cuerpos) + 1, 2) or v.dtype != np.float32 or n.shape != v.shape or v.shape[1:] != (3,)
                or a.shape[1:] != (3,) or tuple(cortes[-1]) != (len(v), len(a)) or (np.diff(cortes, axis=0) < 0).any()):
            return {}
        hechas = {}
        for k, (cid, caras) in enumerate(cuerpos):
            forma = formas.get(cid)
            if forma is not None and len(geo.caras(forma)) == caras:
                (v0, a0), (v1, a1) = cortes[k], cortes[k + 1]
                hechas[cid] = v[v0:v1], n[v0:v1], a[a0:a1]
        return hechas
    except FileNotFoundError:
        return {}
    except Exception:  # noqa: BLE001 — la caché de mallas nunca impide abrir: se malla como siempre
        log.debug("No se pudo leer la caché local de mallas.", exc_info=True)
        return {}


def guardar_mallas_local(ruta, mallas, cuerpos):
    """Guarda `mallas` ({id: (vértices, normales, aristas)}) de los `cuerpos` ({id: Cuerpo}) para `leer_mallas_local`.
    Si no puede, no pasa nada: la próxima apertura malla como siempre."""
    import numpy as np
    try:
        ids = [cid for cid in mallas if cid in cuerpos]
        if not ids:
            return
        partes = [mallas[cid] for cid in ids]
        cortes = np.zeros((len(ids) + 1, 2), np.int64)
        cortes[1:] = np.cumsum([(len(p[0]), len(p[2])) for p in partes], axis=0)
        datos = [[cid, len(geo.caras(cuerpos[cid].forma))] for cid in ids]
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ruta.parent) as carpeta:
            temporal = Path(carpeta) / "mallas.npz"
            np.savez(temporal, cuerpos=np.frombuffer(json.dumps(datos).encode("utf-8"), np.uint8), cortes=cortes,
                     **{k: np.concatenate([p[i] for p in partes]).astype(np.float32, copy=False)
                        for i, k in enumerate("vna")})
            if temporal.stat().st_size <= TOPE_MALLAS_LOCAL:
                os.replace(temporal, ruta)
                _limpiar_cache_local(ruta.parent, ruta)
    except Exception:  # noqa: BLE001 — abrir es válido aunque no se pueda guardar la caché
        log.debug("No se pudo guardar la caché local de mallas.", exc_info=True)


from ..registro_uso.ganchos import archivo as _registrar_archivo


@_registrar_archivo("archivo_guardar")
def guardar(doc, ruta, miniatura_png=None, incluir_cache=True, avisar=True):
    if avisar:   # los plugins pueden ajustar el diseño justo antes de escribirlo
        sdk.emitir("antes_de_guardar", doc, str(ruta))
    final = _escribir(*_preparar(doc, ruta), miniatura_png, doc if incluir_cache else None)
    if avisar:   # el autoguardado no avisa a los plugins
        sdk.emitir("documento_guardado", doc, str(final))
    return final


def _json_bytes(datos, **opciones):
    """JSON en UTF-8; los sustitutos sueltos se escapan para poder guardarlos."""
    try:
        return json.dumps(datos, ensure_ascii=False, **opciones).encode("utf-8")
    except UnicodeEncodeError:
        return json.dumps(datos, ensure_ascii=True, **opciones).encode("ascii")


def _preparar(doc, ruta):
    """(ruta con extensión, manifiesto, receta en bytes): lo que hay que leer del documento para guardarlo."""
    ruta = Path(ruta)
    if ruta.suffix.lower() not in EXTENSIONES:
        ruta = ruta.with_suffix(EXTENSION)
    datos = doc.a_dict()
    doc.anotar_congelados(datos)
    version = 2 if datos["version_receta"] >= 2 else 1
    manifiesto = {"formato": FORMATO, "version_formato": version, "aplicacion": NOMBRE_APP,
                  "version_aplicacion": VERSION, "guardado": _ahora(), "nombre": doc.nombre,
                  "cuerpos": len(doc.estado_final.cuerpos),
                  "unidades": {"longitud": "mm", "angulo": "deg"}}
    dudas = {op.id: textos for op, r in zip(doc.operaciones, doc.resultados, strict=False)
             if (textos := refs.AVISO_DUDA.findall(r.mensaje))}
    if dudas:
        manifiesto["dudas"] = dudas
    receta = _json_bytes(datos, indent=1)
    return ruta, manifiesto, receta


def _escribir(ruta, manifiesto, receta, miniatura_png=None, doc_cache=None):
    """Escribe el ZIP (por un temporal, así un corte no deja el archivo a medias). Sin `doc_cache` no lee nada del
    documento: el autoguardado lo corre en un hilo."""
    fd, temporal = tempfile.mkstemp(suffix=EXTENSION, dir=str(ruta.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(temporal, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifiesto.json", _json_bytes(manifiesto, indent=2))
            z.writestr("receta.json", receta)
            if doc_cache is not None:
                _escribir_cache(z, doc_cache, receta)
            if miniatura_png:      # sin comprimir: el PNG ya lo está, y el lector de miniaturas de Windows la lee directo
                z.writestr("miniatura.png", miniatura_png, zipfile.ZIP_STORED)
        reintentar(os.replace, temporal, ruta)      # B-562: el Explorador o el antivirus pueden tenerlo abierto un instante
    except BaseException:
        if os.path.exists(temporal):
            os.remove(temporal)
        raise
    return ruta


def _json(texto):
    """json.loads de un miembro del proyecto: el JSON roto o anidado a más no poder (RecursionError) es un proyecto
    dañado, no un error interno (T-08 de la prueba de tortura)."""
    try:
        return json.loads(texto)
    except RecursionError:
        raise ErrorProyecto("El archivo está dañado: su JSON está anidado a una profundidad imposible.") from None
    except ValueError as e:
        raise ErrorProyecto(f"El archivo está dañado: no se pudo leer su JSON ({e}).") from None


@_registrar_archivo("archivo_abrir")
def abrir(ruta, esperar=None, aparte=False, trabajador=False):
    """`esperar(segundos)`: la ventana avisa y repinta mientras el hijo ensaya un proyecto grande (B-48). `aparte`: también
    un proyecto chico sin caché válida (guardado con otra versión) se recalcula en el proceso aparte (FL-3: `motor_cohete`,
    41 pasos, recalculaba 5,5 s en el hilo de la ventana). `trabajador` (P-253): la ventana hace sus previas en el
    trabajador; si no lo armó el ensayo, que lo abra a la vez (`aislado.precalentar`)."""
    ruta = Path(ruta)
    calculo, cache = None, None
    ruta_cache = None
    otra, finales, distintas = None, (), 0      # B-2470: de qué versión es lo que se muestra, si no de esta
    try:
        with ruta.open("rb") as archivo, zipfile.ZipFile(archivo) as z:
            nombres = set(z.namelist())
            if "manifiesto.json" not in nombres or "receta.json" not in nombres:
                raise ErrorProyecto("El archivo no es un proyecto de OmniCAD (faltan manifiesto o receta).")
            manifiesto = _json(_leer_miembro(z, "manifiesto.json"))
            texto_receta = _leer_miembro(z, "receta.json")
            receta = _json(texto_receta)
            if not isinstance(manifiesto, dict) or manifiesto.get("formato") not in FORMATOS_LEGIBLES:
                raise ErrorProyecto("Formato desconocido.")
            if manifiesto.get("version_formato", 1) > VERSION_FORMATO:
                raise ErrorProyecto("El proyecto fue guardado con una versión más nueva de OmniCAD.")
            if not isinstance(receta, dict) or not isinstance(receta.get("operaciones", []), list):
                raise ErrorProyecto("La receta del proyecto está dañada: las operaciones deben ser una lista.")
            receta = Documento.congelables(receta)     # P-404
            dudas = manifiesto.get("dudas") or _dudas_de_pasos(z)
            from ..nucleo import aislado
            aislable, pasos = not aislado.EN_HIJO, len(receta.get("operaciones", []))
            grande = aislable and pasos >= aislado.UMBRAL_PREVUELO_PARAMETROS
            if not grande:
                cache, otra, finales = _leer_cache(z, texto_receta)
            if (cache is None or otra) and pasos:
                # B-914: uno grande también: su caché local la dejó el proceso aparte al abrirlo (ya pasó el ensayo)
                ruta_cache = _ruta_cache_local(archivo)
                if ruta_cache is not None:
                    if (de_local := _leer_cache_local(ruta_cache, texto_receta)) is not None:
                        cache, otra, finales = de_local, None, ()     # calculada con este código: mejor que la del archivo
            local = grande and cache is not None
            if aislable and cache is None and (pasos >= aislado.UMBRAL_PREVUELO_PARAMETROS or aparte and pasos):
                try:
                    from ..timeline.calculo_aislado import _leer_calculo
                    salida = aislado.correr_json("prevuelo_abrir", {"ruta": str(ruta.resolve())}, aislado.TOPE_PREVUELO_ABRIR,
                                        esperar)
                    calculo = _leer_calculo(salida)
                    otra, distintas = salida.get("calculado_con"), salida.get("piezas_distintas", 0)
                except (aislado.TareaAislada, ValueError, geo.ErrorGeometria) as e:
                    if pasos >= aislado.UMBRAL_PREVUELO_PARAMETROS:
                        raise ErrorProyecto(f"El proyecto es grande y el ensayo de apertura falló: {e}. No se abrió y OmniCAD "
                                            "sigue andando; guardá una copia y probá de nuevo.") from e
                    calculo = None       # B-456: uno chico iba aparte solo por la fluidez (FL-3): si el hijo cae, se abre en la ventana
    except zipfile.BadZipFile:
        raise ErrorProyecto("El archivo está dañado o no es un ZIP.") from None
    except (zlib.error, NotImplementedError):
        raise ErrorProyecto("El archivo está dañado: su ZIP usa una compresión o una versión que no se puede leer.") from None
    if trabajador and calculo is None:
        aislado.precalentar(archivo=str(ruta.resolve()))
    try:
        with refs.sin_dudas():
            try:
                doc = Documento.desde_dict(receta, cache, _calculo=calculo)
            except Exception:
                if not (otra and cache is not None):
                    raise
                # B-453: la vía rápida de otra versión falla: cae sola al camino de siempre
                log.warning("No se pudo usar lo guardado por otra versión: se recalcula todo.", exc_info=True)
                cache, otra, finales = None, None, ()
                doc = Documento.desde_dict(receta)
    except ErrorOperacion as e:
        if "Tipo de operación desconocido" in str(e):
            raise ErrorProyecto(f"El proyecto tiene una operación que esta OmniCAD ({VERSION}) no conoce "
                                f"({e}): fue guardado con una versión más nueva aunque comparta el mismo "
                                "número de versión.") from None
        raise ErrorProyecto(f"La receta del proyecto está dañada o es incompatible: {e}") from None
    except (ErrorDocumento, ErrorExpresion, KeyError, TypeError, ValueError) as e:
        raise ErrorProyecto(f"La receta del proyecto está dañada o es incompatible: {e}") from None
    doc.nombre = manifiesto.get("nombre") or ruta.stem
    doc.ruta = str(ruta)
    if otra and not doc.avisos_apertura:      # con un paso repetido quitado, `desde_dict` recalculó todo
        distintas = distintas or (_piezas_distintas(doc, finales) if finales else 0)
        if cache is not None or calculo is not None or distintas:      # sin nada tomado y todo igual, no hay que avisar
            doc.calculado_con, doc.piezas_distintas = tuple(otra), distintas
    if ruta_cache is not None and cache is None and calculo is None and not doc.modificado and not doc.calculado_con:
        _guardar_cache_local(ruta_cache, doc, texto_receta)
    _reponer_dudas(doc, dudas)      # después: la caché local es de la receta, no de este archivo
    if local:
        doc._abierto_de_cache_local = True      # el trabajador lee la misma caché (`aislado.precalentar`)
    if cache is not None and calculo is None and not doc.calculado_con:      # B-2470: lo viejo no se acuerda
        doc._abierto_de_cache = True            # B-1045: el trabajador no le mandó nada (`aislado.precalentar`)
    if aislado.MALLAR is not None:
        # y la ventana no malla: Brazo, 257 cuerpos en 6 s. B-914e: tampoco uno chico (paleta, 1,65 s en Windows)
        from ..nucleo.render_cpu import es_malla
        formas = {cid: c.forma for cid, c in doc.estado_final.cuerpos.items() if not es_malla(c.forma)}
        ruta_mallas = ruta_mallas_local(ruta, aislado.MALLAR)
        leidas = leer_mallas_local(ruta_mallas, formas) if cache is not None else {}
        if cache is not None:
            doc.estado_final._mallas_hijo = leidas
        if not local and ruta_mallas is not None and len(leidas) < len(formas):
            doc._mallas_por_guardar = ruta_mallas      # las guarda la ventana con las que muestra (el trabajador, las de uno grande)
    # P-519: los datos de un plugin en un formato viejo, al actual. P-535: la persona se entera (la ventana y open_document)
    cambios, iguales = sdk.avisos_de_apertura(sdk.migrar_datos_del_documento(doc))
    doc.avisos_apertura = [*getattr(doc, "avisos_apertura", []), *cambios]      # cambiaron el archivo: queda por guardar
    doc.avisos_plugins = iguales
    sdk.emitir("documento_abierto", doc, str(ruta))
    return doc


def _dudas_de_pasos(z):
    """Antes de B-2075 el manifiesto no anotaba los avisos: quedaron en los mensajes de la caché de pasos (solo los
    lentos), que se leen aunque esa caché sea de otro código y ya no sirva para la geometría. El mensaje se recorta:
    el archivo es de otro y la expresión de los avisos es lenta en un texto enorme."""
    try:
        return {p["op"]: refs.AVISO_DUDA.findall(p["mensaje"][:4000])
                for p in json.loads(_leer_miembro(z, "cache/pasos.json"))["pasos"]}
    except (KeyError, TypeError, ValueError, OSError, zipfile.BadZipFile, zlib.error, NotImplementedError,
            RecursionError, ErrorProyecto):
        return None      # sin caché de pasos, o dañada: se abre igual


def _reponer_dudas(doc, dudas):
    """Al abrir no se calculan avisos de referencia dudosa (`refs.sin_dudas`): vuelven los que el diseño tenía al
    guardarse (B-2075). El archivo es de otro: solo entra un texto con la forma de esos avisos."""
    if not isinstance(dudas, dict):
        return
    for op, r in zip(doc.operaciones, doc.resultados, strict=False):
        textos = dudas.get(op.id)
        if r.estado not in ("ok", "aviso") or not isinstance(textos, list):
            continue
        for t in textos[:8]:
            if isinstance(t, str) and len(t) < 300 and refs.AVISO_DUDA.fullmatch(t) and t not in r.mensaje:
                r.estado, r.mensaje = "aviso", f"{r.mensaje} {t}".strip()      # en el lugar: el memo usa el mismo


def leer_miniatura(ruta):
    try:
        with zipfile.ZipFile(ruta) as z:
            return _leer_miembro(z, "miniatura.png", TOPE_MINIATURA) if "miniatura.png" in z.namelist() else None
    except (zlib.error, NotImplementedError):
        raise ErrorProyecto("El archivo está dañado: no se pudo leer su miniatura.") from None


# ---------------------------------------------------------------- autoguardado
def carpeta_autoguardado():
    carpeta = carpeta_datos() / "autoguardado"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def ruta_autoguardado(doc):
    """Junto al proyecto si ya tiene ruta; si no, en la carpeta de la aplicación. Cada «Sin título» lleva el
    token de su documento (B-22): dos documentos abiertos no se pisan el autoguardado entre sí."""
    if doc.ruta:
        r = Path(doc.ruta)
        return r.with_name(r.stem + ".autoguardado" + EXTENSION)
    return carpeta_autoguardado() / f"sin_titulo_{getattr(doc, 'token', '0')}.autoguardado{EXTENSION}"


def autoguardar(doc, miniatura_png=None):
    """Guarda una copia de seguridad SIN marcar el documento como guardado."""
    esperar_autoguardado()
    destino = ruta_autoguardado(doc)
    guardar(doc, destino, miniatura_png, incluir_cache=False, avisar=False)
    return destino


_HILOS = []        # autoguardados que se están escribiendo (`autoguardar_en_hilo`)


def esperar_autoguardado():
    """Espera a que terminen los autoguardados en curso. Se llama antes de borrar o leer una copia: si no, el hilo la
    volvería a escribir después de un guardado a mano."""
    while _HILOS:
        _HILOS.pop().join()


def autoguardar_en_hilo(doc, al_terminar, miniatura_png=None):
    """Como `autoguardar`, pero solo la receta se lee acá (rápido, y queda la foto de este momento); comprimir y
    escribir el ZIP va en un hilo, así la ventana no se traba con un proyecto grande. `al_terminar(destino, error)`
    se llama EN EL HILO (error es None o la excepción OSError/RuntimeError). Devuelve el hilo."""
    import threading
    esperar_autoguardado()
    ruta, manifiesto, receta = _preparar(doc, ruta_autoguardado(doc))

    def trabajar():
        try:
            al_terminar(_escribir(ruta, manifiesto, receta, miniatura_png), None)
        except (OSError, RuntimeError) as e:
            al_terminar(ruta, e)

    hilo = threading.Thread(target=trabajar, name="autoguardado", daemon=True)
    hilo.start()
    _HILOS.append(hilo)
    return hilo


def autoguardados_pendientes():
    """Autoguardados de documentos «Sin título», del más nuevo al más viejo (B-22)."""
    esperar_autoguardado()
    return sorted(carpeta_autoguardado().glob("sin_titulo*.autoguardado" + EXTENSION),
                   key=lambda p: p.stat().st_mtime, reverse=True)


def autoguardado_pendiente(ruta_proyecto=None):
    """Si hay un autoguardado más nuevo que el proyecto (o huérfano), devuelve su ruta. Con varios huérfanos,
    el más nuevo (el resto los lista `autoguardados_pendientes`)."""
    esperar_autoguardado()
    if ruta_proyecto:
        p = Path(ruta_proyecto)
        a = p.with_name(p.stem + ".autoguardado" + EXTENSION)
        # ">=": la hora de archivo de Windows puede repetirse en guardados seguidos. Al guardar a mano
        # el autoguardado se borra, así que si sigue existiendo con la misma hora, hay trabajo sin guardar.
        if a.exists() and (not p.exists() or a.stat().st_mtime >= p.stat().st_mtime):
            return a
        return None
    pendientes = autoguardados_pendientes()
    return pendientes[0] if pendientes else None


def pendientes_de_recuperacion(recientes=()):
    """Lista del diálogo «Documentos recuperados» (pendiente 21, como Fusion 360), del más nuevo al más
    viejo: los autoguardados huérfanos (documentos «Sin título») y, de cada proyecto dado en
    ``recientes``, el autoguardado más nuevo que el proyecto. Cada fila trae el nombre a mostrar, la
    fecha de recuperación, la carpeta de la copia, la copia misma (``backup``) y el proyecto original
    (``project``, None para huérfanos). Pura: solo mira archivos."""
    filas = {}
    for copia in autoguardados_pendientes():
        filas.setdefault(copia, {"backup": str(copia), "name": "Sin título", "project": None})
    for ruta in recientes:
        try:
            copia = autoguardado_pendiente(ruta)
        except OSError:
            continue                     # un reciente borrado o inaccesible no puede frenar la lista
        if copia is not None:
            filas.setdefault(copia, {"backup": str(copia), "name": Path(ruta).stem, "project": str(ruta)})
    resultado = []
    for copia, fila in filas.items():
        try:
            mtime = copia.stat().st_mtime
        except OSError:
            continue
        resultado.append({**fila,
                          "date": datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M"),
                          "folder": str(copia.parent)})
    return sorted(resultado, key=lambda fila: fila["date"], reverse=True)


def borrar_autoguardado(doc):
    """Borra la copia de autoguardado del documento. Un archivo bloqueado no puede hacer fallar un guardado que
    ya salió bien: se avisa en el registro y se sigue."""
    esperar_autoguardado()
    destino = ruta_autoguardado(doc)
    try:
        destino.unlink(missing_ok=True)
    except OSError as e:
        log.warning("No se pudo borrar el autoguardado %s: %s", destino, e)


def es_copia_de_autoguardado(ruta):
    """True si el archivo es una copia de autoguardado (`*.autoguardado.omnicad`), nunca un proyecto."""
    return Path(ruta).name.lower().endswith(".autoguardado" + EXTENSION)


def suprimir_copia(ruta):
    """«Suprimir» de Documentos recuperados: borra SOLO una copia de autoguardado. Un proyecto guardado (o
    cualquier otro archivo) que llegue por error se rechaza, no se borra."""
    if not es_copia_de_autoguardado(ruta):
        raise ErrorProyecto(f"«{Path(ruta).name}» no es una copia de autoguardado (*.autoguardado{EXTENSION}): "
                            "no se borra.")
    reintentar(Path(ruta).unlink, missing_ok=True)


def _cache_guardada(z):
    """(versión y código con que se calculó la caché, cache/pasos.json) si es de esta misma receta y trae los cuerpos
    finales; si no (de otra receta, vieja o dañada), ErrorProyecto."""
    try:
        meta = json.loads(_leer_miembro(z, "cache/pasos.json"))
        if meta.get("version") == VERSION_CACHE and isinstance(meta.get("finales"), int) and meta["finales"] > 0:
            if de := _calculo_de(z, _leer_miembro(z, "receta.json"), meta):
                return de, meta
    except (KeyError, TypeError, ValueError, AttributeError, OSError, zipfile.BadZipFile, zlib.error, NotImplementedError):
        pass
    raise ErrorProyecto("El proyecto no trae cuerpos guardados de esta receta.")


def estado_guardado(ruta):
    """B-914: los cuerpos finales que guardó el proyecto (las `finales` primeras formas de cache/cuerpos.brep), sin
    ejecutar ningún paso, sea cual sea la versión que lo guardó: la vista de `abrir_sin_verificar` (Fusion abre mostrando
    lo guardado y no recalcula la línea de tiempo). Solo para mirar. ErrorProyecto si no se puede: se espera a `abrir`."""
    from ..timeline.operaciones import Cuerpo, EstadoModelo
    try:
        with zipfile.ZipFile(ruta) as z:
            finales = _cache_guardada(z)[1]["finales"]
            partes = _partes_cache(z)
    except (OSError, zipfile.BadZipFile, zlib.error, NotImplementedError, geo.ErrorGeometria, RecursionError) as e:
        raise ErrorProyecto(f"Los cuerpos guardados no se pueden leer ({e}).") from e
    if len(partes) < finales:
        raise ErrorProyecto("Los cuerpos guardados están incompletos.")
    # shortcut: sin nombre ni color ni cuerpos de malla (cache/pasos.json no los guarda para los finales); si la vista
    # tiene que verse igual que lo verificado, guardarlos junto a `finales` (con VERSION_CACHE nueva).
    estado = EstadoModelo()
    for k, forma in enumerate(partes[:finales], 1):
        estado.cuerpos[f"guardado{k}"] = Cuerpo(f"guardado{k}", f"Cuerpo{k}", forma, "",
                                                "solido" if geo.solidos(forma) else "superficie")
    return estado


def abrir_sin_verificar(ruta, esperar=None):
    """REN-16 (C13): el modelo tal como lo guardó otra versión de OmniCAD (B-914: sus cuerpos finales, sin ejecutar ningún
    paso, ver `estado_guardado`), armado en el proceso aparte: la ventana lo muestra mientras `abrir` lo verifica. Devuelve
    el EstadoModelo con las mallas que hizo el hijo, solo para mirar: nunca se edita. Si la caché está al día o ya hay
    caché local (B-914: con ella `abrir` tarda ~1 s y una vista aparte solo le disputaba el GIL), o no se puede dar una
    vista, devuelve None y se espera a `abrir`."""
    from ..nucleo import aislado
    try:
        with Path(ruta).open("rb") as archivo, zipfile.ZipFile(archivo) as z:
            de, meta = _cache_guardada(z)
            # B-909: al día, sin previa. Sin pasos lentos (solo cuerpos finales) `abrir` ya es corto: no vale otro proceso
            if aislado.EN_HIJO or de == (VERSION, _huella_codigo()) or not meta.get("pasos"):
                return None
            ruta_cache = _ruta_cache_local(archivo)
            if ruta_cache is not None and ruta_cache.is_file():
                return None  # B-914: no competir con la apertura rápida; `abrir` valida la caché de verdad
        from ..timeline.calculo_aislado import _decodificar
        from ..timeline.operaciones import EstadoModelo
        salida = aislado.correr_json("prevuelo_abrir", {"ruta": str(Path(ruta).resolve()), "sin_verificar": True},
                                     aislado.TOPE_PREVUELO_ABRIR, esperar)
        datos = _decodificar(salida["calculo"])
        if not isinstance(datos["estado"], EstadoModelo) or not isinstance(datos["mallas"], dict):
            raise ValueError("El hijo no entregó los cuerpos guardados.")
        datos["estado"]._mallas_hijo = datos["mallas"]     # B-337: la ventana no malla (`VentanaPrincipal._mallas_de`)
        return datos["estado"]
    except aislado.Cancelado:
        raise                                    # FL-25: la persona cortó la apertura mientras se armaba la vista previa
    except Exception:  # noqa: BLE001 — vía rápida: si falla, la ventana espera a `abrir`, como antes
        log.info("No se pudo mostrar el proyecto sin verificar.", exc_info=True)
        return None


def abrir_recuperado(copia, proyecto_original=None):
    """Documento de una copia de autoguardado, como lo deja «Abrir» de Documentos recuperados: con
    `proyecto_original` guardar a mano pisa ESE proyecto; sin él es un «Recuperado» sin ruta que hereda el
    token de la copia (sin_titulo_<token>), así su autoguardado vuelve a ser la misma copia y al guardar se borra:
    si no, la copia vieja seguía apareciendo en cada arranque."""
    doc = abrir(copia)
    doc.ruta = str(proyecto_original) if proyecto_original else None
    doc.nombre = Path(proyecto_original).stem if proyecto_original else "Recuperado"
    if not proyecto_original:
        m = re.fullmatch(r"sin_titulo_(\w+)\.autoguardado" + re.escape(EXTENSION), Path(copia).name, re.IGNORECASE)
        if m:
            doc.token = m.group(1)
    doc.modificado = True
    return doc
