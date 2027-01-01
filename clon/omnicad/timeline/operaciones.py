# -*- coding: utf-8 -*-
"""
Operaciones (features) del timeline.

Equivalencias con Fusion 360 (informe_analisis.md §3.1, §3.3, §5):
  - Cada operación es un paso del timeline (Feature ↔ TimelineObject 1:1).
  - Patrón "objeto de entrada": cada operación es un objeto de DATOS serializable
    (lo que en Fusion es `createInput(...)`), y `ejecutar()` lo aplica al modelo
    (lo que en Fusion es `add(input)`).
  - `operacion` replica FeatureOperations: nuevo cuerpo / unir / cortar / intersecar.
  - Las primitivas (caja, cilindro, esfera, toroide) son operaciones del timeline,
    como BoxFeature… TorusFeature en Fusion.
"""
import copy
import functools
import itertools
import json
import math
import re

import numpy as np

from ..nucleo import geometria as geo
from ..nucleo import intercambio
from ..nucleo import referencias as refs
from ..nucleo import revision as rv
from ..nucleo.formas_ipc import es_forma
from ..nucleo.malla import Malla
from . import congelado
from . import entidades as ent
from ..nucleo.perfiles import UNIDA, buscar_perfiles, cara_sin_area, detectar_boceto, referencia
from ..restricciones import Boceto, resolver
from ..restricciones.boceto import ErrorBoceto, Texto, distancia_punto_recta, expresiones_de_texto, validar_valor_cota
from .parametros import (ANGULO, ESCALAR, LONGITUD, ErrorExpresion, ErrorMagnitud, acotar, evaluar, nombres_usados,
                         renombrar_en, renombrar_en_texto, texto_con_valores)

OPERACIONES_CUERPO = {"nuevo": "Cuerpo nuevo", "unir": "Unir", "cortar": "Cortar", "intersecar": "Intersecar"}
OPERACIONES_COMBINAR = {"unir": "Unir", "cortar": "Cortar", "intersecar": "Intersecar"}


class ErrorOperacion(RuntimeError):
    """Un paso no se pudo calcular. `campo` (opcional): la clave del campo de la tarjeta que lo causó, para marcarlo."""

    def __init__(self, *args, campo=""):
        super().__init__(*args)
        self.campo = campo


class ParametroMalFormado(ErrorOperacion):
    """Un parámetro del paso no tiene la forma esperada: texto donde va una referencia, None en una lista, un
    dict sin sus claves… `valor` es el objeto que llegó; `Operacion.calcular` lo busca en los parámetros del
    paso para nombrar el `campo` («pivote», «aristas[0]»)."""

    def __init__(self, valor, detalle, campo=""):
        self.valor, self.detalle, self.campo = valor, detalle, campo
        donde = f" «{campo}»" if campo else ""
        super().__init__(f"Parámetro mal formado{donde}: llegó {ent.describir_valor(valor)}; {detalle}")


def id_cuerpo(valor):
    """Id del cuerpo de un campo de cuerpos, que acepta las dos formas: el id (texto, p. ej. "op1.c1") o la
    referencia {"tipo": "cuerpo", "cuerpo": "op1.c1"} (la de los campos de caras). Otra cosa: ParametroMalFormado."""
    if isinstance(valor, str):
        return valor
    if isinstance(valor, dict) and valor.get("tipo") == "cuerpo" and isinstance(valor.get("cuerpo"), str):
        return valor["cuerpo"]
    raise ParametroMalFormado(valor, 'se esperaba un cuerpo: su id (texto, p. ej. "op1.c1") o '
                                     '{"tipo": "cuerpo", "cuerpo": "op1.c1"}')


def _regla_plastico(estado, cuerpos=()):
    """Dict de la regla de plástico aplicable: la del componente de `cuerpos` y, sin cuerpos (cuerpo nuevo), la única
    regla asignada en el diseño (Fusion usa la del componente en el que se trabaja). None si no hay regla."""
    for cid in cuerpos:
        cuerpo = estado.cuerpos.get(id_cuerpo(cid))
        regla = (estado.componentes.get((cuerpo.componente if cuerpo else "") or "") or {}).get("regla_plastico")
        if regla:
            return regla
    if cuerpos:                    # el componente del cuerpo que se toca no tiene regla: no se toma la de otro
        return None
    asignadas = [c["regla_plastico"] for c in estado.componentes.values() if c.get("regla_plastico")]
    return asignadas[0] if len(asignadas) == 1 else None


def espesor_plastico(estado, cuerpos=(), por_defecto="1 mm"):
    """Espesor de pared de las herramientas de plástico: el de la regla del componente de `cuerpos` y, sin cuerpos
    (cuerpo nuevo), el de la única regla asignada en el diseño (Fusion usa la del componente en el que se trabaja).
    `por_defecto` (el de cada herramienta) si no hay regla."""
    regla = _regla_plastico(estado, cuerpos)
    return f"{regla['espesor']:g} mm" if regla else por_defecto


def angulo_desmoldeo_plastico(estado, cuerpos=()):
    """Ángulo de desmoldeo (Draft Angle) de la regla de plástico: como `espesor_plastico`, pero devuelve el ángulo
    en grados; 0 deg si no hay regla. Lo usan Nervio y Red al arrancar (Fusion: la regla da Draft Angle y lo usan
    Rib y Web)."""
    regla = _regla_plastico(estado, cuerpos)
    return f"{regla['angulo_desmoldeo']:g} deg" if regla else "0 deg"


def radio_nominal_plastico(estado, cuerpos=()):
    """Radio nominal (Nominal Radius) de la regla de plástico: como `espesor_plastico`, pero devuelve el radio en mm;
    0 mm si no hay regla. Lo usa la Red al arrancar (Fusion: la regla da Nominal Radius y lo usa Web)."""
    regla = _regla_plastico(estado, cuerpos)
    return f"{regla.get('radio_nominal', 0):g} mm" if regla else "0 mm"


# ---------------------------------------------------------------- estado del modelo
class Cuerpo:
    """Cuerpo del modelo. `tipo`: "solido" | "superficie" | "malla" (como los cuerpos de Fusion).
    `apariencia` (color RGB 0..1) y `material` (nombre de la biblioteca) los fijan las operaciones
    Aspecto y Material físico; `componente` agrupa cuerpos (ENSAMBLAR › Nuevo componente)."""

    # B-2368: matriz 4×4 (16 números) de lo que se movió el cuerpo desde que hay una calcomanía pegada; None: no se movió.
    # Solo memoria, y solo existe en el cuerpo movido: la caché del proyecto no guarda ese paso y al abrir se recalcula.
    pose = None

    def __init__(self, id, nombre, forma, op_id, tipo="solido", apariencia=None, material=None, componente="",
                 origen=(), pose=None):
        self.id, self.nombre, self.forma, self.op_id = id, nombre, forma, op_id
        self.tipo, self.apariencia, self.material, self.componente = tipo, apariencia, material, componente
        self.origen = tuple(origen)     # ids de los cuerpos de los que es copia, el más cercano primero (solo memoria)
        if pose is not None:
            self.pose = pose

    def copia(self):
        return Cuerpo(self.id, self.nombre, self.forma, self.op_id, self.tipo, self.apariencia, self.material,
                      self.componente, self.origen, self.pose)


_CURVAS = {}      # (forma, ¿reparar?) -> (forma reparada | None si es la misma, ¿dañada?): cada forma se mira una vez


def _revisar_curvas(forma, reparar):
    """`solidos_modificar.revisar_curvas` recordada (B-2517): (forma sana, ¿dañada?). Sin `reparar` solo mira; con él,
    dañada=True es que no se pudo reparar."""
    if not es_forma(forma):       # una malla o un cuerpo de plugin mal hecho
        return forma, False
    clave = (forma, reparar)
    if clave not in _CURVAS:
        from ..nucleo.solidos_modificar import revisar_curvas
        sana, mal = revisar_curvas(forma, reparar)
        if len(_CURVAS) >= 1000:    # retiene formas: acotado
            _CURVAS.clear()
        _CURVAS[clave] = (None if sana is forma else sana, mal)
    sana, mal = _CURVAS[clave]
    return (forma if sana is None else sana), mal


HEREDABLES = ("apariencia", "acabado", "material")     # propiedades que una copia toma de su original


def anotar_movimiento(estado, cuerpo, m):
    """Suma a `cuerpo.pose` la matriz 4×4 `m` con la que un paso lo movió, reflejó o escaló, para que la calcomanía pegada
    antes se mueva igual. Sin calcomanía en `estado` no anota nada. También lleva las sombras de rosca (H-114)."""
    if estado.roscas:
        from ..nucleo.solidos_crear_roscas import mover_sombra
        de = next((o for o in (cuerpo.id, *cuerpo.origen) if any(r["cuerpo"] == o for r in estado.roscas.values())), None)
        for clave, r in list(estado.roscas.items()):
            if r["cuerpo"] == de:      # el cuerpo movido cambia su registro; una copia suma el suyo
                estado.roscas[clave if de == cuerpo.id else f"{clave}>{cuerpo.id}"] = mover_sombra(r, m, cuerpo.id)
    if any("ancla" in d for d in estado.lienzos.values()):
        antes = np.identity(4) if cuerpo.pose is None else np.reshape(cuerpo.pose, (4, 4))
        cuerpo.pose = tuple((np.asarray(m, float) @ antes).ravel().tolist())


def atributos_copia(c):
    """Atributos para `EstadoModelo.nuevo_cuerpo` de una copia de `c` (simetría, patrón, mover › copiar…):
    hereda aspecto, material y componente, y recuerda de qué cuerpo sale."""
    return {"apariencia": c.apariencia, "material": c.material, "componente": c.componente,
            "origen": (c.id,) + tuple(getattr(c, "origen", ())), "pose": getattr(c, "pose", None)}


def propiedades_cuerpo(propiedades, cuerpo):
    """Propiedades del documento (`Documento.propiedades`) de `cuerpo`, con el aspecto, el acabado y el material
    que no tenga propios tomados del cuerpo del que es copia (como en Fusion, la copia se ve como el original)."""
    props = dict(propiedades.get(cuerpo.id) or {})
    for oid in getattr(cuerpo, "origen", ()):
        for k in HEREDABLES:
            if k not in props and k in (propiedades.get(oid) or {}):
                props[k] = propiedades[oid][k]
    return props


class BocetoResuelto:
    solver3d = None          # Resultado3D de la geometría 3D del boceto (None si no tiene)
    envuelto = None          # {"cara": referencia, "ancla": [u, v]} si el boceto está sobre la hoja de una cara curva (P-76)
    cara_hoja = None         # la cara con la que se armó `mapa`: `congelado.empacar` la guarda
    caja_hoja = None         # (x0, x1, y0, y1) de la hoja donde cabe el dibujo (`caja_de_hoja`): el relleno se recorta a ella (B-1466)
    mapa = None              # el `MapaDeCara` o `MapaExtrusion` de ese boceto envuelto (solo números: viaja del cálculo aislado); la vista pone el dibujo sobre la cara (P-76 F2)

    def __init__(self, op_id, nombre, boceto, plano, perfiles, solver):
        self.op_id, self.nombre, self.boceto, self.plano = op_id, nombre, boceto, plano
        self.perfiles, self.solver = perfiles, solver

    def poner_hoja(self, cara):
        """`mapa` y `caja_hoja` de un boceto envuelto, sacados de `cara` (no se guardan). La foto de un plugin guarda la
        cara: el mismo paso puede cambiarla después de dibujar, y sin el plugin ya no se la encontraría."""
        from ..nucleo.envolver import caja_de_hoja, hoja_de_cara
        mapa = hoja_de_cara(cara, self.envuelto["ancla"])
        caja = tuple(float(v) for v in caja_de_hoja(mapa, cara))
        self.cara_hoja, self.mapa, self.caja_hoja = cara, mapa, caja      # los tres o ninguno


TODAS = None     # lectura de un diccionario entero (se recorrió)


class _DictLeido(dict):
    """Diccionario del estado que anota qué claves lee un paso al calcularse (`TODAS` si lo recorrió): con eso el
    documento sabe si un paso posterior a una edición puede reusar su último resultado (memo por paso)."""

    def __init__(self, datos):
        super().__init__(datos)
        self.leidas = set()

    def _anotar(self, clave):
        if self.leidas is not TODAS:
            self.leidas.add(clave)

    def _todo(self):
        self.leidas = TODAS

    def __getitem__(self, clave):
        self._anotar(clave)
        return super().__getitem__(clave)

    def get(self, clave, defecto=None):
        self._anotar(clave)
        return super().get(clave, defecto)

    def __contains__(self, clave):
        self._anotar(clave)
        return super().__contains__(clave)

    def pop(self, clave, *defecto):
        self._anotar(clave)
        return super().pop(clave, *defecto)

    def setdefault(self, clave, defecto=None):
        self._anotar(clave)
        return super().setdefault(clave, defecto)

    def __iter__(self):
        self._todo()
        return super().__iter__()

    def __len__(self):
        self._todo()
        return super().__len__()

    def keys(self):
        self._todo()
        return super().keys()

    def values(self):
        self._todo()
        return super().values()

    def items(self):
        self._todo()
        return super().items()

    def copy(self):
        self._todo()
        return dict(super().items())

    def __eq__(self, otro):
        self._todo()
        return super().__eq__(otro)

    def __reversed__(self):
        self._todo()
        return super().__reversed__()

    def popitem(self):
        self._todo()
        return super().popitem()

    __hash__ = None


DICTS_ESTADO = ("cuerpos", "bocetos", "planos", "ejes", "puntos", "medidas", "componentes", "uniones", "lienzos", "herramientas",
                "retoques", "roscas", "planos_de_pieza")


class EstadoModelo:
    """Resultado acumulado del timeline hasta un paso: cuerpos y bocetos disponibles."""

    def __init__(self):
        self.cuerpos = {}
        self.bocetos = {}
        self.planos = {}           # planos de construcción: id de la operación → geo.Plano
        self.ejes = {}             # ejes de construcción: id → (punto, dirección unitaria, nombre)
        self.puntos = {}           # puntos de construcción: id → (punto, nombre)
        # cómo se dibuja un plano o eje de construcción: id → {"redimensionar", "limites"}, en (u0, v0, u1, v1) o (t0, t1);
        # sin `limites`, el tamaño que da la vista
        self.medidas = {}
        # B-2612: id de plano → ids de los cuerpos de donde sale: se mueve con ellos (`ops_ensamblar._mover_componentes`)
        self.planos_de_pieza = {}
        self.componentes = {}      # id → {"nombre", "padre", "matriz" 4x4, "fijo"} (ENSAMBLAR)
        self.uniones = {}          # id → datos de la unión (ENSAMBLAR › Unión)
        self.grupos_rigidos = []   # [[ids de componentes]] que se mueven juntos (ENSAMBLAR › Grupo rígido)
        self.lienzos = {}          # id → imagen sobre un plano (INSERTAR › Lienzo / Calcomanía)
        # id de paso → ((herramienta, operación, objetivo, tipo), …) que aplicó con `aplicar_resultado`: el patrón de
        # operaciones (OpPatron con objeto="operaciones") repite esa herramienta transformada.
        self.herramientas = {}
        # B-2550: id de paso → ((forma de antes, forma de después), …) de cada cuerpo que un empalme o chaflán retocó;
        # esos no tienen herramienta, y quien repite el paso la saca de la diferencia
        self.retoques = {}
        # H-114: clave → rosca cosmética (`nucleo.solidos_crear_roscas.registro_sombra`): el visor la pinta sobre la cara
        self.roscas = {}
        # id de cuerpo → forma que tenía antes del último Recortar (Destrimar recupera sus límites; SUP-5)
        self.recortes = {}
        # unión 2 → unión 1 de cada vínculo de movimiento vigente (ASM-2: una sola por unión y sin ciclos)
        self.vinculos = {}
        # ASM-17: id de cada restricción de componentes ya aplicada → {"nombre", "p"}; «Resolver todas» las vuelve a cumplir
        self.restricciones = {}
        self.contador_cuerpos = 0
        self.componente_activo = ""   # ASM-9: lo que crea el paso en curso entra en este componente ("" = la raíz)
        self.operaciones = []         # lista del documento (la pone Documento.estado_en): resolver un paso por id

    def copia(self):
        e = EstadoModelo()
        e.cuerpos = {k: c.copia() for k, c in self.cuerpos.items()}
        e.bocetos = dict(self.bocetos)
        e.planos = dict(self.planos)
        e.ejes = dict(self.ejes)
        e.puntos = dict(self.puntos)
        e.medidas = dict(self.medidas)
        e.planos_de_pieza = dict(self.planos_de_pieza)
        e.componentes = {k: dict(v) for k, v in self.componentes.items()}
        e.uniones = dict(self.uniones)
        e.grupos_rigidos = [list(g) for g in self.grupos_rigidos]
        e.lienzos = dict(self.lienzos)
        e.herramientas = dict(self.herramientas)
        e.retoques = dict(self.retoques)
        e.roscas = dict(self.roscas)       # los registros no se modifican: se reemplazan
        e.recortes = dict(self.recortes)
        e.vinculos = dict(self.vinculos)
        e.restricciones = dict(self.restricciones)
        e.contador_cuerpos = self.contador_cuerpos
        e.operaciones = self.operaciones
        return e

    def anotar_lecturas(self):
        """Desde ahora los diccionarios del estado anotan qué claves se leen (ver `_DictLeido`)."""
        for nombre in DICTS_ESTADO:
            setattr(self, nombre, _DictLeido(getattr(self, nombre)))

    def cerrar_lecturas(self):
        """Vuelve a diccionarios comunes y devuelve {diccionario: claves leídas o TODAS}."""
        lecturas = {}
        for nombre in DICTS_ESTADO:
            d = getattr(self, nombre)
            if isinstance(d, _DictLeido):
                lecturas[nombre] = d.leidas
                setattr(self, nombre, dict.copy(d))
            else:                       # el paso reemplazó el diccionario entero: cuenta como leído todo
                lecturas[nombre] = TODAS
        return lecturas

    def nuevo_cuerpo(self, op_id, forma, tipo="solido", nombre=None, k=None, copia_de=None, movimiento=None,
                     **atributos):
        """`k`: desde qué número buscar el id libre; lo pasa quien crea muchos seguidos (el número del último + 1) para
        no contar en cada uno los cuerpos del paso (B-425: 5000 copias tardaban 2 s solo en contar).
        `copia_de`: id del cuerpo del que este es copia (aspecto, material y calcomanías lo siguen); `movimiento`:
        matriz 4×4 que llevó al original hasta la copia, si se movió (B-2385: la usan los plugins)."""
        if copia_de is not None:
            heredado = atributos_copia(self.cuerpo(copia_de))
            del heredado["componente"]       # el cuerpo de un plugin sigue yendo al componente activo
            atributos = heredado | atributos
        if movimiento is not None:
            try:
                movimiento = np.array(movimiento, float).reshape(4, 4)
            except (TypeError, ValueError):
                movimiento = None
            if movimiento is None or not np.isfinite(movimiento).all() or abs(np.linalg.det(movimiento)) < 1e-9:
                raise ErrorOperacion("Movimiento inválido: va una matriz 4×4.")
        self.contador_cuerpos += 1
        # Solo cuentan los cuerpos de este mismo paso (sin anotar que se leyeron todos: así un paso que crea un cuerpo
        # no depende de los cuerpos ajenos y la memoria del documento puede reusarlo).
        if k is None:
            k = sum(1 for c in dict.values(self.cuerpos) if c.op_id == op_id) + 1
        cid = f"{op_id}.c{k}"
        while cid in self.cuerpos:
            k += 1
            cid = f"{op_id}.c{k}"
        if self.componente_activo in self.componentes:
            atributos.setdefault("componente", self.componente_activo)
        self.cuerpos[cid] = Cuerpo(cid, nombre or f"Cuerpo{self.contador_cuerpos}", forma, op_id, tipo, **atributos)
        if movimiento is not None:
            anotar_movimiento(self, self.cuerpos[cid], movimiento)
        return cid

    def nombre_de_copia(self, nombre):
        """«X (copia)» para la copia de «X»; si ya existe, «X (copia 2)», «X (copia 3)»… La copia de una copia sale de
        la original («Banco (copia)» → «Banco (copia 2)», no «Banco (copia) (copia)»): nombres repetidos obligaban a
        usar el id (T-16 de la prueba de tortura)."""
        return self.nombres_de_copia()(nombre)

    def nombres_de_copia(self):
        """`nombre_de_copia` para muchas copias seguidas (un patrón): junta los nombres usados una sola vez y sigue
        contando desde la última copia de cada base. Da los mismos nombres si entre una copia y otra no se borra nada
        (B-425: 5000 copias tardaban 3 s solo en nombrarse)."""
        usados = {c.nombre for c in self.cuerpos.values()} | {pl.nombre for pl in self.planos.values()}
        usados |= {e[2] for e in self.ejes.values()} | {pt[1] for pt in self.puntos.values()}
        usados |= {c.get("nombre") for c in self.componentes.values()}
        ultimo = {}

        def nombrar(nombre):
            base = re.sub(r" \(copia(?: \d+)?\)$", "", nombre)
            n = ultimo.get(base, 1)
            while (candidato := f"{base} (copia)" if n == 1 else f"{base} (copia {n})") in usados:
                n += 1
            ultimo[base] = n
            usados.add(candidato)
            return candidato
        return nombrar

    def pasar_roscas(self, absorbidos, principal):
        """H-114: las sombras de rosca de los cuerpos que una unión absorbió siguen al que queda (para moverlas con él)."""
        if self.roscas:
            for clave, r in list(self.roscas.items()):
                if r["cuerpo"] in absorbidos:
                    self.roscas[clave] = dict(r, cuerpo=principal)

    def cuerpo(self, cid):
        cid = id_cuerpo(cid)
        if cid not in self.cuerpos:
            raise ErrorOperacion(f"El cuerpo '{cid}' no existe en este punto.")
        return self.cuerpos[cid]


