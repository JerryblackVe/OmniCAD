# -*- coding: utf-8 -*-
"""
Puente para agentes IA (MCP en vivo): un agente ve y controla la app ABIERTA con las mismas herramientas de
`omnicad.api` que usa sin ventana. Protocolo y descubrimiento: `api/protocolo_puente.py`.

Decisiones:
  - `QTcpServer` SOLO en 127.0.0.1, dentro del bucle de eventos de Qt: sin hilos. Cada pedido corre entero en
    el hilo de la interfaz, así que nunca toca el documento al mismo tiempo que el usuario.
  - Token aleatorio (`secrets`) por arranque, en `puente.json` (carpeta del usuario). Token malo → UNAUTHORIZED y
    la conexión se cierra.
  - Las herramientas que MODIFICAN se rechazan con APP_BUSY si el usuario tiene un comando abierto, edita un
    boceto, está eligiendo un plano o hay un diálogo modal. Las que solo leen funcionan siempre.
  - `new_document` / `open_document`: si la ventana tiene cambios sin guardar → UNSAVED_CHANGES (no se
    descarta nada), salvo discard=true; si no, la ventana pasa a mostrar el documento nuevo. La regla es de las
    herramientas (`api/herramientas_documento.py`): vale igual sin ventana.
  - `execute_code` en vivo: NO se permite salvo la preferencia `general/puente_codigo`. Corre Python en el
    hilo de la interfaz; mientras corre, un diálogo modal «Ejecutando código del agente…» mantiene la ventana
    viva: el vigía del plazo consulta un latido cada ~0,1 s que procesa eventos de Qt (la ventana repinta y
    responde) y su botón Cancelar corta el código con CODE_CANCELLED; el documento vuelve atrás en los dos
    cortes. También se corta al vencer su `timeout` (como mucho PLAZO_MAXIMO_CODIGO, menos que la espera del
    cliente). Un pedido que llega mientras corre queda en la cola y se atiende recién al terminar (no se
    atiende adentro del latido). Sin ventana (servidor MCP --modo sin_ventana) no tiene ese riesgo.
  - Las herramientas del grupo `dev` no corren en vivo: son del servidor MCP (pytest, capturas…).
"""
import json
import os
import secrets
import time
from collections import deque
from functools import partial
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QObject, Qt, Signal
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtWidgets import QApplication, QLabel, QProgressDialog
from shiboken6 import isValid

from .. import VERSION, api
from ..api import protocolo_puente as proto
from ..api.errores import error
from ..io_archivos import proyecto
from ..restricciones.boceto_entidades import avisos_en_mm
from . import basura, temas

TOPE_AVANCE_SIN_LEER = 64 * 1024   # bytes: con más que esto en cola, el cliente no lee y los avances se saltean
PLAZO_MAXIMO_CODIGO = 100.0   # s: execute_code en vivo; menos que puente_cliente.TIEMPO_RESPUESTA



def conectar_sesion(sesion, ventana):
    """Lo que la ventana le presta a una sesión de la API (elegir, capturar, vistas, pestañas, espacios…). Lo usan el
    puente de agentes y las acciones de plugin (P-400)."""
    sesion.seleccionar_cuerpos = getattr(ventana, "seleccionar_cuerpos", None)
    sesion.mostrar_elementos = getattr(ventana, "mostrar_elementos", None)
    sesion.inspeccion_limpia = getattr(ventana, "inspeccion_limpia", None)      # P-477
    sesion.vista_boceto = getattr(ventana, "vista_boceto", None)
    sesion.vista_calcomania = getattr(ventana, "vista_calcomania", None)
    sesion.render_por_placa = getattr(ventana, "render_por_placa", None)      # P-663
    sesion.galeria_render = getattr(ventana, "galeria_render", None)
    sesion.buscar_en_ventana = getattr(ventana, "buscar_en_ventana", None)
    sesion.capturar_visor = getattr(ventana, "capturar_visor", None)
    sesion.leer_camara = getattr(ventana, "leer_camara", None)      # P-428
    sesion.poner_camara = getattr(ventana, "poner_camara", None)
    sesion.leer_seleccion = getattr(ventana, "leer_seleccion", None)
    sesion.seleccionar_entidades = getattr(ventana, "seleccionar_entidades", None)
    for nombre in ("listar_pestanas", "abrir_pestana", "cambiar_pestana", "cerrar_pestana", "mostrar_inicio"):    # P-255
        setattr(sesion, nombre, getattr(ventana, nombre, None))
    sesion.al_cambiar_espacios = getattr(ventana, "releer_espacios", None)
    sesion.al_deshacer = getattr(ventana, "_deshacer_doc", None)
    sesion.recargar_plugin = getattr(ventana, "recargar_plugin", None)
    sesion.preguntar_al_usuario = getattr(ventana, "preguntar_plugin", None)      # P-509
    sesion.configurar_registro = lambda activo: ventana.registro_uso.configurar(activo)
    sesion.aplicar_ajustes_registro = lambda opciones: ventana.registro_uso.aplicar_ajustes(opciones)
    sesion.registrar_marca = lambda label: ventana.registro_uso.marcar(label=label)
    sesion.seleccionar_objetos_vectoriales = partial(PuenteAgentes._seleccionar_objetos_vectoriales,
                                                   SimpleNamespace(sesion=sesion, ventana=ventana))


