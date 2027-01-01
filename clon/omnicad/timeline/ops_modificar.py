# -*- coding: utf-8 -*-
"""
Operaciones de SÓLIDO › MODIFICAR que se guardan en el timeline (además de Combinar, que vive en
`operaciones.py`): Mover/copiar, Quitar y las que usan el núcleo de `solidos_modificar`.
"""
import math

import numpy as np

from ..nucleo import geometria as geo
from . import entidades as ent
from ..restricciones.boceto import aviso_quitadas
from .parametros import LONGITUD, SIN_DIMENSION, acotar, evaluar
from .operaciones import (ANGULO, Boceto, BocetoResuelto, ErrorBoceto, ErrorOperacion, Operacion, ParametroMalFormado, _deps_objetivo, _resolver, anotar_movimiento,
                          _resolver_todas, _migrador, _version_de, atributos_copia, detectar_boceto, espesor_plastico, poner_resultado,
                          registrar_operacion, resolver)


def _sm():
    from ..nucleo import solidos_modificar
    return solidos_modificar


def _sc_crear():
    from ..nucleo import solidos_crear
    return solidos_crear


def _por_cuerpo(refs, estado, que="aristas", tramos=None):
    """{id de cuerpo: [subformas]} a partir de referencias a caras o aristas (pueden ser de varios cuerpos)."""
    grupos = {}
    for e in _resolver_todas(refs, estado, ("arista",) if que == "aristas" else ("cara",), tramos=tramos):
        if e.cuerpo is None:
            raise ErrorOperacion(f"Solo se pueden usar {que} de cuerpos.")
        grupos.setdefault(e.cuerpo, []).append(e.forma)
    if not grupos:
        raise ErrorOperacion(f"Elegí las {que}.")
    return grupos


def _deps_refs(*listas):
    return ent.dependencias_de(*listas)


def _matriz_traslacion(v):
    m = np.identity(4)
    m[:3, 3] = v
    return m


def _matriz_rotacion(punto, eje, angulo_grados):
    eje = np.asarray(eje, float)
    eje = eje / (np.linalg.norm(eje) or 1.0)
    a = math.radians(angulo_grados)
    x, y, z = eje
    c, s = math.cos(a), math.sin(a)
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    r = np.identity(3) + s * k + (1 - c) * (k @ k)
    m = np.identity(4)
    m[:3, :3] = r
    m[:3, 3] = np.asarray(punto, float) - r @ np.asarray(punto, float)
    return m


TIPOS_MOVIMIENTO = {"libre": "Movimiento libre", "traslacion": "Trasladar", "rotacion": "Girar",
                    "punto_a_punto": "Punto a punto", "punto_a_posicion": "Punto a posición"}


def _exigir_id_boceto(bid, valor=None):
    """B-1391: un id de boceto que no es texto (lista, dict, None) no se busca: el error nombra el campo, no «unhashable»."""
    if not isinstance(bid, str):
        raise ParametroMalFormado(bid if valor is None else valor, 'se esperaba el id del boceto (texto, p. ej. "op1")')


def _formas_de_bocetos(ids, estado):
    """Las curvas 3D (sin las de construcción) de cada boceto de `ids`; error claro si un id no es un boceto."""
    salida = []
    for bid in ids:
        _exigir_id_boceto(bid)
        br = estado.bocetos.get(bid)
        if br is None:
            raise ErrorOperacion(f"«{bid}» no es un boceto del timeline.")
        formas = [_resolver({"tipo": "curva_boceto", "boceto": bid, "curva": cid}, estado).forma
                  for cid in br.boceto.curvas if not br.boceto.curvas[cid].construccion]
        if not formas:
            raise ErrorOperacion(f"El boceto «{br.nombre}» no tiene curvas que mover.")
        salida += formas
    return salida


def _bocetos_transformados(op, estado, ids, matriz, copiar, factor=None):
    """Mover o escalar BOCETOS enteros (Move/Copy y Scale › objetos de boceto): el plano del boceto se lleva con `matriz`
    (4x4, giro y traslación, o escala uniforme con `factor`) y su geometría 2D queda igual (o crece `factor`): conserva los
    ids de las curvas, los puntos, las restricciones y las cotas, así lo que lo usa después (extruir, barrer…) lo sigue
    viendo igual. Con `copiar` el resultado es un boceto nuevo `<paso>.b<n>` y el original no cambia."""
    for n, bid in enumerate(ids, 1):
        br = estado.bocetos.get(bid)
        if br is None:
            raise ErrorOperacion(f"«{bid}» no es un boceto del timeline.")
        if br.boceto.geo3d.get("curvas") or br.boceto.geo3d.get("puntos"):
            raise ErrorOperacion(f"Boceto 3D «{br.nombre}»: no se mueve ni escala.")
        r = matriz[:3, :3]
        giro = r / (float(np.cbrt(abs(np.linalg.det(r)))) or 1.0)
        plano = geo.Plano.desde_marco(r @ br.plano.origen + matriz[:3, 3], giro @ br.plano.normal, giro @ br.plano.u,
                                      br.plano.nombre)
        boceto = br.boceto
        if factor is not None:
            boceto = br.boceto.copia()
            try:
                usados = {p for c in boceto.curvas.values() for p in c.puntos()} | boceto.puntos_fijos()
                sueltos = [p for p in boceto.puntos if p > 0 and p not in usados]    # H101; el fijo se queda
                boceto.escalar([*boceto.curvas, *sueltos], (0.0, 0.0), factor)
            except ErrorBoceto as e:
                raise ErrorOperacion(f"«{br.nombre}»: {e}") from e
        nuevo = f"{op.id}.b{n}" if copiar else bid
        estado.bocetos[nuevo] = BocetoResuelto(nuevo, f"{br.nombre} (copia)" if copiar else br.nombre, boceto, plano,
                                               detectar_boceto(boceto, plano), br.solver)


def _anotar_movido(nueva, original, m):
    """P-452: deja dicho que `nueva` es `original` movido con una matriz rígida (sin escala ni espejo), para que el visor
    mueva la malla del original en vez de teselar de nuevo en cada paso del arrastre. Cualquier duda: no se anota y se
    tesela como siempre."""
    try:
        from ..nucleo.solidos_crear_patrones import _gp_trsf_rigida
        from .ops_solido import _anotar_copia
        t = _gp_trsf_rigida(m)
        if t is not None:
            _anotar_copia(nueva, original, t)
    except Exception:  # noqa: BLE001 — vía rápida: si falla, la previa normal
        pass


def ejes_de_componente(estado, comp):
    """Ejes X, Y, Z (filas) del componente `comp` en el mundo: la rotación de su pose (columnas de la matriz). Un cuerpo
    suelto o un componente sin mover da los del diseño. B8: «Component XYZ» de Fusion en Mover/copiar."""
    m = estado.componentes.get(comp, {}).get("matriz") if comp else None
    if m is None:
        return np.identity(3)
    e = np.asarray(m, float)[:3, :3].T
    largos = np.linalg.norm(e, axis=1)
    return e / np.where(largos > 1e-12, largos, 1.0)[:, None]