class _Lecturas(dict):
    """Los valores de los parámetros, anotando qué nombres se consultan (también los que no existen):
    el documento sabe así qué pasos recalcular cuando cambia un parámetro."""

    def __init__(self, valores, usados):
        super().__init__(valores)
        self._usados = usados

    def __contains__(self, nombre):
        self._usados.add(nombre)
        return super().__contains__(nombre)

    def __getitem__(self, nombre):
        self._usados.add(nombre)
        return super().__getitem__(nombre)


class Contexto:
    def __init__(self, valores_parametros, partir=True):
        self.usados = set()       # nombres de parámetros que leyó la operación al ejecutarse
        self.valores = _Lecturas(valores_parametros, self.usados)
        self.avisos = []
        self.previa_aproximada = False  # solo dibujo; jamás al aceptar ni reconstruir
        self.revisar_autointersecciones = False   # B-196/B-358: analizar la forma creada (no en la vista previa)
        self.revisiones = []      # REN-14: lo que la previa no analizó; Aceptar lo corre sobre su forma (None: no se reusa)
        self.partir = partir      # False en un paso de receta vieja: el corte no divide el cuerpo (`Documento._sin_partir`)
        self.ocultos = ()         # lo oculto al crear el paso (`Operacion.calcular`): sin objetos elegidos no se toca
        self.delta_activo = None  # B-1150: cuánto se movió el componente activo desde que se creó el paso (None: nada)
        self.herramienta_movida = False  # B-1150: `aplicar_resultado` ya llevó la herramienta con el componente
        self.historia = None      # REF-3: función(id de cuerpo) → giros y cortes de antes (`refs.anotar_dudas`)

    def evaluar(self, expr, tipo=LONGITUD):
        """Valor de `expr` para un paso: una longitud de más de 1 km o un ángulo de más de 1e6° es un error. Una
        magnitud que no es la del campo (`w * h` en una longitud) no falla, porque una receta vieja tiene que dar el
        mismo modelo, pero se avisa: la interfaz la rechaza al escribirla."""
        try:
            return acotar(evaluar(expr, tipo, self.valores, estricto=tipo != ESCALAR), tipo)
        except ErrorMagnitud as e:
            self.aviso(f"«{expr}»: {e}")
        return acotar(evaluar(expr, tipo, self.valores), tipo)

    def aviso(self, texto):
        self.avisos.append(texto)


def _orden_parte(solido):
    """Clave para ordenar las partes de un corte: la más grande primero y, entre iguales, por su centro (X, Y, Z), así
    recalcular siempre deja cada parte con el mismo id."""
    return -round(abs(geo.volumen_exacto(solido)), 3), *(round(x, 6) for x in geo.centro_directo(solido))


def poner_resultado(estado, ctx, op_id, c, nueva):
    """`nueva` (lo que dejó Cortar o Intersecar) queda en el cuerpo `c`. Si tiene más sólidos que `c`, cada parte es un
    cuerpo, como en Fusion: la más grande sigue siendo `c` y las demás heredan su aspecto, material y componente. Unir
    no pasa por acá: un cuerpo con sólidos separados por Unir es legítimo. Devuelve los ids de los cuerpos."""
    partes = geo.solidos(nueva)
    if not ctx.partir or len(partes) <= len(geo.solidos(c.forma)):
        c.forma = nueva
        return [c.id]
    partes.sort(key=_orden_parte)
    c.forma = partes[0]
    return [c.id] + [estado.nuevo_cuerpo(op_id, s, c.tipo, **atributos_copia(c)) for s in partes[1:]]


def _toca(c, herramienta, cara=None, apoyos=(), clasificar=None):
    """¿El cuerpo toca a la herramienta? B-403: la caja envolvente (cacheada) descarta a los lejanos sin pagar `se_tocan`.
    B-598: `cara`, la del cuerpo donde termina la herramienta («Hasta la cara»): tocarla basta y se mide en 0,1 s; el
    cuerpo entero contra 15 letras B-spline tardaba 108 s. Si no la toca o falla, se mide el cuerpo como siempre.
    B-840: `apoyos`, puntos del perfil de partida (la herramienta los contiene): si uno está sobre el cuerpo, lo toca y
    no hace falta `se_tocan` (0,73 s contra el logo de 451 caras; un punto cuesta 0,09 s).
    B-972: `clasificar`, función que da `geo.clasificadores_rayo(herramienta)` (armados una vez para todos los cuerpos): un
    vértice del cuerpo adentro o sobre la herramienta basta."""
    caja = geo.caja_envolvente(herramienta)
    # VEL-28: del cuerpo, la caja barata (más grande: descarta solo lo que la exacta también); la exacta costaba 2 s
    if not geo.cajas_se_tocan(geo.caja_aproximada(c.forma), caja):
        return False
    try:
        # shortcut: tolerancia de 1e-3 (la de B-281, el punto sale de una malla float32), no la de 1e-6 de se_tocan
        if geo.apoyos_tocan(c.forma, apoyos, 1e-3):
            return True
    except Exception:  # noqa: BLE001 — vía rápida: si falla, el camino de siempre
        pass
    try:
        if clasificar is not None and geo.vertice_toca(c.forma, clasificar(), caja):
            return True
    except Exception:  # noqa: BLE001 — vía rápida (B-453): si falla, el camino de siempre
        pass
    if cara is not None:
        try:
            if geo.se_tocan(cara, herramienta):
                return True
        except Exception:  # noqa: BLE001 — vía rápida: si falla, el camino de siempre
            pass
    return geo.se_tocan(c.forma, herramienta)


def _clasificadores_o_nada(herramienta):
    """`geo.clasificadores_rayo`, o [] si fallan (`functools.cache` no guarda errores: se rearmarían en cada cuerpo)."""
    try:
        return geo.clasificadores_rayo(herramienta)
    except Exception:  # noqa: BLE001 — vía rápida (B-453): sin clasificadores, `_toca` mide como siempre
        return []


UNIR_DE_UNA = 2          # B-972: desde cuántos cuerpos Unir va por la pasada (la base sola primero, en modo pegado)
SOLO_UNA_CARA = "{} se unió a la herramienta compartiendo solo una cara (sin solape)."


def _solo_una_cara(herramienta, objetivos, bases, clasificar):
    """B-972: los cuerpos que se unen a la herramienta compartiendo solo una cara (`SOLO_UNA_CARA`), sin unir de a uno:
    un plano de los ejes los deja de un lado y a la herramienta del otro. Las `bases`, de donde nace la herramienta, no.
    De a uno se avisa si no comparte volumen con lo ya unido; acá, con la herramienta: un cuerpo que solo se apoya en
    ella pero entra en otro también se avisa. None si alguno no se sabe barato: entonces se une de a uno."""
    avisar = []
    for c in objetivos:
        if c in bases:
            continue
        if geo._separadas_por_plano(c.forma, herramienta):
            avisar.append(c)
        elif not geo.solapa(c.forma, clasificar()):
            return None
    return avisar


def _unir_base(herramienta, base, avisos):
    """B-972: la herramienta unida a su base. Apoyada en un plano, el modo pegado del kernel sin la revisión de
    `geo.booleano` (1 s de 3,6 en «paleta lucia»): `_unir_de_una` revisa la unión final (válida, estanca, ningún cuerpo
    perdido) y acá basta que el volumen sea la suma, porque solo se tocan. Si no, el camino verificado de siempre."""
    if geo._separadas_por_plano(herramienta, base):
        try:
            unida = geo._booleana(herramienta, base, "unir", pegar=True)
            suma = abs(geo.volumen_exacto(herramienta)) + abs(geo.volumen_exacto(base))
            if abs(abs(geo.volumen_exacto(unida)) - suma) <= 1e-6 * suma:
                return unida
        except Exception:  # noqa: BLE001 — vía rápida (B-453): si falla, el camino verificado
            pass
    return geo.booleano(herramienta, base, "unir", avisos)


def _unir_de_una(herramienta, objetivos, bases):
    """B-972: la herramienta unida a los `objetivos` en una pasada del kernel (de a uno, cada unión revisa un resultado
    cada vez más grande); la base, el cuerpo de donde nace, antes y sola: apoyada en un plano, el modo pegado la une en
    segundos. Con los controles de la unión de a uno: válida, estanca, sin sólidos de más, volumen creíble y ningún cuerpo
    perdido (sus vértices, adentro o sobre la unión). Con solo la base apoyada en un plano, la unión pegada ya es la final.
    (forma, avisos), o None si algo no da: entonces se une de a uno."""
    avisos = []
    resto = [c.forma for c in objetivos if c not in bases]
    if not resto and not (bases and geo._separadas_por_plano(herramienta, bases[0].forma)):
        return None   # solo la base y sin plano que las separe: nada que ganar sobre la unión verificada de siempre
    inicio = _unir_base(herramienta, bases[0].forma, avisos) if bases else herramienta
    forma = geo.unir_de_una_pasada([inicio, *resto]) if resto else inicio   # sin más cuerpos, la unión pegada es la final
    if (forma is None or len(geo.solidos(forma)) > len(geo.solidos(herramienta)) or not geo.es_valida(forma)
            or not rv.es_estanca(forma)):
        return None
    clasificadores = geo.clasificadores_rayo(forma)
    if not all(geo.contiene_vertices(f, clasificadores) for f in (herramienta, *(c.forma for c in objetivos))):
        return None
    return forma, avisos


def datos_componente(nombre, padre="", fijo=False, matriz=None, base=None, **extra):
    """B-1145: el dict de un componente nuevo en `estado.componentes`; único lugar que lo arma (`base` = `matriz`)."""
    matriz = copy.deepcopy(matriz) if matriz is not None else np.identity(4).tolist()
    return {"nombre": nombre, "padre": padre, "fijo": bool(fijo), "matriz": matriz,
            "base": copy.deepcopy(base) if base is not None else copy.deepcopy(matriz), **extra}


def en_componente_nuevo(op, estado, afectados):
    """H-83 (Operation › New Component de Fusion): los cuerpos que creó `op` van a un componente nuevo, con el id y el
    nombre del paso, hijo del componente activo; todo en una sola operación del timeline."""
    padre = estado.componente_activo if estado.componente_activo in estado.componentes else ""
    matriz = estado.componentes.get(padre, {}).get("matriz", np.identity(4).tolist())
    estado.componentes[op.id] = datos_componente(op.nombre, padre, matriz=matriz)
    for cid in afectados:
        estado.cuerpo(cid).componente = op.id


def avisar_componentes_vacios(estado, ctx, componentes):
    """ASM-7 / B-1143: de los `componentes` (ids), avisa los que se quedaron sin cuerpos (sus uniones ya no mueven nada)."""
    from .ops_ensamblar import es_fijo
    for k in sorted(c for c in componentes if c in estado.componentes):
        if not any(c.componente == k for c in estado.cuerpos.values()):
            nombre = estado.componentes[k].get("nombre") or k
            ctx.aviso(f"El componente «{nombre}» quedó sin cuerpos{' (estaba fijo)' if es_fijo(estado, k) else ''}: "
                      "sus uniones ya no mueven ni sujetan nada. Borralo o pasale otro cuerpo.")


CORTE_SIN_MATERIAL = "El corte no quitó material: revisá hacia qué lado va."


def aplicar_resultado(estado, ctx, op_id, herramienta, operacion, objetivo="", tipo="solido", apoyos=None, limites=None):
    """Aplica una forma recién creada según FeatureOperations. `objetivo`: id de un cuerpo, lista de ids
    ("Objetos para cortar" de Fusion) o vacío = automático (los cuerpos sólidos que toca; P-257: con base, sin los que solo se apoyan). `apoyos`: función que da
    puntos del perfil de partida; el cuerpo que los toca es la base (la cara o el boceto de donde nace la herramienta).
    Devuelve los ids de cuerpos afectados. La herramienta queda anotada en `estado.herramientas[op_id]` (el patrón
    de operaciones la repite)."""
    if geo.esta_vacia(herramienta):
        raise ErrorOperacion("La operación no generó geometría.")
    delta = getattr(ctx, "delta_activo", None)
    if delta is not None and operacion != "nuevo" and tipo != "malla":
        # B-1150: cortar o unir sobre cuerpos de un componente que una unión movió: la herramienta (hecha con coordenadas
        # fijas) va con él; un cuerpo nuevo se mueve después (`_seguir_al_activo`)
        from ..nucleo import solidos_crear
        herramienta, ctx.herramienta_movida = solidos_crear.instanciar(herramienta, delta), True
    anotado = tuple(objetivo) if isinstance(objetivo, (list, tuple)) else objetivo      # un plugin lo lee: sin listas
    estado.herramientas[op_id] = estado.herramientas.get(op_id, ()) + ((herramienta, operacion, anotado, tipo),)
    if operacion == "nuevo":
        sols = (geo.solidos(herramienta) if tipo == "solido" else []) or [herramienta]
        return [estado.nuevo_cuerpo(op_id, s, tipo) for s in sols]
    if operacion not in OPERACIONES_COMBINAR:
        raise ErrorOperacion(f"Operación desconocida: {operacion}")
    lista = list(objetivo) if isinstance(objetivo, (list, tuple)) else [objetivo] if objetivo else []
    puntos_apoyo, bases = None, []
    if lista:
        objetivos = [estado.cuerpo(o) for o in lista]
    else:
        solidos = [c for c in estado.cuerpos.values() if getattr(c, "tipo", "solido") == "solido"]
        objetivos = [c for c in solidos if c.id not in ctx.ocultos and c.componente not in ctx.ocultos]
        if operacion == "unir":
            try:
                puntos_apoyo = apoyos() if apoyos else None
            except Exception:  # noqa: BLE001 — vía rápida de `_toca`: sin los puntos, mide `se_tocan` como siempre
                puntos_apoyo = None
            clasificar = functools.cache(lambda: _clasificadores_o_nada(herramienta))

            def toca(c, apoyos=puntos_apoyo or ()):
                return _toca(c, herramienta, (limites or {}).get(c.id), apoyos, clasificar)
            if ctx.previa_aproximada:
                # B-840: la previa aproximada dibuja solo la herramienta (abajo); basta saber si toca alguno, para el aviso
                # de «No tocó». Medir los demás costaba 0,17-0,24 s en el logo: un cuerpo cerca que no toca pagaba
                # `se_tocan` entero.
                # shortcut: corta en el primero que toca, en el orden de los cuerpos; si la base viene después de uno así, se paga igual
                objetivos = list(itertools.islice(filter(toca, objetivos), 1))
            else:
                try:
                    # B-403: un lejano no paga `punto_toca`
                    bases = [c for c in objetivos if geo.cajas_holgadas_tocan(c.forma, herramienta)
                             and geo.apoyos_tocan(c.forma, puntos_apoyo or (), 1e-3)]
                    medidos = ()      # VEL-28: ya se midieron los apoyos en todos; `_toca` no los repite (0,35 s)
                except Exception:  # noqa: BLE001 — sin bases se une con todo lo que toca, como antes
                    bases, medidos = [], puntos_apoyo or ()
                # P-257: como Join de Fusion, la herramienta se une al cuerpo de donde nace y a los que comparten volumen
                # con ella; los que solo se apoyan (un plano los separa) quedan aparte («paleta lucia»: 25 diseños, 9 s).
                # B-972b: sin medirlos (`_toca` de los 26 diseños, 0,69 s); la base toca: tiene un punto del perfil
                objetivos = [c for c in objetivos
                             if c in bases
                             or not (bases and geo._separadas_por_plano(c.forma, herramienta)) and toca(c, medidos)]
    if not objetivos:
        # B-549: si el cuerpo está pero oculto, el mensaje dice la causa (regla 14: un renglón, sin jerga)
        ocultos = [] if lista else [c for c in solidos if c.id in ctx.ocultos or c.componente in ctx.ocultos]
        if operacion == "unir":
            ocultos = [c for c in ocultos if _toca(c, herramienta)]
            ctx.aviso("El cuerpo está oculto: se creó uno nuevo." if ocultos
                      else "No tocó ningún cuerpo: se creó un cuerpo nuevo.")
            return [estado.nuevo_cuerpo(op_id, herramienta)]
        verbo = OPERACIONES_COMBINAR[operacion].lower()
        raise ErrorOperacion(f"El cuerpo está oculto: mostralo para {verbo}." if ocultos
                             else f"No hay cuerpos sobre los que {verbo}.")

    if operacion == "unir":
        if ctx.previa_aproximada:
            # B-972/B-598: la previa dibuja la herramienta junto a los cuerpos, en el color de la previa, sin la unión
            # (4 s con la Placa de «paleta lucia», 3-6 s con 15 letras). La unión exacta, sus avisos y sus errores son
            # de Aceptar y de reconstruir
            return [estado.nuevo_cuerpo(op_id, s) for s in geo.solidos(herramienta) or [herramienta]]
        resultado, avisos = None, []
        if len(objetivos) >= UNIR_DE_UNA or (bases and objetivos == bases[:1]):   # B-972: la base sola también
            try:
                una_cara = [] if lista else _solo_una_cara(herramienta, objetivos, bases, clasificar)
                de_una = None if una_cara is None else _unir_de_una(herramienta, objetivos, bases[:1])
            except Exception:  # noqa: BLE001 — vía rápida (B-453): si falla, se une de a uno
                de_una = None
            if de_una is not None:
                resultado, avisos = de_una
                for c in una_cara:
                    ctx.aviso(SOLO_UNA_CARA.format(c.nombre))
        de_a_uno = resultado is None   # sin la pasada, o si no se pudo comprobar
        resultado = herramienta if de_a_uno else resultado
        v_previa = None                # volumen de lo acumulado hasta acá (se mide una vez)
        for c in objetivos if de_a_uno else ():
            nueva = geo.booleano(resultado, c.forma, "unir", avisos)
            # Integración exacta: barata. `geo.volumen` malla el cuerpo entero si tiene caras libres (20 s en 500 B-spline)
            # y solo se pide para confirmar un aviso de pérdida de material.
            v_nueva, v_c = geo.volumen_exacto(nueva), geo.volumen_exacto(c.forma)
            if v_previa is None:
                v_previa = geo.volumen_exacto(herramienta)
            if not lista:
                # Un cuerpo que solo TOCA por cara (tope coplanar) se une sin sumar volumen: avisar, así
                # no se absorbe un cuerpo ajeno en silencio (el join sobre la cara es lo normal).
                v_antes = v_previa + v_c
                if v_nueva >= v_antes - max(v_antes, 1.0) * 1e-7:
                    # B-281: el cuerpo de donde nace la herramienta siempre comparte esa cara; no es un cuerpo ajeno. Ya está
                    # en `bases` (VEL-28: no se mide otra vez)
                    if not (c in bases or geo.apoyos_tocan(c.forma, medidos, 1e-3)):
                        ctx.aviso(SOLO_UNA_CARA.format(c.nombre))
            # Una unión no puede pesar menos que lo que ya había (B-52: unir una primitiva a un cuerpo
            # compuesto descartaba en silencio un sólido entero — la espiral, −3.194 mm³).
            v_menor = max(v_previa, v_c)
            if v_nueva < v_menor - max(v_menor, 1.0) * 5e-4:
                v_nueva, v_menor = geo.volumen(nueva), max(geo.volumen(resultado), geo.volumen(c.forma))
                if v_nueva < v_menor - max(v_menor, 1.0) * 5e-4:      # B-308: un resultado roto no se acepta
                    raise ErrorOperacion(f"{c.nombre}: perdió {v_menor - v_nueva:.2f} mm³ (solapá 0,1 mm).")
            v_previa = v_nueva
            resultado = nueva
        principal = objetivos[0]
        principal.forma = resultado
        absorbidos = {c.componente for c in objetivos[1:]} - {principal.componente, ""}
        for c in objetivos[1:]:
            del estado.cuerpos[c.id]
        estado.pasar_roscas({c.id for c in objetivos[1:]}, principal.id)
        avisar_componentes_vacios(estado, ctx, absorbidos)
        # B-972b: la pasada (`_unir_de_una`) ya lo exigió (0,08 s en «paleta lucia»)
        if de_a_uno and (len(geo.solidos(resultado)) > len(geo.solidos(herramienta)) or not rv.es_estanca(resultado)):
            ctx.aviso(f"{principal.nombre}: la unión dejó el cuerpo partido, abierto o con aristas compartidas "
                      f"de más (posible contacto tangente o en cuña); {geo.REVISAR}")
        else:
            for texto in avisos:
                ctx.aviso(f"{principal.nombre}: {texto}")
        return [principal.id]

    afectados, quito, avisado = [], False, False
    for c in objetivos:
        if not lista and not _toca(c, herramienta):
            continue
        avisos = []
        nueva = geo.booleano(c.forma, herramienta, operacion, avisos)
        # B-914 (como B-887): `se_tocan` solo sirve al aviso y eran 13 s al abrir el Brazo Robótico; si el volumen
        # cambió, la herramienta tocaba
        if lista and operacion == "cortar" and _mismo_volumen(c.forma, nueva) and not geo.se_tocan(c.forma, herramienta):
            ctx.aviso(f"La herramienta no toca a {c.nombre}: no le cortó nada.")
            avisado = True
        for texto in avisos:
            ctx.aviso(f"{c.nombre}: {texto}")
        if operacion == "cortar" and not quito:     # B-2472; tolerancia fina: un agujerito en una placa grande sí corta
            quito = not _mismo_volumen(c.forma, nueva, 1e-9)
        if geo.esta_vacia(nueva) and operacion == "intersecar":      # T-22: igual que Combinar, nada se borra
            raise ErrorOperacion(f"El resultado quedó vacío: no toca a {c.nombre}.")
        if geo.esta_vacia(nueva):
            del estado.cuerpos[c.id]
            ctx.aviso(f"{c.nombre} quedó vacío y se eliminó.")
            avisar_componentes_vacios(estado, ctx, {c.componente} - {""})
            afectados.append(c.id)
        else:
            afectados += poner_resultado(estado, ctx, op_id, c, nueva)
    if not afectados:
        ctx.aviso("La herramienta no toca ningún cuerpo: no cambió nada.")
    elif operacion == "cortar" and not (quito or avisado) and CORTE_SIN_MATERIAL not in ctx.avisos:
        ctx.aviso(CORTE_SIN_MATERIAL)       # la herramienta solo apoyaba en la cara (B-2472)
    return afectados