class PuenteAgentes(QObject):
    """Servidor local del modo en vivo. `ventana`: la `VentanaPrincipal` (su `doc` cambia con el tiempo).
    `archivo`: dónde escribir el puente.json (por defecto `protocolo_puente.ruta_info()`)."""

    conectados_cambio = Signal(int)

    def __init__(self, ventana, archivo=None):
        super().__init__(ventana)
        self.ventana = ventana
        self.archivo = archivo or proto.ruta_info()
        self.servidor = None
        self.puerto = None
        self.token = None
        self.sesion = api.Sesion(ventana.doc)
        conectar_sesion(self.sesion, ventana)
        self.sesion.motivo_ocupado = self.motivo_ocupado
        self._conexiones = {}               # socket → {"buffer": bytearray, "autenticado": bool, "cerrando": bool}
        self._cola = deque()                # (socket, línea) pendientes: se atienden de a uno, sin reentrar
        self._atendiendo = False
        # El Asistente en modo suscripción (ui/asistente.py): filtro(herramienta, args) → None si pasa, o el dict de
        # error con el que se rechaza (modo, o la persona no aprobó la tarjeta Aplicar). None = todas pasan.
        self.filtro = None
        self.indicador = None
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.detener)

    # ------------------------------------------------------------ encendido
    def _seleccionar_objetos_vectoriales(self, ids, modo, sketch=None):
        editor = getattr(self.ventana, "modo_boceto", None)
        if editor is None or not editor.activo:
            from ..api.herramientas_boceto import op_boceto
            op = op_boceto(self.sesion, sketch)
            return self.ventana.vectores.seleccionar(op.id, ids, modo)
        lz = editor.lienzo
        if any(i not in lz.b.objetos for i in ids):
            raise error("ENTITY_NOT_FOUND", "Uno de los objetos no existe en el boceto abierto.")
        from ..restricciones.objetos import unidades
        piezas = {i for lista in unidades(lz.b).values() for i in lista}
        if any(i not in piezas for i in ids):
            raise error("INVALID_ARGUMENTS", "Seleccioná el SVG, el DXF, el texto o el grupo completo, no una pieza interna.")
        if any(lz.b.objetos[i]["bloqueado"] or not lz.b.objetos[i]["visible"] for i in ids):
            raise error("INVALID_ARGUMENTS", "Mostrá y desbloqueá esos objetos antes de seleccionarlos.")
        actuales = lz.objetos.seleccion()
        lz.seleccion = (list(dict.fromkeys(actuales + ids)) if modo == "add" else
                        [i for i in actuales if i not in ids] if modo == "remove" else list(dict.fromkeys(ids)))
        lz.objetos.modo_perfiles = False
        lz.perfiles_sel = []
        lz._notificar_seleccion()
        lz.update()
        return {"objects": lz.seleccion, "count": len(lz.seleccion)}

    @property
    def activo(self):
        return self.servidor is not None and self.servidor.isListening()

    @property
    def conectados(self):
        return sum(1 for c in self._conexiones.values() if c["autenticado"])

    def iniciar(self, puerto=proto.PUERTO_POR_DEFECTO):
        """Escucha en 127.0.0.1 (el puerto pedido o uno de los 10 siguientes) y escribe puente.json."""
        if self.activo:
            return True
        servidor = QTcpServer(self)
        for p in range(puerto, puerto + proto.PUERTOS_EXTRA + 1):
            if servidor.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), p):
                break
        else:
            servidor.deleteLater()
            return False
        servidor.newConnection.connect(self._nueva_conexion)
        self.servidor, self.puerto, self.token = servidor, servidor.serverPort(), secrets.token_urlsafe(32)
        try:
            proto.escribir_info(self.archivo, {"port": self.puerto, "token": self.token, "pid": os.getpid(),
                                               "version": VERSION, "protocol": proto.PROTOCOLO})
        except OSError:
            self.detener()
            return False
        self._actualizar_indicador()
        return True

    def detener(self):
        """Cierra las conexiones, deja de escuchar y borra puente.json (si sigue siendo el nuestro)."""
        for socket in list(self._conexiones):
            self._cerrar(socket)
        self._conexiones.clear()
        self._cola.clear()
        if self.servidor is not None:
            self.servidor.close()
            self.servidor.deleteLater()
            self.servidor = None
        if self.token is not None:
            proto.borrar_info(self.archivo, self.token)
        self.puerto = self.token = None
        self._actualizar_indicador()

    # ------------------------------------------------------------ estado de la ventana
    def motivo_ocupado(self):
        """Texto de por qué la app no acepta cambios ahora (o None si los acepta)."""
        v = self.ventana
        if v.panel is not None:
            titulo = getattr(getattr(v.panel, "comando", None), "TITULO", "") or "un comando"
            return f"el usuario está usando el comando «{titulo}»"
        if v.modo_boceto.activo:
            return "el usuario está editando un boceto"
        if v._eleccion is not None:
            return "el usuario está eligiendo un plano en la vista"
        modal = QApplication.activeModalWidget()
        if modal is not None:
            return f"hay un diálogo abierto en OmniCAD («{modal.windowTitle() or 'sin título'}»)"
        return None

    def estado(self):
        doc = self.ventana.doc
        motivo = self.motivo_ocupado()
        return {"app": "OmniCAD", "version": VERSION, "protocol": proto.PROTOCOLO, "pid": os.getpid(),
                "port": self.puerto, "document": doc.nombre, "path": doc.ruta, "modified": doc.modificado,
                "bodies": len(doc.estado_final.cuerpos), "timeline_steps": len(doc.operaciones),
                "busy": motivo is not None, "busy_reason": motivo,
                "command_open": self.ventana.panel is not None, "sketch_open": self.ventana.modo_boceto.activo,
                "execute_code_allowed": self.permite_codigo(), "agents_connected": self.conectados}

    def permite_codigo(self):
        return bool(self.ventana.prefs["general/puente_codigo"])

    # ------------------------------------------------------------ conexiones
    def _nueva_conexion(self):
        while self.servidor is not None and self.servidor.hasPendingConnections():
            socket = self.servidor.nextPendingConnection()
            self._conexiones[socket] = {"buffer": bytearray(), "autenticado": False, "cerrando": False}
            socket.readyRead.connect(lambda s=socket: self._leer(s))
            socket.disconnected.connect(lambda s=socket: self._desconectado(s))

    def _desconectado(self, socket):
        if socket in self._conexiones:
            self._descartar(socket)

    def _descartar(self, socket):
        """Saca la conexión de un socket y pide borrarlo si su objeto C++ todavía existe. B-839: nunca
        tira — el objeto puede haber muerto antes (deleteLater procesado por el processEvents del
        mallado en hilo o del latido de execute_code) y el wrapper Python seguir en `_conexiones`."""
        self._conexiones.pop(socket, None)
        self._actualizar_indicador()
        try:
            socket.deleteLater()
        except RuntimeError:              # el objeto de Qt ya no existe
            pass

    def _cerrar(self, socket):
        datos = self._conexiones.get(socket)
        if datos is not None:
            datos["cerrando"] = True
        try:
            socket.disconnectFromHost()       # manda lo pendiente (p. ej. la respuesta UNAUTHORIZED) y cierra
        except RuntimeError:                  # el objeto de Qt ya no existe
            pass

    def _leer(self, socket):
        datos = self._conexiones.get(socket)
        if datos is not None and not isValid(socket):     # B-839: el objeto C++ ya se borró
            self._descartar(socket)
            return
        if datos is None or datos["cerrando"]:
            return
        datos["buffer"] += bytes(socket.readAll())
        while b"\n" in datos["buffer"]:
            linea, _, resto = bytes(datos["buffer"]).partition(b"\n")
            datos["buffer"] = bytearray(resto)
            if linea.strip():
                self._cola.append((socket, linea))
        if len(datos["buffer"]) > proto.LINEA_MAXIMA:
            self._responder(socket, {"id": None, **error("INVALID_REQUEST", "La línea supera el tamaño máximo.").a_dict()})
            self._cerrar(socket)
            return
        self._atender_cola()

    def _atender_cola(self):
        if self._atendiendo:                  # un diálogo o processEvents dentro de una herramienta: sin reentrar
            return
        self._atendiendo = True
        try:
            while self._cola:
                socket, linea = self._cola.popleft()
                datos = self._conexiones.get(socket)
                if datos is None or datos["cerrando"]:
                    continue
                if not isValid(socket):      # B-839: no atiende el pedido de un objeto ya borrado
                    self._descartar(socket)
                    continue
                respuesta = self._atender(datos, linea, socket)
                if not self._responder(socket, respuesta):   # B-839: cierre limpio, sin dejar al cliente colgado
                    self._descartar(socket)
                    continue
                if respuesta.get("error_kind") == "UNAUTHORIZED":
                    self._cerrar(socket)      # después de mandar la respuesta: disconnectFromHost la despacha
        finally:
            self._atendiendo = False

    def _responder(self, socket, respuesta):
        """Manda la respuesta; False si el objeto C++ del socket ya no existe (B-839): el llamador
        descarta la conexión y el cliente ve el corte, en vez de esperar a un socket muerto."""
        try:
            socket.write(proto.linea(proto.a_cable(respuesta)))
            socket.flush()
            return True
        except RuntimeError:              # el objeto de Qt ya no existe
            return False

    # ------------------------------------------------------------ execute_code en vivo
    def _dialogo_codigo(self):
        """Diálogo modal con botón Cancelar mientras corre execute_code. Devuelve (latido, diálogo): el vigía
        del plazo (api.herramientas_avanzado._plazo) llama al latido cada ~0,1 s; este procesa eventos de Qt
        (la ventana repinta y responde) y devuelve True cuando apretaron Cancelar (o cerraron el diálogo).
        Los pedidos que llegan mientras tanto quedan en la cola: `_atendiendo` ya está en True y el guardia de
        `_atender_cola` no deja atenderlos adentro del latido."""
        dlg = QProgressDialog("Ejecutando código del agente…", "Cancelar", 0, 0, self.ventana)
        dlg.setWindowTitle("OmniCAD")
        dlg.setWindowModality(Qt.WindowModality.ApplicationModal)     # bloquea cualquier edición del usuario
        dlg.setAutoClose(False)
        dlg.show()

        def latido():
            QApplication.processEvents()
            self._recibir_pendientes()      # el readyRead no vuelve a dispararse adentro del dispatch: se drena
            return dlg.wasCanceled() or not dlg.isVisible()
        return latido, dlg

    def _recibir_pendientes(self):
        """Lee los pedidos que llegaron mientras se atendía otro (readyRead de Qt no se re-emite mientras corre
        el handler del mismo socket: sin esto, un pedido enviado durante execute_code se perdía). Solo los
        encola: `_atendiendo` está en True y `_atender_cola` no reentra; se atienden al terminar el actual."""
        for socket in list(self._conexiones):
            try:
                if socket.bytesAvailable() > 0:
                    self._leer(socket)
            except RuntimeError:              # el objeto de Qt ya no existe
                pass

    # ------------------------------------------------------------ pedidos
    def _avance(self, socket, ident):
        """B-2611: manda el avance al agente desde adentro de la herramienta. Nunca espera: `flush` escribe lo que el
        sistema acepte y, si el cliente dejó de leer, la cola de Qt no crece más allá del tope."""
        def avanzar(hecho, total, texto):
            try:
                if socket.bytesToWrite() < TOPE_AVANCE_SIN_LEER:
                    socket.write(proto.linea({"id": ident, "progress": [hecho, total, texto]}))
                    socket.flush()
            except RuntimeError:          # el objeto de Qt ya no existe (B-839)
                pass
        return avanzar

    def _atender(self, datos, linea, socket):
        try:
            pedido = json.loads(linea.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return {"id": None, **error("INVALID_REQUEST", "El pedido no es JSON válido en UTF-8.").a_dict()}
        if not isinstance(pedido, dict):
            return {"id": None, **error("INVALID_REQUEST", "El pedido tiene que ser un objeto JSON.").a_dict()}
        ident = pedido.get("id")
        token = pedido.get("token")
        if not isinstance(token, str) or self.token is None or not secrets.compare_digest(token, self.token):
            return {"id": ident, **error("UNAUTHORIZED", "Token incorrecto: conexión rechazada.").a_dict()}
        if not datos["autenticado"]:
            datos["autenticado"] = True
            self._actualizar_indicador()
        self.sesion.al_avanzar = self._avance(socket, ident) if pedido.get("progress") is True else None
        try:
            return {"id": ident, **self.ejecutar(pedido.get("tool"), pedido.get("args"))}
        except Exception as e:  # noqa: BLE001 — una falla del puente nunca tira la interfaz
            return {"id": ident, **error("INTERNAL_ERROR", f"{type(e).__name__}: {e}").a_dict()}
        finally:
            self.sesion.al_avanzar = None

    def ejecutar(self, herramienta, args):
        """Atiende un pedido ya autenticado. Devuelve el dict de `api.llamar` (o un error del puente)."""
        v = self.ventana
        if herramienta == "ping":
            return {"ok": True, "result": {"pong": True, "version": VERSION, "protocol": proto.PROTOCOLO}, "avisos": []}
        if herramienta == "status":
            return {"ok": True, "result": self.estado(), "avisos": []}
        h = next((x for x in api.catalogo() if x["nombre"] == herramienta), None)    # recargar un plugin la cambia
        if h is not None and h["grupo"] == "dev":
            return error("LIVE_NOT_ALLOWED", f"«{herramienta}» es una herramienta de desarrollo: corre en el servidor "
                         "MCP, no dentro de la ventana.").a_dict()
        if herramienta == "assistant_ask":
            return error("LIVE_NOT_ALLOWED", "assistant_ask no corre en vivo: congelaría la ventana mientras la IA "
                         "responde, y un agente conectado ya ES el asistente.",
                         "Hacé el pedido vos con las herramientas, o usá el servidor MCP con --modo sin_ventana.").a_dict()
        if herramienta == "execute_code" and not self.permite_codigo():
            return error("LIVE_NOT_ALLOWED", "execute_code está desactivado en vivo: correría Python en el hilo de la "
                         "interfaz y un bucle infinito congelaría OmniCAD.").a_dict()
        if herramienta == "execute_code" and isinstance(args, dict) and "timeout" in args:
            plazo = args["timeout"]
            if plazo is None or (isinstance(plazo, (int, float)) and plazo > PLAZO_MAXIMO_CODIGO):
                return error("INVALID_ARGUMENTS", f"En vivo, execute_code corre como mucho {PLAZO_MAXIMO_CODIGO:g} s "
                             "(timeout): a ese plazo se corta solo.",
                             "Partí el trabajo en llamadas más cortas o usá el servidor MCP con --modo sin_ventana.").a_dict()
        modifica = h is not None and h["modifica"]
        if modifica:
            motivo = self.motivo_ocupado()
            if motivo:
                return error("APP_BUSY", f"OmniCAD está ocupado: {motivo}.",
                             "El usuario está usando la app: esperá o pedile que termine lo que está haciendo.").a_dict()
        if self.filtro is not None:
            rechazo = self.filtro(herramienta, args)
            if rechazo is not None:
                return rechazo
        doc = self.sesion.doc = v.doc
        pasos = len(doc.operaciones)
        copia_anterior = proyecto.ruta_autoguardado(doc)     # por si la herramienta guarda en otra ruta o cambia de documento
        habia_cambios = doc.modificado
        # FL-3c: un paso nuevo no traba la ventana (Unir 17 perfiles: 5 s); execute_code ya la tiene tomada con su diálogo y
        # mandaría al proceso aparte cada paso de su bucle con la receta entera: solo manda los costosos (B-1066)
        doc.nuevos_aparte = modifica and (True if herramienta != "execute_code" else "costosos")
        doc.diferir_avisos = modifica           # FL-3c: la ventana se actualiza al final, con las mallas de `_mallar_en_hilo`
        latido, dialogo = self._dialogo_codigo() if herramienta == "execute_code" else (None, None)
        self.sesion.latido = latido
        v.registro_uso.herramienta_api = herramienta
        if modifica:                       # REN-01: mirar no hace «api» a la sesión; cambiar el modelo sí
            v.registro_uso.marcar_api()
        try:
            with avisos_en_mm():          # B-2182: al agente, en mm aunque el documento se vea en pulgadas
                respuesta = api.llamar(self.sesion, herramienta, args)
        finally:
            doc.nuevos_aparte = False
            doc.diferir_avisos, avisar = False, doc._aviso_diferido
            doc._aviso_diferido = False
            v.registro_uso.api_terminada = (herramienta, time.perf_counter())
            v.registro_uso.herramienta_api = ""
            self.sesion.latido = None
            if dialogo is not None:
                dialogo.close()
                dialogo.deleteLater()
                self._recibir_pendientes()     # un pedido de última hora queda en la cola, atendido después
        if self.sesion.doc is not doc:                       # new_document / open_document / recover_document
            if habia_cambios and proyecto.ruta_autoguardado(self.sesion.doc) != copia_anterior:
                proyecto.borrar_autoguardado(doc)            # descartó el trabajo del anterior: su copia ya no es de nadie
            v.set_documento(self.sesion.doc)
            if herramienta == "open_document" and respuesta["ok"] and self.sesion.doc.ruta:
                v._recordar(self.sesion.doc.ruta)
        elif herramienta == "save_document" and respuesta["ok"]:
            v._guardado(Path(doc.ruta), copia_anterior)      # título sin «*», sin autoguardado viejo, reciente nuevo
        elif modifica:
            if respuesta["ok"]:
                self._mallar_en_hilo()
            if v.seleccion:
                v._seleccionar([])                           # lo elegido puede ya no existir
            if avisar:
                doc._notificar()                             # los oyentes que la herramienta dejó esperando (`_actualizar` incluido)
            else:
                v._actualizar()                              # título, deshacer, «modificado» tras un rollback
        v.arrastre.sincronizar()                             # drag_component no cambia el documento: se dibuja igual
        if modifica:
            v._actualizar_sugerencias()                      # P-430: abrir o cerrar una barra de plugin no toca el documento
        if modifica and respuesta["ok"]:
            nuevo = f" → {self.sesion.doc.operaciones[-1].nombre}" if len(self.sesion.doc.operaciones) > pasos else ""
            v.mensaje(f"Agente IA: {herramienta}{nuevo}", 5000)
        return respuesta

    def _mallar_en_hilo(self):
        """FL-3c: malla en otro hilo los cuerpos que dejó la herramienta, con la ventana repintando (sin teclado ni mouse,
        como `_esperando_calculo`). En el hilo de la ventana, `_actualizar` los mallaba de un tirón (editar un paso del
        llavero: 2 s). Si algo falla acá, los malla `_actualizar` como siempre."""
        v = self.ventana
        formas = {id(c.forma): c.forma for c in v.doc.estado_final.cuerpos.values() if id(c.forma) not in v.visor._cache}
        if not formas:
            return
        hecho = {}

        def trabajo():
            try:
                hecho.update({i: v.visor.datos_cuerpo(f) for i, f in formas.items()})
            except Exception:  # noqa: BLE001 — vía rápida: sin mallas, las hace `_actualizar`
                hecho.clear()

        hilo = basura.hilo(trabajo)
        hilo.start()
        app = QApplication.instance()
        app.installEventFilter(v._espera)
        try:
            while hilo.is_alive():
                app.processEvents()
                hilo.join(0.02)
        finally:
            app.removeEventFilter(v._espera)
            v._espera.cancelado = False      # el cambio ya está hecho: un Esc acá no tiene nada que cortar
        v.visor.precargar(hecho)

    # ------------------------------------------------------------ indicador visible
    def _actualizar_indicador(self):
        try:
            self._pintar_indicador()
        except RuntimeError:                  # al salir de la app la ventana ya puede no existir
            pass

    def _pintar_indicador(self):
        estado = self.ventana.timeline.estado
        if self.indicador is None:
            self.indicador = QLabel(objectName="indicador_agente")
            lay = estado.parentWidget().layout()
            lay.insertWidget(lay.indexOf(estado), self.indicador)
        n = self.conectados
        if not self.activo:
            self.indicador.hide()
        elif n:
            self.indicador.setText("● Agente IA conectado" + (f" ({n})" if n > 1 else ""))
            temas.poner_rol(self.indicador, "conectado")
            self.indicador.setToolTip(f"{n} agente(s) IA controlan OmniCAD por el puente MCP en vivo "
                                      f"(127.0.0.1:{self.puerto}). Se apaga en Preferencias › General.")
            self.indicador.show()
        else:
            self.indicador.setText("Puente IA activo")
            temas.poner_rol(self.indicador, "esperando")
            self.indicador.setToolTip(f"OmniCAD acepta agentes IA en 127.0.0.1:{self.puerto} (con el token de "
                                      "puente.json). Se apaga en Preferencias › General.")
            self.indicador.show()
        self.conectados_cambio.emit(n)
