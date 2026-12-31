# -*- coding: utf-8 -*-
"""
Tareas del kernel que pueden no terminar nunca, corridas en un PROCESO APARTE con tope de tiempo.

OpenCascade no se corta desde Python: el análisis de autointersecciones (BOPAlgo_ArgumentAnalyzer) o la
eliminación exacta de líneas ocultas (HLRBRep_Algo) sobre una rosca modelada (caras B-spline helicoidales) pueden
tardar horas, y en la app congelan la ventana (prueba de tortura del 2026-10-17, T-01 y T-02). Acá la forma viaja
como BREP a un hijo que hace la cuenta; si pasa el tope se lo mata y la app sigue viva.

`correr(tarea, forma, tope, **args)` y `correr_json(tarea, datos, tope)` devuelven JSON o lanzan `TareaAislada`
(`TiempoAgotado` si pasó el tope). Sin Qt; solo el hijo de prevuelo importa timeline para reconstruir la receta.
En la app instalada el hijo es la misma `OmniCAD.exe --tarea-aislada`.

RS-X1: `correr_json` no arranca un hijo por cálculo. Un solo trabajador sigue vivo entre cálculos con el documento al
día y su memoria por paso (`_Trabajador`, `_trabajar`). No guarda nada que no se pueda rehacer: cada pedido trae la
receta completa, y si el hijo cae o se lo mata por tiempo, el siguiente pedido arranca otro desde esa receta.

RS-X6: las previas de `CalculoPendiente` también van a ese trabajador. Cancelar no lo mata (perdería el documento vivo):
se deja de esperar su respuesta y solo se lo cierra si no termina en `PACIENCIA_PREVIA`.
"""
import atexit
import json
import math
import os
import queue
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

from ..reintentos import reintentar
from . import intercambio

_RAIZ = Path(__file__).resolve().parents[2]      # la carpeta que contiene el paquete `omnicad`
_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# B-1880: la salida estándar de un hijo en Linux es una tubería que nadie usa: al cerrarla el sistema, avisa que el padre
# murió (`atarse_al_padre`).
SALIDA_VIDA = subprocess.PIPE if sys.platform.startswith("linux") else subprocess.DEVNULL
UMBRAL_PREVUELO_PARAMETROS = 60       # pasos no suprimidos anteriores al marcador
UMBRAL_COSTO_AISLAR_S = 0.5           # B-331: aunque haya menos pasos, si recalcular desde el cambio tarda más de esto (suma de lo que tardó cada paso)
TOPE_PREVUELO_PARAMETROS = 900        # segundos, incluida la reconstrucción del documento
PLAZO_PRIORIDAD_BAJA = 3              # REN-05b: segundos que un repuesto de prioridad baja puede tardar en despertar antes de pasar a la normal
MEMORIA_LIBRE_REPUESTO_MB = 1500      # REN-05b: con menos memoria libre que esto no se abre el repuesto (+255 MB)
TOPE_PREVIA = 30                      # B-598: la vista previa de un comando nunca espera minutos (Extruir de 15 letras hasta una cara: más de 4 min al 90 %)
TOPE_PREVUELO_ABRIR = 900             # segundos para el ensayo de apertura de un archivo grande (B-48)
TOPE_ENSAYO_LECTURA = 900             # segundos para ensayar la importación STEP/IGES completa (B-160)
TOPE_MEMORIA_TRABAJADOR = 2048        # MB: pasado esto se cierra el trabajador al contestar (su memoria se libera con él)
# B-418: el pedido se da por perdido si el trabajador, ya despierto, no lo toma en esto; o si no despierta en lo otro.
PLAZO_RECIBIR, PLAZO_DESPERTAR = 3, 60
PLAZO_PILA = 20                       # B-418: un pedido que pasa de esto deja las pilas de los hilos del trabajador en pila.txt
# Sin el trabajador, todo cálculo aparte va a un hijo de una sola tarea. En Windows lo apaga OMNICAD_PREVIA_EN_VENTANA=1:
# la salida de escape de B-418 (el trabajador se trababa cargando una DLL; ver `_lineas_sin_bloquear`).
TRABAJADOR = sys.platform != "win32" or os.environ.get("OMNICAD_PREVIA_EN_VENTANA") != "1"
# B-337: (deflexión, ángulo) del visor; la ventana lo fija y el hijo malla lo nuevo de un cálculo (OCC no suelta el GIL).
MALLAR = None
_TAREAS_MALLAN = {"prevuelo_parametros", "prevuelo_cambio", "prevuelo_abrir", "recalcular_documento"}
TEXTO_GRANDE = 1 << 20      # P-225: un texto de un paso más largo (el STEP importado: 48 MB) viaja una sola vez al trabajador
ESPERA_MAXIMA_FORMA = 2               # segundos que una tarea sobre una forma espera a una previa cancelada antes de ir a un hijo propio
ARRANQUE_HIJO = 5                     # B-1697: segundos que un hijo de una tarea tarda en arrancar; no son parte de su tope
PACIENCIA_PREVIA = 10               # segundos para una previa vieja antes de cerrar al trabajador (rehacer el documento cuesta más)
EN_HIJO = False
# B-644: calculando una vista previa visual en el trabajador. Lo que se dibuja no se acepta (Aceptar recalcula el paso
# con todas sus revisiones), así que ahí no se abre otro proceso para contar cruces ni se pega lo que solo se ve igual.
EN_PREVIA = False
# B-1754: en el proceso del vaciado de un cuerpo libre: su tope cubre el kernel (no se abre otro para el desfase) y la
# revisión de cruces (BOPAlgo, puede no terminar) sí lleva ahí su proceso con plazo.
EN_VACIADO = False
# En el trabajador: el documento al día y lo que el padre ya tiene (id(objeto) → (número, huella, objeto); huella → número),
# que no se vuelve a mandar. `formas_enviadas` es None en un hijo de una sola tarea. Las mantiene `_codificar`.
documento_vivo = None
formas_enviadas = None
textos_recibidos = {}       # P-225: los textos grandes de la última receta recibida (`_receta_completa`)
huellas_enviadas = {}
huellas_pendientes = []     # FL-22: id de formas enviadas sin huella todavía (`calculo_aislado.completar_huellas`)
estados_enviados = []
marca_enviada = None
proxima_forma = 0
# En el padre: lo del último cálculo recibido (número → objeto) y su marca, que mantiene `_decodificar`. Si la marca no
# es la del trabajador (es otro, o nadie leyó su última respuesta), él vuelve a mandar todo.
formas_recibidas = {}
estados_recibidos = []
marca_recibida = None
# FL-3c: en el trabajador, la carpeta donde deja `avance` («hechos total») para la barra de la ventana (`avance()`)
carpeta_avance = None
PAUSA_AVANCE = 0.1                    # segundos entre dos anotaciones: un archivo por paso costaba más que el paso chico
_ultimo_avance = 0.0


class TareaAislada(Exception):
    """El hijo no pudo hacer la tarea (no arrancó, falló o devolvió basura)."""

    motivo = None       # B-2056: «se cortó por tiempo» o «faltó memoria»: eso se le dice al usuario, no otra cosa


class ArchivoTrabado(TareaAislada):
    """B-562: un archivo del intercambio siguió trabado tras los reintentos (Windows): se repite en un hijo nuevo."""

    def __init__(self, mensaje="un archivo temporal estaba ocupado"):
        super().__init__(mensaje)


def _marcar(ruta, borrar=False):
    """B-562: crea o borra una marca auxiliar (`despierto`, `recibido`, `avance`); si sigue trabada, no voltea el cálculo."""
    try:
        if borrar:
            reintentar(ruta.unlink, missing_ok=True)
        else:
            reintentar(ruta.touch)
    except OSError:
        pass


def _leer_errores(ruta):
    try:
        return ruta.read_bytes()
    except OSError:
        return b""


class TiempoAgotado(TareaAislada):
    """El hijo pasó el tope y se lo mató."""

    motivo = "se cortó por tiempo"


class LecturaColgada(TiempoAgotado):
    """B-1863: el lector de OpenCascade pasó su plazo y el hijo se terminó solo (`intercambio._con_plazo`)."""


class CaidaNativa(TareaAislada):
    """El hijo murió por un error nativo del kernel (B-48), sin dejar resultado."""


class SinMemoria(CaidaNativa):
    """El hijo se quedó sin memoria (o el sistema lo mató por eso)."""

    motivo = "faltó memoria"


class FalloDelCalculo(TareaAislada):
    """El hijo terminó bien y el cálculo dio error (un valor imposible): repetirlo con lo mismo da lo mismo."""


class FalloInterno(TareaAislada):
    """B-455: el cálculo del hijo dio un error que no es de los valores (un TypeError, como B-432): es un bug de esa vía,
    no un valor imposible. La ventana rehace el cálculo en su proceso en vez de mostrarlo."""


class PedidoPerdido(TareaAislada):
    """B-418: el trabajador no tomó el pedido. Otro trabajador sí lo toma."""


class Cancelado(TareaAislada):
    """La persona dejó de esperar el cálculo (Esc o Cancelar): el documento queda como estaba."""


# ---------------------------------------------------------------- lo que corre el hijo
def _autointersecciones(forma, limite, partir=False):
    from . import revision
    return revision._autointersecciones(forma, limite, partir=partir)


def _proyeccion_exacta(forma, e, x, deflexion):
    from . import dibujo
    return dibujo._hlr(forma, dibujo.Marco(e, x), "exacto", deflexion)


def _silueta_exacta(forma, origen, normal, u):
    from . import perfiles
    return perfiles.hlr_exacto_texto(forma, origen, normal, u)


def _empalme_de_siempre(forma, grupos, indices, cadena_tangente, salida):
    from . import solidos_modificar
    return solidos_modificar._empalme_aparte(forma, grupos, indices, cadena_tangente, salida)


def _probar_empalme(forma, indices, radio):
    from . import solidos_modificar
    return solidos_modificar._probar_empalme_aparte(forma, indices, radio)


def _desfase_de_cuerpo(forma, distancia, redondeada, salida):
    from . import solidos_modificar
    return solidos_modificar._desfase_aparte(forma, distancia, redondeada, salida)


def _vaciado_de_cuerpo(forma, indices, ti, te, redondeada, salida, liviano=False, viva=False, nuevo=False):
    from . import solidos_modificar
    return solidos_modificar._vaciado_aparte(forma, indices, ti, te, redondeada, salida, liviano, viva, nuevo)


def _respaldo_de_cuerpo(forma, camino, indices, ti, extra, salida):
    from . import solidos_modificar
    return solidos_modificar._respaldo_aparte(forma, camino, indices, ti, extra, salida)