class OpMover(Operacion):
    """Mover/copiar de Fusion [SLD-USE-MOVE-COPY] para cuerpos: movimiento libre (X/Y/Z y giros alrededor
    del pivote), trasladar (ejes del diseño o una dirección elegida), girar alrededor de un eje, punto a
    punto y punto a posición. «Crear copia» deja el original y agrega cuerpos nuevos.

    Con `caras` (Move Object › Faces) en lugar de `cuerpos` mueve esas caras planas: las vecinas se extienden o se
    recortan (`mover_caras`); con «copia» deja el cuerpo y crea una superficie con cada cara movida. Con `curvas_boceto`
    (Move Object › Sketch Objects: referencias a curvas sueltas) mueve solo esas curvas dentro de su boceto, sin salir
    de su plano."""
    TIPO, ETIQUETA, ICONO = "mover", "Mover", "✥"
    PARAMS = {"componentes": [], "cuerpos": [], "caras": [], "bocetos": [], "curvas_boceto": [], "tipo": "libre", "dx": "0 mm", "dy": "0 mm", "dz": "0 mm", "rx": "0 deg",
              "ry": "0 deg", "rz": "0 deg", "pivote": None, "direccion": None, "distancia": "10 mm", "eje": None,
              "angulo": "90 deg", "origen": None, "destino": None, "x": "0 mm", "y": "0 mm", "z": "0 mm",
              "copiar": False, "ligera": False, "pivote_xyz": None, "marco": None, "marco_pieza": None, "ejes_pieza": False}
    EXPRESIONES = ("dx", "dy", "dz", "rx", "ry", "rz", "distancia", "angulo", "x", "y", "z")
    OPCIONES = {"tipo": TIPOS_MOVIMIENTO}

    def dependencias(self):
        p = self.p
        return (_deps_objetivo(p["cuerpos"]) | _deps_objetivo(p.get("componentes") or []) | _deps_objetivo([p["marco_pieza"]] if p.get("marco_pieza") else []) | set(p.get("bocetos") or []) | ent.dependencias_de(p.get("pivote"), p.get("direccion"),
                                                                   p.get("eje"), p.get("origen"), p.get("destino"),
                                                                   p.get("caras"), p.get("curvas_boceto"), p.get("marco"))
                ) - {self.id}

    def _ejes_marco(self, estado):
        """Ejes X, Y, Z (filas) del marco de referencia de la tríada: los de un plano o cara plana (P-458: la tríada de
        Fusion alineada a la selección), los ejes principales de inercia de un cuerpo (`marco_pieza`, P-437), los del
        componente con `ejes_pieza` (B8: «Component XYZ» de Fusion) o, sin nada de eso, los del diseño."""
        if self.p.get("marco_pieza"):
            from ..nucleo.analisis import ejes_de_pieza
            c = estado.cuerpo(self.p["marco_pieza"])
            if getattr(c, "tipo", "solido") != "solido":
                raise ErrorOperacion(f"«{c.nombre}» no es sólido: faltan ejes.")
            try:
                return np.array(ejes_de_pieza(c.forma, con_simetrias=False)["ejes"], float)
            except geo.ErrorGeometria as e:
                raise ErrorOperacion(str(e)) from e
        if self.p.get("marco"):
            pl = ent.como_plano(_resolver(self.p["marco"], estado))
            return np.array([pl.u, pl.v, pl.normal], float)
        if self.p.get("ejes_pieza"):
            return ejes_de_componente(estado, self.componente_ejes(estado))
        return np.identity(3)

    def componente_ejes(self, estado):
        """El componente cuya pose da los «ejes de la pieza»: el primero elegido o el del primer cuerpo; None = suelto."""
        if self.p.get("componentes"):
            return self.p["componentes"][0]
        primero = estado.cuerpos.get(self.p["cuerpos"][0]) if self.p.get("cuerpos") else None
        return primero.componente if primero is not None else None

    def giro(self, evaluar):
        claves = {"libre": ("rx", "ry", "rz"), "rotacion": ("angulo",)}.get(self.p["tipo"], ())
        angulos = [round(evaluar(self.p[k]) % 360, 6) % 360 for k in claves]
        return angulos if any(angulos) else None

    def matriz(self, estado, ctx, formas):
        p, t = self.p, self.p["tipo"]
        E = self._ejes_marco(estado)     # dx/dy/dz y rx/ry/rz se miden sobre estos ejes
        L = lambda k: ctx.evaluar(p[k])  # noqa: E731
        A = lambda k: ctx.evaluar(p[k], ANGULO)  # noqa: E731
        if t == "libre":
            if p.get("pivote"):
                piv = ent.como_punto_centro(_resolver(p["pivote"], estado), estado)
            elif p.get("pivote_xyz") is not None:   # B-559: donde se hizo clic sobre el cuerpo, como Fusion
                piv = np.asarray(p["pivote_xyz"], float)
            else:                                   # pivote por defecto: centro de la selección
                cajas = [f.caja() if hasattr(f, "caja") else geo.caja_envolvente(f) for f in formas]  # malla o B-rep
                centros = [(np.array(c[0]) + np.array(c[1])) / 2 for c in cajas if c is not None]
                piv = np.mean(centros, axis=0) if centros else np.zeros(3)    # todos vacíos: el origen
            m = np.identity(4)
            for eje, k in ((0, "rx"), (1, "ry"), (2, "rz")):
                ang = A(k)
                if abs(ang) > 1e-12:
                    m = _matriz_rotacion(piv, E[eje], ang) @ m
            return _matriz_traslacion(E.T @ np.array([L("dx"), L("dy"), L("dz")])) @ m
        if t == "traslacion":
            if p.get("direccion"):
                return _matriz_traslacion(ent.direccion(_resolver(p["direccion"], estado)) * L("distancia"))
            return _matriz_traslacion(E.T @ np.array([L("dx"), L("dy"), L("dz")]))
        if t == "rotacion":
            if not p.get("eje"):
                raise ErrorOperacion("Elegí el eje de giro.")
            punto, eje = ent.como_eje(_resolver(p["eje"], estado))
            return _matriz_rotacion(punto, eje, A("angulo"))
        if t in ("punto_a_punto", "punto_a_posicion"):
            if not p.get("origen"):
                raise ErrorOperacion("Elegí el punto de origen.")
            a = ent.como_punto_centro(_resolver(p["origen"], estado), estado)
            if t == "punto_a_posicion":
                return _matriz_traslacion(np.array([L("x"), L("y"), L("z")]) - a)
            if not p.get("destino"):
                raise ErrorOperacion("Elegí el punto de destino.")
            return _matriz_traslacion(ent.como_punto_centro(_resolver(p["destino"], estado), estado) - a)
        raise ErrorOperacion(f"Tipo de movimiento desconocido: {t}")

    def _mover_caras(self, estado, ctx):
        grupos = _por_cuerpo(self.p["caras"], estado, "caras")
        m = self.matriz(estado, ctx, [f for caras in grupos.values() for f in caras])
        for cid, caras in grupos.items():
            c = estado.cuerpo(cid)
            if self.p.get("copiar"):
                for f in caras:
                    estado.nuevo_cuerpo(self.id, geo.transformar(f, m), "superficie")
            else:
                c.forma = _sm().mover_caras(c.forma, caras, m)

    def _mover_curvas(self, estado, ctx):
        """Las curvas sueltas se mueven dentro de su boceto: la matriz tiene que dejarlas en el plano."""
        grupos = {}
        for r in self.p["curvas_boceto"]:
            _exigir_id_boceto(r.get("boceto") if isinstance(r, dict) else None, r)
            grupos.setdefault(r["boceto"], []).append(r["curva"])
        for bid, ids in grupos.items():
            br = estado.bocetos.get(bid)
            if br is None:
                raise ErrorOperacion(f"«{bid}» no es un boceto del timeline.")
            formas = [e.forma for e in _resolver_todas(self.p["curvas_boceto"], estado) if e.forma is not None]
            m, pl = self.matriz(estado, ctx, [geo.compuesto(formas)]), br.plano
            origen, u = m[:3, :3] @ pl.origen + m[:3, 3], m[:3, :3] @ pl.u
            if abs(float((origen - pl.origen) @ pl.normal)) > 1e-6 or abs(abs(float((m[:3, :3] @ pl.normal) @ pl.normal)) - 1) > 1e-9:
                raise ErrorOperacion(f"«{br.nombre}»: mové las curvas solo en su plano.")
            dx, dy = pl.a_uv(origen)
            angulo = float(np.degrees(np.arctan2(u @ pl.v, u @ pl.u)))
            boceto = br.boceto.copia()
            antes = len(boceto.restricciones), len(boceto.cotas)
            try:
                boceto.transformar(ids, dx, dy, angulo, (0.0, 0.0), copiar=bool(self.p.get("copiar")))
            except ErrorBoceto as e:
                raise ErrorOperacion(f"«{br.nombre}»: {e}") from e
            for aviso in (aviso_quitadas(antes, boceto), *dict.fromkeys(boceto.tomar_avisos())):
                if aviso:
                    ctx.aviso(f"«{br.nombre}»: {aviso}")
            estado.bocetos[bid] = BocetoResuelto(bid, br.nombre, boceto, pl, detectar_boceto(boceto, pl), br.solver)

    def ejecutar(self, estado, ctx):
        if self.p.get("componentes"):
            from .ops_ensamblar import _comp_o_error, _mover_componentes, copiar_componente, familia
            elegidos = list(dict.fromkeys(_comp_o_error(estado, c) for c in self.p["componentes"]))
            comps = set().union(*(familia(estado, c) for c in elegidos))
            cuerpos = [c for c in estado.cuerpos.values() if c.componente in comps]
            if not cuerpos:
                raise ErrorOperacion("El componente no tiene cuerpos.")
            m = self.matriz(estado, ctx, [c.forma for c in cuerpos])
            if self.p.get("copiar"):
                raices = [c for c in elegidos if not any(c in familia(estado, otro) for otro in elegidos if otro != c)]
                for i, c in enumerate(raices, 1):
                    nuevo = f"{self.id}.s{i}"
                    copiar_componente(estado, c, nuevo, self.id, lambda cuerpo: cuerpo.forma.copia()
                                      if cuerpo.tipo == "malla" else geo.transformar(cuerpo.forma, np.identity(4)),
                                      estado.componentes[c].get("padre") or "")
                    _mover_componentes(estado, familia(estado, nuevo), m)
            else:
                _mover_componentes(estado, comps, m)
            return
        if self.p.get("caras"):
            return self._mover_caras(estado, ctx)
        if self.p.get("curvas_boceto"):
            return self._mover_curvas(estado, ctx)
        if not self.p["cuerpos"] and not self.p.get("bocetos"):
            raise ErrorOperacion("Elegí los cuerpos o los bocetos a mover.")
        cuerpos = [estado.cuerpo(c) for c in self.p["cuerpos"]]
        cajas = [c.forma for c in cuerpos] or [geo.compuesto(_formas_de_bocetos(self.p["bocetos"], estado))]
        m = self.matriz(estado, ctx, cajas)
        if self.p.get("bocetos"):
            _bocetos_transformados(self, estado, self.p["bocetos"], m, bool(self.p.get("copiar")))
        for c in cuerpos:
            if getattr(c, "tipo", "solido") == "malla":
                nueva = c.forma.copia()
                nueva.vertices = (np.c_[nueva.vertices, np.ones(len(nueva.vertices))] @ m.T)[:, :3]
            elif self.p.get("copiar") and self.p.get("ligera"):      # copia ligera: comparte la geometría del original
                nueva = _sc_crear().instanciar(c.forma, m)
            else:
                nueva = geo.transformar(c.forma, m)
                _anotar_movido(nueva, c.forma, m)      # P-452: el visor mueve la malla ya hecha en vez de teselar
            if self.p.get("copiar"):
                cid = estado.nuevo_cuerpo(self.id, nueva, c.tipo, nombre=estado.nombre_de_copia(c.nombre),
                                          **atributos_copia(c))
                anotar_movimiento(estado, estado.cuerpos[cid], m)
            else:
                c.forma = nueva
                anotar_movimiento(estado, c, m)


