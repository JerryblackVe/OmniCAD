# -*- coding: utf-8 -*-
"""
Sesión de trabajo de la API: el documento activo y cómo se modifica.

`Sesion(documento=None)` crea un documento nuevo o envuelve uno existente (el de la ventana, en el modo
en vivo). Las herramientas con `modifica=True` corren dentro de `transaccion()`:
  - son UN paso de deshacer aunque por dentro toquen el documento varias veces;
  - son atómicas: si fallan, o si algún paso del timeline queda en "error" que antes no lo estaba, el
    documento vuelve exactamente a como estaba (operaciones, parámetros, espacios, deshacer y rehacer);
  - lo que escriban en `doc.espacios` (dibujo, render, guiones de animación) entra en esa misma
    transacción: un cambio es UN paso de deshacer y avisa por `al_cambiar_espacios` (lo arma el puente
    en vivo para que la ventana relea su copia);
  - los pasos que quedan con "aviso" nuevo se informan en `avisos` sin deshacer nada.
"""
import atexit
import copy
import json
import logging
import time
from contextlib import contextmanager
from pathlib import Path

from ..io_archivos import abrir_externo, proyecto
from ..timeline.documento import _LIMITE_DESHACER, Documento
from ..timeline.entidades import aviso_contorno_fuera
from .errores import ErrorAPI, desde_mensaje, error, cercanos

log = logging.getLogger(__name__)
atexit.register(proyecto.esperar_autoguardado)    # B-509: un CLI que termina no corta la copia que se está escribiendo