_TAREAS = {"autointersecciones": _autointersecciones, "proyeccion_exacta": _proyeccion_exacta,
           "silueta_exacta": _silueta_exacta, "empalme_de_siempre": _empalme_de_siempre, "probar_empalme": _probar_empalme,
           "desfase_de_cuerpo": _desfase_de_cuerpo, "vaciado_de_cuerpo": _vaciado_de_cuerpo,
           "respaldo_de_cuerpo": _respaldo_de_cuerpo}


def _documento(receta, cache=None):
    """`receta` calculada. En el trabajador sale del documento vivo: se recalcula solo lo que cambió, y la memoria por
    paso reusa el resto. Lo que un paso no memorizable lee de afuera se vuelve a leer, como en un documento recién hecho.
    `cache`: los pasos lentos que la ventana ya calculó (`Documento.desde_dict`); solo vale al armarlo de cero."""
    global documento_vivo
    from ..timeline.documento import Documento

    if formas_enviadas is None:
        return Documento.desde_dict(receta, cache)
    if documento_vivo is None:
        documento_vivo = Documento.desde_dict(receta, cache)
        if carpeta_avance is not None:
            _marcar(carpeta_avance / "sincronizado")    # REN-04: hasta acá llega lo que cuesta un trabajador nuevo
        return documento_vivo
    actual = documento_vivo.a_dict()
    if actual != receta:     # REF-3: el padre completó referencias viejas de algunos pasos: acá las mismas, sin recalcular
        distintos = [op for op, d in zip(documento_vivo.operaciones, receta.get("operaciones") or (), strict=False)
                     if op.a_dict() != d]
        documento_vivo.completar_referencias(len(documento_vivo.operaciones), *distintos, del_padre=True)
        actual = documento_vivo.a_dict()
    # B-2470: ponerse a la par de la ventana no rehace lo que abrió de otra versión (las vistas previas se arman sobre lo
    # que se ve); lo rehacen los cambios de verdad (`Documento.actualizar_calculo`)
    viejo, documento_vivo.calculado_con = documento_vivo.calculado_con, None
    try:
        if actual != receta:
            if dict(actual, contador=receta.get("contador")) == receta:
                # FL-5c: la ventana pide el id del paso nuevo antes de mandar la receta; recargarla entera por el contador
                # costaba ~0,3 ms por paso en cada pedido (300 pasos: 80 ms)
                documento_vivo._contador = receta["contador"]
            else:
                documento_vivo._cargar(receta)
        if not all(op.MEMORIZABLE for op in documento_vivo.operaciones):
            documento_vivo.recalcular(0)
    finally:
        documento_vivo.calculado_con = viejo
    return documento_vivo


def _prevuelo_parametros(receta, parametros, mallar=None):
    from ..timeline.calculo_aislado import _empaquetar
    from ..timeline.parametros import TablaParametros

    doc = _documento(receta)
    doc.aplicar_parametros(TablaParametros.desde_lista(parametros))
    return _empaquetar(doc, mallar=mallar)


_previa_hijo = None     # FL-24: lo que calculó la última previa de este proceso (`Documento._previa`)
_tras_previa = None     # FL-26: (receta, cambio, receta del documento vivo) de la última previa de editar un paso
# shortcut: la previa no gastada queda retenida (estados de un paso) hasta el próximo pedido de cambio; sirve a lo sumo una vez.


def _prevuelo_cambio(receta, cambio, previa=False, mallar=None, perfiles_diferidos=True):
    """Ensaya editar, suprimir o eliminar un paso (B-48): un cambio del historial también recalcula y podía
    tumbar el proceso con una caída nativa del kernel."""
    global _previa_hijo, _tras_previa
    from ..timeline.calculo_aislado import _empaquetar
    from ..timeline.operaciones import OpBoceto, operacion_desde_dict

    # FL-26: Aceptar la edición que mostró la previa parte de la receta ya editada: volver a la vieja recalculaba el
    # paso viejo (y los posteriores) para enseguida reemplazarlo. Con otra receta o cambio, el camino de siempre.
    tras, _tras_previa = _tras_previa, None
    reusa = not previa and tras is not None and tras[0] == receta and tras[1] == cambio
    doc = _documento(tras[2] if reusa else receta)
    i = int(cambio["indice"])
    estado_previo = None
    diferir_perfiles = False
    if cambio["tipo"] in ("reemplazar", "agregar"):
        nueva = operacion_desde_dict(cambio["operacion"])
        diferir_perfiles = perfiles_diferidos and not previa and isinstance(nueva, OpBoceto)
        if previa:
            estado, avisos = doc.previsualizar(nueva, cambio.get("indice_previa", i))
            estado_previo = {"estado": estado, "avisos": avisos, "usados": set(nueva._usados)}
            _previa_hijo = doc._previa      # agregar la consume; Aceptar la necesita (sobrevive en el trabajador)
        else:
            # FL-24: Aceptar reusa la forma de la previa como REN-14 en la ventana; `_de_previa` verifica que sea el
            # mismo paso sobre el mismo estado y, si no, el paso se calcula entero.
            doc._previa, _previa_hijo = _previa_hijo, None
        if cambio["tipo"] == "agregar":
            doc.mover_marcador(i)
            doc.agregar(nueva, revisar_autointersecciones=not previa)
        else:
            doc.reemplazar(doc.operaciones[i].id, nueva, revisar_autointersecciones=not previa)
            if previa:
                _tras_previa = receta, cambio, doc.a_dict()
    elif cambio["tipo"] == "suprimir":
        doc.suprimir(doc.operaciones[i].id, bool(cambio["suprimida"]))
    elif cambio["tipo"] == "eliminar":
        doc.eliminar_varios(cambio.get("ids") or [doc.operaciones[i].id])
    else:
        raise ValueError(f"Cambio desconocido: {cambio['tipo']}")
    return _empaquetar(doc, estado_previo, mallar, diferir_perfiles)


def _prevuelo_abrir(ruta, mallar=None, sin_verificar=False):
    """Ensaya abrir un proyecto grande (B-48): si el kernel cae al reconstruirlo, la app no lo abre y sigue viva.
    `sin_verificar` (REN-16, B-914): solo los cuerpos finales guardados y sus mallas, sin ejecutar ningún paso, para
    mostrarlos mientras se verifica; no queda como documento vivo (`proyecto.abrir_sin_verificar`)."""
    global documento_vivo
    from ..io_archivos import proyecto
    from .render_cpu import es_malla
    from ..timeline.calculo_aislado import _codificar, _empaquetar, _malla, _mallar_juntos

    if sin_verificar:
        estado = proyecto.estado_guardado(ruta)
        if mallar is not None:      # P-227: en hilos, como `_empaquetar`; si falla, `_malla` malla de a uno
            try:
                _mallar_juntos([c.forma for c in estado.cuerpos.values() if not es_malla(c.forma)], *mallar)
            except Exception:  # noqa: BLE001 — vía rápida (B-453): cae sola al camino de siempre
                pass
        mallas = {cid: _malla(c.forma, *mallar) for cid, c in estado.cuerpos.items()} if mallar is not None else {}
        return {"calculo": _codificar({"estado": estado, "mallas": mallas}, transporte=False)}
    doc = proyecto.abrir(ruta)
    if formas_enviadas is not None:
        documento_vivo = doc
    # B-914: solo el trabajador guarda las que falten (en su rato libre); un hijo de una tarea no tiene ese rato
    mallas_en = proyecto.ruta_mallas_local(ruta, mallar) if mallar is not None and formas_enviadas is not None else None
    # B-2470: la ventana tiene que saber si lo que recibe lo calculó otra versión
    return dict(_empaquetar(doc, mallar=mallar, mallas_en=mallas_en), calculado_con=doc.calculado_con,
                piezas_distintas=doc.piezas_distintas)


def _ensayar_lectura(ruta, formato):
    """B-160: ensaya también la transferencia; ReadFile puede aceptar un STEP que cae al construir la forma."""
    {"STEP": intercambio.leer_step, "STEP_ESTRUCTURA": intercambio.leer_step_estructura,
     "IGES": intercambio.leer_iges}[formato](ruta)
    return {"ok": True}


def _calentar(receta=None, cache=None, ruta=None, mallar=None):
    """FL-9: arma el documento en el trabajador antes de la primera previa (ver `precalentar`). `cache`: {carpeta, pasos}
    de `_cache_para_trabajador`; la carpeta se borra acá. `ruta` (B-914): el proyecto que la ventana abrió de su caché
    local; el trabajador lo abre de esa misma caché."""
    global documento_vivo
    try:
        from ..io_archivos import proyecto
        pasos = proyecto.cache_de_carpeta(cache["carpeta"], cache["pasos"]) if cache else None
        if ruta is not None and formas_enviadas is not None:
            try:
                documento_vivo = proyecto.abrir(ruta)
            except Exception:  # noqa: BLE001 — vía rápida (B-453): sin esa caché arma la receta como siempre
                documento_vivo = None
        elif pasos:
            # P-253: es otro documento (el vacío del arranque o el proyecto anterior): `_documento` usa la caché solo
            # al armar de cero; sobre el viejo rehacía todo («paleta lucia»: 31 s hasta la 1.ª previa)
            documento_vivo = None
        if receta is not None:          # P-253: sin receta, abre `ruta` a la vez que la ventana
            _documento(receta, pasos)
        if mallar is not None and documento_vivo is not None:
            from ..timeline.calculo_aislado import pedir_mallas
            pedir_mallas(documento_vivo.estado_final.cuerpos.values(), mallar)     # B-1045
    finally:
        if cache:
            shutil.rmtree(cache["carpeta"], ignore_errors=True)
    return {}


def _recalcular_documento(receta, sin_memoria=False, mallar=None):
    """`sin_memoria`: «Calcular todo» ejecuta de verdad cada paso, también los que el trabajador tiene en memoria."""
    from ..timeline.calculo_aislado import _empaquetar

    from ..timeline import calculo_aislado
    # B-337: abrir un STEP grande (nada enviado aún); mallan en paralelo mientras se traduce
    if mallar is not None and not formas_enviadas and _textos_grandes(receta):
        calculo_aislado.preparar_ayudantes(mallar)
    try:
        doc = _documento(receta)
        if sin_memoria and formas_enviadas is not None:
            doc.olvidar_memoria()
            doc.recalcular(0)
        doc.actualizar_calculo()      # B-2470: un cambio pedido nunca devuelve lo que calculó otra versión
        return _empaquetar(doc, mallar=mallar)
    finally:
        calculo_aislado.soltar_ayudantes()
        calculo_aislado.mallas_listas.clear()


def _previa_visual(receta, operacion, indice, deflexion, angular, formas=False, gruesa=False):
    from ..timeline.calculo_aislado import previa_visual

    return previa_visual(receta, operacion, indice, deflexion, angular, formas, gruesa)