class OpApoyar(Operacion):
    """Apoyar en el plano: baja o sube cuerpos en Z hasta que lo más bajo toque el plano Z = 0 (el «piso»).
    Con `plano` (un plano de construcción o una cara plana) los empuja a lo largo de su normal hasta que lo más
    cercano a él lo toque, del lado hacia donde mira la normal (no es Fusion). `cuerpos` vacío = todos los del
    diseño. Con `juntos` los cuerpos conservan su posición relativa (se apoya el conjunto); si no, cada uno se
    apoya por su cuenta. Se recalcula con el modelo (no guarda un desplazamiento)."""
    TIPO, ETIQUETA, ICONO = "apoyar", "Apoyar en el plano", "⤓"
    PARAMS = {"cuerpos": [], "juntos": True, "plano": None}

    def dependencias(self):
        return (_deps_objetivo(self.p["cuerpos"]) | ent.dependencias_de(self.p.get("plano"))) - {self.id}

    @staticmethod
    def _z_min(cuerpo):
        f = cuerpo.forma
        caja = f.caja() if hasattr(f, "caja") else geo.caja_envolvente(f)      # malla o B-rep
        return None if caja is None else float(caja[0][2])

    @staticmethod
    def distancia_minima(cuerpo, origen, normal):
        """Menor distancia con signo (mm) de un cuerpo al plano (origen, normal); None si no tiene caja. Exacta con
        una normal alineada a un eje (sale de la caja envolvente); con otra, de los vértices del teselado.
        shortcut: con un plano inclinado una superficie curva queda a la tolerancia del teselado (0,05 mm)."""
        f, n, o = cuerpo.forma, np.asarray(normal, float), np.asarray(origen, float)
        n = n / np.linalg.norm(n)
        if np.isclose(np.abs(n), 1.0, atol=1e-9).any():
            caja = f.caja() if hasattr(f, "caja") else geo.caja_envolvente(f)      # malla o B-rep
            return None if caja is None else float(sum(min(a * k, b * k) for a, b, k in zip(*caja, n, strict=True)) - o @ n)
        puntos = f.vertices if hasattr(f, "vertices") else np.asarray(geo.teselar(f)[0], float).reshape(-1, 3)
        return float(((puntos - o) @ n).min()) if len(puntos) else None

    def ejecutar(self, estado, ctx):
        ids = [estado.cuerpo(c).id for c in self.p["cuerpos"]] or list(estado.cuerpos)
        if not ids:
            raise ErrorOperacion("No hay cuerpos para apoyar en el plano.")
        if self.p.get("plano"):
            pl = ent.como_plano(_resolver(self.p["plano"], estado))
            origen, normal = np.asarray(pl.origen, float), np.asarray(pl.normal, float)
            normal = normal / np.linalg.norm(normal)
        else:
            origen, normal = np.zeros(3), np.array([0.0, 0.0, 1.0])
        zs = {i: self.distancia_minima(estado.cuerpos[i], origen, normal) for i in ids}
        validos = [z for z in zs.values() if z is not None]
        if not validos:
            raise ErrorOperacion("Los cuerpos están vacíos: nada que apoyar.")
        for i, z in zs.items():
            if z is None:
                continue
            d = min(validos) if self.p.get("juntos", True) else z
            if abs(d) < 1e-9:
                continue
            c = estado.cuerpos[i]
            m = _matriz_traslacion(-d * normal)
            if getattr(c, "tipo", "solido") == "malla":
                nueva = c.forma.copia()
                nueva.vertices = (np.c_[nueva.vertices, np.ones(len(nueva.vertices))] @ m.T)[:, :3]
            else:
                nueva = geo.transformar(c.forma, m)
            c.forma = nueva
            anotar_movimiento(estado, c, m)


class OpQuitar(Operacion):
    """Quitar de Fusion [SLD-REMOVE]: saca cuerpos del diseño pero deja el paso en el timeline
    (suprimiéndolo, los cuerpos vuelven)."""
    TIPO, ETIQUETA, ICONO = "quitar", "Quitar", "✖"
    PARAMS = {"cuerpos": []}

    def dependencias(self):
        return _deps_objetivo(self.p["cuerpos"]) - {self.id}

    def ejecutar(self, estado, ctx):
        if not self.p["cuerpos"]:
            raise ErrorOperacion("Elegí los cuerpos a quitar.")
        for cid in self.p["cuerpos"]:
            del estado.cuerpos[estado.cuerpo(cid).id]