class Sesion:
    def __init__(self, documento=None, autoguardado=False):
        self.doc = documento if documento is not None else Documento()
        self.avisos = []
        self._llamadas = 0       # llamadas en curso de registro.llamar (más de una: anidadas, p. ej. execute_code)
        self.al_deshacer = None           # lo arma el puente en vivo: la ventana deshace/rehace con `_deshacer_doc` (B-766)
        self.al_cambiar_espacios = None   # lo arma el puente en vivo: la ventana vuelve a leer doc.espacios
        self.al_avanzar = None            # lo arma el servidor MCP en cada llamada (B-2499): (hecho, total, texto)
        self.recargar_plugin = None       # lo arma la ventana (P-407): recarga y rehace sus menús y pestañas
        self.preguntar_al_usuario = None  # lo arma la ventana (P-509): (texto, opciones, defecto) → opción o None
        self.respuestas_plugins = {}      # P-509: pregunta → respuesta que dejó el agente (`answer_plugin_questions`)
        self.tolerar_errores = False      # ver `transaccion`
        self.renders = []                 # lo hecho con `render_image` en esta sesión (`list_render_gallery`)
        # B-509: copia de recuperación como la ventana. La prenden el servidor MCP y el CLI; apagada en las sesiones
        # que la ventana arma sobre su propio documento (ella ya autoguarda) y en las de vista previa.
        self.autoguardado = autoguardado
        self._ultimo_autoguardado = None
        if autoguardado:          # sesión real de MCP o CLI (no las de prueba): rige la preferencia guardada (H-68)
            from .herramientas_preferencias import _ajustes, _valor
            Documento.parametros_de_pasos = _valor(_ajustes(), "modelo/parametros_pasos")

    def autoguardar_si_toca(self):
        """Autoguardado (B-509): misma carpeta e intervalo (`general/autoguardado_min`) que la ventana. Lo llama
        `registro.llamar` después de cada transacción, fuera de ella: el primer cambio se copia enseguida y después
        como mucho una vez por intervalo. El ZIP se escribe en un hilo; un error se anota y no hace fallar la llamada."""
        # shortcut: copia solo al terminar una llamada; si el agente queda quieto, lo hecho tras la última copia espera
        # a la próxima llamada (pierde hasta un intervalo). Un temporizador leería el documento a mitad de una llamada (B-16).
        if not self.autoguardado or not self.doc.modificado:
            return
        ahora = time.monotonic()
        if self._ultimo_autoguardado is not None and ahora - self._ultimo_autoguardado < _intervalo_autoguardado():
            return
        self._ultimo_autoguardado = ahora
        try:
            proyecto.autoguardar_en_hilo(self.doc, _al_autoguardar)
        except Exception as e:  # noqa: BLE001 — una copia de seguridad nunca hace fallar la herramienta que salió bien
            log.warning("No se pudo autoguardar: %s", e)

    @property
    def ruta(self):
        return self.doc.ruta

    def avisar(self, texto):
        self.avisos.append(str(texto))

    def informar_avance(self, hecho, total, texto):
        """Avance de una herramienta larga, si alguien lo escucha. Las anidadas (`execute_code`) no informan: su cuenta
        volvería a empezar y el protocolo exige que el avance solo crezca."""
        if self.al_avanzar is not None and self._llamadas <= 1:
            self.al_avanzar(hecho, total, texto)

    # ------------------------------------------------------------ archivo
    def reemplazar_doc(self, doc):
        """Pone `doc` en lugar del actual, que se cierra (evento «documento_cerrado» de los plugins)."""
        anterior, self.doc = self.doc, doc
        if anterior is not doc:
            anterior.cerrar()

    def nuevo(self, nombre="Sin título"):
        doc = Documento()
        doc.nombre = nombre
        self.reemplazar_doc(doc)
        return doc

    def abrir(self, ruta, unidades="mm"):
        """Proyecto .omnicad/.fclone, o un archivo de otro programa (STEP, IGES, mallas, DXF, .f3d/.f3z: ver
        `io_archivos.abrir_externo`) como documento nuevo sin ruta; sus avisos van a `avisos`."""
        ruta = Path(ruta)
        if not ruta.is_file():
            raise error("FILE_NOT_FOUND", f"No existe el archivo: {ruta}")
        esperar = self.doc.al_esperar     # B-337: en vivo, la ventana sigue atendiendo mientras calcula el proceso aparte
        if abrir_externo.es_externo(ruta):
            doc, avisos = abrir_externo.documento_desde_archivo(ruta, unidades, esperar=esperar)
            self.reemplazar_doc(doc)
            for aviso in avisos:
                self.avisar(aviso)
        elif ruta.suffix.lower() not in proyecto.EXTENSIONES:
            raise error("UNSUPPORTED_FILE_TYPE", f"Formato no soportado: {ruta.suffix or '(sin extensión)'}.")
        else:
            self.reemplazar_doc(proyecto.abrir(ruta, esperar))
        return self.doc

    def guardar(self, ruta=None, sobrescribir=False, crear_carpetas=False):
        """Guarda el proyecto. Sin ruta (o vacía), en su archivo actual. No pisa un archivo existente distinto del
        actual salvo `sobrescribir`. Con `crear_carpetas` crea las carpetas que falten (y las borra si al final no se
        pudo guardar); sin él, una carpeta inexistente es FILE_NOT_FOUND."""
        if ruta is None or not str(ruta).strip():
            if not self.doc.ruta:
                raise error("MISSING_PATH", "El documento todavía no se guardó: falta la ruta.")
            ruta = self.doc.ruta
        ruta = Path(ruta)
        if ruta.name in ("", ".."):                           # «.», «..», «C:/»: sin nombre de archivo
            raise error("INVALID_ARGUMENTS", f"La ruta «{ruta}» no tiene nombre de archivo.",
                        "Pasá la ruta completa del proyecto, p. ej. C:/piezas/soporte.omnicad.")
        if ruta.suffix.lower() not in proyecto.EXTENSIONES:   # igual que proyecto.guardar
            ruta = ruta.with_suffix(proyecto.EXTENSION)
        actual = Path(self.doc.ruta).resolve() if self.doc.ruta else None
        if ruta.exists() and ruta.resolve() != actual and not sobrescribir:
            raise error("FILE_EXISTS", f"Ya existe el archivo: {ruta}")
        nuevas = crear_carpeta(ruta.parent) if crear_carpetas else []
        if not ruta.parent.is_dir():
            raise error("FILE_NOT_FOUND", f"No existe la carpeta: {ruta.parent}",
                        "save_document crea las carpetas que faltan con create_folders=true.")
        # Como en Fusion, el documento toma el nombre del archivo. Se pone ANTES de escribir para que el manifiesto
        # guarde el mismo nombre que ve la sesión (si no, al reabrir con la API volvía el nombre viejo).
        nombre_anterior, self.doc.nombre = self.doc.nombre, ruta.stem
        copia_anterior = proyecto.ruta_autoguardado(self.doc) if self.autoguardado else None
        try:
            final = proyecto.guardar(self.doc, ruta, self._miniatura())
        except BaseException:
            self.doc.nombre = nombre_anterior
            borrar_carpetas(nuevas)
            raise
        self.doc.ruta = str(final)
        self.doc.modificado = False
        if copia_anterior is not None:     # B-509: guardado, las copias (la de antes y la de la ruta nueva) ya no valen
            proyecto.borrar_autoguardado(self.doc)        # espera la que se está escribiendo
            try:
                copia_anterior.unlink(missing_ok=True)
            except OSError as e:                          # bloqueada: no hace fallar un guardado que salió bien
                log.warning("No se pudo borrar el autoguardado %s: %s", copia_anterior, e)
            self._ultimo_autoguardado = None              # el próximo cambio se copia enseguida
        if nuevas:
            self.avisar(f"Se creó la carpeta {ruta.parent}.")
        return final

    def _miniatura(self):
        """PNG de 256 px (vista guardada o iso) para `miniatura.png`: la que muestra el Explorador de Windows (H-112).
        Sin cuerpos no hay miniatura; si el render falla se guarda igual, sin ella."""
        from .herramientas_inspeccion import PIXELES, get_viewport_image
        marca = PIXELES.set(256 * 256)  # B-574: sin supermuestreo; la de 512 px tardaba 0,5 s de cada guardado
        try:
            return get_viewport_image(self, width=256, height=256)["image"].png
        except ErrorAPI as e:
            if e.error_kind != "NOTHING_TO_RENDER":
                log.warning("No se pudo dibujar la miniatura del proyecto: %s", e)
        except Exception:                      # la miniatura nunca impide guardar
            log.exception("No se pudo dibujar la miniatura del proyecto")
        finally:
            PIXELES.reset(marca)
        return None

    # ------------------------------------------------------------ búsqueda por id o nombre
    def paso(self, ref):
        """Operación del timeline por id o por nombre (sin distinguir mayúsculas)."""
        ops = self.doc.operaciones
        return _buscar(ref, ops, lambda o: o.id, lambda o: o.nombre, "paso", "FEATURE_NOT_FOUND")

    def nombre_cuerpo(self, cuerpo):
        """Nombre visible: el renombrado en el navegador o el que le dio la operación."""
        return self.doc.propiedad(cuerpo.id, "nombre") or cuerpo.nombre

    def cuerpo(self, ref):
        """Cuerpo al final del timeline por id o por nombre (sin distinguir mayúsculas)."""
        cuerpos = list(self.doc.estado_final.cuerpos.values())
        return _buscar(ref, cuerpos, lambda c: c.id, self.nombre_cuerpo, "cuerpo", "BODY_NOT_FOUND")

    def cuerpos_de_pasos(self, pasos):
        """Ids de los cuerpos (al final del timeline) que crearon esos pasos (ids o nombres)."""
        ids = {self.paso(p).id for p in pasos}
        cuerpos = [c.id for c in self.doc.estado_final.cuerpos.values() if c.op_id in ids]
        if not cuerpos:
            raise error("BODY_NOT_FOUND", "Esos pasos no crearon ningún cuerpo que siga vivo.",
                        "get_timeline muestra qué crea cada paso.")
        return cuerpos

    # ------------------------------------------------------------ transacción
    def _estados_pasos(self):
        return {o.id: (r.estado, r.mensaje) for o, r in zip(self.doc.operaciones, self.doc.resultados, strict=False)}

    @contextmanager
    def transaccion(self):
        doc = self.doc
        self.tolerar_errores = False       # una herramienta lo prende dentro de su llamada para dejar pasos en rojo
        doc.completar_referencias()        # REF-3: antes de la foto, o deshacer volvería a las referencias sin completar
        antes = json.dumps(doc.a_dict())
        pila, pila_rehacer, modificado = list(doc._deshacer), list(doc._rehacer), doc.modificado
        unidades = dict(doc.unidades)    # no entran en deshacer (set_document_units): se restauran a mano
        espacios = copy.deepcopy(doc.espacios)   # _cargar los restaura; sin paso de deshacer, a mano (MCP-0b)
        contador = doc._contador         # una llamada que falla no gasta números de id (la receta queda idéntica)
        previos = self._estados_pasos()
        bocetos = dict(doc.estado_final.bocetos)     # H79: cómo estaban, para avisar de un contorno que nadie toma
        pasos_antes = {o.id: o for o in doc.operaciones}
        foto = doc._foto()
        try:
            doc._transacciones += 1     # B-897: la ventana puede diferir también el 2.º cambio de esta llamada
            try:
                yield
            finally:
                doc._transacciones -= 1
            if self.doc is not doc:          # la herramienta cambió de documento (nuevo / abrir)
                return
            nuevos = [(o, r) for o, r in zip(doc.operaciones, doc.resultados, strict=False)
                      if previos.get(o.id) != (r.estado, r.mensaje)]
            rotos = [(o, r) for o, r in nuevos if r.estado == "error" and previos.get(o.id, ("",))[0] != "error"]
            if rotos and self.tolerar_errores:       # la herramienta lo pidió (suprimir varios): quedan en rojo y se avisan
                for o, r in rotos:
                    self.avisar(f"{o.nombre} ({o.id}) quedó con error: {r.mensaje}")
                rotos = []
            if rotos:
                o, r = rotos[0]
                otros = f" También fallaron: {', '.join(x.nombre for x, _r in rotos[1:])}." if rotos[1:] else ""
                e = desde_mensaje(r.mensaje, f"El paso «{o.nombre}» ({o.id}) falló y se deshizo (el documento quedó como estaba): ")
                e.mensaje += otros
                raise e
            for o, r in nuevos:
                if r.estado == "aviso":
                    self.avisar(f"{o.nombre} ({o.id}): {r.mensaje}")
            for o in doc.operaciones:    # H79: solo el boceto que esta llamada editó, no el que cambió al recalcular
                br = doc.estado_final.bocetos.get(o.id)
                if br is not None and o.id in bocetos and pasos_antes.get(o.id, o) is not o and (
                        aviso := aviso_contorno_fuera(doc.operaciones, bocetos[o.id], br)):
                    self.avisar(aviso)
            if doc._deshacer != pila or doc.espacios != espacios:   # varios cambios internos → un solo paso
                doc._deshacer[:] = (pila + [antes])[-_LIMITE_DESHACER:]
            if doc.espacios != espacios:    # una herramienta escribió los espacios (guiones, dibujo, render)
                doc.modificado = True
                if self.al_cambiar_espacios is not None:
                    self.al_cambiar_espacios()
        except BaseException:
            if self.doc is doc and doc._deshacer != pila:
                # B-2578: volver atrás nunca se difiere: un `CalculoDiferido` acá dejaba el cambio a medias y sin agrupar
                diferir, doc.diferir_calculo = doc.diferir_calculo, False
                try:
                    if not doc._volver_a_foto(foto, antes):      # B-331: sin recalcular todo de nuevo
                        doc._cargar(json.loads(antes))
                finally:
                    doc.diferir_calculo = diferir
                doc._deshacer[:], doc._rehacer[:] = pila, pila_rehacer
                doc.modificado = modificado
                from .. import sdk
                sdk.emitir("cambio_deshecho", doc, None)    # P-408: los plugins retiran lo que avisaron durante la llamada
            if self.doc is doc and doc.espacios != espacios:   # falló sin paso de deshacer: se restauran igual
                doc.espacios = espacios
                doc.modificado = modificado
                doc._notificar()
            if self.doc is doc and doc.unidades != unidades:
                doc.unidades = unidades
                doc.modificado = modificado
                doc._notificar()
            if self.doc is doc:
                doc._contador = contador
            raise