def _solape_herramienta(receta, operacion, indice, cuerpos):
    from ..timeline.calculo_aislado import solape_herramienta

    return solape_herramienta(receta, operacion, indice, cuerpos)


def _tuplas(x):
    return tuple(_tuplas(v) for v in x) if isinstance(x, list) else x


def _relleno_boceto(boceto, plano, geometria):
    """B-881: el relleno azul de un boceto en edición (lo que la ventana mostraba con `set_perfiles`): detectar sus
    perfiles, sacar los huecos de las letras y mallarlos, fuera del hilo de la ventana. Devuelve los triángulos
    (float32 en base64) o el aviso corto de un boceto que no se puede rellenar."""
    import base64

    import numpy as np

    from ..restricciones import Boceto
    from . import geometria as geo
    from .perfiles import detectar_boceto, sin_huecos

    b, p = Boceto.desde_dict(boceto), geo.Plano("XY")
    p.origen, p.u, p.v, p.normal = (np.array(plano[k], float) for k in ("origen", "u", "v", "normal"))
    try:
        perfiles = detectar_boceto(b, p, [_tuplas(g) for g in geometria])
    except geo.ErrorGeometria as e:
        return {"aviso": f"⚠ {e}"}
    try:
        pintables = sin_huecos(perfiles, b)
        caras = [x.cara for x in pintables]
    except geo.ErrorGeometria as e:
        return {"aviso": f"No se pudo mostrar el relleno del boceto: {e}"}
    mallas = geo.teselar_por_cara(geo.compuesto(caras)) if caras else []
    if EN_HIJO:
        por_cara = {hash(cara): (cara, t) for cara, t in mallas if len(t)}
        for perfil, cara in zip(pintables, caras, strict=True):
            dato = por_cara.get(hash(cara))
            if dato is not None and cara.IsEqual(dato[0]):   # explorar el compuesto crea otro envoltorio Python
                perfil._tris_relleno = dato[1].reshape(-1, 3)
    tris = [t.reshape(-1, 3) for _, t in mallas]
    tris = np.concatenate(tris).astype(np.float32) if tris else np.zeros((0, 3), np.float32)
    return {"tris": base64.b64encode(tris.tobytes()).decode("ascii")}


def _mallas_lod(carpeta, pedidos):
    """B-335: mallas gruesas del detalle a la distancia del visor, fuera de la ventana (el mallador de OCC no suelta el
    GIL: en un hilo la trababa igual). `carpeta`: un `<i>.bin` (BREP binario, sin malla) por pedido; `pedidos`:
    [deflexión, ángulo] de cada uno. Deja `lod.npz` con `v<i>` y `n<i>`; la pieza que falla no está y se ve la fina."""
    import numpy as np
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape

    from . import geometria as geo
    mallas = {}
    for i, (deflexion, angular) in enumerate(pedidos):
        try:
            forma = TopoDS_Shape()
            BinTools.Read_s(forma, str(Path(carpeta) / f"{i}.bin"))
            mallas[f"v{i}"], mallas[f"n{i}"] = geo.teselar(forma, deflexion, angular)
        except Exception:  # noqa: BLE001, S112 — una pieza que no se malla más gruesa sigue con la fina
            continue
    np.savez(Path(carpeta) / "lod.npz", **mallas)
    return {}


def _con_forma(tarea, ruta, **args):
    """Una tarea de `_TAREAS` hecha en el trabajador: la forma llega en un BREP escrito por el padre."""
    return {"resultado": _TAREAS[tarea](intercambio.leer_brep(Path(ruta)), **args)}    # el trabajador contesta dicts


def _importar_de_plugin(ruta, op_id):
    """P-409: lo que lee el `importar` de un formato de plugin, ya como paso. {} si acá no salió (lo lee el padre)."""
    from .. import api  # noqa: F401 — carga los plugins autorizados
    from .. import sdk_formatos_archivo
    from ..io_archivos import abrir_externo
    formato = sdk_formatos_archivo.de(ruta, "importar")
    if formato is None:
        return {}
    try:
        return {"op": abrir_externo._operacion_de_plugin(formato, Path(ruta), op_id).a_dict()}
    except abrir_externo.ErrorAbrir:
        return {}


_TAREAS_JSON = {"prevuelo_parametros": _prevuelo_parametros, "prevuelo_cambio": _prevuelo_cambio,
                "prevuelo_abrir": _prevuelo_abrir, "recalcular_documento": _recalcular_documento, "calentar": _calentar,
                "previa_visual": _previa_visual, "solape_herramienta": _solape_herramienta, "con_forma": _con_forma,
                "ensayar_lectura": _ensayar_lectura, "relleno_boceto": _relleno_boceto, "mallas_lod": _mallas_lod,
                "importar_de_plugin": _importar_de_plugin}


def _a_json(o):
    if hasattr(o, "tolist"):
        return o.tolist()
    raise TypeError(f"{type(o).__name__} no se guarda como JSON")


def _memoria_mb():
    """Memoria residente de este proceso en MB (`/proc` en Linux; la API de Windows, sin dependencias). 0 sin `/proc`."""
    if sys.platform != "win32":
        try:
            with open("/proc/self/statm", encoding="ascii") as f:
                return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2 ** 20
        except OSError:        # macOS: sin tope, antes que tumbar al trabajador en cada pedido
            return 0
    import ctypes
    from ctypes import wintypes

    class _Contadores(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t)] + [(f"_{i}", ctypes.c_size_t) for i in range(6)]

    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Contadores), wintypes.DWORD]
    c = _Contadores()
    c.cb = ctypes.sizeof(c)
    k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.WorkingSetSize / 2 ** 20


def _motivo(e):
    """El texto que la persona ve de un error: el mismo de una previa en el proceso principal."""
    return str(e) or traceback.format_exception_only(e)[-1].strip()


def _fallo(e):
    """La respuesta de un pedido que falló. B-455: `_interno` si el error no es de los valores (geometría, operación,
    expresión, referencia o el kernel de OCC) sino de esta vía, para que el padre lo rehaga en vez de mostrarlo."""
    from ..timeline.documento import ErrorDocumento
    from ..timeline.entidades import ErrorReferencia
    from ..timeline.operaciones import ErrorOperacion
    from ..timeline.parametros import ErrorExpresion
    from .geometria import ErrorGeometria
    # Sin memoria o sin pila: rehacerlo en la ventana la tumbaría, que es de lo que la protege el proceso aparte
    del_valor = isinstance(e, (ErrorGeometria, ErrorOperacion, ErrorDocumento, ErrorExpresion, ErrorReferencia,
                               MemoryError, RecursionError)) \
        or type(e).__module__.startswith("OCP")
    return {"_fallo": _motivo(e), "_interno": not del_valor}


class TextoFaltante(Exception):
    """P-225: llegó una referencia a un texto que el trabajador no tiene; el padre repite el pedido con el texto."""


def _textos_grandes(receta):
    """P-225: {(paso, parámetro): texto} de los textos de más de TEXTO_GRANDE en los parámetros de los pasos de `receta`
    (el contenido de un STEP o IGES importado)."""
    return {(i, k): v for i, op in enumerate(receta.get("operaciones") or ()) if isinstance(op, dict)
            for k, v in (op.get("params") or {}).items() if isinstance(v, str) and len(v) > TEXTO_GRANDE}


def _receta_liviana(receta, textos, anteriores):
    """P-225, en el padre: `receta` con cada texto grande (`textos`) que el trabajador ya recibió en la receta anterior
    (`anteriores`) cambiado por {"__texto_de__": [paso, parámetro]} de esa receta. Codificar y escribir los 48 MB de un
    STEP trababa la ventana ~0,3 s en cada previa. Se compara por identidad o contenido, nunca por un resumen."""
    ops = None
    for (i, k), texto in textos.items():
        de = next((pos for pos, t in anteriores.items() if t is texto or t == texto), None)
        if de is not None:
            ops = ops or list(receta["operaciones"])
            ops[i] = dict(ops[i], params=dict(ops[i]["params"], **{k: {"__texto_de__": list(de)}}))
    return receta if ops is None else dict(receta, operaciones=ops)


def _receta_completa(receta):
    """P-225, en el trabajador: repone los textos que llegaron como {"__texto_de__": [paso, parámetro]} con los de la
    receta anterior y recuerda los de esta (el padre hace lo mismo en `_Trabajador.enviar`)."""
    global textos_recibidos
    for op in receta.get("operaciones") or ():
        p = op.get("params") if isinstance(op, dict) else None
        for k, v in list((p or {}).items()):
            if isinstance(v, dict) and list(v) == ["__texto_de__"]:
                if tuple(v["__texto_de__"]) not in textos_recibidos:
                    raise TextoFaltante(f"el proceso aparte no tiene el texto del paso {v['__texto_de__'][0] + 1}")
                p[k] = textos_recibidos[tuple(v["__texto_de__"])]
    textos_recibidos = _textos_grandes(receta)


def _fijar_parametros_de_pasos(args):
    """B-1372: la preferencia H-68 (¿crear d1, d2…?) vive en la ventana y el proceso aparte arranca con el valor de
    fábrica: viaja con cada pedido, o el paso nuevo volvía con parámetros que la persona apagó."""
    valor = args.pop("_parametros_de_pasos", None)
    if valor is not None:
        from ..timeline.documento import Documento
        Documento.parametros_de_pasos = bool(valor)


def _atender(tarea, args):
    """Un pedido del trabajador. Un error (una previa con un valor imposible) no lo mata: vuelve como texto, y solo si
    el documento quedó a medias se descarta (el próximo pedido lo arma de la receta)."""
    global documento_vivo, formas_enviadas, huellas_enviadas
    marca = args.pop("_marca")
    if marca != marca_enviada:
        formas_enviadas, huellas_enviadas = {}, {}
        if marca and marca.startswith("apertura:"):
            try:            # B-1045, vía rápida (B-453): si falla, se manda todo como siempre
                from ..timeline.calculo_aislado import acordar_trabajador
                acordar_trabajador(marca)
            except Exception:  # noqa: BLE001, S110
                pass
    os.chdir(args.pop("_cwd"))     # las rutas relativas del documento (derivaciones) valen desde el padre
    _fijar_parametros_de_pasos(args)
    try:
        if isinstance(args.get("receta"), dict):
            _receta_completa(args["receta"])
        return _TAREAS_JSON[tarea](**args)
    except Exception as e:      # noqa: BLE001 — lo que falle en un pedido se informa y el trabajador sigue
        doc = documento_vivo
        if doc is not None and (doc.a_dict() != args.get("receta") or len(doc._estados) != len(doc.operaciones)):
            documento_vivo = None
        return dict(_fallo(e), **({"_texto": True} if isinstance(e, TextoFaltante) else {}))
    finally:
        os.chdir(_RAIZ)         # una carpeta tomada de directorio actual no se puede mover ni borrar en Windows
        if documento_vivo is not None:
            documento_vivo._deshacer.clear()
            documento_vivo._rehacer.clear()