def empalme_de_reglas(p, estado, radio, ctx, op_id=""):
    """Empalme de reglas (Rule Fillet) con `caras_a`, `caras_b`, `regla` y `redondeos` de `p`; también en superficie."""
    otras = _por_cuerpo(p["caras_b"], estado, "caras") if p["regla"] == "entre" else {}
    for cid, caras in _por_cuerpo(p["caras_a"], estado, "caras").items():
        c = estado.cuerpo(cid)
        avisos = []
        forma = _sm().empalme_reglas(c.forma, caras, otras.get(cid) if p["regla"] == "entre" else None,
                                     radio=radio, tipo=p["regla"], redondeos=p["redondeos"],
                                     por_centro=_version_de(p, "version_perfil") == 1, avisos=avisos)
        if op_id:
            _retocar(estado, op_id, c, forma)
        else:
            c.forma = forma
        for texto in avisos:
            ctx.aviso(texto)


def _retocar(estado, op_id, cuerpo, forma):
    """Cambia la forma del cuerpo y anota la de antes y la de después (`estado.retoques`, B-2550)."""
    estado.retoques[op_id] = estado.retoques.get(op_id, ()) + ((cuerpo.forma, forma),)
    cuerpo.forma = forma


class OpEmpalme(Operacion):
    """Empalme de Fusion [SLD-FILLET-SOLID]: tipo Empalme (radio constante, de cuerda o variable entre
    inicio y fin) o Empalme de reglas (todas las aristas de unas caras o las que están entre dos grupos de
    caras, con redondeos, empalmes o ambos) o Redondeo completo (`central` y dos `laterales`: la cara central pasa a ser
    una media caña). La cadena tangente suma las aristas tangentes.

    El radio variable acepta `puntos_radio` [{"posicion": 0..1, "radio": expr}] entre el radio inicial y el final.
    `conjuntos` suma otros conjuntos de selección, cada uno con sus propias `aristas`, `tipo_radio`, `radio`, `radio_fin`,
    `cuerda` y `puntos_radio`, que se redondean en el mismo paso."""
    TIPO, ETIQUETA, ICONO = "empalme", "Empalme", "◜"
    PARAMS = {"tipo": "empalme", "aristas": [], "tipo_radio": "constante", "radio": "1 mm", "radio_fin": "2 mm",
              "cuerda": "1 mm", "radio2": "1 mm", "continuidad": "g1", "esquina": "bola", "setback": "2 mm", "cadena_tangente": True, "caras_a": [], "caras_b": [], "regla": "todas",
              "redondeos": "ambos", "puntos_radio": [], "conjuntos": [], "central": None, "laterales": [], "peso_tangencia": "1",
              "version_cadena": 2, "version_perfil": 2, "version_tramos": 2}
    # B-2070: con la cadena apagada, una receta vieja sigue llevándosela. B-2143: y orienta por el centro de la cara.
    # B-2146: y ante una arista partida por un paso de antes toma un solo tramo (avisando)
    migrar_receta = _migrador("version_cadena", "version_perfil", "version_tramos")
    EXPRESIONES = ("radio", "radio_fin", "cuerda", "radio2", "setback", "peso_tangencia")
    OPCIONES = {"tipo": ("empalme", "reglas", "completo"), "tipo_radio": ("constante", "cuerda", "variable", "asimetrico"),
                "continuidad": ("g1", "g2"), "esquina": ("bola", "setback"),
                "regla": ("todas", "entre"), "redondeos": ("ambos", "redondeos", "empalmes")}

    def dependencias(self):
        extra = [c.get("aristas") for c in self.p.get("conjuntos") or []]
        return _deps_refs(self.p["aristas"], self.p["caras_a"], self.p["caras_b"], self.p.get("laterales") or [],
                          [self.p["central"]] if self.p.get("central") else [], *extra) - {self.id}

    def expresiones(self):
        """Suma los radios de `conjuntos` y `puntos_radio`: un paso que no se calcula también usa esos parámetros."""
        salida = super().expresiones()
        lista = lambda x: x if isinstance(x, list) else []      # archivo ajeno: un paso sin calcular no se validó
        for d in [self.p, *(c for c in lista(self.p.get("conjuntos")) if isinstance(c, dict))]:
            if d is not self.p:
                salida += [d[k] for k in self.EXPRESIONES if isinstance(d.get(k), str)]
            salida += [q[k] for q in lista(d.get("puntos_radio")) if isinstance(q, dict)
                       for k in ("posicion", "radio") if isinstance(q.get(k), str)]
        return salida

    def _completo(self, estado):
        p, sm = self.p, _sm()
        if not p.get("central") or len(p.get("laterales") or []) != 2:
            raise ErrorOperacion("Elegí la cara central y dos laterales.")
        central, l1, l2 = (_resolver(r, estado) for r in [p["central"], *p["laterales"]])
        if not central.cuerpo == l1.cuerpo == l2.cuerpo:
            raise ErrorOperacion("Las 3 caras tienen que ser del mismo cuerpo.")
        c = estado.cuerpo(central.cuerpo)
        try:
            _retocar(estado, self.id, c, sm.empalme_completo(c.forma, central.forma, l1.forma, l2.forma))
        except sm.geo.ErrorGeometria as err:
            raise ErrorOperacion(str(err)) from err

    def ejecutar(self, estado, ctx):
        p, sm = self.p, _sm()
        peso, dimension = evaluar(p["peso_tangencia"], "escalar", ctx.valores, con_dimension=True)
        if dimension not in (None, SIN_DIMENSION):
            raise ErrorOperacion("⚠ Grosor de tangencia: número sin unidad")
        if not math.isfinite(peso) or peso <= 0:
            raise ErrorOperacion("⚠ Grosor de tangencia: un número mayor que 0")
        if peso != 1 and p["tipo"] != "empalme":
            raise ErrorOperacion("⚠ Grosor de tangencia: solo en Empalme")
        if p["tipo"] == "completo":
            return self._completo(estado)
        if p["tipo"] == "reglas":
            return empalme_de_reglas(p, estado, ctx.evaluar(p["radio"]), ctx, self.id)
        por_centro = _version_de(p, "version_perfil") == 1

        def grupo(d):
            r0 = ctx.evaluar(d["radio"])
            medios = [(ctx.evaluar(q["posicion"], "escalar"), ctx.evaluar(q["radio"])) for q in d.get("puntos_radio") or []]
            return {"tipo": d["tipo_radio"], "radio": r0, "cuerda": ctx.evaluar(d["cuerda"]), "por_centro": por_centro,
                    "radio2": ctx.evaluar(d["radio2"]), "continuidad": d["continuidad"], "esquina": d["esquina"],
                    "setback": ctx.evaluar(d["setback"]),
                    "radios": [(0.0, r0), *medios, (1.0, ctx.evaluar(d["radio_fin"]))]}
        por_cuerpo = {}
        enteros = _version_de(p, "version_tramos") == 2
        for d in [p, *(dict(self.PARAMS, **c) for c in p.get("conjuntos") or [])]:
            # un radio variable por tramo sería otra forma: ahí solo se avisa
            for cid, aristas in _por_cuerpo(d["aristas"], estado, tramos=enteros and d["tipo_radio"] != "variable").items():
                por_cuerpo.setdefault(cid, []).append(dict(grupo(d), aristas=aristas))
        for cid, grupos in por_cuerpo.items():
            c = estado.cuerpo(cid)
            avisos = []                  # B-855: si el conteo no llegó, aviso de 1 renglón (la compuerta no rechaza)
            _retocar(estado, self.id, c, sm.empalme(c.forma, grupos, cadena_tangente=p["cadena_tangente"],
                                                    peso_tangencia=peso, avisos=avisos,
                                                    solo_elegidas=_version_de(p, "version_cadena") == 2))
            for texto in avisos:
                ctx.aviso(texto)