def _mismo_volumen(a, b, relativo=1e-6):
    """True si la integral exacta (barata) no ve cambio de volumen entre `a` y `b`: un corte que no tocó."""
    va = geo.volumen_exacto(a)
    return abs(va - geo.volumen_exacto(b)) <= max(abs(va), 1.0) * relativo


def _dependencia_de_cuerpo(cid):
    """Paso que creó el cuerpo (id o referencia de cuerpo); None si el valor no sirve."""
    if isinstance(cid, dict):
        cid = cid.get("cuerpo")
    return cid.split(".c")[0] if cid and isinstance(cid, str) else None


def _deps_objetivo(objetivo):
    """Pasos de los que dependen los cuerpos de un campo (un id, una referencia o una lista de ellos).
    Tolera valores mal formados: el error con el campo lo da la ejecución."""
    lista = list(objetivo) if isinstance(objetivo, (list, tuple)) else [objetivo]
    return {_dependencia_de_cuerpo(c) for c in lista} - {None}


# ---------------------------------------------------------------- operaciones
def _migrador(*claves):
    """`migrar_receta` de una operación cuyo cálculo cambió: las recetas viejas (sin una de las `claves`) la
    reciben = 1 y conservan el cálculo de antes, así un ensamblaje compensado a mano (ángulo 180°, Voltear,
    dz) abre igual. Las operaciones nuevas toman el valor de PARAMS (2)."""
    def migrar(d):
        params = d.get("params", {})
        if isinstance(params, dict) and any(c not in params for c in claves):
            d = dict(d, params={**dict.fromkeys(claves, 1), **params})
        return d
    return staticmethod(migrar)


# Versiones que no se conservan al editar ni al crear por `run_operation`: el paso pasa a las reglas de hoy (B-1464, SOLIDO-23)
VERSIONES_QUE_SE_RENUEVAN = ("version_tope", "version_solevacion", "version_vaciado", "version_escala", "version_perfil",
                             "version_calcomania", "version_desfase", "version_engrosar", "version_combinar", "version_dividir")


def _version_de(p, clave, ultima=2):
    """La versión de cálculo guardada en `clave` (de 1 a `ultima`). Otro valor (texto, lista, None…) es un error que
    nombra el campo."""
    v = p.get(clave)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v not in range(1, ultima + 1):
        raise ErrorOperacion(f"«{clave}» va de 1 a {ultima}: llegó {v!r}.")
    return int(v)


class Operacion:
    TIPO = ""
    ETIQUETA = ""
    ICONO = ""
    PARAMS = {}
    EXPRESIONES = ()   # claves de `p` que son expresiones (pueden usar parámetros)
    # Claves de `p` con una lista cerrada de valores → los valores válidos (tupla o dict valor → etiqueta). Es la
    # única fuente: `validar_opciones` la usa al calcular y describe_operation la muestra como «choices».
    OPCIONES = {}
    # False si el resultado depende de algo fuera del estado y de los parámetros (un archivo externo) o el paso cambia
    # el documento al calcularse: entonces la memoria por paso del documento nunca lo reusa (`Documento._de_memo`).
    MEMORIZABLE = True
    PREVIA_APROXIMADA = False  # opt-in: ctx.previa_aproximada permite una forma solo visual
    REVISA_AUTOINTERSECCIONES = False
    CALCULO_APARTE = False  # P-396: tarda por algo propio (motor externo): con ventana, nunca en su hilo

    def __init__(self, id, nombre=None, suprimida=False, **params):
        self.id = id
        self.nombre = nombre or f"{self.ETIQUETA} {id}"
        self.suprimida = suprimida
        self.p = copy.deepcopy(self.PARAMS)
        self.p.update(params)
        self.ocultos = []       # ids ocultos al crear el paso (`Documento._fijar_ocultos`)
        self.activo = ""        # ASM-9: componente activo al crear el paso; sus cuerpos nuevos entran ahí
        self.pose_activo = None  # B-1135: matriz de ese componente al crear el paso (`Documento._fijar_ocultos`)
        # B-2497: None en los pasos de antes y sin uniones; {} paso nuevo que no sigue a nadie; {"componente", "pose"}
        # el componente movido por una unión al que sigue la herramienta (en un boceto, su hoja); {"aviso"} no se puede seguir
        self.seguir = None
        # B-2612: un plano de construcción creado desde hoy se mueve con los cuerpos de donde sale, también con una unión
        # puesta después; uno de un archivo de antes, no (`Documento._fijar_ocultos`)
        self.con_pieza = False
        # B-2517: repara las curvas de cara dañadas. False en los pasos guardados antes de la 0.5.6 (se calculan igual y
        # solo avisan) y en los bocetos, que no hacen booleanas (`Documento._fijar_ocultos`)
        self.reparar_curvas = self.TIPO != "boceto"
        # Pasos cuyos cuerpos modificó la última ejecución con objetivo "Automático": también son
        # dependencias (si no, se podría mover o borrar el cuerpo que esta operación corta o une).
        self._usados = set()

    def dependencias(self):
        return set(self._usados)

    FILAS_EXPR = {}     # SDK 1.86: {clave de un campo «repetible»: subcampos que son expresiones}; lo pone el SDK al cargar el plugin

    CUENTAS_EXPR = ()   # SDK 1.92: campos «entero» que admiten cuentas (su texto es una expresión); lo pone el SDK

    def expresiones(self):
        return [self.p[k] for k in self.EXPRESIONES] + [
            self.p[k] for k in self.CUENTAS_EXPR if isinstance(self.p.get(k), str)] + [
            f[s] for k, subs in self.FILAS_EXPR.items() for f in self.p.get(k) or () if isinstance(f, dict)
            for s in subs if isinstance(f.get(s), str)]

    def claves_modelo(self):
        """Claves de `p` que la tabla de parámetros lista como parámetros del modelo de este paso (PAR-4)."""
        return [k for k in self.EXPRESIONES if not isinstance(self.p.get(k), bool)
                and isinstance(self.p.get(k), (str, int, float)) and str(self.p[k]).strip()]

    ROTULOS_MACRO = {}          # clave de `p` -> cómo se llama la medida en una macro («n1» -> «cantidad»)

    def claves_macro(self):
        """Medidas de este paso que una macro grabada ofrece como campos: las del modelo (`claves_modelo`) y, donde
        haga falta, más. Una clave puede ser una ruta con puntos («tramos.1.largo»). No toca la tabla de parámetros."""
        return self.claves_modelo()

    def rotulo_macro(self, clave):
        """El nombre de la medida `clave` (de `claves_macro`) en una macro."""
        return self.ROTULOS_MACRO.get(clave, clave.replace("_", " "))

    def renombrar_parametro(self, viejo, nuevo, leido=False):
        """Actualiza las expresiones de este paso (de una copia: `Documento.renombrar_parametro`). True si cambió algo.
        `leido`: el paso consultó `viejo` al calcularse; entonces se miran también las cadenas anidadas de `p`."""
        textos = list(self.expresiones())
        if leido:
            textos += _cadenas({k: v for k, v in self.p.items() if k not in self.OPCIONES})
        cambios = {e: renombrar_en(e, viejo, nuevo) for e in textos
                   if isinstance(e, str) and viejo in nombres_usados(e)}
        if cambios:                 # una opción medida="total" no es el parámetro `total`
            self.p = {k: v if k in self.OPCIONES else _reemplazar_textos(v, cambios) for k, v in self.p.items()}
        return bool(cambios)

    def _registrar_usados(self, afectados):
        self._usados = {_dependencia_de_cuerpo(c) for c in afectados} - {self.id, None}

    def ejecutar(self, estado, ctx):
        raise NotImplementedError

    def revisar_parametros(self):
        """Revisión común de la forma: un parámetro cuyo valor por defecto es una lista (o un dict) tiene que
        serlo; None tampoco vale (las recetas reales nunca lo guardan así)."""
        for k, defecto in self.PARAMS.items():
            v = self.p.get(k, defecto)
            if isinstance(defecto, list) and not isinstance(v, (list, tuple)):
                raise ParametroMalFormado(v, "tiene que ser una lista", k)
            if isinstance(defecto, dict) and not isinstance(v, dict):
                raise ParametroMalFormado(v, "tiene que ser un dict", k)

    def validar_opciones(self):
        """Cada clave de OPCIONES tiene que tener uno de sus valores válidos; si no, un error que nombra el campo y
        los valores. None solo vale si el valor por defecto también es None (campo opcional)."""
        for clave, validos in self.OPCIONES.items():
            valor = self.p.get(clave, self.PARAMS.get(clave))
            if valor is None and self.PARAMS.get(clave) is None:
                continue
            if valor not in list(validos):
                raise ErrorOperacion(f"«{clave}»: llegó {ent.describir_valor(valor)}; válidos: "
                                     f"{', '.join(map(str, validos))}.")

    def entero(self, clave, minimo=1):
        """El parámetro `clave` como entero: acepta un int, un float sin decimales o un texto de dígitos («3»).
        Otra cosa, o menos que `minimo`, es un ErrorOperacion que nombra el campo."""
        valor = self.p.get(clave, self.PARAMS.get(clave))
        n = None
        if isinstance(valor, (int, np.integer)) and not isinstance(valor, bool):
            n = int(valor)
        elif isinstance(valor, float) and valor.is_integer():
            n = int(valor)
        elif isinstance(valor, str):
            try:
                n = int(valor)
            except ValueError:
                pass
        if n is None or (minimo is not None and n < minimo):
            al_menos = f" (al menos {minimo})" if minimo is not None else ""
            raise ErrorOperacion(f"«{clave}» debe ser entero{al_menos}: llegó "
                                 f"{ent.describir_valor(valor)}.")
        return n

    def giro(self, evaluar):
        """REF-3: con qué giro mueve cuerpos este paso (datos para JSON); None si no gira."""
        return None

    def calcular(self, estado, ctx):
        """`ejecutar` con la validación común (lo que usa el documento): revisa los contenedores y los valores de
        lista cerrada (OPCIONES) y, si una referencia o un id de cuerpo llega mal formado, el error nombra el campo
        del paso. No toca `self.p`."""
        self.revisar_parametros()
        self.validar_opciones()
        ctx.ocultos = self.ocultos
        estado.componente_activo = self.activo
        seguir = self.seguir or {}
        comp, volver = seguir.get("componente"), None
        ctx.herramienta_movida = False
        originales = {}
        if comp in estado.componentes:      # B-2497: el paso sigue a una pieza
            from .ops_ensamblar import _dep_componente
            self._usados = self._usados | (_dep_componente(comp) - {self.id})     # no se la borra por debajo
        if comp in estado.componentes and not isinstance(self, (OpBoceto, OpPlano)):   # hoja y plano se mueven solos
            ctx.delta_activo = None
            if (delta := self._delta_activo(estado, comp, seguir["pose"])) is not None:
                volver = _a_la_pose_de_antes(estado, comp, delta)
                # B-2504: un patrón o simetría repite las herramientas de esos pasos: van a la misma pose que la pieza
                if isinstance(pasos := self.p.get("pasos"), list):
                    originales = {k: estado.herramientas[k] for k in pasos
                                  if isinstance(k, str) and k in estado.herramientas}
                    estado.herramientas.update({k: _instanciar_herramientas(v, np.linalg.inv(delta))
                                                for k, v in originales.items()})
                # sin objetos elegidos no alcanza a otra pieza que se mueve: no está donde estaba respecto de esta
                otras = {c for u in estado.uniones.values() for c in u["componentes"]} - volver[0]
                ctx.ocultos = [*self.ocultos, *otras]
        else:
            ctx.delta_activo = self._delta_activo(estado, self.activo, self.pose_activo)
        if seguir.get("aviso"):
            ctx.aviso(seguir["aviso"])
        if es_tipo_plugin(self.TIPO):
            from ..sdk import _aviso_de_archivos     # diferido: sdk importa este módulo
            if aviso := _aviso_de_archivos(self):     # P-424: antes de que el plugin lea la ruta
                raise ErrorOperacion(aviso)
        # B-2517: punto común de todas las booleanas. Un paso nuevo trabaja sobre la forma reparada
        entradas = {}                       # id -> (forma que había, la que recibe el paso, ¿dañada?)
        for cid, c in dict.items(estado.cuerpos):
            sana, mal = _revisar_curvas(c.forma, self.reparar_curvas)
            entradas[cid] = (c.forma, sana, mal)
            c.forma = sana
        antes = dict(dict.items(estado.cuerpos)) if es_tipo_plugin(self.TIPO) else None   # `dict.items`: no cuenta como leer todos
        try:
            with refs.anotar_dudas(ctx.avisos, self.nombre, ctx.historia):
                self.ejecutar(estado, ctx)
            if volver is not None:
                _volver_a_su_pose(estado, self.id, volver)
                estado.herramientas.update(originales)
            if antes is not None:
                self._exigir_cuerpos_del_plugin(estado, antes)
        except (ParametroMalFormado, ent.ReferenciaMalFormada) as e:
            if getattr(e, "campo", ""):
                raise
            raise ParametroMalFormado(e.valor, e.detalle, _ubicar(self.p, e.valor)) from e
        except ent.ErrorReferencia as e:     # como_plano, como_eje…: una referencia del tipo equivocado
            raise ErrorOperacion(str(e)) from e
        if self.activo and self.activo in estado.componentes:
            self._seguir_al_activo(estado, ctx)
        self._cerrar_curvas(estado, ctx, entradas)

    def _cerrar_curvas(self, estado, ctx, entradas):
        """B-2517: lo que el paso no tocó queda como estaba. Lo que deja: un paso nuevo lo repara (así nace sano); uno de
        antes no cambia nada. Avisa solo el paso donde el daño aparece (nuevo: si no se pudo reparar)."""
        for cid, c in dict.items(estado.cuerpos):
            antes, dada, mal = entradas.get(cid, (None, None, False))
            if c.forma is dada:
                c.forma = antes
                continue
            c.forma, queda = _revisar_curvas(c.forma, self.reparar_curvas)
            # el Vaciado guardado de antes ya avisa lo mismo, con qué hacer (B-2330)
            if queda and not mal and not any("fallar al cortar o unir" in x for x in ctx.avisos):
                ctx.aviso(f"⚠ {c.nombre} está dañado: revisá el resultado")

    def _exigir_cuerpos_del_plugin(self, estado, antes):
        """B-1310: lo que un plugin deja en el modelo (cuerpos nuevos o con otra forma) tiene que ser una forma de verdad, válida,
        con volumen y a nombre de ESTE paso; si no, falla el paso con el nombre del plugin y no uno posterior o el exportar."""
        nombre = self.TIPO[len("plugin_"):].partition("__")[0]
        cambiados = []
        for cid, c in dict.items(estado.cuerpos):
            if cid in antes and antes[cid].forma is c.forma:
                continue
            if cid not in antes and c.op_id != self.id:
                raise ErrorOperacion(f"Plugin «{nombre}»: cuerpo de otro paso.")
            if c.tipo not in ("solido", "superficie", "malla"):
                raise ErrorOperacion(f"Plugin «{nombre}»: cuerpo de tipo desconocido.")
            if c.tipo == "malla":
                from ..nucleo.malla import Malla
                if not isinstance(c.forma, Malla):
                    raise ErrorOperacion(f"Plugin «{nombre}»: la malla no es una malla.")
            elif not es_forma(c.forma) or c.forma.IsNull():
                raise ErrorOperacion(f"Plugin «{nombre}»: el cuerpo no es una forma.")
            elif c.tipo == "superficie" and not geo.es_valida(c.forma):
                raise ErrorOperacion(f"Plugin «{nombre}»: superficie inválida.")
            cambiados.append(cid)
        try:
            _exigir_cuerpo_con_volumen(estado, cambiados)
        except ErrorOperacion:
            raise ErrorOperacion(f"Plugin «{nombre}»: cuerpo vacío o inválido.") from None

    def _delta_activo(self, estado, comp, pose):
        """B-1150: el movimiento de `comp` (el activo, o el que el paso sigue: B-2497) desde que se creó el paso, donde estaba
        en `pose` (None si no se movió o el paso no lo sigue)."""
        if pose is None or comp not in estado.componentes:
            return None
        from .ops_ensamblar import _matriz_de
        delta = _matriz_de(estado, comp) @ np.linalg.inv(np.asarray(pose, float))
        return None if np.allclose(delta, np.identity(4), atol=1e-9) else delta

    def _en_su_pieza(self, estado, calcular):
        """B-2607 y B-2609: la hoja de un boceto o un plano de construcción. Una cara sola no dice cuánto giró ni se
        corrió de costado: se calcula con la pieza donde estaba al crear el paso y se mueve con ella. `calcular` da el
        plano. Devuelve (plano, True si hubo que moverlo)."""
        seguir = self.seguir or {}
        comp = seguir.get("componente")
        delta = self._delta_activo(estado, comp, seguir["pose"]) if comp else None
        if delta is None:
            return calcular(), False
        volver = _a_la_pose_de_antes(estado, comp, delta)
        try:
            p = calcular()
        finally:
            _volver_a_su_pose(estado, self.id, volver)
        giro = delta[:3, :3]
        return geo.Plano.desde_marco(giro @ p.origen + delta[:3, 3], giro @ p.normal, giro @ p.u, p.nombre), True

    def _seguir_al_activo(self, estado, ctx):
        """Lo que este paso creó dentro del componente activo depende de él (B-1140: no se borra por debajo) y, si
        después se acciona una unión anterior y el componente queda en otra pose, la sigue (B-1135)."""
        from .ops_ensamblar import _dep_componente, _mover_cuerpo, familia
        suyos = familia(estado, self.activo)
        nuevos = [c.id for c in dict.values(estado.cuerpos) if c.op_id == self.id and c.componente in suyos]
        hijos = [d for k, d in estado.componentes.items()
                 if k.split(".")[0] == self.id and d.get("padre") == self.activo]
        if not nuevos and not hijos:
            return
        self._usados = self._usados | (_dep_componente(self.activo) - {self.id})
        if ctx.delta_activo is not None and nuevos and not ctx.herramienta_movida:   # si no, la herramienta ya vino movida
            for cid in nuevos:
                _mover_cuerpo(estado, estado.cuerpo(cid), ctx.delta_activo)

    def copia(self):
        return operacion_desde_dict(self.a_dict())

    def a_dict(self):
        return {"tipo": self.TIPO, "id": self.id, "nombre": self.nombre, "suprimida": self.suprimida,
                "params": copy.deepcopy(self.p), **({"ocultos": list(self.ocultos)} if self.ocultos else {}),
                **({"activo": self.activo} if self.activo else {}),
                **({"pose_activo": copy.deepcopy(self.pose_activo)} if self.pose_activo is not None else {}),
                **({"seguir": copy.deepcopy(self.seguir)} if self.seguir is not None else {}),
                **({"reparar_curvas": True} if self.reparar_curvas else {}),
                **({"con_pieza": True} if self.con_pieza else {})}