def _lineas_sin_bloquear(mirar, leer, esperar=0.01):     # 10 ms: lo que puede sumar a una previa
    """B-418: las líneas de una tubería de Windows sin dejar un ReadFile esperando. Con uno pendiente sobre la entrada
    estándar, cargar una DLL en otro hilo se trababa para siempre (scipy cargando OpenBLAS en la previa: el trabajador
    tomaba el pedido y no contestaba). `mirar()` dice cuántos bytes llegaron (PeekNamedPipe) y lanza OSError cuando el padre
    cierra la tubería o muere; `leer(n)` lee solo eso."""
    resto = b""
    while True:
        try:
            hay = mirar()
        except OSError:
            break
        if not hay:
            time.sleep(esperar)
            continue
        *lineas, resto = (resto + leer(hay)).split(b"\n")
        yield from (linea + b"\n" for linea in lineas)
    if resto:
        yield resto


def pedidos_del_padre():
    """Las líneas de la entrada estándar. B-396: un hilo las lee y, cuando el padre la cierra o muere (el sistema la
    cierra), termina el proceso aunque haya un cálculo en curso: antes un hijo huérfano seguía horas al 100 % de CPU.
    Vale en Windows también: el python.exe del venv le pasa al hijo real la misma tubería.
    Con una llamada del kernel que no suelta el GIL este hilo no corre: de eso se ocupa `atarse_al_padre`."""
    cola = queue.SimpleQueue()

    def leer():
        try:
            if sys.platform == "win32":
                import _winapi
                import msvcrt
                manija = msvcrt.get_osfhandle(0)
                lineas = _lineas_sin_bloquear(lambda: _winapi.PeekNamedPipe(manija)[0], lambda n: os.read(0, n))
            else:
                lineas = os.fdopen(0, "rb")
            for linea in lineas:
                cola.put(linea)
        except BaseException:       # B-418: sin este hilo el trabajador esperaba para siempre; el padre ve la caída y el motivo
            traceback.print_exc()
            sys.stderr.flush()
            os._exit(3)
        os._exit(0)

    threading.Thread(target=leer, name="omnicad_padre", daemon=True).start()
    while True:
        yield cola.get()


def atarse_al_padre():
    """B-1880: este proceso muere con su padre aunque esté dentro de una llamada del kernel que no suelta el GIL (ahí el
    hilo de `pedidos_del_padre` no llega a correr: un STEP dañado giraba horas). Lo hace el sistema operativo, sin Python.
    Solo para un hijo recién arrancado: toca su salida estándar.
    Linux: la salida estándar es la tubería `SALIDA_VIDA`; al cerrarse la punta del padre el núcleo manda SIGKILL. No es
    PR_SET_PDEATHSIG, que salta cuando termina el HILO que abrió el proceso, no el padre.
    Windows: el grupo de hilos del sistema espera al padre (`OMNICAD_PADRE`; el del sistema es el lanzador del venv) y
    llama a TerminateProcess.
    shortcut: macOS no tiene ninguno de los dos; allá queda solo el hilo."""
    if sys.platform == "win32":
        padre = os.environ.get("OMNICAD_PADRE")
        if not padre:
            return
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32")
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.RegisterWaitForSingleObject.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.HANDLE, ctypes.c_void_p,
                                                    ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG]
        manija = k32.OpenProcess(0x00100000, False, int(padre))     # SYNCHRONIZE
        if manija:
            # El aviso llama f(contexto, venció): calza con TerminateProcess(proceso, código), y -1 es «este proceso»
            k32.RegisterWaitForSingleObject(ctypes.byref(wintypes.HANDLE()), manija,
                                            ctypes.cast(k32.TerminateProcess, ctypes.c_void_p), ctypes.c_void_p(-1),
                                            0xFFFFFFFF, 0x8)         # sin plazo, una sola vez
    elif sys.platform.startswith("linux") and stat.S_ISFIFO(os.fstat(1).st_mode):
        import fcntl
        vida = os.dup(1)        # no se hereda: los nietos no la retienen
        nulo = os.open(os.devnull, os.O_WRONLY)
        os.dup2(nulo, 1)        # lo que alguien imprima va a la nada: nadie lee la tubería
        os.close(nulo)
        fcntl.fcntl(vida, fcntl.F_SETOWN, os.getpid())
        fcntl.fcntl(vida, fcntl.F_SETSIG, signal.SIGKILL)
        fcntl.fcntl(vida, fcntl.F_SETFL, fcntl.fcntl(vida, fcntl.F_GETFL) | os.O_ASYNC)
        cerrada = select.poll()
        cerrada.register(vida, 0)
        if cerrada.poll(0):     # el padre murió antes de armar el aviso
            os._exit(0)


def avanzar(hechos, total):
    """FL-3c: el trabajador anota cuántos pasos lleva (a lo sumo cada `PAUSA_AVANCE`); fuera de él no hace nada."""
    global _ultimo_avance
    ahora = time.monotonic()
    if carpeta_avance is None or ahora - _ultimo_avance < PAUSA_AVANCE:
        return
    _ultimo_avance = ahora
    try:
        (carpeta_avance / "avance").write_text(f"{hechos} {total}", encoding="ascii")
    except OSError:
        pass                    # la barra queda sin dato: no frena el cálculo


def avance():
    """FL-3c: (pasos hechos, total) del pedido en curso del trabajador, o None si todavía no anotó nada.
    shortcut: un hijo de una sola tarea (trabajador ocupado o apagado) no informa; la barra queda en «ocupado»."""
    try:
        hechos, total = map(int, (_trabajador.carpeta / "avance").read_text(encoding="ascii").split())
    except (AttributeError, OSError, ValueError):
        return None
    return hechos, total


def _calentar_calculos():
    """REN-05: lo que el 1.er cálculo importaba tarde (scipy, ~300 ms en un solevado con dirección: 470 ms el 1.º y
    215 ms el 2.º) se importa antes de «despierto». Si falla, el cálculo lo importa como antes."""
    try:
        import scipy.interpolate  # noqa: F401 — superficies (condiciones de extremo, carriles); medido: ya trae scipy.spatial (cKDTree)
    except ImportError:
        pass