class OpChaflan(Operacion):
    """Chaflán de Fusion [SLD-CHAMFER-SOLID]: distancia igual, dos distancias o distancia y ángulo, con
    «Voltear» para pasar la primera distancia a la otra cara."""
    TIPO, ETIQUETA, ICONO = "chaflan", "Chaflán", "◸"
    PARAMS = {"aristas": [], "tipo": "distancia_igual", "distancia": "1 mm", "distancia2": "1 mm",
              "angulo": "45 deg", "voltear": False, "cadena_tangente": True, "esquina": "chaflan", "version_cadena": 2,
              "version_tramos": 2}
    migrar_receta = _migrador("version_cadena", "version_tramos")     # B-2142 y B-2146: como el empalme
    EXPRESIONES = ("distancia", "distancia2", "angulo")
    OPCIONES = {"tipo": ("distancia_igual", "dos_distancias", "distancia_angulo"), "esquina": ("chaflan", "inglete", "mezcla")}

    def dependencias(self):
        return _deps_refs(self.p["aristas"]) - {self.id}

    def ejecutar(self, estado, ctx):
        p, sm = self.p, _sm()
        grupo = {"tipo": p["tipo"], "distancia": ctx.evaluar(p["distancia"]),
                 "distancia2": ctx.evaluar(p["distancia2"]), "angulo": ctx.evaluar(p["angulo"], ANGULO),
                 "voltear": p["voltear"]}
        for cid, aristas in _por_cuerpo(p["aristas"], estado, tramos=_version_de(p, "version_tramos") == 2).items():
            c = estado.cuerpo(cid)
            avisos = []                  # B-855: si el conteo no llegó, aviso de 1 renglón (la compuerta no rechaza)
            _retocar(estado, self.id, c, sm.chaflan(
                c.forma, [dict(grupo, aristas=aristas)], cadena_tangente=p["cadena_tangente"], esquina=p["esquina"],
                avisos=avisos, solo_elegidas=_version_de(p, "version_cadena") == 2))
            for texto in avisos:
                ctx.aviso(texto)


class OpVaciado(Operacion):
    """Vaciado de Fusion [GUID-83A14252]: caras a quitar (o un cuerpo entero: queda hueco), espesor
    interior/exterior, dirección y cadena tangente."""
    TIPO, ETIQUETA, ICONO = "vaciado", "Vaciado", "▢"
    PARAMS = {"caras": [], "cuerpos": [], "espesor_interior": "", "espesor_exterior": "",
              "direccion": "interior", "tangente": True, "tipo": "afilado", "version_vaciado": 4}
    EXPRESIONES = ("espesor_interior", "espesor_exterior")
    OPCIONES = {"direccion": ("interior", "exterior", "ambos"), "tipo": ("afilado", "redondeado")}
    migrar_receta = _migrador("version_vaciado")     # B-2115: lo guardado abre igual, con aviso

    def dependencias(self):
        return (_deps_refs(self.p["caras"]) | _deps_objetivo(self.p["cuerpos"])) - {self.id}

    def ejecutar(self, estado, ctx):
        p, sm = self.p, _sm()
        grupos = _por_cuerpo(p["caras"], estado, "caras") if p["caras"] else {}
        for cid in p["cuerpos"]:
            grupos.setdefault(estado.cuerpo(cid).id, [])
        if not grupos:
            raise ErrorOperacion("Elegí caras a quitar o un cuerpo para vaciar.")
        for cid, caras in grupos.items():
            c = estado.cuerpo(cid)
            # Espesor vacío = el de la regla de plástico del componente (Fusion: la regla da Thickness y la usa Shell).
            interior = str(p["espesor_interior"] or "").strip() or espesor_plastico(estado, (cid,), "1 mm")
            exterior = str(p["espesor_exterior"] or "").strip() or espesor_plastico(estado, (cid,), "1 mm")
            # 3: pared pesada, directo (B-1982); 4: placa con relieve grande, directo por niveles (B-2219)
            avisos, version = [], _version_de(p, "version_vaciado", ultima=4)
            nueva = sm.vaciado(c.forma, caras, espesor_interior=ctx.evaluar(interior),
                               espesor_exterior=ctx.evaluar(exterior), direccion=p["direccion"],
                               tangente=p["tangente"], tipo=p["tipo"], avisos=avisos,
                               abierta_es_error=version >= 2, rapido=version >= 3, esquina_viva=version >= 3,
                               placas_primero=version >= 4)
            if version >= 3:       # B-2173: piezas sueltas = cuerpos aparte, como Fusion
                poner_resultado(estado, ctx, self.id, c, nueva)
            else:
                if len(geo.solidos(nueva)) > len(geo.solidos(c.forma)):
                    avisos.append("Quedaron piezas sueltas en un cuerpo.")
                c.forma = nueva
            for texto in avisos:
                ctx.aviso(texto)


class OpDesmoldeo(Operacion):
    """Desmoldeo de Fusion [GUID-83C650C2]: plano fijo (da la dirección de extracción y el plano neutro),
    caras a inclinar, ángulo, un lado / dos lados / simétrico y voltear la dirección.

    `modo_angulo`: "absoluto" (desde la dirección de extracción; lo que hacían las recetas anteriores) o "relativo"
    (se suma al desmoldeo que la cara ya tiene; es el modo por defecto de Fusion y lo que usan la herramienta y el
    diálogo). `tipo` "linea_particion" (Draft › Parting Line › Fix Parting Line): `plano` pasa a ser la dirección de
    extracción (plano, cara plana o eje) y `herramienta_particion` la línea (plano, cara plana o curva plana):
    las caras giran alrededor de su intersección con ella. Con `linea` "mover" (Move Parting Line) la línea de partición
    se corre: `lado_mover` "arriba" (hacia donde apunta la extracción) hace girar cada cara entera alrededor de su borde más
    atrás, "abajo" alrededor del más adelante y "ambos" deja la línea donde está; `aristas_fijas` (Fixed Edges) pone la
    bisagra en esa arista. La ayuda de Fusion no define la geometría exacta: es una interpretación."""
    TIPO, ETIQUETA, ICONO = "desmoldeo", "Desmoldeo", "◿"
    PARAMS = {"plano": None, "caras": [], "angulo": "3 deg", "lados": "uno", "angulo2": "3 deg", "voltear": False,
              "tipo": "plano_fijo", "modo_angulo": "absoluto", "herramienta_particion": None, "linea": "fija",
              "lado_mover": "ambos", "aristas_fijas": [], "cadena_tangente": True}
    EXPRESIONES = ("angulo", "angulo2")
    OPCIONES = {"lados": ("uno", "dos", "simetrico"), "tipo": ("plano_fijo", "linea_particion"),
                "modo_angulo": ("absoluto", "relativo"), "linea": ("fija", "mover"),
                "lado_mover": ("arriba", "ambos", "abajo")}

    def dependencias(self):
        return _deps_refs(self.p["plano"], self.p["caras"], self.p.get("herramienta_particion"),
                          self.p.get("aristas_fijas")) - {self.id}

    def ejecutar(self, estado, ctx):
        p, sm = self.p, _sm()
        if not p["plano"]:
            raise ErrorOperacion("Elegí el plano fijo (cara plana o plano).")
        e = _resolver(p["plano"], estado)
        if p["tipo"] == "linea_particion":
            if not p.get("herramienta_particion"):
                raise ErrorOperacion("Elegí la herramienta de partición.")
            if e.tipo not in ("plano", "cara", "eje", "arista", "curva_boceto") or (e.plano is None and e.eje is None):
                raise ErrorOperacion("Dirección: un plano, una cara plana o un eje.")
            pull = e.plano.normal if e.plano is not None else e.eje[1]
        else:
            plano = ent.como_plano(e)
            pull = plano.normal
        # Con una cara, la extracción va hacia afuera del material que esa cara limita (al revés de su
        # normal exterior): el cuerpo se angosta alejándose de la cara fija, como en Fusion.
        direccion = -pull if e.tipo == "cara" else pull
        direccion = -direccion if p["voltear"] else direccion
        if p["tipo"] == "linea_particion":
            h = _resolver(p["herramienta_particion"], estado)
            try:
                plano = ent.como_plano(h) if h.plano is not None and h.tipo in ("plano", "cara") else                     sm.plano_de_particion(h.forma, direccion)
            except sm.geo.ErrorGeometria as err:
                raise ErrorOperacion(str(err)) from err
        mover = p["tipo"] == "linea_particion" and p.get("linea") == "mover"
        for cid, caras in _por_cuerpo(p["caras"], estado, "caras").items():
            c = estado.cuerpo(cid)
            if mover and p.get("aristas_fijas"):      # las aristas fijas son la bisagra: el plano neutro pasa por la primera
                fija = _resolver_todas(p["aristas_fijas"], estado, ("arista",))[0]
                plano = sm.plano_de_extremo([fija.forma], direccion, "min")
            elif mover and p.get("lado_mover", "ambos") != "ambos":   # la cara entera gira alrededor de su borde del lado contrario
                plano = sm.plano_de_extremo(caras, direccion, "min" if p["lado_mover"] == "arriba" else "max")
            c.forma = sm.desmoldeo(c.forma, caras, direccion, ctx.evaluar(p["angulo"], ANGULO), plano,
                                   lados=p["lados"], angulo2=ctx.evaluar(p["angulo2"], ANGULO),
                                   modo_angulo=p["modo_angulo"], cadena_tangente=p.get("cadena_tangente", True))


