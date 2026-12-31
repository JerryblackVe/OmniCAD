# -*- coding: utf-8 -*-
"""
MODIFICAR › Mover fácil: tocar una pieza y arrastrarla. Convive con Mover/copiar (que no cambia) mientras se prueba.
Guarda los mismos pasos de siempre («Mover» y «Combinar»), así el archivo abre en versiones sin este comando.
Lo que se ve y se arrastra está en `ui/mover_facil.py`.
"""
import re

import numpy as np

from ...nucleo import geometria as geo
from ...timeline.operaciones import OpCombinar
from ...timeline.ops_modificar import OpMover
from ...timeline.parametros import ANGULO, ErrorExpresion
from ..comando import Comando, ErrorComando, Expresion
from ..mover_facil import ControlMoverFacil, numero
from . import registrar


class MoverFacil(Comando):
    CLAVE, TITULO, ICONO = "mover_facil", "Mover fácil", "mover_facil"
    AYUDA = ("Arrastrá la pieza. Flecha: sube y baja. Puntos de colores: giran (con Mayús, libre); la cruz es el punto "
             "de giro. «Juntar»: tocá una parte y adónde va. Con Alt, de a 0,1 y sin imán.")
    SIN_OP = True            # no recalcula mientras se arrastra: la vista se mueve sola y el paso se crea al aceptar
    ERROR_EN_UN_RENGLON = True
    TARJETA_SIN_TAPAR = True
    control = None
    _elegida = None

    def verificar(self, ctx):
        if not ctx.estado.cuerpos:
            return "Primero hace falta una pieza."
        elegidas = [h["ref"].get("cuerpo") for h in getattr(ctx.ventana, "seleccion", None) or []]
        self._elegida = next((i for i in elegidas if i in ctx.estado.cuerpos), None)
        return None

    def campos(self, ctx):
        return [Expresion("dx", "Corrido a la derecha", "0 mm", ayuda="Cuánto se corrió desde donde estaba."),
                Expresion("dy", "Corrido hacia atrás", "0 mm", ayuda="Cuánto se corrió desde donde estaba."),
                Expresion("altura", "Altura sobre la cama", "0 mm", ayuda="De la cama a lo más bajo de la pieza."),
                Expresion("giro", "Giro", "0 deg", ANGULO, ayuda="Giro sobre la cama."),
                Expresion("rx", "Inclinada hacia adelante", "0 deg", ANGULO, avanzado=True,
                          ayuda="Cuánto se volcó hacia quien mira."),
                Expresion("ry", "Inclinada a la derecha", "0 deg", ANGULO, avanzado=True,
                          ayuda="Cuánto se volcó hacia la derecha.")]

    def preparar_panel(self, panel):
        op = panel.ctx.op
        self.control = ControlMoverFacil(panel, op.p["cuerpos"][0] if op else self._elegida)
        if op:
            self.control.editar(op)

    @staticmethod
    def puede_editar(op):
        """¿El paso es de Mover fácil y sigue como lo dejó? Se reconoce por el nombre (el archivo no cambia). Si después
        se le puso en Mover/copiar otra pieza, otro tipo, un pivote o una fórmula, lo edita Mover/copiar."""
        p = op.p
        return (op.nombre.startswith(MoverFacil.TITULO) and p["tipo"] == "libre" and len(p["cuerpos"]) == 1
                and not any(p[k] for k in ("componentes", "caras", "bocetos", "curvas_boceto", "pivote", "pivote_xyz",
                                           "marco", "marco_pieza", "ejes_pieza"))
                and all(re.fullmatch(rf"-?[\d.]+ {'mm' if k[0] == 'd' else 'deg'}", p[k])
                        for k in ("dx", "dy", "dz", "rx", "ry", "rz")))

    def nombre_nuevo(self, ctx):
        usados = {o.nombre for o in ctx.doc.operaciones}
        return next(n for i in range(1, len(usados) + 2) if (n := f"{self.TITULO}{i}") not in usados)

    def puntos_a_no_tapar(self, ctx, v):
        c = self.control
        ids = [c.pieza.id] if c is not None and c.pieza is not None else [self._elegida] if self._elegida else []
        puntos = []
        for i in ids:
            forma = ctx.estado.cuerpos[i].forma
            if hasattr(forma, "TShape") and (caja := geo.caja_envolvente(forma)):
                puntos += [(x, y, z) for x in (caja[0][0], caja[1][0]) for y in (caja[0][1], caja[1][1])
                           for z in (caja[0][2], caja[1][2])]
        return puntos

    def _leer(self, v):
        c = self.control
        if c is None or c.pieza is None:
            raise ErrorComando("Tocá una pieza para moverla.")
        try:
            return c.leer(v)
        except ErrorExpresion as e:           # «Expresión vacía», «Nombre desconocido»: en palabras de todos
            raise ErrorComando("Escribí un número, por ejemplo 20") from e
        except ValueError as e:
            raise ErrorComando(str(e)) from e

    def mostrar(self, v, ctx):
        c = self.control
        if c is None:
            raise ErrorComando("Tocá una pieza para moverla.")
        if ctx.estado is not c.estado:          # el modelo cambió desde afuera
            c.cargar()
        pos = self._leer(v)
        if not np.allclose(pos, c.pos, atol=0.01):      # lo cambiaron escribiendo en la tarjeta
            c.avisar_metida(pos)
            c.caja_medida.setModified(False)
            eje = c.giro_cambiado(pos)
            if eje is not None:                         # la medida sigue lo último que se cambió
                c.modo, c.eje_giro = "giro", eje
                if c.pivote is not None:                # al girar sobre el punto de giro el centro se corre
                    medidas = {"dx": f"{numero(pos[0])} mm", "dy": f"{numero(pos[1])} mm",
                                 "altura": f"{numero(c.altura(pos))} mm"}
                    c.panel.set_valores(medidas)
            elif not np.allclose(pos[:2], c.pos[:2], atol=0.01):
                c.modo = "plano"
                if np.linalg.norm(pos[:2]) > 1e-6:
                    c.direccion = pos[:2] / np.linalg.norm(pos[:2])
            elif abs(pos[2] - c.pos[2]) > 0.01:
                c.modo = "altura"
            c.pos, c.union = pos, None
        c.refrescar()

    def aplicar(self, v, ctx):
        c = self.control
        if c is None or c.pieza is None:
            return
        pos = self._leer(v)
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
            op = self.crear_op(OpMover, v, ctx, tipo="libre", cuerpos=[ident], copiar=c.copiar, **medidas, **giros)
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

    def al_cerrar(self, ctx):
        if self.control is not None:
            self.control.cerrar()
            self.control = None


registrar(MoverFacil)