def _prioridad_normal():
    """REN-05: el repuesto nace con prioridad baja (`_Trabajador(repuesto=True)`) para que su arranque no frene el cálculo
    que se espera; ya despierto, vuelve a la normal. (El modo de fondo de Windows, que baja también disco y memoria, lo
    hacía despertar en 12 s y no aliviaba el cálculo.)
    shortcut: solo Windows (en Linux subir la prioridad pide permisos); si allá frena, `os.nice` antes de importar."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.GetPriorityClass.argtypes = [wintypes.HANDLE]
    k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    if k32.GetPriorityClass(k32.GetCurrentProcess()) == subprocess.BELOW_NORMAL_PRIORITY_CLASS:
        k32.SetPriorityClass(k32.GetCurrentProcess(), subprocess.NORMAL_PRIORITY_CLASS)


def _escribir_texto(ruta, texto):
    with ruta.open("w", encoding="utf-8", errors="surrogatepass", newline="") as f:
        for i in range(0, len(texto), TEXTO_GRANDE):     # por tramos: codificar 57 MB de una retiene el GIL
            f.write(texto[i:i + TEXTO_GRANDE])


def _leer_texto(ruta):
    with ruta.open(encoding="utf-8", errors="surrogatepass", newline="") as f:
        return f.read()


def _escribir_args(carpeta, datos):
    """`args.json` del pedido. Cada texto grande de la receta va en su archivo y se anota en `_textos`, fuera de la
    receta (así lo que traiga un archivo ajeno no hace leer nada): como JSON, 57 MB retenían el GIL ~0,2 s y la ventana
    se quedaba quieta (VEL-8)."""
    receta = datos.get("receta")
    textos = _textos_grandes(receta) if isinstance(receta, dict) else {}
    if textos:
        ops = list(receta["operaciones"])
        for n, ((i, k), texto) in enumerate(textos.items()):
            reintentar(_escribir_texto, carpeta / f"texto_{n}.txt", texto)
            ops[i] = dict(ops[i], params=dict(ops[i]["params"], **{k: ""}))
        datos = dict(datos, receta=dict(receta, operaciones=ops), _textos=list(textos))
    reintentar((carpeta / "args.json").write_text, json.dumps(datos, default=_a_json), encoding="utf-8", newline="\n")


def _leer_args(carpeta):
    """En el hijo: el pedido de `_escribir_args`, con sus textos repuestos."""
    args = json.loads(reintentar((carpeta / "args.json").read_text, encoding="utf-8"))
    for n, (i, k) in enumerate(args.pop("_textos", ())):
        args["receta"]["operaciones"][i]["params"][k] = reintentar(_leer_texto, carpeta / f"texto_{n}.txt")
    return args


def _trabajar(carpeta):
    """El bucle del trabajador: un pedido por línea de la entrada, hasta que el padre la cierra (también si muere).
    `args.json` trae el pedido; `listo` avisa que `salida.json` ya está completa."""
    global formas_enviadas, carpeta_avance
    formas_enviadas, carpeta_avance = {}, carpeta
    from ..timeline import calculo_aislado  # noqa: F401 — FL-9: OCP y el timeline (~1,5 s) antes del primer pedido
    _calentar_calculos()
    import faulthandler
    pila = reintentar((carpeta / "pila.txt").open, "w", encoding="utf-8")     # B-418: dónde se traba en Windows
    _prioridad_normal()
    _marcar(carpeta / "despierto")
    for linea in pedidos_del_padre():
        _marcar(carpeta / "recibido")       # B-418: el padre sabe que el pedido llegó (si no, lo reintenta)
        # B-908: un hilo de Python, con el GIL; `dump_traceback_later` las lee desde C sin él y, si el principal corre
        # Python (gatoRL: `fuentes.catalogo` a los 20 s), lee una pila liberada y tira el trabajador (0xC0000005).
        # shortcut: si el principal se traba en C con el GIL tomado, la pila sale cuando lo suelta.
        vigia = threading.Timer(PLAZO_PILA, faulthandler.dump_traceback, kwargs={"file": pila})
        vigia.daemon = True
        vigia.start()
        args = _leer_args(carpeta)
        tope = args.pop("_tope_mb")
        salida = _atender(linea.decode("ascii").strip(), args)
        if _memoria_mb() > tope:
            salida["_cerrar"] = True     # lo cierra el padre: si se fuera solo, el próximo pedido lo encontraría saliendo
        reintentar((carpeta / "salida.json").write_text, json.dumps(salida, default=_a_json), encoding="utf-8", newline="\n")
        reintentar((carpeta / "listo").touch)
        try:
            calculo_aislado.completar_huellas()     # FL-22: con el padre ya contestado; si falla, se mandan enteras
        except Exception:  # noqa: BLE001 — esas formas no se reconocen por contenido: viajan otra vez, nada más
            pass
        try:
            calculo_aislado.mallar_bases()      # B-840: también con el padre contestado
        except Exception:  # noqa: BLE001 — vía rápida: sin la malla de partida, la próxima previa malla todo
            pass
        try:
            calculo_aislado.guardar_mallas()     # B-914: la próxima apertura de ese archivo no malla
        except Exception:  # noqa: BLE001 — sin esa caché, la próxima apertura malla como siempre
            pass
        try:
            calculo_aislado.mallar_leidas()      # B-1045: lo abierto de la caché queda como lo calculado acá
        except Exception:  # noqa: BLE001 — vía rápida (B-453): sin esas mallas, el próximo pedido malla lo que use
            pass
        vigia.cancel()


def principal(argv):
    """Punto de entrada del hijo: `tarea carpeta`. Lee args.json y, si corresponde, forma.brep; escribe salida.json."""
    # Con «-m» este módulo es __main__; timeline importa la instancia con su nombre de paquete.
    from . import aislado
    aislado.EN_HIJO = True
    tarea, carpeta = argv[0], Path(argv[1])
    if tarea == "trabajador":
        return aislado._trabajar(carpeta)
    if tarea == "mallar":          # B-337: carga OCP antes de la señal del trabajador
        from ..timeline import calculo_aislado
        return calculo_aislado.ayudante_mallas(carpeta)
    next(pedidos_del_padre())     # B-397: vigila la tubería también durante una sola tarea
    args = _leer_args(carpeta)
    if tarea in _TAREAS_JSON:
        os.chdir(args.pop("_cwd"))     # las rutas relativas del documento (derivaciones) valen desde el padre
        _fijar_parametros_de_pasos(args)
        try:
            salida = _TAREAS_JSON[tarea](**args)
        except Exception as e:  # noqa: BLE001 — como en el trabajador: el motivo vuelve como texto
            salida = _fallo(e)
    else:
        forma = intercambio.leer_brep(carpeta / "forma.brep")
        salida = _TAREAS[tarea](forma, **args)
    reintentar((carpeta / "salida.json").write_text, json.dumps(salida, default=_a_json), encoding="utf-8", newline="\n")
    return 0


# ---------------------------------------------------------------- lo que llama la app
def _entorno_hijo():
    """Limita los hilos antes de importar numpy en el hijo, salvo configuración del usuario."""
    entorno = os.environ.copy()
    entorno.setdefault("OPENBLAS_NUM_THREADS", "1")
    entorno.setdefault("OMP_NUM_THREADS", "1")
    entorno["OMNICAD_PADRE"] = str(os.getpid())     # B-1880
    return entorno


def _cerrar_tuberias(proceso):
    """Las puntas del padre de un hijo ya recogido (antes, cerrar la salida lo mataría: `SALIDA_VIDA`)."""
    if proceso.stdout is not None:
        proceso.stdout.close()
    proceso.stdin.close()     # última: con un hijo ya muerto puede fallar al vaciar lo que quedó escrito


def _comando(tarea, carpeta):
    if getattr(sys, "frozen", False):            # app instalada: no hay «python -m»; OmniCAD.py atiende el flag
        # También se llama desde omnicad-cli / omnicad-mcp, que no atienden ese flag.
        app = Path(sys.executable).with_name("OmniCAD.exe" if sys.platform == "win32" else "OmniCAD")
        return [str(app), "--tarea-aislada", tarea, str(carpeta)]
    return [sys.executable, "-m", "omnicad.nucleo.aislado", tarea, str(carpeta)]


def correr(tarea, forma, tope, **args):
    """Hace `tarea` sobre `forma` en un proceso aparte y devuelve su resultado. `tope`: segundos como máximo."""
    if tarea not in _TAREAS:
        raise ValueError(f"Tarea aislada desconocida: {tarea}")
    if EN_HIJO:
        return _correr(tarea, tope, args, forma)
    # P-125: va al trabajador que ya está vivo. Un proceso nuevo por tarea costaba ~0,9 s solo en arrancar, y el chequeo
    # de autointersección de cada empalme o chaflán con caras B-spline lo pagaba en cada clic.
    with tempfile.TemporaryDirectory(prefix="omnicad_forma_", ignore_cleanup_errors=True) as tmp:
        ruta = Path(tmp) / "forma.brep"
        try:
            intercambio.escribir_brep_binario(forma, ruta)
        except intercambio.ErrorGeometria as e:
            raise TareaAislada(f"no pudo arrancar el proceso aparte ({e})") from e
        return correr_json("con_forma", dict(args, tarea=tarea, ruta=str(ruta)), tope)["resultado"]


def correr_json(tarea, datos, tope, esperar=None):
    """Hace `tarea` en el trabajador con argumentos JSON (`datos`), sin BREP. `tope`: segundos como máximo.
    `esperar(segundos)`: la ventana la usa para avisar y repintar mientras el hijo trabaja (B-48)."""
    try:
        return _correr_json(tarea, datos, tope, esperar)
    except CaidaNativa:
        # B-908: 1 de cada 8 aperturas de gatoRL el trabajador cae (0xC0000005) en un hilo sin Python y la siguiente anda.
        # Las tareas son puras: repetirla en un hijo nuevo no cambia nada. Si cae de nuevo, la caída llega al que llamó.
        # shortcut: la segunda vuelta tiene el tope entero; si la caída fuera fija, el aviso tarda el doble.
        return _correr_json(tarea, datos, tope, esperar)


def _correr_json(tarea, datos, tope, esperar):
    if tarea not in _TAREAS_JSON:
        raise ValueError(f"Tarea aislada desconocida: {tarea}")
    from ..timeline.documento import Documento
    datos = dict(datos, _cwd=os.getcwd(), _parametros_de_pasos=Documento.parametros_de_pasos)
    if MALLAR is not None and tarea in _TAREAS_MALLAN:
        datos["mallar"] = list(MALLAR)
    # FL-25: la vista previa de una apertura (`sin_verificar`) es de una sola tarea, siempre: en el trabajador esperaba su
    # turno antes de la verificación y la atrasaba lo que tarda en mostrarse (~7 s con motor_impreso)
    if TRABAJADOR and not datos.get("sin_verificar") and _ocupado.acquire(blocking=False):
        try:
            # B-1072: una tarea sobre una forma no necesita el documento del trabajador. Si lo calentado tras Aceptar
            # sigue (hasta TOPE_PREVUELO_PARAMETROS), no se espera a su turno: va a un hijo de una sola tarea.
            _esperar_previa_cancelada(esperar, ESPERA_MAXIMA_FORMA if tarea == "con_forma" else None)
            if _previa_en_curso is None:
                salida = _pedir(tarea, dict(datos, _marca=marca_recibida, _tope_mb=TOPE_MEMORIA_TRABAJADOR), tope, esperar)
                if tarea == "prevuelo_abrir" and not datos.get("sin_verificar") and _trabajador is not None:
                    _trabajador.armo_abierto = True
                return salida
        except (PedidoPerdido, ArchivoTrabado):
            pass                    # B-418 / B-562: no lo tomó o un archivo quedó trabado: un hijo de una sola tarea, en otra carpeta
        finally:
            _ocupado.release()
    return _correr(tarea, tope, datos, esperar=esperar)     # otro hilo, documento o previa lo usa: un hijo de una sola tarea


def _subir_a_normal(raiz):
    """REN-05b: prioridad normal para el proceso `raiz` y todos sus descendientes (solo Windows; en otro sistema no se baja)."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    class Entrada(ctypes.Structure):        # PROCESSENTRY32W
        _fields_ = [("tam", wintypes.DWORD), ("uso", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("modulo", wintypes.DWORD), ("hilos", wintypes.DWORD),
                    ("padre", wintypes.DWORD), ("base", wintypes.LONG), ("banderas", wintypes.DWORD),
                    ("exe", wintypes.WCHAR * 260)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entrada)]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    foto = k32.CreateToolhelp32Snapshot(0x2, 0)         # TH32CS_SNAPPROCESS
    if foto in (None, wintypes.HANDLE(-1).value):
        return
    hijos = {}
    try:
        e = Entrada()
        e.tam = ctypes.sizeof(Entrada)
        ok = k32.Process32FirstW(foto, ctypes.byref(e))
        while ok:
            hijos.setdefault(e.padre, []).append(e.pid)
            ok = k32.Process32NextW(foto, ctypes.byref(e))
    finally:
        k32.CloseHandle(foto)
    pendientes, vistos = [raiz], set()
    while pendientes:
        pid = pendientes.pop()
        if pid in vistos:
            continue
        vistos.add(pid)
        pendientes.extend(hijos.get(pid, ()))
        manejo = k32.OpenProcess(0x200, False, pid)     # PROCESS_SET_INFORMATION
        if manejo:
            k32.SetPriorityClass(manejo, subprocess.NORMAL_PRIORITY_CLASS)
            k32.CloseHandle(manejo)