class OpEscala(Operacion):
    """Escala de Fusion [GUID-D3F6F79B]: cuerpos, punto base, uniforme o no uniforme (X, Y, Z)."""
    TIPO, ETIQUETA, ICONO = "escala", "Escala", "⤢"
    PARAMS = {"cuerpos": [], "bocetos": [], "punto": None, "tipo": "uniforme", "factor": "1", "fx": "1", "fy": "1", "fz": "1",
              "version_escala": 2}
    EXPRESIONES = ("factor", "fx", "fy", "fz")
    OPCIONES = {"tipo": ("uniforme", "no_uniforme")}
    migrar_receta = _migrador("version_escala")     # B-2041: una receta vieja conserva sus caras B-spline

    def dependencias(self):
        return (_deps_objetivo(self.p["cuerpos"]) | set(self.p.get("bocetos") or []) | _deps_refs(self.p["punto"])) - {self.id}

    def ejecutar(self, estado, ctx):
        p, sm = self.p, _sm()
        if not p["cuerpos"] and not p.get("bocetos"):
            raise ErrorOperacion("Elegí los cuerpos o los bocetos a escalar.")
        punto = ent.como_punto(_resolver(p["punto"], estado)) if p["punto"] else np.zeros(3)
        def E(k):
            valor, dimension = evaluar(p[k], "escalar", ctx.valores, con_dimension=True)
            if dimension not in (None, SIN_DIMENSION):
                raise ErrorOperacion(f"El factor no lleva unidad: «{p[k]}».")
            return ctx.evaluar(valor, "escalar")
        if p.get("bocetos"):
            if p["tipo"] != "uniforme":
                raise ErrorOperacion("Un boceto solo se escala de forma uniforme.")
            f = E("factor")
            m = np.diag([f, f, f, 1.0])
            m[:3, 3] = (1 - f) * punto
            _bocetos_transformados(self, estado, p["bocetos"], m, False, f)
        for cid in p["cuerpos"]:
            c = estado.cuerpo(cid)
            factores = [E("factor")] * 3 if p["tipo"] == "uniforme" else [E("fx"), E("fy"), E("fz")]
            escala = np.diag([*factores, 1.0])
            escala[:3, 3] = (1 - np.array(factores)) * punto
            if p["tipo"] == "uniforme":
                c.forma = sm.escalar(c.forma, punto, factor=factores[0])
            else:
                c.forma = sm.escalar(c.forma, punto, factores=tuple(factores))
                if _version_de(p, "version_escala") == 2:   # B-2041: lo plano sigue plano; lo recto, recto
                    from ..nucleo.solidos_crear_solevacion import _canonizar
                    c.forma = _canonizar(c.forma)
            anotar_movimiento(estado, c, escala)
            caja = geo.caja_envolvente(c.forma)
            if caja is not None:                    # el mismo tope de 1 km que mover, crear y extruir
                acotar(float(np.abs(caja).max()), LONGITUD)
            if getattr(c, "tipo", "solido") == "solido" and geo.sin_volumen(c.forma):
                raise ErrorOperacion(f"«{c.nombre}» queda sin volumen con esa escala.")


class OpDesfaseCara(Operacion):
    """Cara de desfase / Pulsar-tirar de Fusion [SLD-OFFSET-FACES]: mueve caras a lo largo de su normal."""
    TIPO, ETIQUETA, ICONO = "desfase_cara", "Desfase de cara", "⇱"
    PARAMS = {"caras": [], "distancia": "1 mm", "tangente": True, "origen": "",   # origen "pulsar_tirar": lo creó ese comando
              "version_desfase": 2}
    EXPRESIONES = ("distancia",)
    migrar_receta = _migrador("version_desfase")     # B-2456: un paso guardado abre igual, con aviso

    def dependencias(self):
        return _deps_refs(self.p["caras"]) - {self.id}

    def ejecutar(self, estado, ctx):
        for cid, caras in _por_cuerpo(self.p["caras"], estado, "caras").items():
            c = estado.cuerpo(cid)
            avisos = []                  # B-855: si el conteo no llegó, aviso de 1 renglón (la compuerta no rechaza)
            c.forma = _sm().desfasar_caras(c.forma, caras, ctx.evaluar(self.p["distancia"]),
                                           tangente=self.p["tangente"], avisos=avisos,
                                           estricto=_version_de(self.p, "version_desfase") == 2)
            for texto in avisos:
                ctx.aviso(texto)


class OpDesfaseAristas(Operacion):
    """Desfase de aristas o curvas (Offset Edge / Offset Face Loop de Plasticity): un boceto NUEVO con curvas a una
    distancia de las elegidas, sin tocar ni cortar el cuerpo. Las aristas (de cuerpos o curvas de un boceto) se unen en
    cadenas y se desfasan sobre un plano: el de `plano` (cara o plano) o, si no se da, el que contiene a todas.
    distancia > 0 = a la derecha del recorrido de la cadena (las cerradas crecen); `simetrico` hace los dos lados.
    El boceto resultante es fijo (como una proyección): sigue al modelo, pero no se edita a mano."""
    TIPO, ETIQUETA, ICONO = "desfase_aristas", "Desfase de aristas", "⇉"
    PARAMS = {"referencias": [], "plano": None, "distancia": "1 mm", "simetrico": False, "esquinas": "redondas"}
    EXPRESIONES = ("distancia",)
    OPCIONES = {"esquinas": ("redondas", "vivas")}
    BOCETO_DERIVADO = True          # genera un boceto (de lectura): la API lo acepta en extruir, revolucionar, etc.
    boceto = Boceto()               # sin curvas propias: lo que se dibuja sale de `ejecutar`

    def dependencias(self):
        return _deps_refs(self.p["referencias"], self.p["plano"]) - {self.id}

    def ejecutar(self, estado, ctx):
        from ..nucleo import desfase_aristas as da
        from ..nucleo.perfiles import proyectar_forma
        p = self.p
        if not p["referencias"]:
            raise ErrorOperacion("Elegí las aristas o curvas a desfasar.")
        formas = [e.forma for e in _resolver_todas(p["referencias"], estado, ("arista", "curva_boceto"))]
        try:
            plano = ent.como_plano(_resolver(p["plano"], estado)) if p["plano"] else da.plano_de_aristas(formas)
            alambres = da.desfasar_aristas(formas, plano, ctx.evaluar(p["distancia"]), p["simetrico"], p["esquinas"])
        except geo.ErrorGeometria as e:
            raise ErrorOperacion(str(e)) from None
        boceto = Boceto()
        prims = [prim for w in alambres for prim in proyectar_forma(w, plano)[0]]
        boceto.agregar_proyeccion(prims, ())
        estado.bocetos[self.id] = BocetoResuelto(self.id, self.nombre, boceto, plano,
                                                 detectar_boceto(boceto, plano), resolver(boceto, {}))