def _a_la_pose_de_antes(estado, comp, delta):
    """B-2497: lleva la pieza `comp` (con lo que cuelga de ella) adonde estaba cuando se creó el paso: así la herramienta,
    el «hasta» una cara, el «todo», Combinar o Dividir se calculan igual que aquella vez y después `_volver_a_su_pose` la
    devuelve. Lo que da para `_volver_a_su_pose`."""
    from .ops_ensamblar import _mover_componentes, familia
    suyos = familia(estado, comp)
    planos = dict(estado.planos) if estado.planos_de_pieza else {}
    guardado = (dict(estado.componentes), dict(estado.uniones), set(estado.cuerpos), planos,
                {k: (c, c.forma, getattr(c, "pose", None)) for k, c in estado.cuerpos.items() if c.componente in suyos})
    for k in suyos & estado.componentes.keys():
        estado.componentes[k] = dict(estado.componentes[k])     # `_mover_componentes` les escribe la matriz
    _mover_componentes(estado, suyos, np.linalg.inv(delta))
    return suyos, delta, guardado, {k: estado.cuerpos[k].forma for k in guardado[4]}


def _volver_a_su_pose(estado, op_id, volver):
    """Devuelve la pieza de `_a_la_pose_de_antes` a donde está, con lo que el paso le hizo. Lo que no tocó recupera su
    forma de antes (la misma: ni se vuelve a mallar ni parece cambiado); las herramientas anotadas van con ella."""
    from .ops_ensamblar import _mover_cuerpo
    suyos, delta, (componentes, uniones, ids, planos, cuerpos), movidas = volver
    for k, p in planos.items():
        if k in estado.planos:
            estado.planos[k] = p
    for k, c in list(estado.cuerpos.items()):
        if k in cuerpos and c.forma is movidas[k]:
            _, c.forma, pose = cuerpos[k]
            if getattr(c, "pose", None) != pose:
                c.pose = pose
        elif c.componente in suyos or k not in ids:     # lo que el paso cambió o creó
            _mover_cuerpo(estado, c, delta)
    for k in suyos & componentes.keys():
        if k in estado.componentes:
            estado.componentes[k] = dict(estado.componentes[k], matriz=componentes[k]["matriz"]) \
                if "matriz" in componentes[k] else componentes[k]
    for k in uniones.keys() & estado.uniones.keys():
        estado.uniones[k] = uniones[k]
    if op_id in estado.herramientas:
        estado.herramientas[op_id] = _instanciar_herramientas(estado.herramientas[op_id], delta)


def _instanciar_herramientas(herramientas, m):
    """Las herramientas anotadas de un paso (`EstadoModelo.herramientas`), movidas con la matriz `m`."""
    from ..nucleo import solidos_crear
    return tuple((solidos_crear.instanciar(f, m) if t != "malla" else f, o, obj, t) for f, o, obj, t in herramientas)


def _ubicar(p, valor):
    """Campo de `p` que guarda `valor` (el MISMO objeto): «clave», «clave[i]» o «clave[i].sub»; "" si no está.
    Un None, booleano o número puede estar en varios lados: se busca primero dentro de las listas y arriba
    solo si una única clave lo tiene."""
    escalar = valor is None or isinstance(valor, (bool, int, float))
    arriba = [k for k, v in p.items() if v is valor]
    if arriba and not escalar:
        return arriba[0]
    for k, v in p.items():
        if not isinstance(v, (list, tuple)):
            continue
        for i, x in enumerate(v):
            if x is valor:
                return f"{k}[{i}]"
            if isinstance(x, dict):
                sub = next((s for s, y in x.items() if y is valor), None)
                if sub is not None:
                    return f"{k}[{i}].{sub}"
    return arriba[0] if len(arriba) == 1 else ""


def _plano_de_cara_asociada(cara, estado, ancla=None):
    """Plano de la cara (referencia persistente, como la de los empalmes) recalculado en ESTE estado. Una cara cilíndrica,
    cónica o de extrusión con `ancla` ([u, v] de la cara) da su hoja plana (`nucleo/envolver.py`), que sigue a la cara si cambia."""
    ent.validar(cara)
    cuerpo = estado.cuerpos.get(cara.get("cuerpo"))
    if cuerpo is None:
        raise ErrorOperacion(f"El cuerpo del boceto («{cara.get('cuerpo')}») ya no existe.")
    sub = refs.resolver(cuerpo.forma, cara)
    if sub is None:
        raise ErrorOperacion(f"El boceto perdió la cara de {cuerpo.nombre}: recrealo.")
    plano = geo.plano_de_cara(sub)
    if plano is None and ancla:
        from ..nucleo.envolver import ancla_valida, hoja_de_cara
        if not ancla_valida(ancla):
            raise ErrorOperacion("El ancla: 2 números, hasta 1e6.")      # receta a mano o de otro programa
        try:
            return hoja_de_cara(sub, ancla).plano_hoja()
        except geo.ErrorGeometria:
            raise ErrorOperacion("La cara curva ya no admite el boceto.") from None
    if plano is None:
        raise ErrorOperacion(f"La cara {cuerpo.nombre} del boceto dejó de ser plana.")
    return plano


def resolver_plano(ref, marco, estado, cara=None, ancla=None):
    """Plano de referencia: de origen ("XY", "XZ", "YZ"), una cara ("cara") o un plano de construcción del
    timeline (id de su operación). Con `cara` (referencia persistente) el plano sigue a la cara en cada
    recálculo, como en Fusion; sin ella (proyectos viejos) se usa el `marco` congelado al crear."""
    if not isinstance(ref, str):
        raise ParametroMalFormado(ref, 'se esperaba el plano como texto: "XY", "XZ", "YZ", "cara" o el id de un '
                                       'plano de construcción (p. ej. "op3")')
    if ref in geo.Plano.DEFINICIONES:
        return geo.Plano(ref)
    if ref == "cara":
        if cara:
            return _plano_de_cara_asociada(cara, estado, ancla)
        if not marco:
            raise ErrorOperacion("Falta la definición del plano de la cara.")
        return geo.Plano.desde_marco(marco["origen"], marco["normal"], marco["u"])
    if ref not in estado.planos:
        raise ErrorOperacion("El plano de referencia no está disponible.")
    return estado.planos[ref]


def _es_ref_operacion(ref):
    return bool(ref) and isinstance(ref, str) and ref not in geo.Plano.DEFINICIONES and ref != "cara"


def exigir_sin_ciclo(op, *referencias):
    """B-260: un paso no puede usarse a sí mismo como referencia (vía edit_feature o una receta)."""
    if op.id in ent.dependencias_de(*referencias):
        raise ErrorOperacion(f"«{op.nombre}» no puede referenciarse a sí mismo.")


class OpPlano(Operacion):
    """Plano de construcción (CONSTRUIR de Fusion): de desfase, en ángulo, tangente, medio, por dos
    aristas, por tres puntos, perpendicular o en ruta (`tipo`, ver ops_construir.TIPOS_PLANO). Las
    referencias van en `refs`; los proyectos viejos usan `base`/`marco` (plano de desfase)."""
    TIPO, ETIQUETA, ICONO = "plano", "Plano", "▱"
    PARAMS = {"tipo": "desfase", "base": "XY", "marco": None, "distancia": "10 mm", "refs": [], "angulo": "0 deg",
              "posicion": "0.5", "desfase": "0 mm", "extension": "distancia", "objeto": None, "direccion": "U",
              "lugar": None, "tipo_distancia": "proporcional", "cadena_tangente": False, "redimensionar": "predeterminado",
              "tipo_extension": "distancia", "medida": "0 mm", "objeto_extension": None, "eje_0": ""}
    EXPRESIONES = ("distancia", "angulo", "posicion", "desfase", "medida")

    def dependencias(self):
        deps = super().dependencias() | ent.dependencias_de(self.p["objeto"], self.p["lugar"], self.p["objeto_extension"],
                                                            self.p.get("refs"))
        if not self.p.get("refs") and _es_ref_operacion(self.p["base"]):
            deps |= ent.dependencias({"tipo": "plano", "id": self.p["base"]})      # B-263: «op2_xy» depende de «op2»
        return deps - {self.id}       # B-260: una referencia a sí mismo no lo traba; ejecutar la rechaza

    def refs_de_forma(self):
        """Las referencias que dicen dónde queda el plano (las demás solo cambian cómo se ve)."""
        p = self.p
        salida = list(p.get("refs") or [])
        if p.get("tipo") == "tangente":
            salida = salida[:1]     # el segundo solo marca de dónde se mide el ángulo
        # el diálogo guarda campos de otros tipos: solo cuentan los que este tipo usa
        if (p.get("tipo", "desfase"), p.get("extension")) == ("desfase", "objeto") or (
                p.get("tipo"), p.get("tipo_distancia")) == ("ruta", "objeto"):
            salida.append(p.get("objeto"))
        if p.get("tipo") == "perpendicular" and p.get("lugar") and len(salida) < 2:
            salida.append(p["lugar"])
        return salida

    def _cuerpos_de(self, estado):
        """B-2612: los ids de los cuerpos de donde sale el plano; None si algo no viene de un cuerpo (no va con ninguno)."""
        salida = set()
        for ref in self.refs_de_forma():
            while isinstance(ref, dict) and ref.get("tipo") == "forzado":
                ref = ref.get("base")
            if not isinstance(ref, dict):
                return None
            if isinstance(cid := ref.get("cuerpo"), str) and cid in estado.cuerpos:
                salida.add(cid)
            elif ref.get("tipo") == "plano" and ref.get("id") in estado.planos_de_pieza:   # plano de un plano
                salida.update(estado.planos_de_pieza[ref["id"]])
            else:
                return None
        return tuple(sorted(salida)) or None

    def ejecutar(self, estado, ctx):
        exigir_sin_ciclo(self, self.p["objeto"], self.p["lugar"], self.p["objeto_extension"], self.p.get("refs"))
        if self.p.get("refs"):
            from .ops_construir import calcular_plano, medida_plano

            def calcular():
                entidades = [_resolver(r, estado) for r in self.p["refs"]]
                plano = calcular_plano(self.p, entidades, ctx, estado)
                estado.medidas[self.id] = medida_plano(self.p, plano, entidades, ctx, estado)
                return plano

            plano, _ = self._en_su_pieza(estado, calcular)    # B-2609
            plano.nombre = self.nombre
            estado.planos[self.id] = plano
            if self.con_pieza and (cuerpos := self._cuerpos_de(estado)):
                estado.planos_de_pieza[self.id] = cuerpos
            return
        base = resolver_plano(self.p["base"], self.p["marco"], estado)
        estado.planos[self.id] = base.desplazado(ctx.evaluar(self.p["distancia"]), self.nombre)


# FL-22: id del paso → su última resolución; el solver reusa solo las partes cuya firma (posiciones, restricciones
# y valores) es idéntica, así que un id repetido entre documentos no da un resultado equivocado.
# shortcut: no se vacía al cerrar un documento; lo acota la cantidad de ids distintos, vaciarlo si pesa en memoria.
_SOLVER_PREVIO = {}


def renombrar_en_boceto(boceto, viejo, nuevo):
    """Cambia `viejo` por `nuevo` donde un boceto cite ese parámetro: cotas, patrones, textos y objetos. `nuevo` puede
    ser otro nombre o un valor («(40 mm)»). True si cambió algo."""
    cambio = False
    for objeto in boceto.objetos.values():
        for paso in objeto.get("pasos", []):
            for clave, valor in paso.get("parametros", {}).items():
                if isinstance(valor, str):
                    texto = renombrar_en(valor, viejo, nuevo)
                    cambio = cambio or texto != valor
                    paso["parametros"][clave] = texto
    for c in boceto.cotas.values():
        expresion = renombrar_en(c.expresion, viejo, nuevo)
        cambio = cambio or c.nombre == viejo or expresion != c.expresion
        c.nombre, c.expresion = nuevo if c.nombre == viejo else c.nombre, expresion
    for c in boceto.geo3d.get("cotas", {}).values():
        expresion = renombrar_en(c["expresion"], viejo, nuevo)
        cambio = cambio or expresion != c["expresion"]
        c["expresion"] = expresion
    for r in boceto.patrones:
        expresiones = r["params"].get("expresiones", {})
        for clave, texto in expresiones.items():
            expresion = renombrar_en(texto, viejo, nuevo)
            cambio = cambio or expresion != texto
            expresiones[clave] = expresion
    for c in boceto.curvas.values():
        if isinstance(c, Texto):
            antes = c.texto, c.parametro_texto, c.parametro_altura, c.altura_expr
            c.texto = renombrar_en_texto(c.texto, viejo, nuevo)
            c.parametro_texto = nuevo if c.parametro_texto == viejo else c.parametro_texto
            c.parametro_altura = nuevo if c.parametro_altura == viejo else c.parametro_altura
            c.altura_expr = renombrar_en(c.altura_expr, viejo, nuevo) if c.altura_expr else c.altura_expr
            cambio = cambio or antes != (c.texto, c.parametro_texto, c.parametro_altura, c.altura_expr)
    return cambio


def fijar_cotas_borradas(boceto, valores):
    """H13: donde se citaba una cota que ya no está queda su número. `valores`: {nombre: (valor, "mm" | "deg")} de antes
    del cambio. Devuelve los nombres de las cotas que se tocaron."""
    perdidas = valores.keys() - {k.nombre for k in boceto.cotas.values()}
    previas = {i: k.expresion for i, k in boceto.cotas.items()}
    for nombre in perdidas:
        valor, unidad = valores[nombre]
        renombrar_en_boceto(boceto, nombre, f"({valor:.12g} {unidad})")
    tocadas = [k for i, k in boceto.cotas.items() if k.expresion != previas[i]]
    for k in tocadas:
        if not nombres_usados(k.expresion):      # sin otros nombres ya es un número: pelado (mm o °), sin «fx:»
            k.expresion = f"{evaluar(k.expresion, ANGULO if k.tipo == 'angulo' else LONGITUD):.12g}"
    return [k.nombre for k in tocadas]