class _Trabajador:
    """El hijo que queda vivo entre cálculos (RS-X1). Si cae, se cuelga o pasa el tope, se lo cierra y se informa como
    en una tarea de una sola vez: el documento del padre no se toca y el pedido siguiente arranca otro."""

    def __init__(self, repuesto=False):
        self.temporal = tempfile.TemporaryDirectory(prefix="omnicad_trabajador_", ignore_cleanup_errors=True)
        self.carpeta = Path(self.temporal.name)
        self.proceso = None
        self.creado, self.primer_pedido, self.arranque, self.sincronizar = time.time(), None, None, None
        self.enviado = self.creado
        self.ahorro_cache = None        # FL-18: segundos de los pasos que la caché le ahorró (None: no se sabe)
        self.con_cache = False          # REN-04b: armó su documento con pasos ya calculados por la ventana (ver costo_reinicio)
        self.armo_abierto = False       # REN-16: armó con `prevuelo_abrir` el documento que la ventana va a recibir
        self.receta = None              # P-225: la última receta que recibió: su documento vivo sale de ella
        self.textos = {}                # P-225: los textos grandes de esa receta, que ya tiene (`_receta_liviana`)
        baja = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) if repuesto else 0     # `_prioridad_normal`
        try:
            self.errores = (self.carpeta / "errores.txt").open("wb")
            self.proceso = subprocess.Popen(_comando("trabajador", self.carpeta), bufsize=0, cwd=_RAIZ,
                                            stdin=subprocess.PIPE, stdout=SALIDA_VIDA, stderr=self.errores,
                                            creationflags=_SIN_VENTANA | baja, env=_entorno_hijo())
        except (OSError, ValueError) as e:
            self.cerrar()
            raise TareaAislada(f"no pudo arrancar el proceso aparte ({e})") from e
        if baja:
            # REN-05b: con todos los núcleos ocupados, un proceso de prioridad baja no llega a despertar (medido: 120 s sin
            # despertar contra 11 s a prioridad normal, 12 quemadores). Si a los 3 s sigue dormido, sube a la normal.
            reloj = threading.Timer(PLAZO_PRIORIDAD_BAJA, self._subir_prioridad)
            reloj.daemon = True
            reloj.start()

    def _subir_prioridad(self):
        """Sube a la normal al proceso y a todo lo que abrió: en Windows el python del venv es un lanzador que abre el
        python de verdad, y ese hereda la prioridad baja (medido: subir solo al lanzador no cambiaba nada)."""
        if self.proceso.poll() is None and not (self.carpeta / "despierto").exists():
            _subir_a_normal(self.proceso.pid)

    def _avisar(self, tarea):
        try:
            self.proceso.stdin.write(tarea.encode("ascii") + b"\n")
        except OSError:                  # ya cayó: lo informa la espera
            pass

    def enviar(self, tarea, datos):
        if self.primer_pedido is None:
            self.primer_pedido = time.time()
        _marcar(self.carpeta / "recibido", borrar=True)
        _marcar(self.carpeta / "avance", borrar=True)       # FL-3c: el avance del pedido anterior no vale
        self.enviado = time.time()
        receta = datos.get("receta")
        textos = _textos_grandes(receta) if isinstance(receta, dict) else None
        if textos:
            datos = dict(datos, receta=_receta_liviana(receta, textos, self.textos))
        try:
            _escribir_args(self.carpeta, datos)
        except OSError as e:
            raise ArchivoTrabado() from e
        if textos is not None:          # como `_receta_completa` en el trabajador
            self.receta, self.textos = receta, textos
        self._avisar(tarea)

    def termino(self):
        return (self.carpeta / "listo").is_file() or self.proceso.poll() is not None

    def perdido(self):
        """B-418: ¿el pedido no llegó? Despierto, no lo tomó en `PLAZO_RECIBIR` s; o no despertó en `PLAZO_DESPERTAR`.
        En Windows la primera previa quedaba «Calculando…» para siempre con el trabajador quieto."""
        if (self.carpeta / "recibido").exists() or self.termino():
            return False
        despierto = self.carpeta / "despierto"
        if despierto.exists():
            return time.time() - max(despierto.stat().st_mtime, self.enviado) > PLAZO_RECIBIR
        return time.time() - self.creado > PLAZO_DESPERTAR

    def motivo_perdido(self):
        """El aviso de un pedido que no tomó, con lo último de su salida de errores. Queda en el registro de uso: con él
        se busca la causa en Windows (B-418), aunque el pedido siga por otro camino."""
        ultima = _leer_errores(self.carpeta / "errores.txt").decode("utf-8", "replace").strip().splitlines()
        texto = "el proceso aparte no tomó el pedido" + (f": {ultima[-1]}" if ultima else "")
        from ..registro_uso.ganchos import aviso
        aviso(origen="aislado", mensaje=texto)
        return texto

    def pedir(self, tarea, datos, tope, esperar):
        self.enviar(tarea, datos)
        inicio = aviso = mirado = time.monotonic()
        frio = not (self.carpeta / "despierto").exists()
        while not self.termino():
            ahora = time.monotonic()
            if frio and (self.carpeta / "despierto").exists():
                frio, inicio = False, ahora         # B-1697: el arranque del proceso no es parte del tope
            if ahora - inicio > (tope + ARRANQUE_HIJO if frio else tope):   # B-160: el que nunca despierta también se corta
                self.cerrar()
                raise TiempoAgotado(f"pasó de {tope:.3g} s y se cortó".replace(".", ","))
            if ahora - mirado >= 0.1 and self.perdido():       # cada décima: mira hasta tres archivos
                motivo = self.motivo_perdido()
                self.cerrar()
                raise PedidoPerdido(motivo)
            mirado = mirado if ahora - mirado < 0.1 else ahora
            if esperar is not None and ahora - aviso >= 0.05:
                aviso = ahora
                esperar(ahora - inicio)
            time.sleep(0.001)
        if esperar is not None:
            esperar(time.monotonic() - inicio)
        resultado = self.recoger()
        if resultado.get("_texto") and self.proceso.poll() is None:
            return self.pedir(tarea, datos, tope, esperar)     # P-225: `recoger` vació los textos: ahora va entero
        if "_fallo" in resultado:
            fallo = str(resultado["_fallo"])
            sin = any(t in fallo for t in ("MemoryError", "OutOfMemory", "bad_alloc"))
            raise (SinMemoria if sin else TareaAislada)(f"el proceso aparte falló ({fallo})")
        return resultado

    def recoger(self):
        """La respuesta del pedido que ya terminó."""
        listo, salida = self.carpeta / "listo", self.carpeta / "salida.json"
        if not listo.is_file() and (self.proceso.returncode != 0 or not salida.is_file()):
            codigo = self.proceso.returncode
            self.errores.close()
            ultima = _leer_errores(self.carpeta / "errores.txt")
            self.cerrar()
            raise _caida(codigo, ultima)
        try:
            terminado = listo.stat().st_mtime if listo.is_file() else time.time()
            resultado = json.loads(reintentar(salida.read_text, encoding="utf-8"))
        except OSError as e:
            self.cerrar()
            raise ArchivoTrabado() from e
        except ValueError as e:
            self.cerrar()
            raise TareaAislada(f"el proceso aparte dejó un resultado ilegible ({e})") from e
        try:
            reintentar(salida.unlink)
            reintentar(listo.unlink, missing_ok=True)
        except OSError:
            resultado["_cerrar"] = True      # B-562: con la respuesta vieja en su carpeta no sirve para el próximo
        if self.arranque is None:       # lo que cuesta uno nuevo: de abrirlo a su primera respuesta, sin lo que esperó quieto
            despierto, sincronizado = self.carpeta / "despierto", self.carpeta / "sincronizado"
            quieto = max(0.0, self.primer_pedido - despierto.stat().st_mtime) if despierto.exists() else 0.0
            # REN-04: arrancar, importar y rehacer el documento; el cálculo de su primer pedido no es costo de reiniciar
            listo = sincronizado.stat().st_mtime if sincronizado.exists() else terminado
            self.arranque = listo - self.creado - quieto
            # REN-05: rehacer el documento (lo que cuesta pasarse a un repuesto ya despierto), medido en este documento
            self.sincronizar = (max(0.0, listo - max(despierto.stat().st_mtime, self.primer_pedido))
                                if despierto.exists() else self.arranque)
        if "_fallo" in resultado:
            self.textos = {}            # P-225: por si no tenía un texto: el próximo pedido lo manda entero
        if resultado.get("_cerrar"):
            self.cerrar()
        return resultado

    def cerrar(self, esperar=True):
        """Mata el proceso y limpia. B-546: sin `esperar`, recoger al muerto (~200 ms con OCC cargado) y borrar su carpeta
        van en otro hilo: el corte de una previa vieja no traba la ventana."""
        if self.proceso is not None and self.proceso.poll() is None:
            self.proceso.kill()
            if not esperar:
                threading.Thread(target=self._limpiar, daemon=True).start()
                return
        self._limpiar()

    def _limpiar(self):
        if self.proceso is not None:
            self.proceso.wait()
            _cerrar_tuberias(self.proceso)
        if hasattr(self, "errores"):
            self.errores.close()
            try:            # Windows: el python que abre el lanzador del venv tarda en soltarlo y la carpeta quedaba
                reintentar((self.carpeta / "errores.txt").unlink, missing_ok=True)
            except OSError:
                pass
        self.temporal.cleanup()


_trabajador = None
_repuesto = None                    # REN-05: otro ya despierto (OCP importado) que reemplaza al que se cierra
_ocupado = threading.Lock()
_previa_en_curso = None             # la CalculoPendiente que el trabajador está atendiendo


def cerrar_trabajador(repuesto=True, esperar=True):
    """Cierra el trabajador y suelta lo que este proceso guardaba de sus respuestas; con `repuesto`, también el repuesto
    (al salir o al dejar de usarlos: sin procesos huérfanos). REN-05: sin él, el repuesto queda para el próximo pedido."""
    global _trabajador, _repuesto, formas_recibidas, estados_recibidos, marca_recibida, _previa_en_curso
    _previa_en_curso = None
    # Se suelta el global ANTES de cerrar: cerrar espera, y mientras tanto otro hilo (deshacer) puede abrir uno nuevo.
    viejo, _trabajador = _trabajador, None
    if viejo is not None:
        viejo.cerrar() if esperar else viejo.cerrar(esperar=False)
    if repuesto:
        viejo, _repuesto = _repuesto, None
        if viejo is not None:
            viejo.cerrar()
    formas_recibidas, estados_recibidos, marca_recibida = {}, [], None


atexit.register(cerrar_trabajador)


def _cache_para_trabajador(doc):
    """Los pasos lentos de un documento pesado que la ventana ya calculó, en una carpeta temporal que el trabajador lee y
    borra: así arma la receta sin rehacerlos (una extrusión de texto tarda segundos; el trabajador frío los repetía).
    None si no hay nada que valga o algo falla: entonces arma todo, como antes.
    shortcut: si el trabajador muere antes de leerla, la carpeta queda en el temporal del sistema."""
    if doc is None or getattr(doc, "calculado_con", None) or not doc._prevuelo_corresponde():      # B-2470: la caché vieja no se hereda
        return None
    carpeta = tempfile.mkdtemp(prefix="omnicad_cache_")
    try:
        from ..io_archivos import proyecto
        pasos = proyecto.cache_a_carpeta(doc, carpeta)
    except Exception:  # noqa: BLE001 — vía rápida: si falla, el trabajador arma todo sin mostrar el error
        pasos = []
    if not pasos:
        shutil.rmtree(carpeta, ignore_errors=True)
        return None
    return {"carpeta": carpeta, "pasos": pasos}


def _acordar_apertura(receta, doc):
    """B-1045: una sola vez, con el documento tal como salió de la caché (`calculo_aislado.acordar_ventana`)."""
    if receta is None or not getattr(doc, "_abierto_de_cache", False):
        return
    doc._abierto_de_cache = False
    try:            # vía rápida (B-453): sin acuerdo, el trabajador manda todo como siempre
        from ..timeline.calculo_aislado import acordar_ventana
        acordar_ventana(receta, doc._estados)
    except Exception:  # noqa: BLE001, S110
        pass


