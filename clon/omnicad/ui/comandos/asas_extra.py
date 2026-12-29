# -*- coding: utf-8 -*-
"""Asas en la vista (flechas, arcos, aros de posición y tríada) para comandos que solo tenían campos de texto.

Mismo criterio que Fusion: lo que se escribe en un campo de medida se puede tirar con el ratón en la vista.
Cada función `_asas_*` es el `Comando.manipuladores` de un comando y se engancha al final (`_enganchar`).
"""
import functools
import math

import numpy as np

from ...nucleo import geometria as geo
from ...timeline import entidades as ent
from ...timeline.parametros import ANGULO
from . import CATALOGO
from .comunes import evaluar_o_cero, simetria_total


def _mp():
    from .. import manipuladores as mp
    return mp


def _cuerpos_ids(v, clave="cuerpos"):
    return [h["ref"]["cuerpo"] for h in v.get(clave) or [] if h["ref"].get("tipo") == "cuerpo"]


def _centro_cuerpos(ctx, v, clave="cuerpos"):
    """Centro de la caja envolvente de los cuerpos elegidos (None si no hay ninguno)."""
    centros = []
    for c in _cuerpos_ids(v, clave):
        if c not in ctx.estado.cuerpos:
            continue
        try:
            caja = geo.caja_envolvente(ctx.estado.cuerpos[c].forma)
        except Exception:  # noqa: BLE001 — cuerpos de malla: sin caja exacta
            caja = None
        if caja:
            centros.append((np.array(caja[0]) + np.array(caja[1])) / 2)
    return np.mean(centros, axis=0) if centros else None


def _punto_de(ctx, hit):
    """Punto 3D de una selección (vértice, punto de construcción…) o None."""
    mp = _mp()
    try:
        return np.asarray(ent.como_punto(mp.entidad(hit, ctx.estado)), float)
    except Exception:  # noqa: BLE001
        return None


def _direccion_de(ctx, hit):
    try:
        return _mp().unitario(ent.direccion(_mp().entidad(hit, ctx.estado)))
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- escala
def _asas_escala(self, ctx, v):
    """Flecha del factor (o una por eje en «No uniforme») que sale del punto base; con factor 1 la punta queda a la
    mitad de la diagonal de los cuerpos, así que la escala se lee como «cuántas veces el tamaño»."""
    mp = _mp()
    base = _punto_de(ctx, v["punto"][0]) if v.get("punto") else np.zeros(3)
    if base is None:
        return []
    radios = []
    for c in _cuerpos_ids(v, "entidades"):
        try:
            caja = geo.caja_envolvente(ctx.estado.cuerpos[c].forma)
        except Exception:  # noqa: BLE001 — cuerpos de malla o ya borrados: sin caja exacta
            continue
        if caja:
            radios.append(float(np.linalg.norm(np.array(caja[1]) - np.array(caja[0]))) / 2)
    radio = max(radios, default=20.0)
    if v.get("tipo") == "no_uniforme":
        return [mp.Flecha(k, base, eje, factor=radio, minimo=0.001) for k, eje in
                (("fx", (1, 0, 0)), ("fy", (0, 1, 0)), ("fz", (0, 0, 1)))]
    return [mp.Flecha("factor", base, (1, 1, 1), factor=radio, minimo=0.001)]


# ---------------------------------------------------------------- barrido
def _asas_barrido(self, ctx, v):
    """Asa que desliza por la ruta el largo del barrido (`distancia`, de 0 a 1, solo en Barrido de sólido) y arco de la
    torsión alrededor de la tangente al inicio de la ruta (Fusion: manipuladores de «Distance» y «Twist Angle»)."""
    from ...nucleo.construccion import muestras_ruta
    mp = _mp()
    formas = [f for f in (_forma_de(ctx, h) for h in v.get("ruta") or []) if f is not None]
    pt = _punto_y_tangente(formas[0], 0.0) if formas else None
    if pt is None:
        return []
    salida = []
    if "distancia" in v:
        try:
            ts = np.linspace(0.0, 1.0, 81)
            salida.append(mp.AsaRuta("distancia", ts, muestras_ruta(formas, ts)))
        except Exception:  # noqa: BLE001 — una ruta partida o que no se puede muestrear no rompe el diálogo
            pass
    torsion = next(c for c in self.campos(ctx) if c.clave == "torsion")      # barrido sólido y de superficie: difieren
    if torsion.visible_si is None or torsion.visible_si(v):
        salida.append(mp.AnilloAngulo("torsion", pt[0], pt[1], mp.perpendiculares(pt[1])[0]))      # P-139: el anillo de Fusion
    return salida


