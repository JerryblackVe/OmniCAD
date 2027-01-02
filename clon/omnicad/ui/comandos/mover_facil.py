# -*- coding: utf-8 -*-
"""
MODIFICAR › Mover fácil: tocar una pieza y arrastrarla. Convive con Mover/copiar (que no cambia) mientras se prueba.
Guarda los mismos pasos de siempre («Mover» y «Combinar»), así el archivo abre en versiones sin este comando.
Lo que se ve y se arrastra está en `ui/mover_facil.py`.
"""
import re

import numpy as np

from ...nucleo import geometria as geo
from ...nucleo import mover_facil as mf
from ...timeline.operaciones import OpCombinar
from ...timeline.ops_modificar import OpMover
from ...timeline.parametros import ANGULO, ErrorExpresion
from ..comando import Comando, ErrorComando, ErrorSeleccion, Expresion
from ..mover_facil import CLAVES, LADOS, ControlMoverFacil, ErrorValor, numero
from . import registrar


class MoverFacil(Comando):
    CLAVE, TITULO, ICONO = "mover_facil", "Mover fácil", "mover_facil"
    AYUDA = ("Arrastrá la pieza y escribí cuántos milímetros; para subirla usá «Altura sobre la cama» o miralá de costado. Tocá un lado, un "
             "borde, una esquina o un agujero: se ve sobre qué gira. "
             "«Llevar a…» la pega a otra y Ctrl+Z vuelve un paso. Mayús: giro libre. Alt: de a 0,1 y sin imán.")
    SIN_OP = True            # no recalcula mientras se arrastra: la vista se mueve sola y el paso se crea al aceptar
    ERROR_EN_UN_RENGLON = True
    TARJETA_SIN_TAPAR = True
    control = None
    _elegidas, _componente = (), None

    def verificar(self, ctx):
        if not ctx.estado.cuerpos:
            return "Primero hace falta una pieza."
        refs = [h["ref"] for h in getattr(ctx.ventana, "seleccion", None) or []]
        self._elegidas = list(dict.fromkeys(r.get("cuerpo") for r in refs if r.get("cuerpo") in ctx.estado.cuerpos))
        self._componente = next((r.get("componente") for r in refs if r.get("componente") in ctx.estado.componentes), None)
        return None

    def campos(self, ctx):
        def lado(clave, *a, **k):      # la etiqueta cambia de lado en vez de mostrar un número negativo
            return Expresion(clave, LADOS[clave][0], *a, etiqueta_si=lambda _v: self.control.etiqueta(clave), **k)

        return [lado("dx", "0 mm", ayuda="Cuánto se corrió desde donde estaba."),
                lado("dy", "0 mm", ayuda="Cuánto se corrió desde donde estaba."),
                Expresion("altura", "Altura sobre la cama", "0 mm", ayuda="De la cama a lo más bajo de la pieza."),
                lado("giro", "0 deg", ANGULO, ayuda="Giro sobre la cama."),
                lado("rx", "0 deg", ANGULO, avanzado=True, ayuda="Cuánto se volcó para adelante o para atrás."),
                lado("ry", "0 deg", ANGULO, avanzado=True, ayuda="Cuánto se volcó para un costado.")]

    def preparar_panel(self, panel):
        op = panel.ctx.op
        if op:
            comp = op.p["componentes"][0] if op.p["componentes"] else None
            self.control = ControlMoverFacil(panel, ids=op.p["cuerpos"], comp=comp)
            self.control.editar(op)
        else:
            self.control = ControlMoverFacil(panel, ids=self._elegidas, comp=self._componente)

    @staticmethod
    def puede_editar(op):
        """¿El paso es de Mover fácil y sigue como lo dejó? Se reconoce por el nombre (el archivo no cambia). Si después
        se le puso en Mover/copiar otra pieza, otro tipo, un pivote o una fórmula, lo edita Mover/copiar."""
        p = op.p
        return (op.nombre.startswith(MoverFacil.TITULO) and p["tipo"] == "libre"
                and (bool(p["cuerpos"]) != bool(p["componentes"])) and len(p["componentes"]) <= 1
                and not any(p[k] for k in ("caras", "bocetos", "curvas_boceto", "pivote", "pivote_xyz",
                                           "marco", "marco_pieza", "ejes_pieza"))
                and all(re.fullmatch(rf"-?[\d.]+ {'mm' if k[0] == 'd' else 'deg'}", p[k])
                        for k in ("dx", "dy", "dz", "rx", "ry", "rz")))

    def nombre_nuevo(self, ctx):
        usados = {o.nombre for o in ctx.doc.operaciones}
        return next(n for i in range(1, len(usados) + 2) if (n := f"{self.TITULO}{i}") not in usados)

    def puntos_a_no_tapar(self, ctx, v):
        c = self.control
        if c is not None and c.pieza is not None:          # donde está puesta ahora, no donde empezó
            mn, mx = mf.caja(c.pieza, c.pos)
            return [(x, y, z) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])]
        ids = self._elegidas
        puntos = []
        for i in ids:
            forma = ctx.estado.cuerpos[i].forma
            if hasattr(forma, "TShape") and (caja := geo.caja_envolvente(forma)):
                puntos += [(x, y, z) for x in (caja[0][0], caja[1][0]) for y in (caja[0][1], caja[1][1])
                           for z in (caja[0][2], caja[1][2])]
        return puntos

    def puntos_a_respetar(self, ctx, v):
        """Las otras piezas a la vista: de dos lugares que no tapan la tuya, la tarjeta elige el que no las tapa."""
        c = self.control
        if c is None or c.pieza is None:
            return []
        cajas = [(o.mn, o.mx) for o in c.otras()]
        return [p for mn, mx in cajas for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])
                if c.visor.proyectar(p := (x, y, z)) is not None]

    def _leer(self, v):
        c = self.control
        if c is None or c.pieza is None:
            raise ErrorComando("Tocá una pieza para moverla.")
        try:
            return c.leer(v)
        except ErrorExpresion as e:           # «Expresión vacía», «Nombre desconocido»: en palabras de todos
            raise ErrorComando("Escribí un número, por ejemplo 20") from e
        except ErrorValor as e:
            raise ErrorSeleccion(e.campo, str(e)) from e

    def mostrar(self, v, ctx):
        c = self.control
        if c is None:
            raise ErrorComando("Tocá una pieza para moverla.")
        if ctx.estado is not c.estado:          # el modelo cambió desde afuera
            c.cargar()
        pos = self._leer(v)
        escribiendo = any((w := c.panel.widgets[k]).hasFocus() and w.isModified() for k in CLAVES)
        # lo de la tarjeta se aplica al salir del campo o con Enter, no con cada tecla
        if not escribiendo and not np.allclose(pos, c.pos, atol=0.01):
            antes = c._foto()
            campo = int(np.argmax(np.abs(pos - c.pos)))
            c.avisar_metida(pos)
            for caja in c.cajas:
                caja.setModified(False)
            eje = c.giro_cambiado(pos)
            if eje is not None:                         # la medida sigue lo último que se cambió
                c.parte = None
                c.empezar_giro(np.identity(3)[eje])
                c.girado = float(pos[3 + eje] % 360)
                c.eje_giro, c.girada_en = eje, pos.copy()
            elif not np.allclose(pos[:2], c.pos[:2], atol=0.01):
                c.modo, c.parte = "plano", None
                if np.linalg.norm(pos[:2]) > 1e-6:
                    c.direccion = pos[:2] / np.linalg.norm(pos[:2])
            elif abs(pos[2] - c.pos[2]) > 0.01:
                c.modo, c.parte = "altura", None
            c.pos, c.union = pos, None
            c.panel.set_valores(c.textos(pos, ["altura"]))      # girar no la cambia: el campo dice la que quedó
            c.olvidar.start()
            c.anotar(antes, clave=f"tarjeta {campo}")
        c.refrescar()

    def aplicar(self, v, ctx):
        c = self.control
        if c is None or c.pieza is None:
            return
        if not c.aplicar_lo_escrito():      # «Aceptar» con el número a medio escribir
            raise ErrorComando(c.cartel)
        pos = self._leer(v)                  # `v` es la de la tarjeta: ya tiene lo aplicado
        unir = v.get("unir")
        antes = set(ctx.doc.estado_en(ctx.doc.marcador).cuerpos)
        ident = c.pieza.id

        def agregar(op):
            res = ctx.doc.agregar(op)
            if res.estado == "error":
                raise ErrorComando(res.mensaje)

        c.pos = pos
        if ctx.op is not None or c.copiar or c.movida():
            # con 6 decimales: una cara apoyada sigue apoyada al reabrir
            medidas = {k: f"{numero(x, 6)} mm" for k, x in zip(("dx", "dy", "dz"), pos[:3], strict=True)}
            giros = {k: f"{numero(x, 6)} deg" for k, x in zip(("rx", "ry", "rz"), pos[3:], strict=True)}
            que = {"componentes": [c.comp]} if c.comp else {"cuerpos": list(c.todos)}
            op = self.crear_op(OpMover, v, ctx, tipo="libre", copiar=c.copiar, **que, **medidas, **giros)
            if ctx.op is None:
                agregar(op)
            elif v != getattr(ctx, "al_abrir", None):      # Aceptar sin tocar nada deja el paso como estaba
                ctx.doc.reemplazar(ctx.op.id, op, confirmar=True)
                res = ctx.doc.resultados[ctx.doc.indice(ctx.op.id)]
                if res.estado == "error":
                    raise ErrorComando(res.mensaje)
        if unir:
            nuevas = [i for i in ctx.doc.estado_en(ctx.doc.marcador).cuerpos if i not in antes]
            usados = {o.nombre for o in ctx.doc.operaciones}
            nombre = next(n for i in range(1, len(usados) + 2) if (n := f"Combinar{i}") not in usados)
            agregar(OpCombinar(ctx.doc.nuevo_id(), nombre, objetivo=unir, herramientas=nuevas or [ident],
                               operacion="unir"))

    def deshacer_gesto(self, panel):
        c = self.control        # con un arrastre a medias no se deshace ni se cierra
        return c is not None and (c._drag is not None or c.deshacer())

    def antes_de_suprimir(self, panel):
        """Lo movido no se pierde: se acepta (queda en el historial) y «Suprimir» abre con esas piezas."""
        c = self.control
        if c is None or c.pieza is None:
            return []
        ids, copia = list(c.todos), c.copiar
        if not c.pendiente():
            return ids
        doc, antes, v = panel.ctx.doc, set(c.estado.cuerpos), panel.ctx.ventana

        def movidas():
            if not copia:
                return ids
            op = panel.ctx.op      # al editar, `antes` es de antes del paso: los de pasos posteriores no son la copia
            return [i for i in doc.estado_final.cuerpos if i not in antes and (op is None or i.startswith(f"{op.id}."))]

        aparte = panel.aceptar()
        if v.panel is not panel:
            return movidas()
        if aparte:      # se calcula en el proceso aparte: «Suprimir» abre cuando termine
            panel.aceptado.connect(lambda _: v.abrir_suprimir(movidas()))
        return None        # o un valor que no sirve: ya lo dice la tarjeta

    def antes_de_cambiar(self, panel, otro):
        """Se pide otra herramienta: lo movido (o escrito) se acepta, queda en el historial. False si todavía no se pudo:
        un valor que no sirve (ya lo dice la tarjeta) o un cálculo aparte (la ventana abre lo pedido al terminar)."""
        c = self.control
        if c is None or c.pieza is None or not (c.pendiente() or any(k.isModified() for k in c.cajas)):
            return True
        v = panel.ctx.ventana
        panel.aceptar()
        return v.panel is not panel

    def al_cerrar(self, ctx):
        if self.control is not None:
            self.control.cerrar()
            self.control = None


registrar(MoverFacil)