def precalentar(receta=None, doc=None, archivo=None):
    """FL-9: el trabajador arranca y arma `receta` ya, para que la primera previa no espere abrir el proceso, importar OCP
    y rehacer el documento (2,3 s con un barrido sencillo). Sin `receta`, solo lo abre (en la portada). `doc`: el documento de
    esa receta, ya calculado; si es pesado el trabajador recibe sus pasos lentos en vez de rehacerlos. `archivo` (P-253, sin
    `receta`): el proyecto que la ventana empieza a abrir; el trabajador lo abre a la vez, así la 1.ª previa no espera que
    rehaga después lo que la caché no guarda (los bocetos de «paleta lucia»: 2,5 s). No espera nada: el pedido que llegue
    atrás espera su turno, y si el trabajador está ocupado no se abre otro proceso para esto."""
    if not TRABAJADOR or not _ocupado.acquire(blocking=False):
        return
    try:
        # Un calentado ya contestado queda «en curso» hasta que alguien recoge su respuesta: sin esto, abrir un
        # proyecto después del calentado del arranque no calentaba nada y la 1.ª previa armaba todo («paleta»: 25 s)
        _soltar_previa()
        if _previa_en_curso is None:
            _trabajador_vivo()
            _abrir_repuesto()           # REN-05: despierto antes de la 1.ª previa, por si hay que cortarla al teclear
        _acordar_apertura(receta, doc)  # después: `_trabajador_vivo` vacía las tablas cuando arranca uno
        if _previa_en_curso is not None:
            return
    except TareaAislada:
        return                          # la primera previa lo vuelve a intentar e informa
    finally:
        _ocupado.release()
    if receta is None and archivo is None:
        return
    # REN-16: si ya armó este documento al abrirlo, escribir la caché (Write_s retiene el GIL: 1,3 s) no le sirve de nada.
    # Si no es el mismo (se canceló la apertura), lo rehace él, sin trabar la ventana. P-225: tampoco si ya recibió esta
    # receta (un STEP abierto lo arma el trabajador con `recalcular_documento`).
    armado = receta is not None and _trabajador is not None and (_trabajador.armo_abierto or _trabajador.receta == receta)
    if armado:
        _trabajador.armo_abierto = False
    # B-914: abierto en la ventana de la caché local: el trabajador la lee él (escribirla acá retiene el GIL)
    # B-2470: uno de otra versión también: el trabajador lo abre de la misma caché en vez de rehacerlo entero de fondo
    ruta = archivo or (str(Path(doc.ruta).resolve()) if not armado and doc is not None
                       and (getattr(doc, "_abierto_de_cache_local", False) or getattr(doc, "calculado_con", None)) else None)
    cache = None if armado or ruta else _cache_para_trabajador(doc)
    try:
        calculo = CalculoPendiente("calentar", {"receta": receta, **({"cache": cache} if cache else {}),
                                                **({"ruta": ruta} if ruta else {}),
                                                **({"mallar": list(MALLAR)} if MALLAR is not None else {})})
    except TareaAislada:
        calculo = None                  # la primera previa lo vuelve a intentar e informa
    if calculo is None or calculo.trabajador is None:
        if calculo is not None:
            calculo.cancelar()
        if cache:
            shutil.rmtree(cache["carpeta"], ignore_errors=True)
        return
    calculo.trabajador.con_cache = bool(cache or ruta) or armado     # REN-04b: lo que cuesta uno nuevo no se midió
    # P-253: el `precalentar` de después de abrir no le manda la caché: lo encuentra armado (o lo ajusta por la memoria
    # por paso). shortcut: si el trabajador no pudo abrir el archivo, ese pedido lo rehace sin caché; lento, pero bien.
    calculo.trabajador.armo_abierto = archivo is not None
    # FL-18: lo que la caché le ahorró; siempre se reasigna (un documento anterior en el mismo trabajador no vale)
    calculo.trabajador.ahorro_cache = (sum(p["duracion"] for p in cache["pasos"])
                                       if cache and all("duracion" in p for p in cache["pasos"]) else None)
    # Cancelada de entrada: su respuesta se tira y el pedido que llegue espera su turno. El plazo es el de una previa, no
    # PACIENCIA_PREVIA: armar un documento grande tarda más de 10 s y sirve igual; uno que se cuelga se cierra a los 900 s.
    calculo.limite = time.monotonic() + TOPE_PREVUELO_PARAMETROS
    reloj = threading.Timer(TOPE_PREVUELO_PARAMETROS, _vencio_previa, (calculo,))
    reloj.daemon = True
    reloj.start()


def costo_reinicio():
    """Segundos que tardó el trabajador vivo en estar listo (arrancar, importar y rehacer el documento, REN-04): lo que
    cuesta cerrarlo y empezar otro. Infinito si todavía no contestó: cortarlo no adelanta nada (FL-1).
    REN-05: con un repuesto despierto, solo lo que el vivo tardó en rehacer el documento (lo que paga el repuesto). Un
    corte gasta el repuesto: hasta que despierte otro (~2 s) vuelve el costo en frío, así que no se corta cada tecla."""
    t = _trabajador
    if t is None or t.arranque is None:
        return math.inf
    base = t.sincronizar if repuesto_despierto() else t.arranque
    if not t.con_cache:
        return base
    # REN-04b/FL-18: con caché el vivo midió menos de lo que tarda uno nuevo (arranca sin ella): se le suma lo que
    # tardaron los pasos cacheados. Sin esa suma (armó al abrir, o la caché no traía duraciones) no se sabe: no se corta.
    return math.inf if t.ahorro_cache is None else base + t.ahorro_cache


def repuesto_despierto():
    """REN-05b: hay un repuesto vivo que ya importó OCP: cortar el cálculo en curso cuesta solo rehacer el documento."""
    r = _repuesto
    return r is not None and r.proceso.poll() is None and (r.carpeta / "despierto").exists()


def _memoria_libre_mb():
    """Memoria disponible del equipo en MB; `None` si no se sabe (entonces no se frena nada)."""
    try:
        if sys.platform == "win32":
            import ctypes

            class _Estado(ctypes.Structure):
                _fields_ = [("largo", ctypes.c_ulong), ("carga", ctypes.c_ulong)] + [(f"_{i}", ctypes.c_ulonglong) for i in range(7)]

            e = _Estado()
            e.largo = ctypes.sizeof(e)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e)):
                return None
            return e._1 / 2 ** 20           # ullAvailPhys (_0 es ullTotalPhys)
        with open("/proc/meminfo", encoding="ascii") as f:
            return next(int(x.split()[1]) / 1024 for x in f if x.startswith("MemAvailable:"))
    except (OSError, StopIteration, ValueError, AttributeError):
        return None


def _trabajador_vivo():
    """El trabajador vivo; si no hay, el repuesto (REN-05: sin pagar arrancar ni importar OCP) o uno nuevo."""
    global _trabajador, _repuesto
    if _trabajador is None or _trabajador.proceso.poll() is not None:
        cerrar_trabajador(repuesto=False)
        repuesto, _repuesto = _repuesto, None
        if repuesto is not None and repuesto.proceso.poll() is None:
            _trabajador = repuesto      # su `arranque` descuenta lo que esperó quieto: sigue siendo lo que cuesta uno nuevo
            # shortcut: si todavía no despertó, sigue con prioridad baja hasta despertar (solo tras un corte por FL-1)
        else:
            if repuesto is not None:
                repuesto.cerrar()       # cayó: el camino de siempre, sin aviso
            _trabajador = _Trabajador()
    return _trabajador


def _abrir_repuesto():
    """Con `_ocupado` tomado y el vivo recién contestado: deja un repuesto arrancando, con prioridad baja hasta que
    despierta (tope de 2 trabajadores: los hijos de una sola tarea, que atienden cuando el trabajador está ocupado, no
    cuentan). Solo desde la previa de la ventana (`CalculoPendiente`): sin ventana no hay cortes y serían 255 MB quietos."""
    global _repuesto
    if _repuesto is not None and _repuesto.proceso.poll() is not None:
        _repuesto.cerrar()
        _repuesto = None
    libre = _memoria_libre_mb()
    if libre is not None and libre < MEMORIA_LIBRE_REPUESTO_MB:
        return                          # sin memoria de sobra, un repuesto quieto (255 MB) quita más de lo que da
    if _repuesto is None and _trabajador is not None and _trabajador.proceso.poll() is None:
        try:
            _repuesto = _Trabajador(repuesto=True)
        except Exception:  # noqa: BLE001 — vía rápida: sin repuesto (disco, temporales) el próximo corte arranca uno nuevo
            pass


def _pedir(tarea, datos, tope, esperar):
    for intento in range(2):
        try:
            return _trabajador_vivo().pedir(tarea, datos, tope, esperar)
        except PedidoPerdido:        # B-418: `pedir` ya lo cerró; una vez más con otro trabajador
            if intento:
                raise
        except TareaAislada as e:
            if isinstance(e, Cancelado):
                cerrar_trabajador(repuesto=False)  # sigue calculando lo cancelado: su respuesta se tomaría por la del próximo
            raise
        except BaseException:        # quedó con un pedido a medias: no sirve para el próximo
            cerrar_trabajador(repuesto=False)
            raise


def _soltar_previa(matar=False):
    """Con `_ocupado` tomado: si la previa en curso se canceló y terminó, tira su respuesta. Con `matar`, si no terminó,
    cierra al trabajador."""
    global _previa_en_curso
    previa = _previa_en_curso
    if previa is None or previa.limite is None:
        return
    if previa.trabajador.termino():
        _previa_en_curso = None
        try:
            previa.trabajador.recoger()
        except (TareaAislada, OSError):        # el error de una previa cancelada no le importa a nadie
            pass
    elif matar or previa.trabajador.perdido():     # B-418: un precalentado o una previa cancelada cuyo pedido no llegó
        cerrar_trabajador(repuesto=False)


def _vencio_previa(previa):
    with _ocupado:
        if _previa_en_curso is previa:
            _soltar_previa(matar=True)


def _esperar_previa_cancelada(esperar, maximo=None):
    """Con `_ocupado` tomado: aceptar en plena previa no pierde el documento vivo, le da tiempo a terminar. `maximo`
    (segundos): pasado ese tiempo deja de esperar, sin cerrar al trabajador, y quien llama sigue por otro camino."""
    inicio = time.monotonic()
    while _previa_en_curso is not None and _previa_en_curso.limite is not None:
        if maximo is not None and time.monotonic() - inicio > maximo:
            return
        _soltar_previa(matar=time.monotonic() > _previa_en_curso.limite)
        if esperar is not None:
            esperar(time.monotonic() - inicio)
        time.sleep(0.02)