# ---------------------------------------------------------------- planos de corte
def _asas_corte(clave_valor):
    """Tríada del plano de corte (Análisis de sección, Sección de malla y Corte de plano), como la de Mover: el eje de la
    normal tira de la distancia y el arco alrededor del eje u del plano gira el ángulo (después del desfase)."""
    def asas(self, ctx, v):
        mp = _mp()
        e = mp.entidad(v["plano"][0], ctx.estado) if v.get("plano") else None
        if e is None:
            return []
        try:
            # el Análisis de sección nace en la pieza (B-2343); los comandos de malla, en el origen de su plano
            plano = self.plano_base(v, ctx) if hasattr(self, "plano_base") else ent.como_plano(e)
            centro = np.asarray(plano.origen, float)      # el plano gira alrededor de su origen (`Plano.girado`)
        except Exception:  # noqa: BLE001
            return []
        n, u = np.asarray(plano.normal, float), np.asarray(plano.u, float)
        ejes = np.array([u, np.cross(n, u), n])
        centro = centro + n * evaluar_o_cero(ctx, v.get(clave_valor))
        return [mp.Triada(centro, claves=(None, None, clave_valor), giros=("angulo" if "angulo" in v else None, None, None),
                          planos=False, esfera=False, ejes=ejes)]
    return asas


# ---------------------------------------------------------------- superficies
def _asas_desfase_superficie(self, ctx, v):
    from .modificar import _cara_y_normal
    base = _cara_y_normal(ctx, v.get("caras"))
    return [_mp().Flecha("distancia", base[0], base[1], hacia_afuera=True)] if base is not None else []


def _asas_engrosar(self, ctx, v):
    from .modificar import _cara_y_normal
    base = _cara_y_normal(ctx, v.get("caras"))
    if base is None:
        return []
    # «Simétrica»: el espesor es el total y se reparte a los dos lados
    return [_mp().Flecha("espesor", base[0], base[1], factor=0.5 if v.get("direccion") == "simetrica" else 1.0)]


def _asas_invertir_normal(self, ctx, v):
    """SUP-23: una flecha sobre cada superficie elegida, del lado que queda positivo después de invertirla."""
    from ...nucleo import superficies as sf
    mp = _mp()
    salida = []
    for h in v.get("cuerpos") or []:
        e = mp.entidad(h, ctx.estado)
        if e is not None and e.forma is not None:
            punto, normal = sf.normal_muestra(e.forma)
            salida.append(mp.FlechaNormal(len(salida), punto, -normal))
    return salida