class OpBoceto(Operacion):
    """Crear boceto de Fusion: curvas 2D con restricciones y cotas sobre un plano de origen, una cara plana o
    un plano de construcción. Sus perfiles cerrados alimentan Extruir, Revolución y los demás. Sobre una cara
    queda asociado a ella: si un parámetro la mueve o la gira, el boceto la sigue; si se pierde, el paso da error."""
    TIPO, ETIQUETA, ICONO = "boceto", "Boceto", "✎"
    # plano: "XY" | "XZ" | "YZ" | "cara" (con `cara` y `marco`) | id de un plano de construcción.
    # cara: referencia persistente a la cara (nucleo.referencias); `marco` queda de respaldo y es lo único que
    # tienen los proyectos viejos (boceto con marco congelado).
    # desplazamiento: se conserva por compatibilidad con los proyectos anteriores (bocetos desfasados).
    # angulo_plano: giro del plano alrededor de su eje u, después del desplazamiento (boceto de sección de malla).
    # ancla: [u, v] de la cara curva del boceto (cilindro, cono o extrusión: P-76, P-609); sin ella la cara tiene que ser plana.
    PARAMS = {"plano": "XY", "desplazamiento": "0", "marco": None, "cara": None, "angulo_plano": "0 deg", "ancla": None}
    EXPRESIONES = ("desplazamiento", "angulo_plano")

    def __init__(self, id, nombre=None, suprimida=False, boceto=None, **params):
        super().__init__(id, nombre, suprimida, **params)
        self.boceto = boceto if boceto is not None else Boceto()
        self.perdidas = []              # ids de las proyecciones que no coincidieron en el último cálculo (solo memoria)
        self.rehechas = {}              # {id: (primitivas, puntos)} de las siluetas rehechas en el último cálculo (H-77)
        self._textos_parametricos = {}  # contenido leído al calcular, para declarar sus expresiones actuales

    def valores_cotas(self, ctx):
        """Valor de cada cota. Sin el tope de `Contexto.evaluar`: una cota fuera de rango no falla el boceto, la
        valida el propio boceto y avisa (test_cota_manejada_por_parametro_fuera_de_rango_avisa)."""
        return {c.id: evaluar(c.nombre or c.expresion, ANGULO if c.tipo == "angulo" else LONGITUD, ctx.valores)
                for c in self.boceto.cotas.values() if not c.referencia}

    def expresiones(self):
        from ..restricciones import objetos
        en_textos = [e for c in self.boceto.curvas.values() if isinstance(c, Texto)
                     for e in (expresiones_de_texto(self._textos_parametricos.get(c.id, c.texto))
                               + ([c.parametro_texto] if c.parametro_texto else [])
                               + ([c.altura_expr] if c.altura_expr else []))]
        return (super().expresiones() + [e for c in self.boceto.cotas.values() if not c.referencia
                                       for e in (c.nombre, c.expresion)]
                + en_textos + [c["expresion"] for c in self.boceto.geo3d.get("cotas", {}).values()]
                + objetos.expresiones(self.boceto)
                + [e for r in self.boceto.patrones for e in r["params"].get("expresiones", {}).values()])

    def claves_modelo(self):
        return []                # los parámetros de un boceto son sus cotas

    def renombrar_parametro(self, viejo, nuevo, leido=False):
        cambio = super().renombrar_parametro(viejo, nuevo, leido)
        return renombrar_en_boceto(self.boceto, viejo, nuevo) or cambio

    def dependencias(self):
        deps = super().dependencias()
        if _es_ref_operacion(self.p["plano"]):
            deps |= ent.dependencias({"tipo": "plano", "id": self.p["plano"]})     # B-263: «op2_xy» depende de «op2»
        if self.p["plano"] == "cara":
            deps |= ent.dependencias_de(self.p.get("cara"))
        for registro in self.boceto.proyecciones:
            deps |= ent.dependencias_de(registro["refs"], [registro["eje"]] if registro.get("eje") else [])
        for c in self.boceto.geo3d.get("curvas", {}).values():     # Intersection Curve / Project To Surface
            if "origen" in c:
                deps |= ent.dependencias_de(c["origen"].get("refs"), c["origen"].get("curves")) - {self.id}
        for origen in self.boceto.geo3d.get("vinculos", {}).values():      # vértices de Incluir geometría 3D
            deps |= ent.dependencias_de(origen.get("refs")) - {self.id}
        return deps

    def plano(self, estado, ctx):
        def calcular():
            return resolver_plano(self.p["plano"], self.p.get("marco"), estado, self.p.get("cara"), self.p.get("ancla"))

        base, movido = self._en_su_pieza(estado, calcular)
        if not movido and not self.p.get("ancla"):
            base = self._anclar_a_la_cara(base, estado)    # la hoja sigue sola a su cara
        d = ctx.evaluar(self.p["desplazamiento"])
        plano = base.desplazado(d) if d else base
        angulo = ctx.evaluar(self.p.get("angulo_plano", "0 deg"), ANGULO)
        return plano.girado(angulo) if angulo else plano

    def _anclar_a_la_cara(self, plano, estado):
        """B-1135: el origen de un boceto sobre una cara es la proyección del origen del mundo, así que la cara sola
        no arrastra lo dibujado de costado. En una cara del componente activo, origen y eje u siguen a su pose."""
        marco = self.p.get("marco")
        if self.pose_activo is None or not marco or self.activo not in estado.componentes:
            return plano
        from .ops_ensamblar import _matriz_de
        delta = _matriz_de(estado, self.activo) @ np.linalg.inv(np.asarray(self.pose_activo, float))
        if np.allclose(delta, np.identity(4), atol=1e-9):
            return plano
        giro = delta[:3, :3]
        origen = giro @ np.asarray(marco["origen"], float) + delta[:3, 3]
        origen = origen - plano.normal * float((origen - plano.origen) @ plano.normal)
        return geo.Plano.desde_marco(origen, plano.normal, giro @ np.asarray(marco["u"], float), plano.nombre)

    def _reproyectar(self, boceto, plano, estado, ctx):
        """Recalcula las proyecciones asociativas antes del solver, sin alterar el boceto guardado. Las que ya no
        coinciden con el modelo quedan como estaban y se anotan en `perdidas` (Manage Lost Projections)."""
        self.perdidas, self.rehechas = [], {}
        for registro in list(boceto.proyecciones):      # una silueta rehecha cambia de lugar en la lista
            primitivas, puntos = [], []
            try:
                entidades = [ent.resolver(ref, estado) for ref in registro["refs"]]
                giro = None if registro["modo"] != "giro" else {
                    "eje": ent.como_eje(ent.resolver(registro["eje"], estado)), "tolerancia": registro["tolerancia"],
                    "invertir": registro["invertir"], "margen": registro.get("margen", 1.25)}
            except (ent.ErrorReferencia, ent.ReferenciaMalFormada):
                coincide = False
            else:
                for e in entidades:
                    p, q = ent.proyectar_entidad(e, plano, registro["modo"], giro)
                    primitivas.extend(p)
                    puntos.extend(q)
                coincide = boceto.reproyectar(registro, primitivas, puntos)
                rehacer = not coincide and registro["modo"] in ("silueta", "giro") and (primitivas or puntos)  # B-1914
                # Guardado antes de B-1914 con otra forma de partirlo (rectas donde hoy hay arcos) y el cuerpo no
                # cambió: queda como en main (sus curvas, marcado perdido); no se rehace.
                if rehacer and registro["modo"] == "giro" and "margen" not in registro:
                    rehacer = not boceto.cae_sobre(registro, primitivas)
                if rehacer:
                    quitadas = boceto.rehacer_proyeccion(registro, primitivas, puntos)       # H-77: como Fusion
                    self.rehechas[registro["id"]] = (primitivas, puntos)
                    coincide = True
                    if quitadas:
                        ctx.aviso(f"{self.nombre}: cotas o restricciones quitadas: {quitadas}.")
            if not coincide:
                self.perdidas.append(registro["id"])
                ctx.aviso(f"{self.nombre}: la proyección ya no coincide con el modelo; queda como estaba.")

    def rehacer_en(self, boceto):
        """Aplica a `boceto` (una copia del guardado, para editarla) las siluetas que el último cálculo rehízo (H-77), en
        el mismo orden: así sus tramos tienen los mismos ids que muestran get_sketch y la ventana, y se pueden
        restringir. La edición guarda la silueta nueva, como Fusion. Devuelve `boceto`."""
        for rid, (primitivas, puntos) in self.rehechas.items():
            registro = next((r for r in boceto.proyecciones if r["id"] == rid), None)
            if registro is not None:
                boceto.rehacer_proyeccion(registro, primitivas, puntos)
        return boceto

    def copia(self):
        """Las ediciones (API, parámetros, ventana) parten de una copia: lleva las siluetas rehechas (`rehacer_en`)."""
        nueva = super().copia()
        self.rehacer_en(nueva.boceto)
        return nueva

    def _conservar_lado_cotas(self, boceto):
        """Si un borde proyectado cruzó una entidad acotada, inicia el solver del lado original de la cota."""
        fijos = boceto.puntos_fijos()
        for cota in boceto.cotas.values():
            if cota.referencia or cota.tipo != "distancia" or len(cota.entidades) != 2:
                continue
            linea, entidad = cota.entidades
            curva = boceto.curvas.get(entidad)
            if curva is not None and curva.tipo == "linea" and curva.proyectada:
                linea, entidad = entidad, linea
            curva = boceto.curvas.get(linea)
            if curva is None or curva.tipo != "linea" or not curva.proyectada:
                continue
            puntos = boceto.puntos_de([entidad])
            if not puntos or any(p in fijos for p in puntos):
                continue
            if linea not in self.boceto.curvas or puntos[0] not in self.boceto.puntos:
                continue        # B-1914: tramo rehecho; la cota pasó a uno sobre la misma recta, no hay lado que cuidar
            antes = distancia_punto_recta(self.boceto.coords(puntos[0]), *self.boceto._extremos_linea(linea))
            despues = distancia_punto_recta(boceto.coords(puntos[0]), *boceto._extremos_linea(linea))
            if antes != 0 and antes * despues <= 0:
                ux, uy = boceto._direccion(linea)
                for pid in puntos:
                    boceto.puntos[pid].x -= uy * (antes - despues)
                    boceto.puntos[pid].y += ux * (antes - despues)

    def _seguir_al_modelo(self, boceto, plano, estado, ctx):
        """Recalcula EN LA COPIA las curvas 3D de Intersection Curve / Project To Surface / Include 3D Geometry (y los
        vértices incluidos) con el modelo actual, conservando sus ids. Cada curva sigue a la de su «index» en el
        resultado (las que se borraron no cuentan); si
        la referencia se perdió o esa curva ya no existe o cambió de tipo, aviso y queda como estaba."""
        from ..nucleo import curvas3d
        from ..restricciones import boceto3d as b3
        g = b3.datos(boceto)
        grupos = {}
        for cid, c in g["curvas"].items():
            if "origen" in c and not (c["origen"].get("mode") == "vector" and "direction" not in c["origen"]):
                clave = {k: v for k, v in c["origen"].items() if k != "index"}
                grupos.setdefault(json.dumps(clave, sort_keys=True), []).append(cid)
        for ids in grupos.values():
            nuevo = Boceto()
            try:
                descs = aristas_de_origen(g["curvas"][ids[0]]["origen"], estado)
                if not any("nudos" in g["curvas"][i] for i in ids):   # guardado antes de B-619b: splines de ajuste
                    descs = [curvas3d.como_ajuste(d) for d in descs]
                nuevas = [b3.agregar_desde_mundo(nuevo, d, plano) for d in descs]
            except (ent.ErrorReferencia, ent.ReferenciaMalFormada, geo.ErrorGeometria, ErrorBoceto, KeyError) as e:
                ctx.aviso(f"{self.nombre}: una curva 3D ya no se puede recalcular ({e}); queda como estaba.")
                continue
            h = b3.datos(nuevo)
            for pos, i in enumerate(ids):
                k = g["curvas"][i]["origen"].get("index", pos)       # recetas anteriores: la posición en el grupo
                n = nuevas[k] if isinstance(k, int) and 0 <= k < len(nuevas) else None
                if n is None or (g["curvas"][i]["tipo"], len(g["curvas"][i]["puntos"])) != (
                        h["curvas"][n]["tipo"], len(h["curvas"][n]["puntos"])):
                    ctx.aviso(f"{self.nombre}: la intersección o proyección cambió de forma; la curva 3D queda como "
                              "estaba.")
                    continue
                for viejo, punto in zip(g["curvas"][i]["puntos"], h["curvas"][n]["puntos"], strict=True):
                    g["puntos"][viejo] = h["puntos"][punto]
                for clave in ("radio", "normal", "eje_mayor", "radio_menor", "cerrada", "nudos", "grado", "pesos"):
                    if clave in h["curvas"][n]:
                        g["curvas"][i][clave] = h["curvas"][n][clave]
                    elif clave in ("nudos", "grado", "pesos"):              # pasó de spline de control a la de ajuste
                        g["curvas"][i].pop(clave, None)
        for pid, origen in g.get("vinculos", {}).items():                 # H-79: los vértices incluidos también
            try:
                g["puntos"][pid] = b3.a_boceto(plano, ent.resolver(origen["refs"][0], estado).punto)
            except (ent.ErrorReferencia, ent.ReferenciaMalFormada, KeyError, TypeError) as e:
                ctx.aviso(f"{self.nombre}: un vértice incluido ya no se encuentra ({e}); queda como estaba.")

    def ejecutar(self, estado, ctx):
        plano = self.plano(estado, ctx)
        # Se resuelve una COPIA: el boceto guardado no se toca. Si un parámetro deja el boceto en
        # conflicto, al volver a un valor válido se parte otra vez de la geometría original.
        boceto = self.boceto.copia()
        for aviso in self.boceto.avisos_patron:        # H76: lo que se descartó al abrir el archivo
            ctx.aviso(f"{self.nombre}: {aviso}")
        if boceto.objetos:
            from ..restricciones import objetos
            objetos.evaluar(boceto, lambda v, k: ctx.evaluar(v, ANGULO if k == "angulo" else
                                                            ESCALAR if k in ("sx", "sy") else LONGITUD))
        self._reproyectar(boceto, plano, estado, ctx)
        boceto.evaluar_patrones(ctx.evaluar)
        if boceto.proyecciones:
            self._conservar_lado_cotas(boceto)
        self._textos_parametricos = {}
        crecidos = {}                                  # id de texto → cuánto cambió su altura
        for c in boceto.curvas.values():               # {parámetro} dentro de un texto (el fx de Fusion)
            if isinstance(c, Texto):
                try:
                    contenido = _contenido_texto(c, ctx.valores)
                    self._textos_parametricos[c.id] = contenido
                    c.texto = contenido
                    c.texto = texto_con_valores(contenido, ctx.valores)
                except ErrorExpresion as e:
                    ctx.aviso(f"{self.nombre}: texto «{c.texto}»: {e}")
            if isinstance(c, Texto) and c.altura_expr:  # «Text height» de Fusion: la altura sigue al parámetro
                try:
                    altura = ctx.evaluar(c.altura_expr)
                    if c.altura_a and c.altura > 0:           # el % de Fusion no cambia con la altura; los mm, sí
                        c.espaciado *= altura / c.altura
                    if c.marco and c.altura > 0 and abs(altura - c.altura) > 1e-9:
                        crecidos[c.id] = altura / c.altura
                    c.altura = altura
                except ErrorExpresion as e:
                    ctx.aviso(f"{self.nombre}: altura del texto «{c.altura_expr}»: {e}")
        valores = self.valores_cotas(ctx)
        for c in self.boceto.cotas.values():           # una cota manejada por parámetro puede quedar fuera de rango
            if c.referencia:
                continue
            try:
                validar_valor_cota(c.tipo, valores[c.id])
            except ErrorBoceto as e:                   # aviso y no error: los proyectos viejos abren igual
                ctx.aviso(f"{self.nombre}: {e}")
        # FL-22: con la resolución anterior de este paso, el solver reusa las partes que no cambiaron (REN-03)
        marcos = {t.id: _giro_del_marco(boceto, t) for t in boceto.curvas.values() if isinstance(t, Texto) and t.marco}
        res = _SOLVER_PREVIO[self.id] = resolver(boceto, valores, previo=_SOLVER_PREVIO.get(self.id))
        if res.ok and _derechos_los_marcos(boceto, marcos):
            res = _SOLVER_PREVIO[self.id] = resolver(boceto, valores)
        _marcos_con_la_altura(boceto, crecidos)
        if not res.ok:
            ctx.aviso(res.descripcion())
        elif res.aviso:                     # «ok» con algo aproximado: también al recalcular, no solo en la ventana
            ctx.aviso(res.aviso)
        perfiles = detectar_boceto(boceto, plano)
        br = BocetoResuelto(self.id, self.nombre, boceto, plano, perfiles, res)
        if self.p.get("ancla") and self.p["plano"] == "cara":
            br.envuelto = {"cara": self.p["cara"], "ancla": list(self.p["ancla"])}
            br.poner_hoja(ent.resolver(self.p["cara"], estado).forma)
        if any(boceto.geo3d.values()):                 # Boceto 3D: su propio solver, sobre la misma copia
            from ..restricciones import boceto3d
            estado.bocetos[self.id] = br               # una curva fuente puede ser de este mismo boceto
            self._seguir_al_modelo(boceto, plano, estado, ctx)
            br.solver3d = boceto3d.resolver(boceto, {
                k: ctx.evaluar(c["expresion"], ANGULO if c.get("tipo") == "angulo" else LONGITUD)
                for k, c in boceto.geo3d.get("cotas", {}).items()})
            if not br.solver3d.ok:
                ctx.aviso(f"{self.nombre}: {br.solver3d.mensaje}")
        estado.bocetos[self.id] = br

    def a_dict(self):
        d = super().a_dict()
        d["boceto"] = self.boceto.a_dict()
        return d


def _giro_del_marco(b, t):
    """(u, v): los lados de abajo y de la izquierda del marco del texto `t`."""
    (ax, ay), (bx, by), (cx, cy) = (b.coords(p) for p in (t.punto, *t.marco))
    return (bx - ax, by - ay), (cx - ax, cy - ay)


def _derechos_los_marcos(boceto, antes):
    """B-2476: las cotas de ancho y alto de un marco no tienen sentido, así que al correrse el ancla el solver puede
    dejarlo espejado o dado vuelta (letras al revés). Se vuelve a armar del lado que tenía, desde su ancla nueva; True si tocó alguno."""
    tocado = False
    for tid, (u0, v0) in antes.items():
        t = boceto.curvas[tid]
        u, v = _giro_del_marco(boceto, t)
        if min(math.hypot(*u0), math.hypot(*v0)) < 1e-9:
            continue
        espejado = (u[0] * v[1] - u[1] * v[0]) * (u0[0] * v0[1] - u0[1] * v0[0]) < 0
        lados = set(boceto._lineas_auxiliares(t))
        con_angulo = any(c.tipo == "angulo" and lados & set(c.entidades) for c in boceto.cotas.values())
        media_vuelta = not con_angulo and u[0] * u0[0] + u[1] * u0[1] < 0       # una cota de ángulo sí puede girarlo
        if not (espejado or media_vuelta):
            continue
        der, arriba = t.marco
        esquinas = set(boceto.puntos_de(lados)) - {t.punto, der, arriba}
        ax, ay = boceto.coords(t.punto)
        lu, lv = math.hypot(*u) / math.hypot(*u0), math.hypot(*v) / math.hypot(*v0)
        for pid, xy in ((der, (u0[0] * lu, u0[1] * lu)), (arriba, (v0[0] * lv, v0[1] * lv)),
                        *((p, (u0[0] * lu + v0[0] * lv, u0[1] * lu + v0[1] * lv)) for p in esquinas)):
            boceto.puntos[pid].x, boceto.puntos[pid].y = ax + xy[0], ay + xy[1]
        tocado = True
    return tocado


def _marcos_con_la_altura(boceto, crecidos):
    """B-2476: el marco de un texto acotado estira las letras (`marco_base`). Si «Text height» cambió y el marco lo siguió,
    ese crecimiento ya está en la altura: sin esto las letras crecían dos veces."""
    for o in boceto.objetos.values():
        razon = crecidos.get(o.get("texto_automatico"))
        if razon is None or "marco_base" not in o:
            continue
        _u, v = _giro_del_marco(boceto, boceto.curvas[o["texto_automatico"]])
        alto_base = o["marco_base"][3]                  # el que tenía el marco antes del cambio
        if abs(math.hypot(*v) - alto_base) > 1e-6 * alto_base:
            o["marco_base"] = [x * razon for x in o["marco_base"]]     # las letras ya crecieron: su caja también


def aristas_de_origen(origen, estado):
    """Curvas (`curvas3d.describir`, coordenadas del mundo) que deja hoy la selección guardada en el «origen» de una
    curva 3D de Intersection Curve o Project To Surface (lo que calculan intersect_curves y project_to_surface). Un
    plano, o una cara elegida como plano («infinito»), se corta como plano infinito."""
    from ..nucleo import curvas3d
    objetivos = []
    for ref in origen["refs"]:
        e = ent.resolver(ref, estado)
        if ref["tipo"] == "plano" or ref.get("infinito"):
            pl = ent.como_plano(e)
            objetivos.append((pl.origen, pl.normal))
        else:
            objetivos.append(e.forma)
    if origen["tool"] == "isoparametric_curve":
        return curvas3d.isoparametricas(objetivos[0], origen["point"], origen["direction"], origen["type"],
                                        origen.get("distance"), origen.get("quantity"))
    if origen["tool"] == "include_3d":           # Include 3D Geometry: las aristas (o el borde de la cara) donde están
        return [curvas3d.describir(a) for f in objetivos for a in geo._aristas_unicas(f)]
    fuente = [(e.forma, e.plano.normal) for e in (ent.resolver(r, estado) for r in origen["curves"])]
    if origen["tool"] == "project_to_surface":
        caras = geo.compuesto(objetivos)
        if origen["mode"] == "vector":
            return [curvas3d.describir(x) for a, _ in fuente
                    for x in curvas3d.proyectar_vector(a, caras, origen["direction"])]
        salida = []
        for a, _ in fuente:
            pts = curvas3d.proyectar_cercano(a, caras)
            cerrada = math.dist(pts[0], pts[-1]) < 1e-7
            salida.append({"tipo": "spline", "puntos": list(pts[:-1] if cerrada else pts), "cerrada": cerrada})
        return salida
    formas = [f for f in objetivos if not isinstance(f, tuple)] + [a for a, _ in fuente]
    lejos = [np.linalg.norm(p) for f in formas for caja in [geo.caja_envolvente(f)] if caja for p in caja]
    medio = 2 * max(lejos + [np.linalg.norm(f[0]) for f in objetivos if isinstance(f, tuple)] + [1.0]) + 100
    destinos = [curvas3d.cara_de_plano(*f, medio) if isinstance(f, tuple) else f for f in objetivos]
    if fuente:
        pares = [(curvas3d.extruir_arista(a, n, medio), f) for a, n in fuente for f in destinos]
    else:
        pares = [(destinos[i], destinos[j]) for i in range(len(destinos)) for j in range(i + 1, len(destinos))]
    return [curvas3d.describir(x) for a, f in pares for x in curvas3d.seccion(a, f)]


def _contenido_texto(texto, valores):
    """Contenido editable de un texto: su parámetro automático, o el texto de una receta anterior."""
    nombre = texto.parametro_texto
    if nombre is None:
        return texto.texto
    if nombre not in valores or not isinstance(valores[nombre], str):
        raise ErrorExpresion(f"El parámetro '{nombre}' del texto no existe o no es de tipo texto.")
    return valores[nombre]


def _exigir_tipos(ref, tipos):
    """Con `tipos` (p. ej. ("cara",)), una referencia bien formada de otro tipo es un ParametroMalFormado: sin esto,
    un cuerpo en un campo de caras llega al núcleo y el kernel falla con un TypeError sin nombre de campo."""
    if tipos and ref["tipo"] not in tipos:
        raise ParametroMalFormado(ref, f"se esperaba una referencia de tipo {' o '.join(tipos)}, no «{ref['tipo']}» "
                                       f"(p. ej. {ent._EJEMPLOS[tipos[0]]})")


def _resolver(ref, estado, tipos=()):
    try:
        e = ent.resolver(ref, estado)
    except ent.ReferenciaMalFormada as e:
        raise ParametroMalFormado(e.valor, e.detalle) from e
    except ent.ErrorReferencia as e:
        raise ErrorOperacion(str(e)) from e
    _exigir_tipos(ref, tipos)
    return e


def _resolver_todas(lista, estado, tipos=(), de_a_una=False, tramos=None):
    try:
        salida = ent.resolver_todas(lista, estado, de_a_una, tramos)
    except ent.ReferenciaMalFormada as e:
        raise ParametroMalFormado(e.valor, e.detalle) from e
    except ent.ErrorReferencia as e:
        raise ErrorOperacion(str(e)) from e
    for ref in lista or []:
        _exigir_tipos(ref, tipos)
    return salida


def _caja_todo(estado):
    """Caja envolvente de todos los cuerpos sólidos (extensión "Todo")."""
    cajas = [geo.caja_envolvente(c.forma) for c in estado.cuerpos.values() if getattr(c, "tipo", "solido") != "malla"]
    cajas = [c for c in cajas if c]
    if not cajas:
        raise ErrorOperacion("«Todo» necesita cuerpos para atravesar.")
    return (tuple(min(c[0][i] for c in cajas) for i in range(3)), tuple(max(c[1][i] for c in cajas) for i in range(3)))


def _kernel_crear():
    try:
        from ..nucleo import solidos_crear
        return solidos_crear
    except ImportError:
        return None