class CalculoPendiente:
    """Una previa en proceso aparte: sondear no espera al kernel. La atiende el trabajador con su documento vivo; si otra
    previa lo ocupa, un hijo de una sola tarea, que cancelar mata. Detrás de una previa cancelada, espera su turno."""

    def __init__(self, tarea, datos, tope=TOPE_PREVUELO_PARAMETROS):
        if tarea not in _TAREAS_JSON:
            raise ValueError(f"Tarea aislada desconocida: {tarea}")
        self.tarea, self.datos = tarea, dict(datos, _cwd=os.getcwd())
        self.inicio, self.tope = time.monotonic(), tope
        self.inicio_calculo = self.inicio
        self.proceso = self.trabajador = self.temporal = self.limite = None
        self.reintentada = False
        try:
            previa = _previa_en_curso
            if not self._al_trabajador() and (previa is None or previa.limite is None):
                self._arrancar_hijo()
        except (OSError, TypeError, ValueError) as e:
            self.cancelar()
            raise TareaAislada(f"No pude iniciar la vista previa aparte ({e}).") from e

    def _al_trabajador(self):
        global _previa_en_curso
        if not TRABAJADOR or not _ocupado.acquire(blocking=False):
            return False
        try:
            _soltar_previa()
            if _previa_en_curso is not None:
                return False
            t = _trabajador_vivo()
            try:
                t.enviar(self.tarea, dict(self.datos, _marca=marca_recibida, _tope_mb=TOPE_MEMORIA_TRABAJADOR))
            except ArchivoTrabado:
                return False                    # B-562: la hace un hijo de una sola tarea, en otra carpeta
            self.trabajador, self.proceso, _previa_en_curso = t, t.proceso, self
            return True
        finally:
            _ocupado.release()

    def _arrancar_hijo(self):
        self.temporal = tempfile.TemporaryDirectory(prefix="omnicad_previa_", ignore_cleanup_errors=True)
        self.carpeta = Path(self.temporal.name)
        _escribir_args(self.carpeta, self.datos)
        self.errores = (self.carpeta / "errores.txt").open("wb")
        self.proceso = subprocess.Popen(_comando(self.tarea, self.carpeta), cwd=_RAIZ, bufsize=0,
                                        stdin=subprocess.PIPE, stdout=SALIDA_VIDA,
                                        stderr=self.errores, creationflags=_SIN_VENTANA |
                                        getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0), env=_entorno_hijo())
        self.proceso.stdin.write(b"\n")

    def _termino(self):
        if self.proceso is None and not self._al_trabajador():
            return False
        return self.proceso.poll() is not None if self.trabajador is None else self.trabajador.termino()

    def sondear(self):
        """None mientras calcula; devuelve el JSON terminado o informa el fallo sin tocar el documento."""
        global _previa_en_curso
        if not self._termino():
            if self.trabajador is not None and _previa_en_curso is self and self.trabajador.perdido():
                self.trabajador.motivo_perdido()
                cerrar_trabajador(repuesto=False)
                self.trabajador = self.proceso = None
                self.inicio_calculo = time.monotonic()      # REN-04b: lo perdido no cuenta como lo que tarda el cálculo
                if self.reintentada:             # tampoco el segundo: un hijo de una sola tarea, que lee el pedido de un archivo
                    self._arrancar_hijo()
                self.reintentada = True          # B-418: una vez más con un trabajador nuevo (lo arranca `_termino`)
                return None
            if time.monotonic() - self.inicio > self.tope:
                self.cancelar(ya=True)
                raise TiempoAgotado("La vista previa tardaba demasiado y se cortó")
            return None
        try:
            if self.trabajador is not None:
                if _previa_en_curso is self:
                    _previa_en_curso = None
                resultado = self.trabajador.recoger()
                if _ocupado.acquire(blocking=False):
                    try:
                        _abrir_repuesto()
                    finally:
                        _ocupado.release()
            else:
                self.errores.close()
                if self.proceso.returncode:
                    raise _caida(self.proceso.returncode, _leer_errores(self.carpeta / "errores.txt"))
                resultado = json.loads(reintentar((self.carpeta / "salida.json").read_text, encoding="utf-8"))
        except TareaAislada as e:
            raise TareaAislada(f"No se pudo calcular la vista previa: {e}.") from e
        except (OSError, ValueError) as e:
            raise TareaAislada(f"La vista previa dejó un resultado ilegible ({e}).") from e
        finally:
            self.cancelar()
        if "_fallo" in resultado:
            raise (FalloInterno if resultado.get("_interno") else FalloDelCalculo)(resultado["_fallo"])
        return resultado

    def cancelar(self, ya=False):
        """Deja de esperarla. En el trabajador sigue corriendo y se le da tiempo a terminar; con `ya`, se lo cierra."""
        if self.trabajador is not None:
            if _previa_en_curso is self and ya:
                cerrar_trabajador(repuesto=False, esperar=False)
            elif _previa_en_curso is self and self.limite is None:
                self.limite = time.monotonic() + PACIENCIA_PREVIA
                reloj = threading.Timer(PACIENCIA_PREVIA, _vencio_previa, (self,))
                reloj.daemon = True
                reloj.start()
            return
        if self.proceso is not None and self.proceso.poll() is None:
            self.proceso.kill()
            self.proceso.wait()
        if self.proceso is not None:
            _cerrar_tuberias(self.proceso)
        if hasattr(self, "errores"):
            self.errores.close()
        if self.temporal is not None:
            self.temporal.cleanup()


def _ejecutar(comando, tope, esperar):
    """`subprocess.run`; con `esperar` corre en un hilo y el que llama la invoca cada 50 ms (sin Qt acá)."""
    procesos, cortado = [], threading.Event()    # FL-25: el Popen en curso; si `esperar` corta (Cancelado), se lo mata

    def correr():
        lectura, escritura = os.pipe()
        # run() cerraría stdin=PIPE al comunicar: esta tubería vive hasta que termina la espera.
        with os.fdopen(lectura, "rb") as entrada, os.fdopen(escritura, "wb", buffering=0) as aviso:
            aviso.write(b"\n")
            if esperar is None:
                return subprocess.run(comando, cwd=_RAIZ, stdin=entrada, capture_output=True, timeout=tope,
                                      creationflags=_SIN_VENTANA, check=False, env=_entorno_hijo())
            with subprocess.Popen(comando, cwd=_RAIZ, stdin=entrada, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  creationflags=_SIN_VENTANA, env=_entorno_hijo()) as hijo:
                procesos.append(hijo)
                if cortado.is_set():        # se cortó antes de que el hijo existiera
                    hijo.kill()
                try:
                    salida, errores = hijo.communicate(timeout=tope)
                except BaseException:       # el tope (el que llama lo informa) o el kill de abajo: no queda zombi
                    hijo.kill()
                    hijo.communicate()
                    raise
                return subprocess.CompletedProcess(comando, hijo.returncode, salida, errores)

    if esperar is None:
        return correr()
    salida = []

    def trabajo():
        try:
            salida.append(correr())
        except BaseException as e:      # se relanza en el hilo que espera
            salida.append(e)

    hilo, inicio = threading.Thread(target=trabajo, daemon=True), time.monotonic()
    hilo.start()
    while hilo.is_alive():
        hilo.join(0.05)
        try:
            esperar(time.monotonic() - inicio)
        except BaseException:           # Cancelado: el hijo no sigue gastando CPU para nadie
            cortado.set()
            for hijo in procesos:
                hijo.kill()
            raise
    if isinstance(salida[0], BaseException):
        raise salida[0]
    return salida[0]


def _caida(codigo, errores):
    """La excepción de un hijo que terminó sin resultado. `errores`: lo que dejó en stderr."""
    if b"Timeout (0:" in (errores or b""):       # lo escribe el reloj de `intercambio._con_plazo` antes de salir
        return LecturaColgada("el lector no terminó de leerlo y se cortó")
    # 0xC0000017: STATUS_NO_MEMORY de Windows. Un -9 de Linux no dice por qué lo mataron.
    if codigo == 0xC0000017 or any(t in (errores or b"") for t in (b"MemoryError", b"OutOfMemory", b"bad_alloc")):
        return SinMemoria("el proceso aparte se quedó sin memoria")
    if codigo < 0 or codigo >= 0x80000000:
        # B-48: caída nativa del kernel (p. ej. 0xC0000005 en TKernel). Acá llega como error en español
        # y la app sigue viva; sin el proceso aparte mataba a todo el programa.
        return CaidaNativa(f"el kernel cayó por un error nativo (código {codigo:#x}) dentro "
                           "del proceso aparte; OmniCAD sigue andando")
    ultima = (errores or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or ["sin detalle"]
    if ultima[0].startswith("PermissionError"):      # B-562: el hijo no pudo con un archivo trabado
        return ArchivoTrabado()
    return TareaAislada(f"el proceso aparte falló ({ultima[0][:200]})")


def _correr(tarea, tope, args, forma=None, esperar=None):
    if tope <= 0:
        raise TiempoAgotado("no quedó tiempo para correrla")
    with tempfile.TemporaryDirectory(prefix="omnicad_tarea_", ignore_cleanup_errors=True) as tmp:   # en Windows el hijo
        # recién muerto puede tardar en soltar el archivo: borrar la carpeta no tiene que tumbar la revisión
        carpeta = Path(tmp)
        try:
            if forma is not None:
                intercambio.escribir_brep_binario(forma, carpeta / "forma.brep")
            _escribir_args(carpeta, args)
            hijo = _ejecutar(_comando(tarea, carpeta), tope + ARRANQUE_HIJO, esperar)
        except subprocess.TimeoutExpired:         # run() ya mató al hijo
            raise TiempoAgotado(f"pasó de {tope:.3g} s y se cortó".replace(".", ",")) from None
        except (OSError, TypeError, ValueError, intercambio.ErrorGeometria) as e:
            raise TareaAislada(f"no pudo arrancar el proceso aparte ({e})") from e
        salida = carpeta / "salida.json"
        if hijo.returncode != 0 or not salida.is_file():
            raise _caida(hijo.returncode, hijo.stderr)
        try:
            resultado = json.loads(reintentar(salida.read_text, encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise TareaAislada(f"el proceso aparte dejó un resultado ilegible ({e})") from e
        if isinstance(resultado, dict) and "_fallo" in resultado:      # B-1007: una tarea puede devolver None
            raise TareaAislada(f"el proceso aparte falló ({resultado['_fallo']})")
        return resultado


if __name__ == "__main__":
    atarse_al_padre()
    sys.exit(principal(sys.argv[1:]))