def _asas_extruir_superficie(self, ctx, v):
    """Flecha de distancia y asa de conicidad; la dirección es la que usa la operación: la elegida, la normal
    del boceto o, con aristas de un cuerpo (sin plano), el eje Z."""
    mp = _mp()
    if v.get("extension", "distancia") != "distancia":
        return []
    ents = [e for e in (mp.entidad(h, ctx.estado) for h in v.get("curvas") or []) if e is not None and e.forma is not None]
    if not ents:
        return []
    centro = np.mean([mp.centroide(e.forma) for e in ents], axis=0)
    if v.get("direccion"):
        n = _direccion_de(ctx, v["direccion"][0])
    else:
        plano = next((e.plano for e in ents if e.plano is not None), None)
        n = mp.unitario(plano.normal) if plano is not None else np.array([0.0, 0.0, 1.0])
    if n is None:
        return []
    if v.get("invertir"):
        n = -n
    if v.get("inicio") == "desfase":
        centro = centro + n * evaluar_o_cero(ctx, v.get("desfase_inicio"))
    lados = "simetrica" if v.get("simetrica") else v.get("lados", "un_lado")
    if lados == "simetrica":
        total = v.get("simetrica") or v.get("medida", "total") == "total"
        salida = [mp.Flecha("distancia", centro, n, factor=0.5 if total else 1.0, minimo=0.0)]
    else:
        salida = [mp.Flecha("distancia", centro, n)]
    if lados == "dos_lados":
        salida.append(mp.Flecha("distancia2", centro, -n, minimo=0.0))
    lateral = mp.perpendiculares(n)[0]
    borde = mp.punto_borde([e.forma for e in ents], centro, lateral)
    t = n * (-1.0 if evaluar_o_cero(ctx, v.get("distancia")) < 0 else 1.0)
    salida.append(mp.Angulo("conicidad", borde, np.cross(t, lateral), t, minimo=-89.0, maximo=89.0, caja="arrastre"))
    return salida


# ---------------------------------------------------------------- patrones
def _paso(v, n_clave, dist_clave, ctx):
    """Distancia (con signo) entre copias vecinas: la distancia dada (Espaciado) o repartida entre las copias (Extensión)."""
    from ...nucleo import solidos_crear as sc
    d, n = evaluar_o_cero(ctx, v.get(dist_clave)), max(1, int(evaluar_o_cero(ctx, v.get(n_clave)) or 1))
    return sc._paso(n, d, v.get("distribucion") or "espaciado", _a_los_dos_lados(v, n_clave, ctx))


def _a_los_dos_lados(v, n_clave, ctx):
    """¿La cantidad `n_clave` se reparte a los dos lados del original, con la última copia en n // 2 pasos (PAT-1)?"""
    return bool(v.get("simetrico" if n_clave == "n1" else "simetrico2")) and simetria_total(ctx)