class _OpConPerfiles(Operacion):
    """Base de extrusión y revolución: perfiles de un boceto (por firma) y/o caras planas (`caras`)."""
    MENSAJE_CARAS = "Las caras elegidas no miran para el mismo lado: hacé la operación con una cara por paso."

    def dependencias(self):
        deps = super().dependencias()
        if self.p.get("boceto") and isinstance(self.p["boceto"], str):
            deps.add(self.p["boceto"].split(".", 1)[0])
        for ref in self.p.get("perfiles") or []:
            # B-637: cada perfil recuerda su boceto; el de la referencia no alcanza.
            if isinstance(ref, dict) and isinstance(ref.get("boceto"), str) and ref["boceto"]:
                deps.add(ref["boceto"].split(".", 1)[0])
        deps |= _deps_objetivo(self.p.get("objetivo")) | _deps_objetivo(self.p.get("objetivos"))
        deps |= ent.dependencias_de(self.p.get("caras"), self.p.get("hasta"), self.p.get("inicio_objeto"),
                                    self.p.get("eje_ref"), self.p.get("hasta2"), self.p.get("curvas"))
        return deps - {self.id}

    def _caras(self, estado, ctx=None):
        """(plano, caras): los perfiles elegidos y las caras planas elegidas, todos coplanares."""
        caras, plano = [], None
        if self.p.get("boceto") is not None and not isinstance(self.p["boceto"], str):    # [] y {} también
            raise ParametroMalFormado(self.p["boceto"], 'se esperaba el id del boceto (texto, p. ej. "op1")')
        if self.p.get("perfiles"):
            vistos, unidas, planos = set(), set(), []
            # B-637: Fusion pide perfiles COPLANARES, no del mismo boceto. Cada referencia trae su boceto (las
            # viejas caen al de la operación); se buscan agrupadas por él para no mezclar firmas de bocetos distintos.
            por_boceto = {}
            # H2: las letras de un texto que cambió, al día antes de buscarlas (sin tocar `self.p`)
            elegidos, avisos = ent.perfiles_al_dia(self.p["perfiles"], estado, self.p["boceto"])
            for aviso in avisos:
                ctx is not None and ctx.aviso(aviso)
            for i, ref in enumerate(elegidos):
                detalle = ent.problema_perfil(ref)
                if detalle:
                    raise ParametroMalFormado(ref, detalle)
                bid = ref.get("boceto") or self.p["boceto"]
                if not isinstance(bid, str):
                    raise ParametroMalFormado(ref, 'se esperaba el id del boceto del perfil (texto, p. ej. "op1")')
                por_boceto.setdefault(bid, []).append(i)
            resueltos = [None] * len(elegidos)
            for bid, indices in por_boceto.items():
                br = estado.bocetos.get(bid)
                if br is None:
                    raise ErrorOperacion("El boceto de referencia no está disponible.")
                if getattr(br, "envuelto", None):          # getattr: hay pruebas con un boceto resuelto de mentira
                    raise ErrorOperacion("No disponible: solo relieve o grabado.")
                refs = [elegidos[i] for i in indices]
                pares = zip(refs, buscar_perfiles(br.perfiles, refs, br.plano, br.boceto), strict=True)
                for i, (ref, (perfil, nota)) in zip(indices, pares, strict=True):
                    if nota is UNIDA or (perfil is not None and id(perfil) in unidas):    # B-995: la misma letra unida
                        unidas.add(id(perfil))
                        if id(perfil) in vistos:
                            continue
                        nota = None
                    if perfil is not None and id(perfil) in vistos:     # B-404: dos referencias, una sola región
                        perfil, nota = None, "Dos perfiles elegidos son ahora la misma región del boceto: revisá la operación."
                    if perfil is None and nota:
                        ctx is not None and ctx.aviso(nota)
                        continue
                    if perfil is None:
                        if ent.es_de_texto(ref["firma"], br):
                            raise ErrorOperacion("El perfil era de una letra: elegí el texto.")
                        raise ErrorOperacion("Un perfil ya no existe (cambió su contorno).")
                    if nota and ctx is not None:
                        ctx.aviso(nota)
                    vistos.add(id(perfil))
                    resueltos[i] = perfil.cara
                    planos.append(br.plano)
            if planos:
                n0, o0 = np.asarray(planos[0].normal, float), np.asarray(planos[0].origen, float)
                if any(abs(abs(float(np.dot(p.normal, n0))) - 1.0) > 1e-9
                       or abs(float(np.dot(np.asarray(p.origen) - o0, n0))) > 1e-7 for p in planos[1:]):
                    raise ErrorOperacion("Los perfiles deben estar en un mismo plano.")
            caras.extend(c for c in resueltos if c is not None)
            plano = planos[0] if planos else None      # H2: se pueden perder todos
        normal_cara = None
        for e in _resolver_todas(self.p.get("caras"), estado):
            if e.plano is None:
                raise ErrorOperacion("Solo se pueden usar caras planas.")
            if normal_cara is None:
                normal_cara = e.plano.normal
            elif float(normal_cara @ e.plano.normal) < 1 - 1e-6:
                # Cada cara se extruye en la normal del perfil: si miran para lados distintos, el resultado es un
                # cuerpo degenerado (B-164). En Fusion las caras de una extrusión tienen que ser coplanares.
                raise ErrorOperacion(self.MENSAJE_CARAS)
            caras.append(e.forma)
            plano = plano or e.plano
        if not caras:
            raise ErrorOperacion(avisos[0] if self.p.get("perfiles") and avisos else "No hay perfiles ni caras seleccionados.")
        return plano, caras

    @staticmethod
    def referencia_perfil(perfil, br=None):
        """`br`: el boceto resuelto del perfil; sin él, una letra no puede seguir al texto cuando cambia (H2)."""
        return referencia(perfil, br)

    def _objetivo(self):
        return self.p.get("objetivos") or self.p.get("objetivo") or ""


DIRECCIONES = {"un_lado": "Un lado", "dos_lados": "Dos lados", "simetrica": "Simétrica"}


def _cadenas(x):
    """Las cadenas de `x` a cualquier profundidad, sin las de «tipo» (como `_reemplazar_textos`)."""
    if isinstance(x, dict):
        x = [v for k, v in x.items() if k != "tipo"]
    if isinstance(x, list):
        return [s for v in x for s in _cadenas(v)]
    return [x] if isinstance(x, str) else []


def _reemplazar_textos(x, cambios):
    """`x` con cada cadena que está en `cambios` reemplazada, a cualquier profundidad de listas y diccionarios.
    shortcut: no se sabe qué cadena es expresión; salvo OPCIONES y «tipo», una opción que se llame igual que el parámetro
    cambia con él. Si aparece un caso, cada paso tendría que listar sus claves de expresión."""
    if isinstance(x, dict):
        return {k: v if k == "tipo" else _reemplazar_textos(v, cambios) for k, v in x.items()}
    if isinstance(x, list):
        return [_reemplazar_textos(v, cambios) for v in x]
    return cambios.get(x, x) if isinstance(x, str) else x


class OpExtrusion(_OpConPerfiles):
    """Extruir de Fusion [SLD-EXTRUDE-SOLID]: tipo (normal o delgada), inicio (plano del perfil, desfase u
    objeto), dirección (un lado, dos lados, simétrica con media longitud o longitud total), extensión
    (distancia, al objeto o todo), ángulo de conicidad y operación (nuevo cuerpo, unir, cortar, intersecar)
    sobre los cuerpos automáticos o los elegidos en «Objetos para cortar»."""
    TIPO, ETIQUETA, ICONO = "extrusion", "Extrusión", "⬆"
    _guardar_herramienta_previa = False

    @property
    def PREVIA_APROXIMADA(self):
        """B-972: la previa de Unir no hace la booleana (`aplicar_resultado`); la de Cortar o Nuevo sigue exacta."""
        return self.p.get("operacion") == "unir"

    MENSAJE_CARAS = "Las caras elegidas no miran para el mismo lado: extruí cada cara por separado."
    PARAMS = {"boceto": "", "perfiles": [], "caras": [], "tipo": "solida", "inicio": "plano", "desfase_inicio": "0 mm",
              # El panel y la API arrancan en «Longitud total» (H-86); acá queda "mitad": es lo que calcula una
              # receta vieja sin la clave, que tiene que abrir igual (igual que en `proyectar_eje`, CAP-12).
              "inicio_objeto": None, "direccion": "un_lado", "medida": "mitad", "extension": "distancia",
              "distancia": "10 mm", "hasta": None, "extension2": "distancia", "distancia2": "10 mm", "hasta2": None,
              "conicidad": "0 deg", "conicidad2": "0 deg", "espesor": "", "ubicacion": "lado1", "invertir": False,
              "hasta_modo": "cara", "desfase_hasta": "0 mm", "curvas": [], "cadena": True,
              "simetrica": False, "operacion": "nuevo", "objetivo": "", "objetivos": [], "forma_cara": "curvo"}
    # forma_cara (P-607): con un perfil de una cara curva, "curvo" lo envuelve; "recto" lo estira plano desde el ancla.
    # cadena: «Tangent Chain» de Fusion (solo delgada, marcada por defecto): suma a las curvas elegidas las que les siguen
    # tangentes. B-519: redondear las esquinas del boceto después deja las placas unidas por los arcos nuevos.
    EXPRESIONES = ("distancia", "distancia2", "desfase_inicio", "conicidad", "conicidad2", "espesor", "desfase_hasta")
    # espesor "" = el de la regla de plástico asignada (1 mm sin regla)
    # Lo que no se usa con estas opciones no se lista: Fusion crea AlongDistance y TaperAngle, por lado.
    def claves_modelo(self):
        p = self.p
        dos_lados = p.get("direccion") == "dos_lados"
        activas = {"distancia": p.get("extension") == "distancia", "distancia2": dos_lados and p.get("extension2") == "distancia",
                   "desfase_inicio": p.get("inicio") in ("desfase", "objeto"), "conicidad": True, "conicidad2": dos_lados,
                   "espesor": p.get("tipo") == "delgada",
                   "desfase_hasta": "objeto" in (p.get("extension"), p.get("extension2"))}
        return [k for k in super().claves_modelo() if activas[k]]

    OPCIONES = {"tipo": ("solida", "delgada"), "inicio": ("plano", "desfase", "objeto"), "direccion": DIRECCIONES,
                "medida": ("mitad", "total"), "extension": ("distancia", "objeto", "todo"),
                "extension2": ("distancia", "objeto", "todo"), "hasta_modo": ("cara", "adyacentes", "cuerpo", "a_traves"),
                "ubicacion": ("lado1", "lado2", "centro"), "forma_cara": ("curvo", "recto"),
                "operacion": {**OPERACIONES_CUERPO, "componente_nuevo": "Componente nuevo"}}

    def expresiones(self):
        return [self.p[k] for k in self.EXPRESIONES if k in self.p]

    def _envuelta(self, estado):
        """El Repujado que hace esta extrusión si sus perfiles son de un boceto envuelto en una cara curva (P-76): unir =
        relieve, cortar = grabado. None si no lo son."""
        ids = [(r.get("boceto") or self.p["boceto"]) if isinstance(r, dict) else None for r in self.p.get("perfiles") or []]
        # B-1391: un id que no es texto (lista, dict) no es hashable: `_caras` da el error con el nombre del campo
        envueltos = [br.envuelto for br in (estado.bocetos.get(b) for b in ids if isinstance(b, str))
                     if br is not None and br.envuelto]
        if not envueltos:
            return None
        if self.p["operacion"] not in ("unir", "cortar"):
            raise ErrorOperacion("Sobre una cara curva: Unir o Cortar.")
        p = self.p
        sin_conicidad = str(p.get("conicidad", "0")).split()[0] in ("0", "0.0", "-0.0", "")
        if p.get("tipo", "solida") != "solida" or p.get("direccion", "un_lado") != "un_lado" or p.get("extension", "distancia") != "distancia" \
                or p.get("inicio", "plano") != "plano" or p.get("simetrica") or not sin_conicidad:
            raise ErrorOperacion("No disponible: solo una distancia, un lado.")
        from .ops_solido import OpRepujado
        return OpRepujado(self.id, self.nombre, perfiles=[dict(r, tipo="perfil", boceto=r.get("boceto") or p["boceto"]) for r in p["perfiles"]], caras=[envueltos[0]["cara"]], profundidad=p["distancia"],
                          tipo="relieve" if p["operacion"] == "unir" else "grabado", envolver=True, recto=p.get("forma_cara") == "recto")     # unir sale y cortar entra solo: `invertir` (que la API pone en cortar) no cuenta

    def ejecutar(self, estado, ctx):
        repujado = self._envuelta(estado)
        if repujado is not None:
            repujado.ejecutar(estado, ctx)
            self._usados = repujado._usados
            return
        forma = self._forma(estado, ctx)
        apoyos = None
        if self.p.get("inicio", "plano") == "plano" and (self.p.get("perfiles") or self.p.get("caras")):
            apoyos = lambda: [geo.punto_dentro(c) for c in self._caras(estado, None)[1]]  # noqa: E731
        limites = {}
        if self.p.get("extension") == "objeto" and self.p.get("operacion") == "unir":
            try:    # B-598: la cara donde termina la extrusión dice rápido qué cuerpo toca
                limite = _resolver(self.p["hasta"], estado)
                if limite.tipo == "cara" and limite.cuerpo:
                    limites[limite.cuerpo] = limite.forma
            except Exception:  # noqa: BLE001 — vía rápida: sin el límite, `_toca` mide el cuerpo entero
                pass
        componente_nuevo = self.p["operacion"] == "componente_nuevo"
        afectados = aplicar_resultado(estado, ctx, self.id, forma, "nuevo" if componente_nuevo else self.p["operacion"],
                                      "" if componente_nuevo else self._objetivo(), apoyos=apoyos, limites=limites)
        self._registrar_usados(afectados)
        _exigir_cuerpo_con_volumen(estado, afectados)
        if componente_nuevo:
            en_componente_nuevo(self, estado, afectados)
        if self._guardar_herramienta_previa:
            self._herramienta_previa = forma

    def _forma(self, estado, ctx):
        """Herramienta común a la previa y al resultado; los límites se calculan por lado."""
        p = self.p
        curvas = _resolver_todas(p.get("curvas"), estado) if p.get("tipo") == "delgada" else []
        aristas = [e.forma for e in curvas]
        if aristas and p.get("cadena", True):
            from .ops_solido import _en_cadena
            aristas = _en_cadena(curvas, aristas, estado)
        if curvas and not p.get("perfiles") and not p.get("caras"):
            plano = next((e.plano for e in curvas if e.plano is not None), None)
            if plano is None:
                raise ErrorOperacion("Curvas abiertas: tienen que ser de un boceto.")
            caras = []
        else:
            plano, caras = self._caras(estado, ctx)
        n = -plano.normal if p.get("invertir") else plano.normal
        direccion = "simetrica" if p.get("simetrica") else p.get("direccion", "un_lado")
        medida = "total" if p.get("simetrica") else p.get("medida", "mitad")
        d1 = ctx.evaluar(p["distancia"])
        d2 = ctx.evaluar(p.get("distancia2", "0")) if direccion == "dos_lados" else None
        desfase = 0.0
        inclinado = None
        if p.get("inicio") in ("desfase", "objeto"):
            desfase = ctx.evaluar(p.get("desfase_inicio", "0"))
        if p.get("inicio") == "objeto":
            e = _resolver(p.get("inicio_objeto"), estado) if p.get("inicio_objeto") else None
            if e is None or e.plano is None:
                raise ErrorOperacion("Elegí una cara plana o un plano de inicio.")
            if abs(float(e.plano.normal @ n)) < 1 - 1e-9:
                # Fusion (Start = Object): con el objeto inclinado la base de la extrusión es el perfil proyectado
                # sobre él a lo largo de la dirección; con un objeto paralelo basta el desfase, como siempre.
                inclinado = e.plano
            else:
                desfase += float((e.plano.origen - plano.origen) @ n)
        if not p.get("simetrica") and p.get("direccion") == "dos_lados":
            if p.get("extension2") == "objeto" and not p.get("hasta2"):
                raise ErrorOperacion("Elegí el límite del lado 2 de la extrusión.")
            if p.get("extension") != "distancia" or p.get("extension2") != "distancia":
                if p.get("extension2") == "distancia":
                    geo.exigir_longitud(ctx.evaluar(p["distancia2"]), "La distancia del lado 2")
                formas, signo = [], 1
                for sufijo in ("", "2"):
                    extension = p.get("extension" + sufijo, "distancia")
                    distancia = abs(ctx.evaluar(p["distancia" + sufijo])) if extension == "distancia" else 1.0
                    lado = type(self)(self.id, self.nombre, **dict(
                        p, direccion="un_lado", extension=extension, distancia=str(signo * distancia),
                        hasta=p.get("hasta" + sufijo), conicidad=p.get("conicidad" + sufijo, "0 deg")))
                    formas.append(lado._forma(estado, ctx))
                    if not sufijo:
                        # Two Sides es un lado a cada lado del plano: «A objeto» o «Todo» del 1 pueden salir hacia
                        # atrás, y ahí el 2 va hacia adelante (B-486: se encimaban y su distancia se perdía)
                        base = desfase if inclinado is None else float((inclinado.origen - plano.origen) @ n)
                        atras = extension != "distancia" and float((geo.centro_masa(formas[0]) - plano.origen) @ n) < base
                        signo = 1 if atras else -1
                return geo.unir_todos(formas)
        hasta = caja = dueno = None
        if p.get("extension") == "objeto":
            if not p.get("hasta"):
                raise ErrorOperacion("Elegí el límite de la extrusión.")
            limite = _resolver(p["hasta"], estado)
            if problema := self.problema_plano_limite(limite, n):
                raise ErrorOperacion(problema)
            hasta = self._forma_objeto(limite)
            if p.get("hasta_modo") == "adyacentes" and limite.tipo == "cara" and limite.cuerpo:
                dueno = estado.cuerpos[limite.cuerpo].forma
        elif p.get("extension") == "todo":
            caja = _caja_todo(estado)
        delgado = None
        if p.get("tipo") == "delgada":
            espesor = str(p.get("espesor") or "").strip() or espesor_plastico(estado, self._cuerpos_objetivo())
            delgado = {"espesor": ctx.evaluar(espesor), "ubicacion": p.get("ubicacion", "lado1")}
        conicidad = ctx.evaluar(p.get("conicidad", "0"), ANGULO)
        conicidad2 = ctx.evaluar(p.get("conicidad2", "0"), ANGULO)
        kernel = _kernel_crear()
        avanzada = delgado or abs(conicidad) > 1e-9 or abs(conicidad2) > 1e-9 or hasta is not None or caja is not None
        if kernel is not None and hasattr(kernel, "extruir_avanzado") and avanzada:
            if hasta is not None and direccion == "simetrica":
                raise ErrorOperacion("«Al objeto» no va con la dirección simétrica.")
            forma = kernel.extruir_avanzado(caras, n, inicio_desfase=desfase, direccion=direccion, distancia1=d1,
                                            distancia2=d2, conicidad1=conicidad, conicidad2=conicidad2,
                                            medida_simetrica=medida, delgado=delgado,
                                            aristas=aristas or None, hasta=hasta,
                                            hasta_modo=p.get("hasta_modo", "cara"),
                                            hasta_desfase=ctx.evaluar(p.get("desfase_hasta", "0")), hasta_caja=caja,
                                            inicio_plano=inclinado, hasta_dueno=dueno)
        elif avanzada:
            raise ErrorOperacion("Esta opción de extrusión no está disponible.")
        else:
            if inclinado is not None:
                caras = [geo.proyectar_sobre_plano(c, n, inclinado) for c in caras]
            forma = _extrusion_basica(caras, n, d1, d2, direccion, medida, desfase)
        if not geo.esta_vacia(forma) and caras and all(cara_sin_area(c) for c in caras):
            raise ErrorOperacion("El perfil casi no tiene área: sin volumen.")
        return forma

    def _cuerpos_objetivo(self):
        """Los cuerpos de «Objetos para cortar», siempre como lista (vacía = automático)."""
        o = self._objetivo()
        return list(o) if isinstance(o, (list, tuple)) else ([o] if o else [])

    @staticmethod
    def problema_plano_limite(limite, normal):
        if limite is not None and limite.tipo == "plano" and abs(float(limite.plano.normal @ normal)) < 1e-9:
            return "El plano límite es paralelo al avance."
        return None

    @staticmethod
    def _forma_objeto(e):
        if e.forma is not None:
            return e.forma
        if e.plano is not None:
            return geo.cara_de_plano(e.plano)
        raise ErrorOperacion("El objeto elegido no sirve de límite.")


def _exigir_cuerpo_con_volumen(estado, ids):
    """Un cuerpo que sale con volumen 0 (o menos) o con una forma inválida es un fallo del paso, no un resultado:
    extruir caras de distinta dirección dejaba un cuerpo de volumen 0 y el paso salía «ok» (B-164)."""
    for cid in ids:
        c = estado.cuerpos.get(cid)
        if c is None or getattr(c, "tipo", "solido") != "solido":
            continue
        if not geo.es_valida(c.forma):
            # B-674: un perfil con arcos casi tangentes (contorno que OCC marca con autointersección) extruye bien
            # y solo el chequeo lo rechaza; ShapeFix lo deja válido con el mismo volumen.
            sana = geo.sanar_forma(c.forma)
            if not geo.es_valida(sana) or abs(geo.volumen_exacto(sana) - geo.volumen_exacto(c.forma)) > 1e-4 * geo.volumen_exacto(sana):
                raise ErrorOperacion("La extrusión dejó un cuerpo inválido.")
            c.forma = sana
        if geo.volumen_exacto(c.forma) <= 0:
            raise ErrorOperacion("La extrusión dejó un cuerpo sin volumen.")


def _extrusion_basica(caras, n, d1, d2, direccion, medida, desfase):
    geo.exigir_distancias_extrusion(direccion, d1, d2, medida)     # con el campo y el valor escritos
    if abs(desfase) > 1e-12:
        caras = [geo.trasladar(c, n * desfase) for c in caras]
    if direccion == "simetrica":
        return geo.extruir(caras, n, abs(d1) * (2 if medida == "mitad" else 1), simetrica=True)
    if direccion == "dos_lados":
        # Cada lado va al suyo (Fusion: «a unique extrusion on each side»): el número es una magnitud, su signo no
        # invierte el lado. Sin esto, un lado 2 negativo se perdía en la unión y con conicidad no.
        return geo.unir_todos([geo.extruir(caras, n, abs(d1)), geo.extruir(caras, -n, abs(d2))])
    return geo.extruir(caras, n, d1)