class OpReemplazarCara(Operacion):
    """Reemplazar cara de Fusion [GUID-CA081251]: lleva caras del cuerpo hasta una cara o plano destino. `cadena_tangente`
    (Tangent Chain) suma a las caras de origen las que les siguen tangentes."""
    TIPO, ETIQUETA, ICONO = "reemplazar_cara", "Reemplazar cara", "⇥"
    PARAMS = {"caras": [], "destino": None, "cadena_tangente": False}

    def dependencias(self):
        return _deps_refs(self.p["caras"], self.p["destino"]) - {self.id}

    def ejecutar(self, estado, ctx):
        if not self.p["destino"]:
            raise ErrorOperacion("Elegí la cara o el plano destino.")
        e = _resolver(self.p["destino"], estado)
        destino = e.forma if e.tipo == "cara" else ent.como_plano(e)
        for cid, caras in _por_cuerpo(self.p["caras"], estado, "caras").items():
            c = estado.cuerpo(cid)
            if self.p.get("cadena_tangente"):
                caras = _sm().caras_en_cadena(c.forma, caras)
            c.forma = _sm().reemplazar_cara(c.forma, caras, destino)


class OpEditarCara(Operacion):
    """Editar cara de Fusion (Edit Face), con grilla B-spline en lugar de T-Spline (`nucleo/editar_cara.py`): `n_u` y `n_v` son
    los factores de Dividir caras, `espaciado` su Espaciado de contorno, `cortes_u` y `cortes_v` las líneas que sumó la extrusión
    con Alt (fracciones de 0 a 1) y `desplazamientos` {"i,j": [dx, dy, dz]}, los puntos movidos de la grilla."""
    TIPO, ETIQUETA, ICONO = "editar_cara", "Editar cara", "✥"
    PARAMS = {"cara": None, "n_u": 1, "n_v": 1, "desplazamientos": {}, "cortes_u": [], "cortes_v": [], "espaciado": "0 mm"}
    REFS = ("cara",)
    EXPRESIONES = ("espaciado",)

    def dependencias(self):
        return _deps_refs([self.p["cara"]]) - {self.id}

    def ejecutar(self, estado, ctx):
        from ..nucleo import editar_cara
        if not self.p["cara"]:
            raise ErrorOperacion("Elegí la cara.")
        try:
            despl = {tuple(map(int, k.split(","))): d for k, d in self.p["desplazamientos"].items()}
        except ValueError as e:
            raise ErrorOperacion("Los puntos de la grilla se escriben «i,j».") from e
        for cid, caras in _por_cuerpo([self.p["cara"]], estado, "caras").items():
            c = estado.cuerpo(cid)
            c.forma = editar_cara.editar_cara(c.forma, caras[0], int(self.p["n_u"]), int(self.p["n_v"]), despl, self.p["cortes_u"],
                                              self.p["cortes_v"], ctx.evaluar(self.p["espaciado"]))


def _herramienta(ref, estado):
    """Herramienta de corte: cara, plano (geo.Plano), cuerpo o arista."""
    e = _resolver(ref, estado)
    if e.tipo in ("plano", "boceto"):
        return ent.como_plano(e)
    return e.forma


def _herramientas_division(refs, estado, forma, extender):
    """Las herramientas de Dividir cuerpo (H-127): `refs` es una o varias; las curvas de un mismo boceto cortan como un
    solo trazo barrido en la normal del boceto (H-128)."""
    sueltas, trazos = [], {}
    for ref in refs if isinstance(refs, list) else [refs]:
        e = _resolver(ref, estado)
        if e.tipo == "curva_boceto":
            trazos.setdefault(ref["boceto"], (e.plano.normal, []))[1].append(e.forma)
        else:
            sueltas.append(_herramienta(ref, estado))
    for normal, aristas in trazos.values():
        sueltas += _sm().cortina_de_curvas(aristas, normal, forma, extender=extender)
    return sueltas


class OpDividirCara(Operacion):
    """Dividir cara de Fusion [GUID-BA98BF29]: parte caras con una cara, un plano o aristas.
    `tipo`: «superficie» (Split with Surface), «vector» (Along Vector, con `direccion`) o «cercano» (Closest Point).
    `cadena` (Chain Selection) suma a las caras las que les siguen tangentes."""
    TIPO, ETIQUETA, ICONO = "dividir_cara", "Dividir cara", "⊟"
    PARAMS = {"caras": [], "herramienta": None, "extender": True, "tipo": "superficie", "direccion": None, "cadena": False}
    OPCIONES = {"tipo": ("superficie", "vector", "cercano")}

    def dependencias(self):
        return _deps_refs(self.p["caras"], self.p["herramienta"], self.p["direccion"]) - {self.id}

    def ejecutar(self, estado, ctx):
        if not self.p["herramienta"]:
            raise ErrorOperacion("Elegí la herramienta de división.")
        herramienta = _herramienta(self.p["herramienta"], estado)
        direccion = ent.direccion(_resolver(self.p["direccion"], estado)) if self.p["direccion"] else None
        for cid, caras in _por_cuerpo(self.p["caras"], estado, "caras").items():
            c = estado.cuerpo(cid)
            if self.p.get("cadena"):
                caras = _sm().caras_en_cadena(c.forma, caras)
            c.forma = _sm().dividir_cara(c.forma, caras, herramienta, extender=self.p["extender"],
                                         tipo=self.p["tipo"], direccion=direccion)


class OpDividirCuerpo(Operacion):
    """Dividir cuerpo de Fusion [SLD-SPLIT-BODY-SOLID]: el cuerpo queda partido en varios cuerpos."""
    TIPO, ETIQUETA, ICONO = "dividir_cuerpo", "Dividir cuerpo", "⊘"
    # version_dividir 2 (B-2592): descarta láminas sin volumen
    PARAMS = {"cuerpo": "", "herramienta": None, "extender": True, "version_dividir": 2}
    migrar_receta = _migrador("version_dividir")

    def dependencias(self):
        return (_deps_objetivo(self.p["cuerpo"]) | _deps_refs(self.p["herramienta"])) - {self.id}

    def ejecutar(self, estado, ctx):
        if not self.p["cuerpo"] or not self.p["herramienta"]:
            raise ErrorOperacion("Elegí el cuerpo a dividir y la herramienta.")
        c = estado.cuerpo(self.p["cuerpo"])
        nuevo = _version_de(self.p, "version_dividir") == 2
        herr = _herramientas_division(self.p["herramienta"], estado, c.forma, self.p["extender"])
        partes = _sm().dividir_con_varias(c.forma, herr, extender=self.p["extender"])
        if geo.solidos(c.forma):
            utiles = [p for p in partes if not geo.sin_volumen(p)]
            if nuevo:
                partes = utiles
            elif len(utiles) < len(partes):
                ctx.aviso("Quedó una parte sin volumen.")
        if len(partes) < 2:
            raise ErrorOperacion("La herramienta no divide el cuerpo.")
        c.forma = partes[0]
        for parte in partes[1:]:
            estado.nuevo_cuerpo(self.id, parte, c.tipo, **atributos_copia(c))


class OpDivisionSilueta(Operacion):
    """División de silueta de Fusion [SLD-REF-SILHOUETTE-SPLIT]: parte el cuerpo por su silueta vista desde una
    dirección. `operacion`: «caras» (Split Faces Only: el cuerpo sigue siendo uno), «vaciado» (Split Shelled Body) o
    «solido» (Split Solid Body): estos dos lo parten en dos cuerpos si la línea de partición es plana."""
    TIPO, ETIQUETA, ICONO = "division_silueta", "División de silueta", "◐"
    PARAMS = {"cuerpo": "", "direccion": None, "operacion": "caras"}
    OPCIONES = {"operacion": ("caras", "vaciado", "solido")}

    def dependencias(self):
        return (_deps_objetivo(self.p["cuerpo"]) | _deps_refs(self.p["direccion"])) - {self.id}

    def ejecutar(self, estado, ctx):
        if not self.p["cuerpo"] or not self.p["direccion"]:
            raise ErrorOperacion("Elegí el cuerpo y la dirección de vista.")
        c = estado.cuerpo(self.p["cuerpo"])
        d = ent.direccion(_resolver(self.p["direccion"], estado))
        if self.p["operacion"] == "caras":
            c.forma = _sm().division_silueta(c.forma, d)
            return
        partes = _sm().division_silueta_cuerpo(c.forma, d, modo=self.p["operacion"])
        c.forma = partes[0]
        for parte in partes[1:]:
            estado.nuevo_cuerpo(self.id, parte, c.tipo, **atributos_copia(c))