def _asa_cantidad(clave, origen, direccion, paso, a_los_dos_lados=False):
    """Asa de cantidad de las copias alineadas: la última queda en `origen + direccion·paso·(n-1)` (paso con signo); a los
    dos lados, en `origen + direccion·paso·(n//2)`, y cada paso del asa suma dos copias."""
    signo = -1.0 if paso < 0 else 1.0
    pasos = (lambda n: n // 2) if a_los_dos_lados else (lambda n: n - 1)
    largo = (abs(paso) or 10.0) / (2 if a_los_dos_lados else 1)
    return _mp().AsaCantidad(clave, lambda n: (origen + direccion * paso * pasos(n), direccion * signo), largo)


# ---------------------------------------------------------------- sistemas de coordenadas y uniones
def _asas_scu(self, ctx, v):
    """Tríada en el origen del SCU, con sus ejes alineados: flechas = Desfase X/Y/Z, arcos = Ángulo X/Y/Z."""
    from ...nucleo import construccion as cs
    mp = _mp()
    if not v.get("origen"):
        return []
    origen = _punto_de(ctx, v["origen"][0])
    if origen is None:
        return []
    direccion = lambda k: ent.como_eje(mp.entidad(v[k][0], ctx.estado))[1] if v.get(k) else None  # noqa: E731
    m = cs.scu(origen, direccion("eje_x") if v.get("eje_x") else (1.0, 0.0, 0.0), eje_z=direccion("eje_z"))
    ejes = np.array([m["x"], m["y"], m["z"]])
    L = lambda k: evaluar_o_cero(ctx, v.get(k))  # noqa: E731
    return [mp.Triada(origen + np.array([L("dx"), L("dy"), L("dz")]) @ ejes, claves=("dx", "dy", "dz"), giros=("rx", "ry", "rz"), ejes=ejes)]


def _asas_union(clave_origen, clave_punto):
    """Tres flechas de desfase sobre los ejes del marco del origen (X, Y y Z de la unión, no los del mundo: así los
    calcula la operación) y el arco del ángulo alrededor de su Z, como los manipuladores de Fusion al crear una unión."""
    def asas(self, ctx, v):
        from ...timeline.ops_ensamblar import _marco
        mp = _mp()
        if not v.get(clave_origen) or "dx" not in v:      # «Unión construida» no tiene desfases
            return []
        e = mp.entidad(v[clave_origen][0], ctx.estado)
        if e is None:
            return []
        try:
            F, _eje = _marco(e, v.get(clave_punto) or "centro", ctx.op.p.get("version_marco", 1) if ctx.op else 2)
        except Exception:  # noqa: BLE001 — una selección sin marco no rompe el diálogo
            return []
        ejes, d = F[:3, :3], np.array([evaluar_o_cero(ctx, v.get(k)) for k in ("dx", "dy", "dz")])
        centro = F[:3, 3] + ejes @ d
        flechas = [mp.Flecha(k, F[:3, 3] + ejes @ np.where(np.arange(3) == i, 0.0, d), ejes[:, i], caja="arrastre")
                   for i, k in enumerate(("dx", "dy", "dz"))]
        return flechas + [mp.Angulo("angulo", centro, ejes[:, 2], ejes[:, 0])]
    return asas


# ---------------------------------------------------------------- bobina
def _asas_bobina(self, ctx, v):
    """Asa de diámetro sobre X del plano y flecha de altura sobre su normal, si el tipo usa altura."""
    mp = _mp()
    sel = v.get("plano") or []
    plano = ent.como_plano(mp.entidad(sel[0], ctx.estado)) if sel else geo.Plano("XY")
    centro = _punto_de(ctx, v["centro"][0]) if v.get("centro") else plano.origen
    if centro is None:
        return []
    asas = [mp.AsaRadial("diametro", centro, plano.u, factor=0.5, minimo=0.1)]
    if v.get("tipo") in ("rev_altura", "altura_paso"):
        asas.append(mp.Flecha("altura", centro, plano.normal, minimo=0.0))
    return asas


# ---------------------------------------------------------------- ayudas de curvas y aristas
def _punto_y_tangente(forma, fraccion=0.5):
    """(punto, tangente unitaria) de la primera arista de `forma` a esa fracción de su recorrido."""
    from ...nucleo.consultas import punto_y_tangente
    return punto_y_tangente(forma, fraccion)


def _forma_de(ctx, hit):
    e = _mp().entidad(hit, ctx.estado)
    return e.forma if e is not None else None


def _saliente_de_arista(ctx, hit):
    """(punto medio de la arista, dirección que sale de su cara) para tirar de las extensiones."""
    from ...nucleo.consultas import saliente_de_arista
    e = _mp().entidad(hit, ctx.estado)
    if e is None or e.forma is None or getattr(e, "cuerpo", None) not in ctx.estado.cuerpos:
        return None
    cuerpo = ctx.estado.cuerpos[e.cuerpo].forma
    return saliente_de_arista(e.forma, cuerpo)


# ---------------------------------------------------------------- nervio, red, repujado, rosca, tubería
def _asas_nervio(self, ctx, v):
    """B-219: la Profundidad apunta adonde crece la pared, con el sentido que elige el núcleo (la cara más cercana del
    cuerpo, o la contraria con «Cambiar dirección»). El espesor del Nervio se mide por la normal del plano; el de la
    Red, dentro del plano."""
    mp = _mp()
    base = mp.base_perfiles(v.get("curvas"), ctx.estado)
    if base is None:
        return []
    _centro, plano, formas = base
    n = mp.unitario(plano.normal)
    pt = _punto_y_tangente(formas[0]) if formas else None
    salida = []
    if pt is not None:
        lateral = (np.cross(n, pt[1]) if self.CLAVE == "red" else n) * (-1.0 if v.get("direccion") == "lado2" else 1.0)
        if np.linalg.norm(lateral) > 1e-9:
            salida.append(mp.Flecha("espesor", pt[0], lateral, factor=0.5 if v.get("direccion") == "simetrica" else 1.0,
                                    minimo=0.0))
        if v.get("extension") == "profundidad":
            try:
                punto, d, _ = self.construir(v, ctx).crecimiento(ctx.estado)
            except Exception:  # noqa: BLE001 — sin cuerpo al alcance de la curva no hay hacia dónde apuntar
                return salida
            salida.append(mp.Flecha("profundidad", punto, d, minimo=0.0))
    return salida


def _asas_repujado(self, ctx, v):
    mp = _mp()
    base = mp.base_perfiles(v.get("perfiles"), ctx.estado)
    caras = v.get("caras") or v.get("cara")
    cara = _forma_de(ctx, caras[0]) if caras else None
    if base is None or cara is None:
        return []
    punto, n = mp.punto_normal_cara(cara)
    centro = base[0] + n * float((punto - base[0]) @ n)         # el centro del perfil, sobre la cara
    # P-142: desfases y giro como en Emboss de Fusion, en los ejes que usa el núcleo (`_alinear_repujado`): los de la
    # cara plana o, sobre un cilindro, los del boceto del perfil. Se gira alrededor del centro y después se corre.
    pl = geo.plano_de_cara(cara) or base[1]
    h, vv = evaluar_o_cero(ctx, v.get("desfase_h")), evaluar_o_cero(ctx, v.get("desfase_v"))
    corrido = centro + pl.u * h + pl.v * vv
    # Fusion: profundidad negativa SIEMPRE graba; el asa baja de 0 (sin tope) y apunta al lado del material.
    prof = evaluar_o_cero(ctx, v.get("profundidad"))
    es_relieve = prof >= 0 and v.get("tipo") == "relieve"
    signo = 1.0 if es_relieve else -math.copysign(1.0, prof)
    # El anillo deja el asa de giro fuera de las flechas, también a 0° y 90°.
    giro = mp.AnilloAngulo("giro", corrido, n, pl.u)
    giro.ayuda = "Especificar el ángulo de giro"
    return [mp.Flecha("profundidad", corrido, n * signo, minimo=None),
            mp.Flecha("desfase_h", centro, pl.u), mp.Flecha("desfase_v", centro + pl.u * h, pl.v),
            giro]


def _asas_solevacion(self, ctx, v):
    """P-147: la flecha del Peso de despegue de cada perfil en «Dirección», como Loft de Fusion. Va por la normal del
    perfil, en el sentido de la solevación (del primer perfil al último): con peso 1 nace en el centro, y cada unidad de
    peso la corre lo mismo que a la sección auxiliar del núcleo, 0,15 × la distancia al perfil vecino
    (`superficies._auxiliares`). Con una fila
    elegida, solo la de ese perfil (como sus campos); sin fila, las de los dos extremos. Con la flecha va el anillo del
    Ángulo de despegue (P-139), centrado en el perfil y de canto a él, como en Fusion: el ángulo se mide desde la normal
    (P-147d), así que a 0° el asa queda justo encima de la flecha y a 90°, acostada. Como el signo no cuenta (P-147), el
    asa va de 0° a 90°: no cruza la normal ni pasa el plano de la sección."""
    from ...timeline.ops_solido import angulo_sin_signo
    from .crear import _en_fila, _fila_media
    mp = _mp()
    secs = v.get("secciones") or []
    bases = [mp.base_perfiles([h], ctx.estado) for h in secs]
    filas = [(0, "inicio", 1), (len(secs) - 1, "fin", -1)]
    if _fila_media(v) and self._de_fila(v):
        filas.append((v["fila_secciones"], "medio", 1))
    salida = []
    for i, lado, paso in filas:
        if lado != "medio" and (v.get(f"condicion_{lado}") != "direccion" or not _en_fila(lado)(v)):
            continue
        if not 0 <= i + paso < len(secs) or bases[i] is None or bases[i + paso] is None:
            continue
        centro, plano = bases[i][0], bases[i][1]
        hacia = bases[i + paso][0] - centro
        distancia = float(np.linalg.norm(hacia))
        n = mp.unitario(plano.normal)
        if distancia < 1e-9 or abs(float(n @ hacia)) < 1e-9:
            continue
        n = n * paso * (1.0 if float(n @ hacia) > 0 else -1.0)      # el sentido de la solevación: del primero al último
        k = 0.15 * distancia                # lo que corre la sección auxiliar por unidad de peso
        # como Fusion: con el peso por defecto (1) la flecha nace en el centro del perfil y el asa del ángulo queda encima
        salida.append(mp.Flecha(f"peso_{lado}", centro - n * k, n, factor=k, minimo=0.0, estricto=True))
        u = mp.unitario(plano.u)
        # como Fusion: 0° sobre la normal; 90° (acostada) da error en el núcleo: el asa frena un paso antes
        anillo = mp.AnilloAngulo(f"angulo_{lado}", centro, np.cross(n, u), n, minimo=0.0, maximo=89.9)
        anillo.ver = angulo_sin_signo           # −30° se dibuja donde sale el sólido: en 30°, como Fusion
        salida.append(anillo)
    return salida


@functools.lru_cache(maxsize=None)          # las 150 designaciones de la métrica cuestan 30 ms y el asa se rearma en cada valor
def _radio_con_clase(fam, designacion, clase, interna):
    """Radio que Fusion muestra en el asa de Tamaño: la mitad del Ø mayor medio de la clase de tolerancia (M20 6g: 9,895);
    sin clase o sin límites en la norma, el nominal."""
    from ...nucleo import tolerancias as tol
    from ...nucleo.solidos_crear import datos_rosca
    d = datos_rosca(designacion)
    clase = tol.CLASE_AUTOMATICA.get(fam, (None, None))[0 if interna else 1] if clase in (None, "auto") else clase
    try:
        a, b = tol.limites_rosca(fam, d["diametro"], d["paso"], clase, interna)["diametro_mayor"] if clase else (None, None)
    except Exception:  # noqa: BLE001 — sin tabla para ese tamaño: se muestra el nominal
        a = b = None
    return (a + b) / 4 if a is not None and b is not None else d["diametro"] / 2


def _bocas(ctx, hit, info):
    """B-2453: los extremos (centro sobre el eje) de la cara donde puede ir la flecha del Tamaño: en un agujero, los
    abiertos (su boca; el fondo de uno ciego no)."""
    puntos = [info["origen"] + info["eje"] * z for z in (info["zmin"], info["zmax"])]
    if not info["interna"]:
        return puntos
    cuerpo = _mp().entidad(hit, ctx.estado).cuerpo
    solidos = [geo._clasificador(s) for s in geo.solidos(ctx.estado.cuerpos[cuerpo].forma)]
    costado = _mp().perpendiculares(info["eje"])[0] * info["radio"] * 0.95
    afuera = [p for p, sentido in zip(puntos, (-1, 1), strict=True)
              if not geo.punto_adentro(solidos, p + costado + info["eje"] * sentido * 0.01)]
    return afuera or puntos


def _asas_rosca(self, ctx, v):
    """Como Fusion: con «Longitud completa», el asa de Tamaño (sin caja: B-424); en modo parcial, solo Desfase y
    Longitud sobre la pared (B-497: el Tamaño suelto con su radio «8,895» confundía; se elige en el panel)."""
    from ...nucleo.solidos_crear import analizar_rosca
    from ...timeline.ops_solido import OpRosca
    mp = _mp()
    forma = _forma_de(ctx, v["caras"][0]) if v.get("caras") else None
    if forma is None:
        return []
    info = analizar_rosca(None, forma)          # con la cara dada no mira el cuerpo
    sentido = -info["eje"] if v.get("invertir") else info["eje"]
    inicio = info["origen"] + info["eje"] * (info["zmax"] if v.get("invertir") else info["zmin"])
    alto, radio = info["zmax"] - info["zmin"], -info["radio"] if info["interna"] else info["radio"]
    desfase, largo = (evaluar_o_cero(ctx, v.get(k)) for k in ("desfase", "longitud"))
    if v.get("largo_completo"):
        fam = v.get("tipo_rosca") or "iso_metrica"
        version = (ctx.op.p if ctx.op is not None else OpRosca.PARAMS).get("version_tamano")
        try:            # la misma cuenta que la tarjeta (B-2438): lo que elige «Automático» para esta cara
            auto = analizar_rosca(None, forma, familia=fam, version=version)["datos"]["tamano"]
        except geo.ErrorGeometria:          # cónica o externa en un agujero: sin automático
            auto = None
        cara = (ctx.estado, repr(v["caras"][0]["ref"]))     # arrastrando, las asas se rearman en cada paso
        if getattr(self, "_bocas_de", (None, None))[0] != cara:
            self._bocas_de = cara, _bocas(ctx, v["caras"][0], info)
        return [mp.AsaTamanoRosca(fam, self._bocas_de[1], info["eje"], info["radio"],
                                  lambda des: _radio_con_clase(fam, des, v.get("clase_" + fam), info["interna"]),
                                  auto)]
    return [mp.FlechaCilindro("desfase", inicio, sentido, radio, minimo=0.0, maximo=max(0.0, alto - largo), estricto=False),
            mp.FlechaCilindro("longitud", inicio + sentido * desfase, sentido, radio, giro=25.0, minimo=0.0,
                              maximo=alto - desfase)]


def _asas_tuberia(self, ctx, v):
    mp = _mp()
    forma = _forma_de(ctx, v["ruta"][0]) if v.get("ruta") else None
    pt = _punto_y_tangente(forma, 0.0) if forma is not None else None
    if pt is None:
        return []
    radial, _ = mp.perpendiculares(pt[1])
    return [mp.AsaRadial("tamano", pt[0], radial, factor=0.5, minimo=0.1)]


# ---------------------------------------------------------------- superficies con aristas
def _asas_extender(self, ctx, v):
    if not v.get("aristas"):
        return []
    s = _saliente_de_arista(ctx, v["aristas"][0])
    return [_mp().Flecha("distancia", s[0], s[1], minimo=0.0)] if s is not None else []


def _asas_reglada(self, ctx, v):
    """Flecha de distancia y arco de ángulo en el punto medio de la primera arista: la dirección sale de la cara de la
    arista («normal», «tangente») o de lo elegido («dirección»)."""
    from ...nucleo import superficies as sf
    mp = _mp()
    if not v.get("aristas"):
        return []
    e = mp.entidad(v["aristas"][0], ctx.estado)
    pt = _punto_y_tangente(e.forma) if e is not None and e.forma is not None else None
    if pt is None:
        return []
    angulo = evaluar_o_cero(ctx, v.get("angulo"), ANGULO)
    if v.get("tipo") == "direccion":
        base = _direccion_de(ctx, v["direccion"][0]) if v.get("direccion") else None
        d = None if base is None else sf._rotar(mp.unitario(base), pt[1], np.radians(angulo))
    else:
        cuerpo = ctx.estado.cuerpos.get(getattr(e, "cuerpo", None))
        try:
            d = sf.direccion_reglada(e.forma, cuerpo.forma if cuerpo is not None else e.plano, v.get("tipo"), angulo)
            base = sf.direccion_reglada(e.forma, cuerpo.forma if cuerpo is not None else e.plano, v.get("tipo"))
        except Exception:  # noqa: BLE001 — una arista sin cara vecina no tiene dirección: sin asas
            return []
    if d is None or base is None:
        return []
    return [mp.Flecha("distancia", pt[0], d), mp.Angulo("angulo", pt[0], pt[1], base, 25.0)]


def _asas_sup_revolucion(self, ctx, v):
    """Arco de ángulo alrededor del eje, a la distancia del primer punto del perfil."""
    mp = _mp()
    if not v.get("curvas") or not v.get("eje") or v.get("extension", "angulo") != "angulo":
        return []
    forma = _forma_de(ctx, v["curvas"][0])
    pt = _punto_y_tangente(forma) if forma is not None else None
    try:
        punto, d = ent.como_eje(mp.entidad(v["eje"][0], ctx.estado))
    except Exception:  # noqa: BLE001 — sin eje válido todavía no hay asa
        return []
    if pt is None:
        return []
    d, punto = mp.unitario(d), np.asarray(punto, float)
    pie = punto + d * float((pt[0] - punto) @ d)
    radio = float(np.linalg.norm(pt[0] - pie))
    if radio <= 1e-6:
        return []
    salida = [mp.AnilloAngulo("angulo", pt[0], d, pt[0] - pie)]      # P-139: el anillo de Fusion, en el perfil
    if v.get("lados") == "dos_lados":
        salida.append(mp.AnilloAngulo("angulo2", pt[0], -d, pt[0] - pie))
    return salida


def _asas_empalme_superficie(self, ctx, v):
    from .modificar import _flecha_arista
    try:
        return _flecha_arista(ctx, v.get("aristas"), "medida", chaflan=v.get("tipo") == "chaflan")
    except Exception:  # noqa: BLE001 — una arista suelta de superficie puede no tener ángulo definido
        return []


def _asas_desmoldeo(self, ctx, v):
    mp = _mp()
    if not v.get("plano") or not v.get("caras"):
        return []
    try:
        e = mp.entidad(v["plano"][0], ctx.estado)
        plano = ent.como_plano(e)
        cara = _forma_de(ctx, v["caras"][0])
        c_f = np.array(geo.centro_masa(cara, True), float)
        _p, n_f = mp.punto_normal_cara(cara)
    except Exception:  # noqa: BLE001
        return []
    n_p = mp.unitario(plano.normal)
    eje = np.cross(n_f, n_p)
    if np.linalg.norm(eje) < 1e-6:
        return []
    eje = eje / np.linalg.norm(eje)
    w = np.cross(eje, n_f)                         # en la cara, perpendicular a la línea neutra
    den = float(n_p @ w)
    if abs(den) < 1e-9:
        return []
    punto = c_f + w * (-float(n_p @ (c_f - np.asarray(plano.origen, float))) / den)
    salida = [mp.AnilloAngulo("angulo", punto, eje, w)]      # P-139: el anillo de Fusion, en la línea neutra
    if v.get("lados") == "dos":
        salida.append(mp.AnilloAngulo("angulo2", punto, -eje, w))
    for a in salida:
        a.ayuda = ""                  # el cartel del anillo es el de la inclinación de Extruir (habla de la distancia)
    return salida


def _enganchar():
    tabla = {
        "sup_desfase": _asas_desfase_superficie, "engrosar": _asas_engrosar, "sup_extruir": _asas_extruir_superficie,
        "invertir_normal": _asas_invertir_normal,
        "barrido": _asas_barrido, "sup_barrido": _asas_barrido, "escala_3d": _asas_escala, "seccion": _asas_corte("desfase"),
        "seccion_malla": _asas_corte("distancia"), "cortar_plano": _asas_corte("desfase"),
        "scu": _asas_scu, "union": _asas_union("origen2", "clave2"), "origen_union": _asas_union("origen", "clave"),
        "bobina": _asas_bobina,
        "nervio": _asas_nervio, "red": _asas_nervio, "repujado": _asas_repujado, "rosca": _asas_rosca,
        "tuberia": _asas_tuberia, "extender_sup": _asas_extender,
        "reglada": _asas_reglada, "sup_revolucion": _asas_sup_revolucion, "sup_empalme": _asas_empalme_superficie,
        "desmoldeo": _asas_desmoldeo, "solevacion": _asas_solevacion, "sup_solevacion": _asas_solevacion,
    }
    for clave, funcion in tabla.items():
        cls = CATALOGO.get(clave)
        if cls is not None:
            cls.manipuladores = funcion


_enganchar()