class OpRevolucion(_OpConPerfiles):
    """Revolución de Fusion [SLD-REVOLVE-SOLID]: eje (línea, arista, eje de construcción o de origen),
    tipo de extensión (ángulo, completa), dirección (un lado, dos lados, simétrica) y operación. `tipo` «delgada»:
    gira una pared de `espesor` sobre el contorno, como la Extrusión delgada."""
    TIPO, ETIQUETA, ICONO = "revolucion", "Revolución", "↻"
    PARAMS = {"boceto": "", "perfiles": [], "caras": [], "eje": "v", "eje_ref": None, "extension": "angulo",
              "angulo": "360 deg", "direccion": "un_lado", "angulo2": "90 deg", "invertir": False,
              "operacion": "nuevo", "objetivo": "", "objetivos": [], "hasta": None, "hasta2": None,
              # El panel y la API arrancan con el eje proyectado (Fusion lo trae marcado); acá queda False: es lo
              # que calcula una receta guardada sin la clave, que tiene que abrir igual (docs/brechas_herramientas_solido.md › CAP-12).
              "proyectar_eje": False, "tipo": "solida", "espesor": "", "ubicacion": "lado1"}
    EXPRESIONES = ("angulo", "angulo2", "espesor")        # espesor "" = el de la regla de plástico (1 mm sin regla)
    OPCIONES = {"extension": ("angulo", "completa", "objeto"), "direccion": DIRECCIONES, "operacion": OPERACIONES_CUERPO,
                "tipo": ("solida", "delgada"), "ubicacion": ("lado1", "lado2", "centro")}

    def expresiones(self):
        return [self.p[k] for k in self.EXPRESIONES if k in self.p]

    def _eje(self, estado, plano):
        if self.p.get("eje_ref"):
            return ent.como_eje(_resolver(self.p["eje_ref"], estado))
        eje = self.p["eje"]
        br = estado.bocetos.get(self.p.get("boceto"))
        if eje in ("u", "v"):
            return plano.a_3d(0, 0), (plano.u if eje == "u" else plano.v)
        try:
            lid = int(eje)
        except (TypeError, ValueError):
            raise ErrorOperacion("«eje»: «u», «v» o línea. X/Y/Z: «eje_ref».") from None
        if br is None or lid not in br.boceto.curvas or br.boceto.curvas[lid].tipo != "linea":
            raise ErrorOperacion("La línea del eje ya no existe en el boceto.")
        (u1, v1), (u2, v2) = br.boceto._extremos_linea(lid)
        punto = plano.a_3d(u1, v1)
        return punto, plano.a_3d(u2, v2) - punto

    def _hasta(self, estado, clave="hasta"):
        """El objeto de «A objeto» (`hasta2`: el del lado 2) como lo entiende `solidos_crear.revolver_hasta`."""
        if not self.p.get(clave):
            raise ErrorOperacion("Elegí el vértice, el plano, la cara plana o el cuerpo hasta donde gira el perfil"
                                 + (" en el lado 2." if clave == "hasta2" else "."))
        e = _resolver(self.p[clave], estado)
        if e.tipo in ("vertice", "punto", "punto_boceto"):
            return "punto", ent.como_punto(e)
        if e.plano is not None:
            return "plano", e.plano
        if e.tipo == "cuerpo" and e.forma is not None:
            return "forma", e.forma
        raise ErrorOperacion("El objeto tiene que ser plano, cara o cuerpo.")

    def eje_de_giro(self, estado, plano):
        """(punto, dirección) del eje alrededor del que gira el perfil: proyectado al plano con «Eje de proyecto» y
        dado vuelta con «Invertir». Lo usa también la previa barata de la ventana (FL-2)."""
        punto, direccion = self._eje(estado, plano)
        if self.p.get("proyectar_eje"):         # «Eje de proyecto»: el eje se lleva al plano del perfil
            n = np.asarray(plano.normal, float)
            proyectado = np.asarray(direccion, float) - n * float(np.asarray(direccion, float) @ n)
            if np.linalg.norm(proyectado) >= 1e-9:   # eje perpendicular: no se proyecta, queda donde está
                punto = np.asarray(punto, float) - n * float((np.asarray(punto, float) - plano.origen) @ n)
                direccion = proyectado
        return punto, np.asarray(direccion, float) * (-1 if self.p.get("invertir") else 1)

    def ejecutar(self, estado, ctx):
        plano, caras = self._caras(estado, ctx)
        punto, direccion = self.eje_de_giro(estado, plano)
        if self.p.get("tipo") == "delgada":
            _kernel_crear()
            from ..nucleo.solidos_crear_extrusion import _bandas_cerradas
            espesor = str(self.p.get("espesor") or "").strip() or espesor_plastico(estado, self.p.get("objetivos") or ())
            caras = _bandas_cerradas(caras, ctx.evaluar(espesor), self.p.get("ubicacion", "lado1"), para_girar=True)
        caras0 = caras
        apoyos = lambda: [geo.punto_dentro(c) for c in caras0]  # noqa: E731  (B-281: la cara de partida)
        if self.p.get("extension") == "objeto":
            modo = self.p.get("direccion", "un_lado")
            if modo == "simetrica":
                raise ErrorOperacion("«A objeto» no va con «Simétrica».")
            kernel = _kernel_crear()
            if kernel is None or not hasattr(kernel, "revolver_hasta"):
                raise ErrorOperacion("«A objeto» no está disponible con este motor.")
            forma = kernel.revolver_hasta(caras, punto, direccion, self._hasta(estado))
            if modo == "dos_lados":         # B-384/H-88: como Fusion, cada lado gira hasta su propio objeto
                lado2 = kernel.revolver_hasta(caras, punto, -direccion, self._hasta(estado, "hasta2"))
                if geo.volumen(forma) + geo.volumen(lado2) > geo.volumen(geo.revolver(caras, punto, direccion, 360)) * (1 + 1e-6):
                    raise ErrorOperacion("Los dos lados juntos pasan de 360°.")
                forma = geo.unir_todos([forma, lado2])
            self._registrar_usados(aplicar_resultado(estado, ctx, self.id, forma, self.p["operacion"], self._objetivo(),
                                                 apoyos=apoyos))
            return
        a1 = 360.0 if self.p.get("extension") == "completa" else ctx.evaluar(self.p["angulo"], ANGULO)
        modo = self.p.get("direccion", "un_lado")
        a2 = ctx.evaluar(self.p.get("angulo2", "0"), ANGULO) if modo == "dos_lados" and self.p.get("extension") != "completa" else 0.0
        if abs(a1) > 360.0 + 1e-9 or abs(a2) > 360.0 + 1e-9 or (modo == "dos_lados" and abs(a1) + abs(a2) > 360.0 + 1e-9):
            raise ErrorOperacion("El ángulo no puede pasar de 360° en total.")
        if modo == "simetrica" and self.p.get("extension") != "completa":
            caras = [geo.rotar(c, punto, direccion, -a1 / 2) for c in caras]
            forma = geo.revolver(caras, punto, direccion, a1)
        elif modo == "dos_lados" and self.p.get("extension") != "completa":
            # «Dos lados» elige el lado la dirección, no el signo: cada ángulo es una magnitud, como en
            # `revolver_avanzado`, en la revolución de superficie y en la Extrusión de dos lados.
            forma = geo.unir_todos([geo.revolver(caras, punto, direccion, abs(a1)),
                                    geo.revolver(caras, punto, -direccion, abs(a2))])
        else:
            forma = geo.revolver(caras, punto, direccion, a1)
        self._registrar_usados(aplicar_resultado(estado, ctx, self.id, forma, self.p["operacion"], self._objetivo(),
                                                 apoyos=apoyos))


class OpPrimitiva(Operacion):
    """Caja, Cilindro, Esfera y Toroide de Fusion (CREAR): primitiva con sus medidas y posición (x, y, z) como
    cuerpo nuevo o unida, cortada o intersecada con los cuerpos existentes.

    Caja: (x, y, z) es la esquina mínima; con caja_centrada (lo que guarda create_box) (x, y) es el centro de la
    base y z la base. ancho = tamaño en X, largo = en Y, alto = en Z.

    `plano` (referencia a un plano o una cara plana, o None): la primitiva se crea sobre ese plano, como en Fusion:
    (x, y) son coordenadas en el plano (ejes u y v), z la distancia sobre su normal y el eje de la caja, el cilindro
    y el toroide es la normal. Sin `plano`, (x, y, z) son coordenadas del mundo y el eje es Z."""
    TIPO, ETIQUETA, ICONO = "primitiva", "Primitiva", "■"
    CAMPOS = {
        "caja": ["ancho", "largo", "alto"],
        "cilindro": ["radio", "alto"],
        "esfera": ["radio"],
        "toroide": ["radio_mayor", "radio_menor"],
    }
    ETIQUETAS = {"caja": "Caja", "cilindro": "Cilindro", "esfera": "Esfera", "toroide": "Toroide"}
    ICONOS = {"caja": "■", "cilindro": "◯", "esfera": "●", "toroide": "◎"}
    PARAMS = {"forma": "caja", "ancho": "20 mm", "largo": "20 mm", "alto": "20 mm", "radio": "10 mm",
              "radio_mayor": "20 mm", "radio_menor": "5 mm", "posicion_toroide": "centro", "x": "0", "y": "0", "z": "0",
              "operacion": "nuevo", "objetivo": "", "caja_centrada": False, "plano": None}
    OPCIONES = {"forma": CAMPOS, "operacion": OPERACIONES_CUERPO, "posicion_toroide": ("interior", "centro", "exterior")}

    def __init__(self, id, nombre=None, suprimida=False, **params):
        forma = params.get("forma", "caja")
        if nombre is None:
            nombre = f"{self.ETIQUETAS.get(forma, 'Primitiva')} {id}"
        super().__init__(id, nombre, suprimida, **params)

    @property
    def icono(self):
        return self.ICONOS.get(self.p["forma"], "■")

    def dependencias(self):
        return super().dependencias() | _deps_objetivo(self.p.get("objetivo")) | ent.dependencias_de(self.p.get("plano"))

    def expresiones(self):
        return [self.p[k] for k in self.CAMPOS.get(self.p["forma"], []) + ["x", "y", "z"]]

    def claves_modelo(self):
        return list(self.CAMPOS.get(self.p["forma"], []))

    def ejecutar(self, estado, ctx):
        v = {k: ctx.evaluar(self.p[k]) for k in self.CAMPOS[self.p["forma"]] + ["x", "y", "z"]}
        pos = (v["x"], v["y"], v["z"])
        f = self.p["forma"]
        if f == "caja":
            if self.p.get("caja_centrada"):         # create_box: (x, y) es el centro de la base
                pos = (v["x"] - v["ancho"] / 2, v["y"] - v["largo"] / 2, v["z"])
            forma = geo.caja(v["ancho"], v["largo"], v["alto"], pos)
        elif f == "cilindro":
            forma = geo.cilindro(v["radio"], v["alto"], pos)
        elif f == "esfera":
            forma = geo.esfera(v["radio"], pos)
        elif f == "toroide":
            # Position de Fusion: el tubo va adentro, centrado o afuera del círculo de radio_mayor.
            lado = {"interior": -1, "centro": 0, "exterior": 1}[self.p.get("posicion_toroide", "centro")]
            forma = geo.toroide(v["radio_mayor"] + lado * v["radio_menor"], v["radio_menor"], pos)
        else:
            raise ErrorOperacion(f"Primitiva desconocida: {f}")
        if self.p.get("plano"):                 # sobre un plano o una cara cualquiera: del marco local al del plano
            pl = ent.como_plano(_resolver(self.p["plano"], estado))
            m = np.identity(4)
            m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = pl.u, pl.v, pl.normal, pl.origen
            forma = geo.transformar(forma, m)
        self._registrar_usados(aplicar_resultado(estado, ctx, self.id, forma, self.p["operacion"], self.p["objetivo"]))


class OpCombinar(Operacion):
    """Equivalente a CombineFeature: cuerpo objetivo + herramientas + operación + mantener herramientas."""
    TIPO, ETIQUETA, ICONO = "combinar", "Combinar", "⊕"
    PARAMS = {"objetivo": "", "herramientas": [], "operacion": "unir", "mantener": False, "holgura": "0 mm",
              "otra_pieza": "metalica", "version_holgura": 2, "version_combinar": 2}
    # B-2439: una receta guardada antes conserva el desfase de siempre; la rosca por fórmula entra solo si aquel falla
    # version_combinar 2 (B-2591): no consume la herramienta que no cortó y rechaza
    # la intersección sin volumen; lo guardado se calcula igual y solo avisa
    migrar_receta = _migrador("version_holgura", "version_combinar")
    EXPRESIONES = ("holgura",)          # P-156: Cortar con «Dejar holgura» agranda la herramienta antes de cortar
    # «otra_pieza» solo le dice al panel de qué valor general salió `holgura` (P-156: «Impresa» se lleva la mitad)
    OPCIONES = {"operacion": OPERACIONES_COMBINAR}

    def dependencias(self):
        return _deps_objetivo(self.p.get("objetivo")) | _deps_objetivo(self.p.get("herramientas"))

    def _cortar_junto(self, ctx, objetivo, herramientas, formas, forma_objetivo):
        """Cortar con varias herramientas en una sola pasada (T-20). None si no corresponde o el kernel no puede: se
        corta de a una, con sus reintentos y su mensaje por herramienta. Con menos de 5 no conviene: la comprobación
        ya corta con cada una, y en un cuerpo grande esa pasada de más pesa más que lo que se ahorra."""
        if self.p["operacion"] != "cortar" or len(herramientas) < 5:
            return None
        avisos = []
        try:
            resultado = geo.cortar_varias(forma_objetivo, [formas[h.id] for h in herramientas], avisos)
        except geo.ErrorGeometria:
            return None
        for h in herramientas:
            if not geo.se_tocan(objetivo.forma, h.forma):
                ctx.aviso(f"{h.nombre} no toca a {objetivo.nombre}: no le cortó nada.")
        for texto in avisos:
            ctx.aviso(f"{objetivo.nombre}: {texto}")
        return resultado

    def ejecutar(self, estado, ctx):
        if not self.p["objetivo"] or not self.p["herramientas"]:
            raise ErrorOperacion("Elegí un cuerpo objetivo y una herramienta.")
        objetivo = estado.cuerpo(self.p["objetivo"])
        herramientas = list({h.id: h for h in map(estado.cuerpo, self.p["herramientas"])}.values())   # B-127: sin repetidas
        if any(h.id == objetivo.id for h in herramientas):
            raise ErrorOperacion("El objetivo no puede ser también herramienta.")
        if any(isinstance(c.forma, Malla) for c in (objetivo, *herramientas)):     # B-347: antes, TypeError del kernel
            raise ErrorOperacion("Combinar no toma mallas: usá Combinar mallas.")
        # B-1240: como en Fusion, un sólido se combina solo con sólidos (intersecar lo dejaba en una cara, sin volumen)
        sin_volumen = next((h for h in herramientas if not geo.solidos(h.forma) and not geo.esta_vacia(h.forma)), None)
        if sin_volumen is not None and geo.solidos(objetivo.forma):
            raise ErrorOperacion(f"⚠ {sin_volumen.nombre} es superficie: usá Dividir cuerpo.")
        from ..nucleo import solidos_modificar as sm
        nuevo = _version_de(self.p, "version_combinar") == 2

        forma_objetivo = objetivo.forma
        formas = {h.id: h.forma for h in herramientas}
        holgura = ctx.evaluar(self.p.get("holgura") or "0 mm") if self.p["operacion"] == "cortar" else 0.0
        if holgura > 0:     # P-156: la herramienta que se conserva no cambia; se corta con su copia agrandada
            try:
                primero = _version_de(self.p, "version_holgura") == 2
                formas = {k: sm.agrandar_con_holgura(f, holgura, primero) for k, f in formas.items()}
            except sm.holgura_rosca.HolguraEnRosca as e:
                raise ErrorOperacion(str(e)) from e
            except geo.ErrorGeometria as e:
                # B-609: el número de la casilla (con «Impresa» el paso guarda la mitad), con coma y en 1 renglón
                casilla = holgura * (2 if self.p.get("otra_pieza") == "impresa" else 1)
                raise ErrorOperacion(f"⚠ No pude dejar {casilla:g} mm de holgura en esta pieza".replace(".", ",")) from e
        junto = self._cortar_junto(ctx, objetivo, herramientas, formas, forma_objetivo)
        # B-2591: herramientas que no cortaron nada (solo sólidos: una superficie no tiene volumen que comparar)
        sin_corte = set()
        cortando = nuevo and self.p["operacion"] == "cortar" and bool(geo.solidos(forma_objetivo))
        if cortando and junto is not None and _mismo_volumen(forma_objetivo, junto, 1e-9):
            # shortcut: con 5 o más y alguna que sí corta, la que solo toca se consume sin aviso
            sin_corte, junto = {h.id for h in herramientas}, forma_objetivo
            for h in herramientas:
                if geo.se_tocan(forma_objetivo, formas[h.id]):
                    ctx.aviso(f"{h.nombre} solo toca: no cortó nada.")
        elif cortando and junto is not None:
            sin_corte = {h.id for h in herramientas if not geo.se_tocan(forma_objetivo, formas[h.id])}
        resultado = forma_objetivo if junto is None else junto
        v_previa = None
        for h in herramientas if junto is None else ():
            parcial = resultado
            avisos = []
            resultado = geo.booleano(resultado, formas[h.id], self.p["operacion"], avisos)
            # B-887: `se_tocan` cuesta ~0,1 s por corte y solo sirve al aviso: si el volumen cambió, la herramienta tocaba
            if (self.p["operacion"] == "cortar" and _mismo_volumen(parcial, resultado)
                    and not geo.se_tocan(parcial, formas[h.id])):
                ctx.aviso(f"{h.nombre} no toca a {objetivo.nombre}: no le cortó nada.")
                if cortando:
                    sin_corte.add(h.id)
            elif cortando and _mismo_volumen(parcial, resultado, 1e-9):
                ctx.aviso(f"{h.nombre} solo toca: no cortó nada.")
                sin_corte.add(h.id)
                resultado = parcial
            if self.p["operacion"] == "unir":
                # Una unión no puede pesar menos que lo que ya había (B-52: la unión de la espiral
                # del motor descartaba un sólido entero del compuesto en silencio).
                # B-914: integral exacta primero (como `aplicar_resultado`); `geo.volumen` malla las caras libres
                # (4,7 s al abrir el Brazo Robótico) y solo confirma una pérdida
                if v_previa is None:
                    v_previa = geo.volumen_exacto(forma_objetivo)
                v_nueva = geo.volumen_exacto(resultado)
                if v_nueva < v_previa - max(v_previa, 1.0) * 5e-4:
                    v_antes, v_despues = geo.volumen(parcial), geo.volumen(resultado)
                    if v_despues < v_antes - max(v_antes, 1.0) * 5e-4:      # B-308: un resultado roto no se acepta
                        raise ErrorOperacion(f"{objetivo.nombre} y {h.nombre}: la unión perdió "
                                             f"{v_antes - v_despues:.2f} mm³.")
                v_previa = v_nueva
                # Tampoco puede quedar peor que las entradas (B-37/B-52): más sólidos que la suma de
                # las partes (explotó), partes que se tocaban y no se fusionaron (la espiral contra la
                # campana quedaba en 2 sólidos), o un resultado abierto. Unir cuerpos que NO se tocan
                # es legítimo (cuerpo multi-sólido): eso no avisa.
                n_antes = len(geo.solidos(parcial)) + len(geo.solidos(h.forma))
                n_despues = len(geo.solidos(resultado))
                # RS-X4: se_tocan va último (era el 30 % de combinar en motor_impreso); con menos sólidos ya se fusionó
                if (n_despues > n_antes or (n_despues == n_antes and geo.se_tocan(parcial, h.forma))
                        or not rv.es_estanca(resultado)):
                    ctx.aviso(f"{objetivo.nombre}: la unión con {h.nombre} dejó el cuerpo partido, sin "
                              f"fusionar lo que se toca o abierto (posible contacto tangente o en cuña); {geo.REVISAR}")
                    avisos = []             # ya lo cubre el aviso de arriba
            for texto in avisos:
                ctx.aviso(f"{objetivo.nombre}: {texto}")
        if geo.esta_vacia(resultado):
            raise ErrorOperacion("La herramienta se lleva toda la pieza." if self.p["operacion"] == "cortar"
                                 else "El resultado quedó vacío: no se intersecan.")
        if self.p["operacion"] == "intersecar" and geo.solidos(forma_objetivo) and geo.sin_volumen(resultado):
            if nuevo:
                raise ErrorOperacion("La intersección no tiene volumen.")
            ctx.aviso("La intersección no tiene volumen.")
        if self.p["operacion"] == "unir":
            objetivo.forma = resultado
        elif len(sin_corte) < len(herramientas):         # si ninguna cortó, el objetivo queda como estaba
            poner_resultado(estado, ctx, self.id, objetivo, resultado)
        if not self.p["mantener"]:
            gastadas = [h for h in herramientas if h.id not in sin_corte]
            consumidos = {h.componente for h in gastadas} - {objetivo.componente, ""}
            for h in gastadas:
                del estado.cuerpos[h.id]
            avisar_componentes_vacios(estado, ctx, consumidos)