class OpAlinear(Operacion):
    """Alinear de Fusion [SLD-ALIGN-CMD]: lleva una referencia de los cuerpos (punto, plano o eje) sobre
    otra; planos enfrentados, ejes coincidentes; «Voltear» gira 180° y «Ángulo» gira de a 90° (o lo que se pida)."""
    TIPO, ETIQUETA, ICONO = "alinear", "Alinear", "⇶"
    PARAMS = {"cuerpos": [], "componentes": [], "origen": None, "destino": None, "voltear": False, "copiar": False, "angulo": 0,
              "version_centro": 2, "otros_cuerpos": None, "centrar": True}  # selección explícita del panel; None en recetas anteriores y en la API
    migrar_receta = _migrador("version_centro")      # B-560: las recetas viejas toman la cara por el origen de su plano

    def giro(self, evaluar):
        return ["alinear", bool(self.p["voltear"]), str(self.p["angulo"])]

    def dependencias(self):
        return (_deps_objetivo(self.p["cuerpos"]) | _deps_objetivo(self.p.get("componentes") or [])
                | _deps_refs(self.p["origen"], self.p["destino"])) - {self.id}

    @staticmethod
    def _dato(e, centro=True):
        if e.tipo in ("vertice", "punto", "punto_boceto"):
            return {"tipo": "punto", "punto": ent.como_punto(e)}
        if e.tipo == "eje" or (e.tipo in ("arista", "curva_boceto") and e.eje is not None):
            p, d = ent.como_eje(e)
            return {"tipo": "eje", "punto": p, "direccion": d}
        if e.plano is not None:
            # B-560: una cara plana se toma por su centro (Fusion se engancha ahí); el origen de su superficie podía
            # caer lejos y Voltear o Girar hacian saltar la pieza fuera de la cara de destino.
            punto = ent.como_punto(e) if centro and e.tipo == "cara" else e.plano.origen
            return {"tipo": "plano", "origen": punto, "normal": e.plano.normal}
        if e.tipo == "cara":
            p, d = ent.como_eje(e)
            return {"tipo": "eje", "punto": p, "direccion": d}
        raise ErrorOperacion("Referencia de alineación: punto, plano o eje.")

    def ejecutar(self, estado, ctx):
        p = self.p
        if not p["cuerpos"] or not p["origen"] or not p["destino"]:
            raise ErrorOperacion("Elegí los cuerpos, el origen y el destino.")
        centro = _version_de(p, "version_centro") == 2
        _, m = _sm().alinear(None, self._dato(_resolver(p["origen"], estado), centro),
                             self._dato(_resolver(p["destino"], estado), centro), voltear=p["voltear"],
                             angulo=float(p.get("angulo") or 0), centrar=bool(p.get("centrar", True)))
        if p.get("componentes"):
            from .ops_ensamblar import _comp_o_error, _mover_componentes, copiar_componente, familia
            elegidos = list(dict.fromkeys(_comp_o_error(estado, c) for c in p["componentes"]))
            if p["copiar"]:
                raices = [c for c in elegidos if not any(c in familia(estado, otro) for otro in elegidos if otro != c)]
                for i, c in enumerate(raices, 1):
                    nuevo = f"{self.id}.s{i}"
                    copiar_componente(estado, c, nuevo, self.id, lambda cuerpo: cuerpo.forma.copia()
                                      if cuerpo.tipo == "malla" else geo.transformar(cuerpo.forma, np.identity(4)),
                                      estado.componentes[c].get("padre") or "")
                    _mover_componentes(estado, familia(estado, nuevo), m)
            else:
                comps = set().union(*(familia(estado, c) for c in elegidos))
                _mover_componentes(estado, comps, m)
            return
        for cid in p["cuerpos"]:
            c = estado.cuerpo(cid)
            nueva = geo.transformar(c.forma, m)
            if p["copiar"]:
                cid = estado.nuevo_cuerpo(self.id, nueva, c.tipo, nombre=estado.nombre_de_copia(c.nombre),
                                          **atributos_copia(c))
                anotar_movimiento(estado, estado.cuerpos[cid], m)
            else:
                c.forma = nueva
                anotar_movimiento(estado, c, m)


class OpQuitarEmpalmes(Operacion):
    """«Quitar empalmes» (PL6, Remove Fillets de Plasticity): quita de cada cuerpo TODOS los
    redondeos con radio <= radio_max (defeaturing, caras cilíndricas con arista recta contra una cara
    plana: los agujeros taladrados no entran) y une la topología que queda."""
    TIPO, ETIQUETA, ICONO = "quitar_empalmes", "Quitar empalmes", "⌒"
    PARAMS = {"cuerpos": [], "radio_max": "5 mm"}
    EXPRESIONES = ("radio_max",)

    def dependencias(self):
        return _deps_objetivo(self.p["cuerpos"]) - {self.id}

    def ejecutar(self, estado, ctx):
        p = self.p
        r = ctx.evaluar(p["radio_max"])
        for cid in p["cuerpos"]:
            c = estado.cuerpo(cid)
            c.forma, radios = _sm().quitar_empalmes(c.forma, r)
            ctx.aviso(f"{c.nombre}: se quitaron {sum(n for _r, n in radios)} empalme(s) con radio "
                      + ", ".join(f"{radio:g} mm ×{n}" for radio, n in radios))


class OpEliminarOperaciones(Operacion):
    """«Eliminar operaciones» (PLA-9, Remove Features de Fusion › Simplify): quita de cada cuerpo los
    empalmes, chaflanes y agujeros de los tipos pedidos con medida hasta `tamano` (defeaturing) y une la
    topología que queda."""
    TIPO, ETIQUETA, ICONO = "eliminar_operaciones", "Eliminar operaciones", "⊘"
    PARAMS = {"cuerpos": [], "tipos": ["empalme", "chaflan", "agujero"], "tamano": "5 mm"}
    EXPRESIONES = ("tamano",)

    def dependencias(self):
        return _deps_objetivo(self.p["cuerpos"]) - {self.id}

    def ejecutar(self, estado, ctx):
        from ..nucleo import simplificar
        p = self.p
        tamano = ctx.evaluar(p["tamano"])
        for cid in p["cuerpos"]:
            c = estado.cuerpo(cid)
            o_marco = c.forma
            c.forma, cuantas = simplificar.quitar_operaciones(o_marco, tamano, p["tipos"])
            if o_marco.IsSame(c.forma):
                raise ErrorOperacion(f"{c.nombre}: las caras no cierran el hueco.")
            ctx.aviso(f"{c.nombre}: se quitaron " + ", ".join(f"{n} {tipo}" for tipo, n in cuantas.items() if n))


class OpBorrarCaras(Operacion):
    """Borrar caras (Suprimir de Fusion sobre caras [SLD-DELETE]): quita caras y cierra el hueco
    extendiendo las vecinas (defeaturing)."""
    TIPO, ETIQUETA, ICONO = "borrar_caras", "Borrar caras", "⌫"
    PARAMS = {"caras": []}

    def dependencias(self):
        return _deps_refs(self.p["caras"]) - {self.id}

    def ejecutar(self, estado, ctx):
        for cid, caras in _por_cuerpo(self.p["caras"], estado, "caras").items():
            c = estado.cuerpo(cid)
            c.forma = _sm().quitar_caras(c.forma, caras)


registrar_operacion(OpMover, OpQuitar, OpEmpalme, OpChaflan, OpVaciado, OpDesmoldeo, OpEscala, OpDesfaseCara,
                    OpDesfaseAristas, OpReemplazarCara, OpEditarCara, OpDividirCara, OpDividirCuerpo, OpDivisionSilueta, OpAlinear, OpBorrarCaras,
                    OpApoyar, OpQuitarEmpalmes, OpEliminarOperaciones)