def _intervalo_autoguardado():
    """Segundos entre copias: la preferencia de la ventana (Preferencias › General), leída en cada uso."""
    from .herramientas_preferencias import _ajustes, _valor
    return _valor(_ajustes(), "general/autoguardado_min") * 60


def _al_autoguardar(destino, error):
    """Corre en el hilo del autoguardado: no hay a quién avisar en la llamada (ya terminó), queda en el registro."""
    if error is not None:
        log.warning("No se pudo autoguardar %s: %s", destino, error)


def crear_carpeta(carpeta):
    """Crea `carpeta` y las que falten arriba. Devuelve las que creó, de la de más arriba a la de más abajo (para
    borrarlas si después la escritura falla). Un archivo en el camino o sin permiso: FILE_ERROR o PERMISSION_DENIED."""
    carpeta, faltan = Path(carpeta), []
    p = carpeta
    while not p.exists() and p.parent != p:
        faltan.append(p)
        p = p.parent
    faltan.reverse()
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        borrar_carpetas([f for f in faltan if f.is_dir()])
        raise error("PERMISSION_DENIED" if isinstance(e, PermissionError) else "FILE_ERROR",
                    f"No se pudo crear la carpeta {carpeta}: {e.strerror or e}") from None
    return faltan


def borrar_carpetas(carpetas):
    """Borra (de la más profunda a la de más arriba) las carpetas que creó `crear_carpeta`, si quedaron vacías."""
    for c in reversed(carpetas):
        try:
            c.rmdir()
        except OSError:
            pass


def _buscar(ref, elementos, id_de, nombre_de, que, error_kind):
    ref = str(ref).strip()
    for x in elementos:
        if id_de(x) == ref:
            return x
    clave = ref.casefold()
    hallados = [x for x in elementos if str(nombre_de(x)).casefold() == clave]
    if len(hallados) == 1:
        return hallados[0]
    if hallados:
        raise error("AMBIGUOUS_REFERENCE", f"Hay {len(hallados)} {que}s llamados «{ref}»: "
                    + ", ".join(id_de(x) for x in hallados) + ".")
    opciones = [id_de(x) for x in elementos] + [nombre_de(x) for x in elementos]
    parecidos = cercanos(ref, opciones, n=3, cutoff=0.5)
    raise error(error_kind, f"No existe el {que} '{ref}'.",
                *([f"¿Quisiste decir: {', '.join(parecidos)}?"] if parecidos else []))