class OpImportarSTEP(Operacion):
    """Importa un STEP como cuerpo(s). El contenido se embebe en la receta para que el proyecto sea autónomo.
    Con `estructura` (Archivo › Abrir) conserva lo que traiga el archivo: nombres de las piezas, colores y
    componentes (también Insertar archivo de la API y los `.f3d`); sin ella (recetas viejas y Insertar STEP de la ventana)
    todo entra como cuerpos sueltos."""
    TIPO, ETIQUETA, ICONO = "importar_step", "Importar STEP", "⇩"
    PARAMS = {"archivo": "", "contenido": "", "estructura": False}

    def ejecutar(self, estado, ctx):
        if not self.p["contenido"]:
            raise ErrorOperacion("La importación no tiene contenido STEP.")
        if not self.p.get("estructura"):
            aplicar_resultado(estado, ctx, self.id, intercambio.leer_step_texto(self.p["contenido"]), "nuevo")
            return
        datos = intercambio.leer_step_estructura_texto(self.p["contenido"])
        ids = {}
        for c in datos["componentes"]:
            ids[c["id"]] = f"{self.id}.{c['id']}"
            estado.componentes[ids[c["id"]]] = {"nombre": c["nombre"], "padre": ids.get(c["padre"], ""),
                                                "fijo": False, "matriz": np.identity(4).tolist()}
        for c in datos["cuerpos"]:
            estado.nuevo_cuerpo(self.id, c["forma"], c["tipo"], nombre=c["nombre"] or None,
                                apariencia=list(c["color"]) if c["color"] else None,
                                componente=ids.get(c["componente"], ""))


class OpOperacionBase(Operacion):
    """Crear operación base de Fusion [SLD-CREATE-BASE-FEATURE]: los cuerpos quedan guardados tal cual (B-rep
    dentro de la receta) y dejan de depender de los pasos anteriores. Si el cuerpo original sigue existiendo
    se reemplaza con la copia congelada (mismo id); si no, se agrega.

    `cuerpos`: lista de copias congeladas {"id", "nombre", "tipo" ("solido"|"superficie"), "apariencia",
    "brep" (texto B-rep de OpenCascade)}. Por run_operation alcanza con los ids o nombres de los cuerpos
    (["op1.c1"]): se congelan en ese momento. Las mallas no entran.

    Opcionales por cuerpo (los trae la apertura de un .f3d con componentes repetidos o movidos): "matriz" (16 números,
    matriz 4×4 por filas, en mm) mueve el B-rep a su lugar, y "ref" (id de un cuerpo anterior de este paso) en vez de
    "brep" toma el B-rep de ese cuerpo: es una copia LIGERA, comparte su geometría sin repetirla en el archivo
    (`solidos_crear.instanciar`). Sin estos campos el cuerpo queda tal cual está guardado.

    ASM-21: "componentes" ({clave: nombre}) crea esos componentes (raíz, `<id del paso>.<clave>`) y cada cuerpo con
    "componente": clave entra en el suyo, como el ensamble de un .f3d. Sin ellos los cuerpos quedan sueltos. P-511: el
    valor de un componente puede ser también {"nombre": …, "padre": clave de otro componente} (un árbol), y "informe" guarda el
    informe de importación de un formato de plugin ({"severidad", "mensaje", "grupo"}; `get_import_report` lo lee)."""
    TIPO, ETIQUETA, ICONO = "operacion_base", "Operación base", "▣"
    PARAMS = {"cuerpos": [], "componentes": {}, "informe": []}

    @classmethod
    def desde_cuerpos(cls, op_id, cuerpos):
        datos = [{"id": c.id, "nombre": c.nombre, "tipo": getattr(c, "tipo", "solido"), "apariencia": c.apariencia,
                  "brep": intercambio.brep_a_texto(c.forma)} for c in cuerpos if getattr(c, "tipo", "solido") != "malla"]
        if not datos:
            raise ErrorOperacion("Elegí cuerpos sólidos o de superficie.")
        return cls(op_id, cuerpos=datos)

    def ejecutar(self, estado, ctx):
        locales = {}                                      # B-rep de cada cuerpo con "brep", en su propio lugar
        comps = {k: f"{self.id}.{k}" for k in self.p.get("componentes") or {}}
        for k, dato in (self.p.get("componentes") or {}).items():
            nombre, padre = (dato.get("nombre"), dato.get("padre")) if isinstance(dato, dict) else (dato, None)
            estado.componentes[comps[k]] = datos_componente(nombre, comps.get(padre, ""))
        for d in self.p["cuerpos"]:
            if (not isinstance(d, dict) or not isinstance(d.get("id"), str)
                    or not (isinstance(d.get("brep"), str) or isinstance(d.get("ref"), str))):
                raise ParametroMalFormado(d, 'se esperaba un cuerpo congelado: {"id": "op1.c1", "brep": "…", …} (lo '
                                             'arma Crear operación base, no se escribe a mano)')
            if isinstance(d.get("brep"), str):
                local = locales[d["id"]] = intercambio.forma_de_texto(d["brep"])
            else:
                local = locales.get(d["ref"])
                if local is None:
                    raise ParametroMalFormado(d, f'"ref" apunta a «{d["ref"]}», que no es un cuerpo con "brep" '
                                                 'anterior de este mismo paso')
            forma = local if d.get("matriz") is None else _ubicar_cuerpo(local, d)
            if d["id"] in estado.cuerpos:
                estado.cuerpos[d["id"]].forma = forma
            else:
                extra = {"componente": comps[d["componente"]]} if d.get("componente") in comps else {}
                estado.nuevo_cuerpo(self.id, forma, d.get("tipo", "solido"), nombre=d.get("nombre"),
                                    apariencia=d.get("apariencia"), **extra)
        graves = sum(1 for e in self.p.get("informe") or [] if isinstance(e, dict) and e.get("severidad") != "info")
        if graves:
            ctx.aviso(f"La importación dejó {graves} aviso(s) o error(es): get_import_report los muestra.")


def _ubicar_cuerpo(forma, d):
    """`forma` movida por la "matriz" del cuerpo congelado `d` (copia ligera si el movimiento es rígido)."""
    m = d["matriz"]
    if not (isinstance(m, list) and len(m) == 16
            and all(type(x) in (int, float) and np.isfinite(x) and abs(x) < 1e6 for x in m)):   # 1e6 mm = 1 km
        raise ParametroMalFormado(d, '"matriz" tiene que ser una lista de 16 números finitos (matriz 4×4 por filas, '
                                     'en mm)')
    from ..nucleo import solidos_crear
    try:
        return solidos_crear.instanciar(forma, np.array(m, float).reshape(4, 4))
    except Exception as e:                                # noqa: BLE001 - OpenCascade lanza Standard_Failure
        raise ParametroMalFormado(d, f'"matriz" no es un movimiento válido ({e})') from None


class OpCongelada(Operacion):
    """P-404: paso de un plugin que no está activo, como una Custom Feature de Fusion sin su complemento (ícono
    genérico, aviso y no se edita: help.autodesk.com › Fusion-360-API › CustomFeatures_UM): conserva la
    receta tal cual, repite la foto de lo que hizo (`Documento.anotar_congelados`) y no se edita. Al activar el plugin
    y reabrir, el paso vuelve a ser el de su clase y se recalcula."""

    def __init__(self, d):
        foto = d["congelado"] if isinstance(d.get("congelado"), dict) else {}
        params = d.get("params") if isinstance(d.get("params"), dict) else {}
        etiqueta, expresiones = foto.get("etiqueta"), foto.get("expresiones")
        self.TIPO, self.foto = d["tipo"], foto
        self.plugin = self.TIPO[len("plugin_"):].partition("__")[0]
        self.ETIQUETA = etiqueta if isinstance(etiqueta, str) else "Paso de plugin"
        self.EXPRESIONES = tuple(k for k in params if isinstance(expresiones, list) and k in expresiones)
        self.PARAMS = dict.fromkeys(params)
        self.OPCIONES = dict.fromkeys(set(params) - set(self.EXPRESIONES))   # renombrar un parámetro: solo expresiones
        super().__init__(d["id"], d.get("nombre"), d.get("suprimida", False), **copy.deepcopy(params))
        self._formas = {}      # misma forma en cada recálculo: la memoria por paso reusa los pasos siguientes
        self._otros = None     # lo que no es cuerpo (`congelado.ATRIBUTOS`), ya rehecho
        self._hojas = {}       # {id de boceto: el de `_otros` con la hoja sobre la cara de hoy}

    def _textos_foto(self, clave):
        valor = self.foto.get(clave)
        return [x for x in valor if isinstance(x, str)] if isinstance(valor, list) else []

    def dependencias(self):
        return (self._usados | set(self._textos_foto("dependencias"))
                | {cid.partition(".")[0] for cid in self._textos_foto("previos")})

    @property
    def motivo(self):
        """Por qué está congelado, para decírselo a la persona."""
        from ..sdk import PENDIENTES_CARGA
        if self.plugin in PENDIENTES_CARGA:      # B-2155: no falta, se está preparando; el paso vuelve solo
            return f"se está preparando el plugin «{self.plugin}»: el paso se recalcula solo"
        return f"falta el plugin «{self.plugin}». Activalo en Archivo › Administrar plugins…"

    def calcular(self, estado, ctx):
        self.ejecutar(estado, ctx)

    def ejecutar(self, estado, ctx):
        foto, falta = self.foto, self.motivo
        if foto.get("error"):
            raise ErrorOperacion(f"Congelado, {falta} (no se guardó: {foto['error']})")
        if "cuerpos" not in foto and not foto.get("sin_calcular"):
            raise ErrorOperacion(f"Sin geometría guardada: {falta}")
        if any(cid not in estado.cuerpos for cid in self._textos_foto("previos")):     # no revivir lo suprimido
            raise ErrorOperacion(f"Falta un cuerpo de este paso, y {falta}")
        try:
            otros = foto.get("otros", {})
            perdido = any(k not in getattr(estado, a) for a, c in otros.items() if a in congelado.ATRIBUTOS
                          for k in c.get("previos", ()))
        except Exception as e:  # noqa: BLE001 — archivo ajeno
            raise ErrorOperacion(f"La geometría guardada está dañada; {falta}") from e
        if perdido:
            raise ErrorOperacion(f"Falta algo que este paso cambiaba, y {falta}")
        try:
            for cid in foto.get("quitados", ()):
                estado.cuerpos.pop(cid, None)
            for m in foto.get("cuerpos", ()):
                if not all(isinstance(m[k], str) for k in ("id", "nombre", "op_id", "tipo", "componente")):
                    raise TypeError("texto")
                previo = estado.cuerpos.get(m["id"])     # foto sin pose (B-2368): sigue la que traía
                pose = previo.pose if previo else None
                if m.get("pose") is not None:            # archivo ajeno: 16 números finitos
                    pose = np.array(m["pose"], float).reshape(16)
                    if not np.isfinite(pose).all():
                        raise ValueError("pose")
                    pose = tuple(pose.tolist())
                estado.cuerpos[m["id"]] = Cuerpo(m["id"], m["nombre"], self._forma(m), m["op_id"], m["tipo"],
                                                 m["apariencia"], m["material"], m["componente"], m["origen"], pose)
            estado.contador_cuerpos += int(foto.get("contador", 0))
            anotadas = tuple((self._forma(h), h["operacion"], tuple(o) if isinstance(o := h["objetivo"], list) else o, h["tipo"])
                             for h in foto.get("herramientas", ()))
            self._reponer(otros, estado, ctx)
        except Exception as e:  # noqa: BLE001 — archivo ajeno; OpenCascade lanza Standard_Failure
            raise ErrorOperacion(f"La geometría guardada está dañada; {falta}") from e
        if anotadas:
            estado.herramientas[self.id] = anotadas
        sin = " sin geometría" if foto.get("sin_calcular") else ""
        ctx.avisos.append(f"Congelado{sin}: {falta}")

    def _reponer(self, otros, estado, ctx):
        if self._otros is None:      # mismos objetos en cada recálculo, como las formas
            self._otros = {a: congelado.desempacar(c["poner"], self._forma)
                           for a, c in otros.items() if a in congelado.ATRIBUTOS}
        for atributo, valor in self._otros.items():
            actual = getattr(estado, atributo)
            quitar = otros[atributo].get("quitar", ())
            if isinstance(actual, list):
                setattr(estado, atributo, [g for g in actual if g not in quitar] + [list(g) for g in valor])
                continue
            for k in quitar:
                actual.pop(k, None)
            actual.update({k: dict(v) if atributo == "componentes" else v for k, v in valor.items()})
            if atributo == "bocetos":
                for bid, br in valor.items():
                    if br.envuelto:
                        actual[bid] = self._sobre_cara_curva(bid, br, estado, ctx)

    def _sobre_cara_curva(self, bid, br, estado, ctx):
        """El boceto sobre cara curva de este cálculo. Si el paso no tocó ese cuerpo, la hoja sigue a la cara de hoy (con
        lo editado antes); si lo tocó, vale la de la cara guardada. `br` no se modifica: lo comparten otros estados y el
        proceso que pidió el cálculo."""
        try:
            ref = br.envuelto["cara"]
            tocados = {m["id"] for m in self.foto.get("cuerpos", ())} | set(self.foto.get("quitados", ()))
            if ref["cuerpo"] not in tocados:
                with refs.anotar_dudas(ctx.avisos, self.nombre, ctx.historia):     # avisa como con el plugin
                    cara = ent.resolver(ref, estado).forma
                hoy = self._hojas.get(bid)
                if hoy is None or not hoy.cara_hoja.IsSame(cara):
                    hoy = copy.copy(br)
                    hoy.poner_hoja(cara)
                    self._hojas[bid] = hoy
                return hoy
        except Exception:  # noqa: BLE001 — la cara ya no está o la referencia es de un archivo ajeno
            if br.mapa is not None:
                ctx.avisos.append(f"«{br.nombre}»: no se encontró su cara curva; queda sobre la cara guardada.")
        if br.mapa is None:
            ctx.avisos.append(f"«{br.nombre}» quedó plano: no se pudo rehacer su hoja sobre la cara curva.")
        return br

    def _forma(self, m):
        clave = m.get("brep") or id(m)      # el mismo BREP, el mismo objeto: una calcomanía reconoce su cuerpo
        if clave not in self._formas:
            if "malla" in m:
                from ..nucleo.malla import Malla
                self._formas[clave] = Malla.desde_dict(m["malla"])
            else:
                self._formas[clave] = intercambio.convertir_forma(intercambio.forma_de_texto(m["brep"]))
        return self._formas[clave]

    def a_dict(self):
        # Siempre con "congelado", aunque vacío: copias, deshacer y trabajadores releen esta receta sin el plugin.
        return {**super().a_dict(), "congelado": self.foto}


class OpQuitada(Operacion):
    """B-1740: paso de un tipo que OmniCAD ya no tiene (`TIPOS_QUITADOS`, p. ej. chapa metálica): el proyecto se abre
    igual, este paso queda sin calcular (marcado en error, con su aviso), no se edita y la receta se guarda tal cual vino."""

    def __init__(self, d):
        self.TIPO, self.motivo = d["tipo"], TIPOS_QUITADOS[d["tipo"]]
        self.ETIQUETA = f"Paso de {self.motivo}"
        params = d.get("params") if isinstance(d.get("params"), dict) else {}
        self.crudo = copy.deepcopy(d)       # lo que no es de `Operacion` (p. ej. el boceto) vuelve igual al guardar
        super().__init__(d["id"], d.get("nombre"), d.get("suprimida", False), **copy.deepcopy(params))

    def calcular(self, estado, ctx):
        self.ejecutar(estado, ctx)

    def ejecutar(self, estado, ctx):
        raise ErrorOperacion(f"Quitado: {self.motivo} ya no está en OmniCAD.")

    def a_dict(self):
        return {**copy.deepcopy(self.crudo), **super().a_dict()}


TIPOS_OPERACION = {c.TIPO: c for c in (OpBoceto, OpExtrusion, OpRevolucion, OpPrimitiva, OpCombinar, OpImportarSTEP,
                                       OpPlano, OpOperacionBase)}


def registrar_operacion(*clases):
    """Los módulos `ops_*` registran sus operaciones acá para que las recetas las puedan cargar."""
    for c in clases:
        TIPOS_OPERACION[c.TIPO] = c
    return clases


TOPE_NOMBRE = 255


def exigir_nombre(nombre):
    """B-262: el nombre de un paso o cuerpo no puede tener NUL ni pasar de TOPE_NOMBRE caracteres (receta, archivo o rename).
    B-284: tampoco un sustituto UTF-16 suelto (U+D800…U+DFFF): entraba y después el archivo no se podía guardar."""
    if nombre is not None and (not isinstance(nombre, str) or "\0" in nombre or len(nombre) > TOPE_NOMBRE
                               or not _codificable(nombre)):
        raise ErrorOperacion(f"Nombre: sin caracteres raros y hasta {TOPE_NOMBRE}.")
    return nombre


def _codificable(texto):
    try:
        texto.encode("utf-8")
        return True
    except UnicodeEncodeError:
        return False


def es_tipo_plugin(tipo):
    """Reconoce el espacio de nombres reservado a plugins, no un módulo importable."""
    return isinstance(tipo, str) and tipo.startswith("plugin_")


def clase_operacion(tipo):
    """Resuelve una clase; los trabajadores sin ventana cargan solo plugins autorizados."""
    clase = TIPOS_OPERACION.get(tipo) if isinstance(tipo, str) else None
    if clase is None and es_tipo_plugin(tipo):
        # La API registra ambos catálogos de forma atómica. La receta nunca elige qué importar.
        from .. import api  # noqa: F401
        clase = TIPOS_OPERACION.get(tipo)
        if clase is None:
            from ..sdk import _id_valido
            nombre = tipo[len("plugin_"):].partition("__")[0]
            raise ErrorOperacion(f"Falta plugin: {nombre}" if _id_valido(nombre) else "Falta plugin de operación")
    return clase


def clase_de_paso(d):
    """`clase_operacion` de un paso de receta: sin su plugin, el que trae foto se abre congelado (P-404)."""
    try:
        return clase_operacion(d.get("tipo"))
    except ErrorOperacion as e:
        if str(e).startswith("Falta plugin: ") and isinstance(d.get("congelado"), dict):
            return OpCongelada
        raise


# P-559: tipos de paso que OmniCAD ya no tiene (recorte para impresión 3D): un proyecto viejo que los usa lo dice claro
# en vez de «versión más nueva». Chapa metálica: 8 tipos (P-560).
TIPOS_QUITADOS = {t: "chapa metálica" for t in ("pestana", "dobladillo", "plegar", "desplegar", "patron_plano",
                                                  "convertir_chapa", "desgarro", "unir_plegando")}


def operacion_desde_dict(d):
    clase = clase_de_paso(d)
    if clase is None:
        if isinstance(d["tipo"], str) and d["tipo"] in TIPOS_QUITADOS:
            clase = OpQuitada       # B-1740: el resto del proyecto se abre
        else:
            raise ErrorOperacion(f"Tipo de operación desconocido: {d['tipo']}")
    exigir_nombre(d.get("nombre"))
    params = copy.deepcopy(d.get("params", {}))
    if clase is OpBoceto:
        params["boceto"] = Boceto.desde_dict(d.get("boceto", {}))
    op = (clase(d) if clase in (OpCongelada, OpQuitada)
          else clase(d["id"], d.get("nombre"), d.get("suprimida", False), **params))
    ocultos = d.get("ocultos")
    op.ocultos = [i for i in ocultos if isinstance(i, str)] if isinstance(ocultos, list) else []
    op.activo = d["activo"] if isinstance(d.get("activo"), str) else ""
    op.reparar_curvas = d.get("reparar_curvas") is True
    op.con_pieza = d.get("con_pieza") is True
    op.pose_activo = _pose_de_archivo(d.get("pose_activo"))
    if isinstance(seguir := d.get("seguir"), dict):
        comp, pose = seguir.get("componente"), _pose_de_archivo(seguir.get("pose"))
        op.seguir = ({"componente": comp, "pose": pose} if isinstance(comp, str) and pose else
                     {"aviso": seguir["aviso"]} if isinstance(seguir.get("aviso"), str) else {})
    return op


def _pose_de_archivo(valor):
    """De un archivo ajeno: solo una matriz 4x4 de números que se pueda invertir; si no, None."""
    try:
        pose = np.asarray(valor, float)
        if pose.shape == (4, 4) and np.isfinite(pose).all() and abs(np.linalg.det(pose)) > 1e-9:
            return pose.tolist()
    except (TypeError, ValueError):
        pass
    return None


# Operaciones de los otros módulos (se registran al importarse; van al final por el import circular).
from . import (ops_calibracion, ops_construir, ops_derivacion, ops_engranaje, ops_ensamblar, ops_fijacion,  # noqa: E402,F401
                ops_grafo, ops_insertar, ops_malla, ops_modificar, ops_revision, ops_solido, ops_superficie)

from . import ops_celosia, ops_distribuir  # noqa: E402,F401
