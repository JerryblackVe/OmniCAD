"""Patrones PRO: una tarjeta para repetir cuerpos, caras, perfiles y construcción
en forma rectangular, circular o por trayectoria, en el espacio o sobre una cara.

Motor propio: este plugin calcula posiciones, transformaciones y copias en su
`ejecutar` con `omnicad.sdk`/`sdk.geo`, sin usar el patrón nativo de la app.
OCP se importa dentro de las funciones solo para lo que `sdk.geo` no expone
(rotar, clasificar un punto en una cara, punto a una distancia sobre una curva);
la matriz de compatibilidad del proyecto lo detalla.
"""
import base64
import functools
import math
import re
from typing import Literal
from weakref import WeakKeyDictionary

from omnicad import sdk
from omnicad.sdk import ErrorOperacion, Operacion, geo

plugin = sdk.Plugin(2, sdk_minimo="1.92",
                    descripcion="Repite piezas en filas, círculo o por una trayectoria.")

TOPE_COPIAS = 1000          # posiciones máximas por patrón (aviso claro al pasar)
CERO = (0.0, 0.0, 0.0)

TIPO_OBJETOS = ("cuerpos", "caras", "planos", "ejes", "puntos", "operaciones")   # sin boceto: a pedido
TIPO_REF = ("eje", "plano", "cara_plana", "arista", "punto", "curva_boceto", "cuerpo")
# La Referencia de la tarjeta: cualquier cara. En rectangular es el destino «En cara» (plana o curva); en circular una cara
# redonda marca el eje de giro (no hace falta preguntar: cada patrón entiende la cara a su manera).
TIPO_REF_TARJETA = ("eje", "plano", "cara", "arista", "punto", "curva_boceto", "cuerpo")
TIPO_TRAY = ("curvas_boceto", "aristas")

# Iconos PNG 64x64 de los tres patrones (rasterizados desde los SVG aportados por Gerardo).
_ICO_RECTANGULAR = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAEtUlEQVR4nO2bbUxbVRjH/+f2"
    "lnc22iqMzWSaOQKVaFhCAfGFmck2JTEEcJkfnDOL30xkUuYSFySoIC34Gj+Y+GH7MMMgwy2wqKgwYQyBsUQFJrpki4yXDsrrRl9u"
    "7/GDdLl0UErp4Nid/7dznnP+z5On6Tm9v9wCXFxcXArt6zSn5nWbE9e7jrUSUQ5e7qh8gRLSCAAU9EBdWvEJb5sTct5+IP6heCMA"
    "DA8OmwYaqsb8KWI9fe404JXWco0zRLQqg2qHpD359NGJu3aVlAhPDYW/uWlT7Bu7sncmAaBNPzRfGR2xfNW2ee5zlJbKPlXMgM9/"
    "DaCUFHSa6wG85BE/U2soygUh1D2R+mrpPq025t3de3ZtT9QnhCoXX+kbsH/3fdPAxPjUB10nSmq81cyKDwGA/A7TW4Tg48UWUIrC"
    "unTjJyn7jz6r1T1Y+UxWZmKqYccGb0V1dfZMn29u75+xWo50fVN+XhljzUfI/fVDHSGoXGozIagsaK/WqkIjC2UqPA4qq70lAwCX"
    "LKsll/zEbVld6BljzUeEpFZBhB2AnYKWEZCPAICCHiEgxwBAoi5REMPHtqdnh13q+9PxS+uXtt17ssTkZL2oNOvt7ZfONfwsTbqi"
    "VSQqKUSe7B73TMiaj1ifabQUtFdvlahLVAlED2E+IpNOScY2kaik+szDVsOhKgDAozsyQyBnoKXtp7m21i773r3PRYCANjb8ODc8"
    "JQtElxKuggDZPuP1U2HFRwSA2icPWwEg/6JJrwzWZxoti+4SBCRmPB9+e2YCNaca7Ta7BIcmKVLQRXotlkUfcdkVXhQRrUFYTFzo"
    "xCSFWr3CohnxEZZfEtzyuQEU8pB1dNDu63rnLatNBrnBuo9KOdAfyn6YELw2n+F439dN19yxoZ6m5pC4hFHLP1e3RURu1IVHbyQA"
    "cPPGNczaAFVYNABAujUmzw1d7ndOjZQM1L5X5ZmQNR+fGwAAI78192g0jx0fnx51TlqGtkRs0OimrTcxawMIKGyjvX85rde/CLFO"
    "HuxrKO/wTMaiz4KHofyLpiwioBkAqIyddRnGlqWSJ+QUbomJ23yMguyftclEdtpPuqSZ9/8+XTm41B4WffxugFtb895JgRO4frbi"
    "8koKZsVn1Q34v+u+vwZX9UMoGICIfw1YHEDkxMZXBAJkrKnPis8AVkBGoHx8bgBrICNgQMTbRqVYAxmBAyI+ijWQETAg4msD3GIF"
    "ZATKx79bgAGQESgfDkT8zhYk4kBEOeBAhAMRDkQ4EOFA5D4TByL+JGIBZATKhwMRXxvAGsjgQIQDEQ5EAuLDgcjKMi0UByJBIA5E"
    "lAMORDgQCR4gAmKvj3jEYb5UVva7t31BCUSi4oQY/QHNWQChlKK4Lq3oU+Ub70oFJRDJvWCKFUVcBRA1P3VG7ZAOLvbfhyUbQIBS"
    "WUbLPa/2XkmgBveL324RSl88lV58bsGcclDQYc4HobVrUd96SSDEUGMo6rozVgZlEX+sfUlrK4m6FpwFxHNBXrc5UZCQTCn1C0ux"
    "IkFAGgUqlHPLfgWCRXcfgvRbtcP1+mKH4KoehpiV6HQBagBwghJjbVrRZ0tdg0Gr3Aum2IL2au1618HFuv4FIO9xiu1pbeQAAAAA"
    "SUVORK5CYII="
)

_ICO_CIRCULAR = base64.b64decode(
    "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"
    "YuKDtOF/AIZSw5kPoTI9AAAAAElFTkSuQmCC"
)

_ICO_TRAYECTORIA = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAIA0lEQVR4nO2ae1BU1x3Hv+fu"
    "3cdlee6qELNqEFYWkeW1uIhS64P0Lxkbksw4Tf9I2mEy05lmxnRMJC0Z0apV2/zVSXSamYxph4kNkzTpxE5o0qiLuAjyDAiYImUF"
    "geWxuMvucvfe0z8IVHRh17p7Fxk+f3LPj/M733v2nN/jAiussMJyJK3kUExayaGYQONkUjgjNYWvHCtb94zunHa15merNhUI/U1f"
    "Ny40lpXSsXCT+9OKfdoEzZG9xTsNmVlbOABobW1/Jyo66tXh8Ym3Wz+s/PxBGyK9m6HHWHrYnKRLOmrelmcq2LY1gZD5y6KU4lrd"
    "9TFrXUPjXdvd37RWn7DOPnviBSgqO1mTa8rZvGOHea06Wr3oWJfTBYvFOnCjoanjyrk3iwGAkcTLMKEvef05EFmRzyfEBmvj44VY"
    "n0CK9PsOlgLL4AzQZRQoRzw+xdlz592m/ExuR2EhGNn89yoKImprr7mv1t0QHUhSU+4ZAgwBWAYCAIBOn0F0+gyus+0arl9/F7t3"
    "7UBOThYAoKmpdfrLLy8LDiFOzmpNLAuAdwzM2S4LAWZJySwAUIDahq9gsdTzVBB9w1MsYbQmbqGFPjkCUEp+XH9Co4BSJ0LUUUA3"
    "Uuvc62+owbQH7bU18iEn5HLt+kX/7ZIV4AXr6WQC8iMRdBcB0lB/JhWQq0WIAGauL6WWBRz+7RlWDshowHmWlgCUkuetZ0oIIa8B"
    "dBcFDfs9vWQEKG04Y2Dqz7wHgp1A4DcHAFySHENd7VDHaRGrWRWUjeCZBO+w3WbA3ACWSC7wvPVUETz0X1REGpEt+s7dAHoB2gzK"
    "XGZU5MI0c+/9/rrbrqkJhzY6XhPLKpQAgJE7t+H0ADLVTD5EeQ+8I902fvTWR9Ou4Zd7Pvt9H7AEdsCL1jP7nZ2+v8oH4lgA4NdO"
    "Qp0+d49fJ0A1GGqRCYpbVebXhkGIv+1RtXl/ebZ94D+VT6emF643ZGlnH1AqgB/rs0+P2+oEr6ui59PjzfcbRjQU3nny2BHOHVWx"
    "M38nsoxGAEBLWyu+qbvkcnGu05byX1cusOAFST9QXhyj1lbKVVyew0Xhc483Ct6pip5Pjtf4Gx8RAYylh82J69f8buu2vKJCcwHz"
    "KMlLsGS8+NYhXhCZ7uoTJxcbJ7kAj5u8hBpJk6HZ5IUXfJpgbR5MXkKN5IegLqNAaXfzOPv+eeTnZWL7tkdLXkJNRG4BnX4LdPot"
    "6Gi7hvr6d7Hnh0V8dq5RDgROXkJNRK/B2eTFUv+1cOWK1UepiEDJS6iR9AwgSkbu7++GrbtVgjyOG3QncIw2QyWlT5LugHi90rDQ"
    "s2CTl1Aj6Q7g1rC5Us4XDJIKEJemTBu6247JMXvQNg8mL6FGsp9AWcNZ+bgwmUJ2OdDb8gVUd3TYsDEfKrX/5g3lPfCO/tsmuIYv"
    "TrvHj373+R/6w+GXZAKM4l4KA7CKWBk0RRTuwd7+hr8PND9q8hJqJBNAJsBw/xHHPcW21f/pYEn6gfLiO7c6KuUqLk9wUXjtPYsm"
    "L6FGMgEoEQ2g/0s9KGgXAHRWHa8BUBNs8hJqJBPANwUjI6NgFDMiEMrcvP/5txd+e0oqX+5HEgEKXzlWJl6J2S/K7it4MGKXFHMH"
    "IqwC+OvWtrS14tLFSxgbd24I59zBEpZ6wON0a6Um5AIstYJHIEIaCYaiWys1IT8D5rq1Z8+78vOzmO3bC7hIFjwCEZZD8Pturbqz"
    "1eqzWt/z7tm7XTnXrW1uoTX/uOydEOMlKXgEIqy3wEajmYXRzNY2fAVLrRWUUow4WZFo8lURb0h8jyTZoMG0BwITj0FnAogmY0l0"
    "o2YJ+CJmv7Xr+uzUvceZKFIFj0AsugNyX6osS0pOvpqUnHw196XKMqmckhK/O8B4oGJfdFz8kQzzDwzrUtM5AOjv6XxHFa1+1elw"
    "vN1a9fD3dgDAUNI0cKujTx2n3fD/dmulZp4AxtLD5uhViUdTjDmm1My8eRHcOn16lC7VkPNd+40PomM1jU770EMRXE65lrrGR7t7"
    "O77YsFQKHoGYW6Hp5RM1yenZmzdlm9YquahFjbzuKXQ3Nwz0djZ36H8hPyCIdDcoLaYgPwHAAYBnSMC9Fjk0nMG7LjVH2dVgweAE"
    "BRubKGnBIxAsMBPBUciKBIHngzUUMP2UQOla+7fukXiDCg9G1apEGZTPihe6/mj9wHbzZkWkCh6BmPsJKBKzlINjgsL28V9c+i1G"
    "ZlNWPkeY+WckFUV0t1nR096McSdHRCRgFfwWOO2g5ODH5tf/DDOhAC5GquARCALM7IBVm5+tjlq9EQDgtDX7MGXjt+Rvl29Iy2AB"
    "oK+7DW3XLZhwsfApkmaMvePYWGzHzA4AAPAU5EO5DG9UmX4VfOk3gvi9BaJ12SyQzbY113luNtfzoCIzNsnLvAodC8X8sZSnAwC+"
    "ASWXfGS6+hNz+agEfoeMRQOhmORtqokeCxyTLojc037H9P1t4pf//HlFdVi8k4DAobCMBWWe6G+qF2X5rixIGGAmgnMP9/RNu8aC"
    "t/S5wXhHIxbBhQoZAIx2X51QrzdU+ybtMT7v5Bp5VEIsw86cdp5xGzzeaYDlAABE5MFMDdiIZ+gjyjvmvrd7UnmoJrh5f3k2E51Q"
    "qV6dUqhem6513G7AhOMeqDIejHvYTrwTdRBcFT2fno5oBBcqFiyK6l8oL1Yq4ioZhSpvasoL8M5GQn1LJoKTjPTn3jqUWvrGm5H2"
    "Y4UVVlghHPwXOHPDepBoYgcAAAAASUVORK5CYII="
)

# ------------------------------------------------------------------ vectores
def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _len(a):
    return math.hypot(a[0], a[1], a[2])


def _unit(a):
    n = _len(a)
    return tuple(c / n for c in a) if n > 1e-12 else None


def _rotar_punto(p, origen, eje, grados):
    """Rodrigues: gira `p` alrededor de la recta (origen, eje unitario)."""
    if abs(grados) < 1e-12:
        return tuple(p)
    t = math.radians(grados)
    v = _sub(p, origen)
    giro = _add(_add(_mul(v, math.cos(t)), _mul(_cross(eje, v), math.sin(t))),
                _mul(eje, _dot(eje, v) * (1 - math.cos(t))))
    return _add(origen, giro)


_IDENTIDAD = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def _matriz_rotacion(eje, grados):
    t = math.radians(grados)
    x, y, z = eje
    c, s, C = math.cos(t), math.sin(t), 1 - math.cos(t)
    return ((c + x * x * C, x * y * C - z * s, x * z * C + y * s),
            (y * x * C + z * s, c + y * y * C, y * z * C - x * s),
            (z * x * C - y * s, z * y * C + x * s, c + z * z * C))


def _matriz_mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _matriz_a_eje_angulo(m):
    cosang = max(-1.0, min(1.0, (m[0][0] + m[1][1] + m[2][2] - 1) / 2))
    ang = math.degrees(math.acos(cosang))
    if ang < 1e-9:
        return (1.0, 0.0, 0.0), 0.0
    if ang > 179.9:
        i = max(range(3), key=lambda k: m[k][k])
        eje = [0.0, 0.0, 0.0]
        eje[i] = math.sqrt(max(0.0, (m[i][i] + 1) / 2))
        if eje[i] > 1e-12:
            for j in range(3):
                if j != i:
                    eje[j] = (m[i][j] + m[j][i]) / (4 * eje[i])
        return _unit(eje) or (1.0, 0.0, 0.0), ang
    eje = (m[2][1] - m[1][2], m[0][2] - m[2][0], m[1][0] - m[0][1])
    return _unit(eje) or (1.0, 0.0, 0.0), ang


def _centro(forma, tipo="solido"):
    try:
        return tuple(float(c) for c in geo.centro_masa(forma, superficie=tipo != "solido"))
    except Exception:                                     # vértice/arista: centro de la caja
        caja = geo.caja_envolvente(forma)
        if caja is None:
            return CERO
        return tuple((a + b) / 2 for a, b in zip(caja[0], caja[1], strict=True))


def _paso_de(modo, cantidad, distancia):
    """Paso entre copias: en «espaciado» es la distancia; en «extensión», el total/(n-1)."""
    if cantidad <= 1:
        return 0.0
    return float(distancia) if modo == "espaciado" else float(distancia) / (cantidad - 1)


def _offsets(cantidad, paso, simetrico):
    # Simétrico se ancla en el original (índice cantidad//2): con cantidad par una
    # posición coincide con el original y el total visible es la cantidad pedida.
    centro = cantidad // 2 if simetrico else 0
    return [(i - centro) * paso for i in range(cantidad)]


def _suprimidas(texto):
    return {s.strip() for s in str(texto or "").split(",") if s.strip()}


def _clave_suprimidas(ids):
    return ",".join(sorted(ids))


# ------------------------------------------------- OCP puntual (lo que geo no da)
def _rotar_forma(forma, punto, eje, grados):
    if abs(grados) < 1e-12:
        return forma
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
    u = _unit(eje) or (0.0, 0.0, 1.0)
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(*map(float, punto)), gp_Dir(*u)), math.radians(grados))
    return BRepBuilderAPI_Transform(forma, t, True).Shape()


def _adaptador(forma):
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopoDS import TopoDS
    return BRepAdaptor_Curve(TopoDS.Edge(forma))


def _muestrear_arista(forma, paso_mm=2.0):
    """Puntos de una arista/curva por parámetro, con su largo real acumulado."""
    ad = _adaptador(forma)
    u0, u1 = ad.FirstParameter(), ad.LastParameter()
    try:
        largo = float(geo.longitud(forma))
    except Exception:
        largo = 0.0
    n = int(min(800, max(24, largo / paso_mm))) if largo > 0 else 200
    pts = []
    for i in range(n + 1):
        p = ad.Value(u0 + (u1 - u0) * i / n)
        pts.append((float(p.X()), float(p.Y()), float(p.Z())))
    return pts, largo


def _vertices(forma):
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_VERTEX
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    pnt = getattr(BRep_Tool, "Pnt_s", None) or BRep_Tool.Pnt
    salida, exp = [], TopExp_Explorer(forma, TopAbs_VERTEX)
    while exp.More():
        p = pnt(TopoDS.Vertex(exp.Current()))
        salida.append((float(p.X()), float(p.Y()), float(p.Z())))
        exp.Next()
    return salida


# ------------------------------------------------------------------ «En cara» sobre una cara curva (P-543 F4)
def _marco_en(mapa, x, y, h=1e-3, vuelta=None):
    """(punto, (ex, ey, n)) de la cara en el lugar (x, y) de la hoja del mapa: ex y ey siguen la hoja, n sale de la cara.
    None si ese lugar no cae en la cara (el mapa da NaN)."""
    if mapa.tipo == "extrusion" and not mapa.cerrada:       # pasado el borde la hoja sigue derecho, en el aire (B-2207)
        desde, hasta = mapa.rango_x
        if not desde - 1e-6 <= x <= hasta + 1e-6:
            return None
    cerca = mapa.a_cara([(x, y), (x + h, y), (x - h, y), (x, y + h), (x, y - h)])
    if not all(math.isfinite(c) for p in cerca for c in p):
        return None
    otra = mapa.a_hoja(cerca[0])        # un lugar que no vuelve a donde estaba (más de media vuelta, el otro lado del vértice) no es único
    ancho = otra[0] - x
    if vuelta:                          # justo a media vuelta el mismo lugar puede volver por el otro lado
        ancho -= vuelta * round(ancho / vuelta)
    if abs(ancho) > 1e-6 * max(1.0, abs(x), abs(y)) or abs(otra[1] - y) > 1e-6 * max(1.0, abs(x), abs(y)):
        return None
    ex = _unit(_sub(tuple(cerca[1]), tuple(cerca[2])))
    ey0 = _unit(_sub(tuple(cerca[3]), tuple(cerca[4])))
    if ex is None or ey0 is None:
        return None
    n = _unit(_cross(ex, ey0))
    if n is None:
        return None
    return tuple(float(c) for c in cerca[0]), (ex, _cross(n, ex), n)


def _transformacion_en_cara(mapa, marco0, x, y, seguir, vuelta=None):
    """La transformación de una copia que va del lugar (0, 0) de la hoja al (x, y): se traslada, y con `seguir` se gira
    lo que la cara gira entre los dos lugares. None si (x, y) cae fuera de la cara. `vuelta`: el perímetro de una cara que
    cierra sobre sí misma; pasada la media vuelta el lugar se busca por el otro lado (B-2549)."""
    if vuelta:
        x -= vuelta * round(x / vuelta)
    if abs(x) < 1e-12 and abs(y) < 1e-12:
        return ("vec", CERO)
    marco = _marco_en(mapa, x, y, vuelta=vuelta)
    if marco is None:
        return None
    if not seguir:
        return ("vec", _sub(marco[0], marco0[0]))
    # R = F(x, y) · F(0, 0)ᵀ con F de columnas (ex, ey, n); x' = R·(x − A) + P
    m, m0 = marco[1], marco0[1]
    R = tuple(tuple(sum(m[k][i] * m0[k][j] for k in range(3)) for j in range(3)) for i in range(3))
    return ("mat", (R, _sub(marco[0], _mat_matvec(R, marco0[0]))))


def _dentro_de_cara(cara):
    """`f(punto)`: ¿el punto, bajado a la cara por el camino más corto, cae dentro de ella (el borde cuenta)? Lo caro (superficie,
    límites, períodos) se calcula una sola vez por cara. Una cara periódica no siempre está en [0, período): se corre el (u, v)."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepTools import BRepTools
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.gp import gp_Pnt
    superficie, sup = BRep_Tool.Surface_s(cara), BRepAdaptor_Surface(cara)
    u0, _u1, v0, _v1 = BRepTools.UVBounds_s(cara)

    def dentro(punto):
        proy = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, punto)), superficie)
        if proy.NbPoints() == 0:
            return False
        u, v = proy.LowerDistanceParameters()
        if sup.IsUPeriodic():
            u += sup.UPeriod() * math.ceil((u0 - u) / sup.UPeriod() - 1e-9)
        if sup.IsVPeriodic():
            v += sup.VPeriod() * math.ceil((v0 - v) / sup.VPeriod() - 1e-9)
        return _punto_en_cara_uv(cara, (u, v))
    return dentro


def _punto_en_cara_uv(cara, uv):
    """¿(u, v) está en la cara (el borde cuenta)? Clasificador exacto de OCC: respeta huecos."""
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON
    from OCP.gp import gp_Pnt2d
    return BRepClass_FaceClassifier(cara, gp_Pnt2d(float(uv[0]), float(uv[1])), 1e-7).State() in (TopAbs_IN, TopAbs_ON)


_ultimos_puntos = None      # (forma, puntos): la previa recalcula seguido sobre la misma forma


def _puntos_prueba(forma):
    """Puntos de la forma para probar si una copia queda entera sobre una cara:
    vértices, muestras de los bordes y vértices de la teselación (superficie curva).

    shortcut: la teselación es gruesa (deflexión 0,5 mm); una saliente menor que
    eso entre muestras puede pasar. Subir la densidad si hace falta exactitud."""
    global _ultimos_puntos
    if _ultimos_puntos is not None and _ultimos_puntos[0] is forma:
        return _ultimos_puntos[1]
    puntos = list(dict.fromkeys(_vertices(forma)))
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    exp = TopExp_Explorer(forma, TopAbs_EDGE)
    while exp.More():
        try:
            puntos.extend(_muestrear_arista(exp.Current())[0])
        except Exception:
            pass
        exp.Next()
    try:
        puntos.extend(tuple(round(float(c), 4) for c in v) for v in sdk.fantasma(forma, 0.5).triangulos)
    except Exception:
        pass
    puntos = list(dict.fromkeys(tuple(round(float(c), 4) for c in p) for p in puntos))
    if len(puntos) > 2500:
        puntos = puntos[::len(puntos) // 2500 + 1]
    _ultimos_puntos = (forma, puntos)
    return puntos


def _forma_de_plano(plano):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.gp import gp_Pnt
    u, v = tuple(plano.u), tuple(plano.v)
    esquinas = [_add(plano.origen, _add(_mul(u, a), _mul(v, b))) for a, b in ((-100, -100), (100, -100), (100, 100), (-100, 100))]
    poli = BRepBuilderAPI_MakePolygon(*[gp_Pnt(*map(float, p)) for p in esquinas], True)
    return BRepBuilderAPI_MakeFace(poli.Wire(), True).Face()


def _aristas(forma):
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    exp, salida = TopExp_Explorer(forma, TopAbs_EDGE), []
    while exp.More():
        salida.append(TopoDS.Edge(exp.Current()))
        exp.Next()
    return salida


def _forma_de_eje(punto, direccion):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.gp import gp_Pnt
    return BRepBuilderAPI_MakeEdge(gp_Pnt(*map(float, _sub(punto, _mul(direccion, 50)))),
                                    gp_Pnt(*map(float, _add(punto, _mul(direccion, 50))))).Edge()


def _forma_de_punto(punto):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.gp import gp_Pnt
    return BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, punto))).Vertex()


# ------------------------------------------------------------------ trayectoria
class _Ruta:
    """Cadena de curvas ordenada por extremos, recorrida por longitud real."""

    def __init__(self, formas):
        tramos = [_muestrear_arista(f)[0] for f in formas]
        if not tramos:
            raise ErrorOperacion("Elegí al menos una curva para la trayectoria.", campo="trayectoria_ref")
        ordenados = [tramos.pop(0)]
        while tramos:
            fin, inicio_ruta = ordenados[-1][-1], ordenados[0][0]
            hallado = None
            for i, pts in enumerate(tramos):
                if math.dist(pts[0], fin) < 1e-3:
                    hallado = (i, pts, True)
                    break
                if math.dist(pts[-1], fin) < 1e-3:
                    hallado = (i, pts[::-1], True)
                    break
                if math.dist(pts[-1], inicio_ruta) < 1e-3:
                    hallado = (i, pts, False)
                    break
                if math.dist(pts[0], inicio_ruta) < 1e-3:
                    hallado = (i, pts[::-1], False)
                    break
            if hallado is None:
                raise ErrorOperacion("La trayectoria tiene tramos sueltos: elegí curvas que se toquen "
                                     "en cadena.", campo="trayectoria_ref")
            i, pts, al_final = hallado
            if al_final:
                ordenados.append(pts)
            else:
                ordenados.insert(0, pts)
            tramos.pop(i)
        self.puntos, self.largos = [], []
        acumulado = 0.0
        for pts in ordenados:
            for a, b in zip(pts, pts[1:], strict=False):
                seg = math.dist(a, b)
                if not self.puntos:
                    self.puntos.append(a)
                    self.largos.append(0.0)
                acumulado += seg
                self.puntos.append(b)
                self.largos.append(acumulado)
        self.total = acumulado
        if self.total < 1e-9:
            raise ErrorOperacion("La trayectoria no tiene largo.", campo="trayectoria_ref")
        self.tangentes = []
        for i in range(len(self.puntos)):
            a = self.puntos[max(0, i - 1)]
            b = self.puntos[min(len(self.puntos) - 1, i + 1)]
            self.tangentes.append(_unit(_sub(b, a)) or (1.0, 0.0, 0.0))

    def _indice_en(self, s):
        lo, hi = 0, len(self.largos) - 1
        while lo < hi - 1:
            mid = (lo + hi) // 2
            if self.largos[mid] <= s:
                lo = mid
            else:
                hi = mid
        return lo, hi

    def _tangente_en(self, s):
        """Tangente en `s` interpolando las direcciones de los segmentos vecinos
        (cada dirección de segmento es la tangente en su punto medio)."""
        s = max(0.0, min(self.total, s))
        lo, hi = self._indice_en(s)

        def dir_seg(i):
            return _unit(_sub(self.puntos[i + 1], self.puntos[i])) or (1.0, 0.0, 0.0)

        if lo == 0 or hi >= len(self.puntos) - 1:
            if len(self.puntos) < 3:
                return dir_seg(0)
            primero = lo == 0
            i = 0 if primero else len(self.puntos) - 2
            base = dir_seg(i)
            vecino = dir_seg(1 if primero else i - 1)
            eje = _cross(vecino, base)
            sin = _len(eje)
            if sin < 1e-12:
                return base
            medio = math.degrees(math.atan2(sin, _dot(base, vecino))) / 2
            return _unit(_rotar_punto(base, CERO, _mul(eje, 1 / sin), medio)) or base
        a, b = dir_seg(lo - 1), dir_seg(lo)
        m_a = (self.largos[lo - 1] + self.largos[lo]) / 2
        m_b = (self.largos[lo] + self.largos[hi]) / 2
        w = 0.0 if m_b - m_a < 1e-12 else max(0.0, min(1.0, (s - m_a) / (m_b - m_a)))
        return _unit(tuple(a[k] + (b[k] - a[k]) * w for k in range(3))) or a

    def rotacion_desde(self, s, s0=0.0):
        """Eje y ángulo del transporte paralelo de la tangente en `s0` a la de `s`:
        compone las rotaciones mínimas muestra a muestra (sin salto en el punto opuesto)."""
        s = max(0.0, min(self.total, s))
        s0 = max(0.0, min(self.total, s0))
        lo0, _ = self._indice_en(s0)
        lo, _ = self._indice_en(s)
        paso = 1 if lo >= lo0 else -1
        entre = range(lo0, lo + paso, paso)
        waypoints = [self._tangente_en(s0), *[self.tangentes[k] for k in entre], self._tangente_en(s)]
        m = _IDENTIDAD
        for a, b in zip(waypoints, waypoints[1:], strict=False):
            eje_giro = _cross(a, b)
            sin = _len(eje_giro)
            if sin < 1e-12:
                if _dot(a, b) < 0:
                    m = _matriz_mul(_matriz_rotacion(_perpendicular(a), 180.0), m)
            else:
                ang = math.degrees(math.atan2(sin, _dot(a, b)))
                m = _matriz_mul(_matriz_rotacion(_mul(eje_giro, 1 / sin), ang), m)
        return _matriz_a_eje_angulo(m)

    def punto_en(self, s):
        """(punto, tangente unitaria) a la distancia `s` desde el inicio (0..total).
        La suma de cuerdas subestima el arco (en un círculo, ~0,2 %): se tolera ese borde."""
        if s < -1e-3 or s > self.total * 1.002 + 1e-3:
            raise ErrorOperacion(f"La copia queda fuera de la trayectoria ({s:g} mm de {self.total:g} mm).",
                                 campo="distancia")
        s = max(0.0, min(self.total, s))
        lo, hi = self._indice_en(s)
        p0, p1 = self.puntos[lo], self.puntos[hi]
        tramo = self.largos[hi] - self.largos[lo]
        t = 0.0 if tramo < 1e-12 else (s - self.largos[lo]) / tramo
        punto = tuple(a + (b - a) * t for a, b in zip(p0, p1, strict=True))
        a = self.puntos[max(0, lo - 1)]
        b = self.puntos[min(len(self.puntos) - 1, hi + 1)]
        tangente = _unit(_sub(b, a)) or (1.0, 0.0, 0.0)
        return punto, tangente


# ------------------------------------------------------------------ referencias
def _resolver(valor, estado, tipo, campo):
    if valor in (None, "", []):
        return []
    try:
        return sdk.resolver_seleccion(valor, estado, tipo)
    except ErrorOperacion:
        raise
    except Exception as exc:
        raise ErrorOperacion(str(exc), campo=campo) from exc


def _eje_de_giro(ent, campo):
    """(punto, dirección) del eje de un patrón circular. Como Fusion: un eje, una arista o una cara
    redonda; un plano o una cara plana no marcan eje (su normal podía pasar por la pieza y las copias
    giraban en su lugar sin formar el círculo)."""
    if ent.tipo == "plano" or (ent.tipo == "cara" and getattr(ent, "plano", None) is not None):
        raise ErrorOperacion("En circular el centro es un eje: elegí un eje, una arista o una cara redonda "
                             "(un plano no sirve).", campo=campo)
    try:
        punto, direccion = sdk.como_eje(ent)
    except Exception as exc:
        raise ErrorOperacion("Elegí un eje, una arista o una cara redonda para girar alrededor.",
                             campo=campo) from exc
    return tuple(map(float, punto)), _unit(tuple(map(float, direccion)))


def _direccion_de(ent, origen, campo):
    """Dirección de una referencia: eje/arista recta → paralela; plano/cara para una
    dirección suelta → normal (o eje si es cilíndrica); punto/cuerpo → desde el
    origen del patrón. Una arista o curva curva no da una dirección única."""
    if ent.eje is not None:
        return _unit(tuple(float(c) for c in ent.eje[1]))
    if ent.tipo in ("arista", "curva_boceto"):
        raise ErrorOperacion("Esa curva no marca una dirección única: elegí una arista recta, "
                             "un eje, un plano, una cara o un punto.", campo=campo)
    try:
        return _unit(tuple(float(c) for c in sdk.como_eje(ent)[1]))
    except Exception:
        pass
    try:
        v = _sub(tuple(float(c) for c in sdk.como_punto(ent)), origen)
    except Exception as exc:
        raise ErrorOperacion("Elegí un eje, una arista recta, un plano, una cara plana o un punto.",
                             campo=campo) from exc
    u = _unit(v)
    if u is None:
        raise ErrorOperacion("El punto elegido coincide con el origen del patrón: no da una dirección.",
                             campo=campo)
    return u


def _perpendicular(direccion):
    # Igual que la derivada nativa (entidades.direccion_perpendicular): giro de +90°
    # alrededor de Z — X → Y, Y → −X, Z → −Y. Antes iba espejada (cross al revés).
    aux = (0.0, 0.0, 1.0) if abs(direccion[2]) < 0.99 else (1.0, 0.0, 0.0)
    return _unit(_cross(aux, direccion))


def _solidos(forma):
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    exp, salida = TopExp_Explorer(forma, TopAbs_SOLID), []
    while exp.More():
        salida.append(TopoDS.Solid(exp.Current()))
        exp.Next()
    return salida


def _cuerpos_de_forma(forma, estado):
    """Ids de los sólidos del estado que son parte de `forma` (misma caja y volumen). Un corte con el cuerpo
    automático no nombra el cuerpo en sus parámetros: la app resuelve el paso a los sólidos que tocó (B-1322)."""
    if forma is None:
        return []
    partes = [(geo.volumen(sol), geo.caja_envolvente(sol)) for sol in _solidos(forma)]

    def igual(a, b):
        return a is not None and b is not None and all(abs(x - y) < 1e-6 for p, q in zip(a, b, strict=True)
                                                       for x, y in zip(p, q, strict=True))

    salida = []
    for cid, c in estado.cuerpos.items():
        if getattr(c, "tipo", "solido") != "solido" or c.forma is None:
            continue
        v, caja = geo.volumen(c.forma), geo.caja_envolvente(c.forma)
        if any(abs(v - pv) <= 1e-6 * max(1.0, abs(pv)) and igual(caja, pc) for pv, pc in partes):
            salida.append(cid)
    return salida


def _cuerpos_en_params(valor, salida=None):
    """Ids de cuerpo («opN.cM») nombrados en los parámetros de un paso (espejo chico del resolver)."""
    if salida is None:
        salida = []
    if isinstance(valor, dict):
        c = valor.get("cuerpo")
        if isinstance(c, str) and c not in salida:
            salida.append(c)
        for v in valor.values():
            _cuerpos_en_params(v, salida)
    elif isinstance(valor, (list, tuple)):
        for v in valor:
            _cuerpos_en_params(v, salida)
    elif isinstance(valor, str) and re.fullmatch(r"op\d+\.c\d+", valor) and valor not in salida:
        salida.append(valor)
    return salida


def _forma_origen(ent, estado):
    """(forma, tipo de cuerpo, nombre) de lo que se repite, sin tocar la recibida."""
    if ent.tipo == "operacion":
        # En el proceso aislado la entidad pierde los atributos extra: el id del paso viaja en `cuerpo`.
        # Los pasos que modifican en sitio (chaflán…) no dejan cuerpos con su id: se derivan de sus
        # parámetros (los cuerpos que referencian), igual que en el resolver del anfitrión.
        del_op = [c for c in estado.cuerpos.values() if c.op_id == ent.cuerpo]
        nombre_op = getattr(ent, "nombre_op", None)
        if not del_op:
            op = next((o for o in getattr(estado, "operaciones", []) or [] if o.id == ent.cuerpo), None)
            if op is not None:
                nombre_op = nombre_op or op.nombre
                vistos = []
                for cid in _cuerpos_en_params(op.p) or _cuerpos_de_forma(ent.forma, estado):
                    if cid in estado.cuerpos and cid not in vistos:
                        vistos.append(cid)
                        del_op.append(estado.cuerpos[cid])
        tipo_op = "solido" if del_op and all(c.tipo == "solido" for c in del_op) else "superficie"
        nombre_op = nombre_op or (del_op[0].nombre if del_op else ent.cuerpo)
        return ent.forma, tipo_op, nombre_op
    if ent.tipo == "cuerpo":
        cuerpo = estado.cuerpos[ent.cuerpo]
        if cuerpo.tipo == "malla" or ent.forma is None:
            raise ErrorOperacion(f"«{cuerpo.nombre}» es una malla: este patrón repite sólidos y "
                                 "superficies.", campo="objetos")
        return ent.forma, cuerpo.tipo, cuerpo.nombre
    if ent.forma is not None:
        nombre = estado.cuerpos[ent.cuerpo].nombre if ent.cuerpo else "Perfil"
        return ent.forma, "superficie", nombre
    if ent.tipo == "plano":
        return _forma_de_plano(sdk.como_plano(ent)), "superficie", "Plano"
    if ent.tipo == "eje":
        punto, direccion = sdk.como_eje(ent)
        return _forma_de_eje(tuple(map(float, punto)), _unit(tuple(map(float, direccion)))), "superficie", "Eje"
    if ent.tipo == "punto":
        return _forma_de_punto(tuple(map(float, sdk.como_punto(ent)))), "superficie", "Punto"
    raise ErrorOperacion("No sé repetir lo elegido.", campo="objetos")


# ------------------------------------------------------------------ motor
def _antes_de_4(num):
    """¿Es un paso guardado con la versión 3 o una anterior? Se calcula como entonces. Sin la clave (la tarjeta, las
    pruebas del motor) vale la de ahora."""
    return num.get("version_repetir") in (1, 2, 3)


def _por_cuerpo(ent, estado):
    """B-2551: un paso elegido que creó varios cuerpos se repite cuerpo por cuerpo, no como un solo bloque."""
    if getattr(ent, "tipo", None) == "operacion":
        suyos = [c.id for c in estado.cuerpos.values() if c.op_id == ent.cuerpo]
        if len(suyos) > 1:
            return _resolver(suyos, estado, TIPO_OBJETOS, "objetos")
    return [ent]


def _mat_matvec(m, v):
    return tuple(sum(m[i][k] * v[k] for k in range(3)) for i in range(3))


def _a_matriz(transformacion):
    """(R, t) de una transformación vec/rot/ruta2/mat: x' = R·x + t (para componer el segundo patrón)."""
    clase, datos = transformacion
    if clase == "vec":
        return _IDENTIDAD, tuple(float(c) for c in datos)
    if clase == "mat":
        return datos
    if clase == "rot":
        punto, eje, grados = datos
        R = _matriz_rotacion(eje, grados)
        return R, _sub(punto, _mat_matvec(R, punto))
    desde, eje, grados, delta = datos      # ruta2: gira sobre `desde` y después traslada
    R = _matriz_rotacion(eje, grados)
    return R, _add(delta, _sub(desde, _mat_matvec(R, desde)))


def _componer_matriz(m2, m1):
    """La matriz que aplica primero m1 y después m2."""
    R2, t2 = m2
    R1, t1 = m1
    return _matriz_mul(R2, R1), _add(_mat_matvec(R2, t1), t2)


def _es_identidad(m):
    R, t = m
    return _len(t) < 1e-9 and all(abs(R[i][j] - (1.0 if i == j else 0.0)) < 1e-9 for i in range(3) for j in range(3))


def _aplicar_matriz(forma, matriz):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    R, t = matriz
    tr = gp_Trsf()
    tr.SetValues(R[0][0], R[0][1], R[0][2], t[0], R[1][0], R[1][1], R[1][2], t[1],
                 R[2][0], R[2][1], R[2][2], t[2])
    return BRepBuilderAPI_Transform(forma, tr, True).Shape()


def _centro_transformado(centro, transformacion, forma_idx=0):
    clase, datos = transformacion
    if clase == "vec":
        return _add(centro, datos)
    if clase == "rot":
        punto, eje, grados = datos
        return _rotar_punto(centro, punto, eje, grados)
    if clase == "mat":
        return _add(_mat_matvec(datos[0], centro), datos[1])
    if clase == "matpf":                   # una matriz por forma (segundo patrón circular «Iguales»)
        R, t = datos[forma_idx]
        return _add(_mat_matvec(R, centro), t)
    desde, eje, grados, delta = datos
    return _add(_rotar_punto(centro, desde, eje, grados), delta)


def _matriz_4x4(transformacion, forma_idx=0):
    """La transformación de una posición como matriz 4×4 (a dónde van el origen y los tres ejes): lo que OmniCAD pide
    para que la calcomanía del original siga a la copia."""
    o = _centro_transformado(CERO, transformacion, forma_idx)
    ejes = [_sub(_centro_transformado(e, transformacion, forma_idx), o) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    return [[*(e[i] for e in ejes), o[i]] for i in range(3)] + [[0, 0, 0, 1]]


def _cuerpo_copiado(ent, estado):
    """El id del cuerpo del que salen las copias de `ent`, o None si no es un cuerpo entero (una cara, un plano…)."""
    if ent.tipo == "cuerpo":
        return ent.cuerpo
    if ent.tipo == "operacion":
        suyos = [c.id for c in estado.cuerpos.values() if c.op_id == ent.cuerpo]
        return suyos[0] if len(suyos) == 1 else None
    return None


def _aplicar(forma, transformacion, forma_idx=0):
    clase, datos = transformacion
    if clase == "vec":
        return geo.trasladar(forma, tuple(datos))
    if clase == "rot":
        return _rotar_forma(forma, datos[0], datos[1], datos[2])
    if clase == "mat":
        return _aplicar_matriz(forma, datos)
    if clase == "matpf":
        return _aplicar_matriz(forma, datos[forma_idx])
    desde, eje, grados, delta = datos
    girada = _rotar_forma(forma, desde, eje, grados) if abs(grados) > 1e-12 else forma
    return geo.trasladar(girada, tuple(delta))


def _paso_angular(modo, completo, total, n, invertido, campo, donde=""):
    """Paso en grados de un patrón circular (el principal y el segundo comparten esta regla):
    la rotación va de 0° a 360°, sin negativos; 360° entre copias reparte el círculo completo."""
    if total < -1e-9 or total > 360.0 + 1e-9:
        raise ErrorOperacion(f"El ángulo{donde} va de 0° a 360°: escribí un valor entre 0 y 360.", campo=campo)
    if modo == "espaciado":
        paso = total
        if n > 1 and abs(paso) < 1e-12:
            raise ErrorOperacion(f"El ángulo entre copias{donde} es 0.", campo=campo)
        if n > 1 and abs(paso % 360) < 1e-9:
            paso = total / n       # 360° entre copias = círculo completo repartido (como SolidCraft)
    elif completo and abs(total - 360.0) < 1e-9:
        paso = total / n           # círculo completo sin repetir el inicio
    else:
        paso = total / (n - 1) if n > 1 else 0.0
        if n > 1 and abs(paso) < 1e-12:
            raise ErrorOperacion(f"La extensión angular{donde} es 0.", campo=campo)
    return -paso if invertido else paso


def _transforms_b(num, estado, centro0):
    """Transformaciones del segundo patrón, sin componer (vec/rot/ruta2, o el marcador «identica»)."""
    patron_b, modo_b = num["patron_b"], num["modo_b"]
    si_b = bool(num["simetrico_b"])
    if num["cantidad_b"] is None:
        raise ErrorOperacion("La cantidad del segundo patrón no es un número válido.", campo="cantidad_b")
    n = int(num["cantidad_b"])
    if n < 1:
        raise ErrorOperacion("La cantidad del segundo patrón tiene que ser al menos 1.", campo="cantidad_b")
    if patron_b == "rectangular":
        if n > 1 and num["distancia_b"] is None:
            raise ErrorOperacion("La separación del segundo patrón no es un número válido.", campo="distancia_b")
        paso = _paso_de(modo_b, n, 0.0 if num["distancia_b"] is None else float(num["distancia_b"]))
        if n > 1 and abs(paso) < 1e-12:
            raise ErrorOperacion("La separación del segundo patrón es 0.", campo="distancia_b")
        refs = _resolver(num["referencia_b"], estado, TIPO_REF, "referencia_b")
        if refs and refs[0].tipo == "plano" and refs[0].plano is not None:
            direccion = tuple(map(float, refs[0].plano.u))
        else:
            direccion = _direccion_de(refs[0], centro0, "referencia_b") if refs else (1.0, 0.0, 0.0)
        return [(f"b_{i}", ("vec", _mul(direccion, off))) for i, off in enumerate(_offsets(n, paso, si_b))]
    if patron_b == "circular":
        refs = _resolver(num["referencia_b"], estado, TIPO_REF, "referencia_b")
        if not refs:
            raise ErrorOperacion("Para el segundo patrón circular elegí un eje en Referencia (segundo patrón).",
                                 campo="referencia_b")
        punto_eje, dir_eje = _eje_de_giro(refs[0], "referencia_b")
        if n > 1 and num["angulo_b"] is None:
            raise ErrorOperacion("El ángulo del segundo patrón no es un número válido.", campo="angulo_b")
        total_ang = 0.0 if num["angulo_b"] is None else float(num["angulo_b"])
        paso_ang = _paso_angular(modo_b, num["completo_b"], total_ang, n, num["invertir_b"],
                                 "angulo_b", " del segundo patrón")
        if num["orientacion_b"] == "identica":
            return [(f"b_{i}", ("identica", punto_eje, dir_eje, ang))
                    for i, ang in enumerate(_offsets(n, paso_ang, si_b))]
        return [(f"b_{i}", ("rot", (punto_eje, dir_eje, ang)))
                for i, ang in enumerate(_offsets(n, paso_ang, si_b))]
    ents = _resolver(num["trayectoria_ref_b"], estado, TIPO_TRAY, "trayectoria_ref_b")
    if not ents and num["referencia_b"]:      # compat invisible, como en el patrón principal
        refs_r = _resolver(num["referencia_b"], estado, TIPO_REF, "referencia_b")
        if refs_r and refs_r[0].tipo in ("arista", "curva_boceto"):
            ents = refs_r
        elif refs_r:
            raise ErrorOperacion("Para el segundo patrón elegí una curva o una arista en Trayectoria "
                                 "(segundo patrón).", campo="trayectoria_ref_b")
    if not ents:
        raise ErrorOperacion("Elegí la curva o la arista del segundo patrón en Trayectoria (segundo patrón).",
                             campo="trayectoria_ref_b")
    try:
        ruta = _Ruta([e.forma for e in ents])
    except ErrorOperacion as exc:
        raise ErrorOperacion(str(exc), campo="trayectoria_ref_b") from exc
    if n > 1 and num["distancia_b"] is None:
        raise ErrorOperacion("La distancia del segundo patrón no es un número válido.", campo="distancia_b")
    paso = _paso_de(modo_b, n, 0.0 if num["distancia_b"] is None else float(num["distancia_b"]))
    if n > 1 and abs(paso) < 1e-12:
        raise ErrorOperacion("La distancia entre copias del segundo patrón es 0.", campo="distancia_b")
    if num["inicio_b"] is None:
        raise ErrorOperacion("El inicio del segundo patrón no es un número válido.", campo="inicio_b")
    inicio = float(num["inicio_b"])
    base = ruta.total - inicio if num["invertir_b"] and not _antes_de_4(num) else inicio      # B-2554: dónde está el original
    try:
        p_ini, _t = ruta.punto_en(base)
    except ErrorOperacion as exc:
        raise ErrorOperacion(str(exc), campo="inicio_b") from exc
    seguir = num["orientacion_b"] == "seguir"
    salida = []
    for i, off in enumerate(_offsets(n, paso, si_b)):
        s = inicio + off
        if num["invertir_b"]:
            s = ruta.total - s
        try:
            p_hasta, _t = ruta.punto_en(s)
        except ErrorOperacion as exc:
            raise ErrorOperacion(str(exc), campo="distancia_b") from exc
        if seguir:
            eje_giro, ang_giro = ruta.rotacion_desde(s, base)
            datos = (p_ini, eje_giro, ang_giro, _sub(p_hasta, p_ini))
        else:
            datos = (p_ini, (1.0, 0.0, 0.0), 0.0, _sub(p_hasta, p_ini))
        salida.append((f"b_{i}", ("ruta2", datos)))
    return salida


def _componer_segundo(posiciones, formas, transforms_b):
    """Cada copia del primer patrón, otra vez transformada por el segundo (matriz R,t por par)."""
    centros = [_centro(f[0], f[1]) for f in formas]
    salida = []
    for pid1, t1 in posiciones:
        m1 = _a_matriz(t1)
        for pid2, spec in transforms_b:
            if spec[0] == "identica":
                mats = {}
                for j, cj in enumerate(centros):
                    cij = _centro_transformado(cj, t1)
                    vecb = _sub(_rotar_punto(cij, spec[1], spec[2], spec[3]), cij)
                    mats[j] = _componer_matriz(_a_matriz(("vec", vecb)), m1)
                salida.append((f"{pid1}__{pid2}", ("matpf", mats)))
            else:
                salida.append((f"{pid1}__{pid2}", ("mat", _componer_matriz(_a_matriz(spec), m1))))
    return salida


def _herramientas_del_retoque(estado, oid):
    """B-2550: un chaflán o empalme no deja herramienta; es lo que le quitó a la pieza («cortar») y lo que le agregó
    («unir», en un rincón)."""
    return [(forma, operacion) for antes, despues in estado.retoques.get(oid, ())
            for forma, operacion in ((geo.booleano(antes, despues, "cortar"), "cortar"),
                                     (geo.booleano(despues, antes, "cortar"), "unir"))
            if geo.caja_envolvente(forma) is not None]


def _calcular(num, estado):
    """Posiciones y transformaciones de todas las copias (incluido el original).

    `num`: valores ya evaluados en mm/grados. Devuelve el dict que usan
    `ejecutar`, la previa dibujada y el clic de supresión. Lanza
    `ErrorOperacion` con `campo` si algo no sirve.
    """
    patron, modo = num["patron"], num["modo"]
    si = bool(num["simetrico"])
    objetos = num["objetos"]
    if isinstance(objetos, list):
        # Un id de paso («op18», por API/MCP) se expande a los cuerpos que ese paso dejó en el estado:
        # patronar una operación es patronar su resultado (este plugin copia geometría, no recalcula pasos).
        expandidos = []
        for o in objetos:
            if isinstance(o, str) and re.fullmatch(r"op\d+", o) and o not in estado.cuerpos:
                expandidos.extend(c.id for c in estado.cuerpos.values() if getattr(c, "op_id", None) == o)
            else:
                expandidos.append(o)
        objetos = expandidos
    entidades = _resolver(objetos, estado, TIPO_OBJETOS, "objetos")   # cualquier tipo elegible
    if not entidades:
        raise ErrorOperacion("Elegí al menos un cuerpo, una cara o un elemento de construcción para repetir.",
                             campo="objetos")
    if not _antes_de_4(num):
        entidades = [s for e in entidades for s in _por_cuerpo(e, estado)]
    formas = [_forma_origen(e, estado) for e in entidades]
    # Operaciones elegidas: en «ejecutar» la operación se aplica en sitio sobre los objetos que ya están
    # en cada posición (sin crear cuerpos nuevos); esta es la fuente que no se toca.
    # Un paso que une o corta sin crear cuerpos (Extruir, Repujado, agujero): donde no hay una pieza igual parada en el
    # lugar, se repite su herramienta. Solo en pasos con «version_repetir» 2 o más (chaflán y empalme, desde 3): uno guardado antes da lo mismo de siempre.
    op_fuentes, op_herramientas = {}, {}
    for idx_f, ent in enumerate(entidades):
        if getattr(ent, "tipo", None) == "operacion":
            oid = ent.cuerpo
            if any(c.op_id == oid for c in estado.cuerpos.values()):
                continue                   # el paso creó cuerpos: se copian como cualquier otro objeto
            op = next((o for o in getattr(estado, "operaciones", []) or [] if o.id == oid), None)
            nombrados = _cuerpos_en_params(op.p) if op is not None else []
            fuentes = frozenset(nombrados or _cuerpos_de_forma(ent.forma, estado))
            op_fuentes[idx_f] = (oid, fuentes, formas[idx_f][0])
            suyas = [(h, o) for h, o, _objetivo, t in estado.herramientas.get(oid, ()) if o in ("unir", "cortar") and t == "solido"]
            solido = formas[idx_f][1] == "solido"                 # el retoque de una superficie no tiene volumen
            if not suyas and solido and num.get("version_repetir") not in (1, 2):      # B-2550: chaflán, empalme
                suyas = _herramientas_del_retoque(estado, oid)
            if suyas and num.get("version_repetir") != 1:
                op_herramientas[idx_f] = (suyas, fuentes)
                formas[idx_f] = (geo.compuesto([h for h, _o in suyas]), "solido", formas[idx_f][2])
    agregadas = [h for suyas, _fuentes in op_herramientas.values() for h, _o in suyas]   # lo que los pasos le pusieron
    for idx_f, (suyas, fuentes) in op_herramientas.items():
        propias = [c.forma for c in estado.cuerpos.values() if c.id in fuentes]
        iguales = frozenset(c.id for c in estado.cuerpos.values()
                            if c.id not in fuentes and c.tipo == "solido"
                            and any(_misma_pieza(c.forma, f, agregadas) for f in propias))
        op_herramientas[idx_f] = (suyas, fuentes, iguales)
    centro0 = _centro(formas[0][0], formas[0][1])

    plano = cara_forma = mapa_cara = None
    # «En cara» se pide con el parámetro `en` (API) o, en rectangular, eligiendo
    # una cara plana como Referencia: esa cara es el destino. En trayectoria la
    # referencia se resuelve más abajo solo si hace falta (hay trayectoria_ref).
    refs_en = _resolver(num["referencia"], estado, TIPO_REF_TARJETA, "referencia") if num["referencia"] and (
        num["en"] == "cara" or patron in ("rectangular", "circular")) else []
    # `en`: «auto» (nuevo, el de la tarjeta) toma cualquier cara de Referencia como destino en rectangular; «espacio» es lo de
    # los pasos viejos (solo una cara plana es destino: una cilíndrica marca su eje); «cara» lo fuerza.
    en_cara = num["en"] == "cara" or (num["patron"] == "rectangular" and refs_en and refs_en[0].tipo == "cara"
                                      and (num["en"] == "auto" or refs_en[0].plano is not None))
    if en_cara:
        refs = refs_en
        if not refs or refs[0].tipo != "cara" or refs[0].forma is None:
            raise ErrorOperacion("En cara elegí una cara del modelo.", campo="referencia")
        cara_forma, plano = refs[0].forma, refs[0].plano
        if plano is None:                                     # cara curva: la hoja es el mapa de la cara (cilindro, cono, esfera, libre)
            if patron != "rectangular":
                raise ErrorOperacion("En una cara curva el patrón es rectangular.", campo="patron")
            if num["bordes"] == "recortar":
                raise ErrorOperacion("«Recortar» solo sirve en caras planas: en una cara curva elegí «Dentro» o «Libre».", campo="bordes")
            try:
                mapa_cara = sdk.geo.mapa_de_cara(cara_forma, centro0)
            except Exception as exc:                          # el mensaje del núcleo ya viene en español
                raise ErrorOperacion(str(exc), campo="referencia") from exc

    posiciones, direcciones, ruta, eje_circular, fuera_de_cara = [], [], None, None, 0
    if patron == "rectangular":
        cantidades = []
        for clave in ("cantidad", "cantidad2", "cantidad3", "cantidad4"):
            if num[clave] is None:
                raise ErrorOperacion("La cantidad no es un número válido: revisá el valor.", campo=clave)
            cantidades.append(int(num[clave]))
        if any(c < 1 for c in cantidades):
            raise ErrorOperacion("La cantidad tiene que ser al menos 1.", campo="cantidad")
        distancias = []
        for j in range(4):
            clave = "distancia" if j == 0 else f"distancia{j + 1}"
            if cantidades[j] > 1 and num[clave] is None:
                raise ErrorOperacion("La distancia no es un número válido: revisá el valor o la expresión.",
                                     campo=clave)
            distancias.append(0.0 if num[clave] is None else float(num[clave]))
        total = 1
        for c in cantidades:
            total *= max(c, 0)
        if total > TOPE_COPIAS:
            raise ErrorOperacion(f"Son {total} copias: el tope es {TOPE_COPIAS}. Bajá una cantidad.", campo="cantidad")
        refs = [refs_en]
        for j in (1, 2, 3):       # solo se resuelve la referencia de una dirección con cantidad > 1
            refs.append(_resolver(num[f"referencia{j + 1}"], estado, TIPO_REF, f"referencia{j + 1}")
                        if cantidades[j] > 1 else [])
        # Un plano de construcción en Referencia reparte SOBRE ese plano (1ª = su u,
        # 2ª = su v, 3ª = su normal), como la cara destino en «En cara» pero sin
        # filtro de bordes. Antes daba su normal: Plano YZ iba a +X, igual que sin
        # referencia, y parecía que no pasaba nada al elegirlo.
        plano_ref = refs[0][0].plano if plano is None and refs[0] and refs[0][0].tipo == "plano" else None
        if mapa_cara is not None:
            if cantidades[2] > 1 or cantidades[3] > 1:
                raise ErrorOperacion("En una cara curva solo hay dos direcciones (la 3ª y la 4ª quedan en 1).", campo="cantidad3")
            marco0 = _marco_en(mapa_cara, 0.0, 0.0)
            if marco0 is None:
                raise ErrorOperacion("La pieza queda fuera de la cara: acercala o elegí otra cara.", campo="referencia")
            base = [tuple(map(float, marco0[1][0])), tuple(map(float, marco0[1][1])), tuple(map(float, marco0[1][2])), None]
            vuelta = None                                     # cilindro o extrusión cerrada: la hoja se repite a lo ancho
            if num.get("version_repetir") not in (1, 2) and (
                    mapa_cara.tipo == "cilindro" or mapa_cara.tipo == "extrusion" and mapa_cara.cerrada):
                vuelta = mapa_cara.rango_x[1] - mapa_cara.rango_x[0]
        elif plano is not None or plano_ref is not None:
            ejes = plano if plano is not None else plano_ref
            base = [tuple(map(float, ejes.u)), tuple(map(float, ejes.v)), tuple(map(float, ejes.normal)), None]
        else:
            primera = _direccion_de(refs[0][0], centro0, "referencia") if refs[0] else (1.0, 0.0, 0.0)
            base = [primera, _perpendicular(primera), _unit(_cross(primera, _perpendicular(primera))), None]
        for j in range(4):
            if cantidades[j] <= 1:
                direcciones.append(base[j] or (1.0, 0.0, 0.0))
                continue
            paso = _paso_de(modo, cantidades[j], distancias[j])
            if abs(paso) < 1e-12:
                campo = "distancia" if j == 0 else f"distancia{j + 1}"
                raise ErrorOperacion("La distancia es 0: todas las copias quedarían en el mismo lugar.", campo=campo)
            if (plano is not None or plano_ref is not None or mapa_cara is not None) and j < 2:
                direcciones.append(base[j])          # en cara / plano: la grilla sigue (u, v) del plano
            elif refs[j]:
                direcciones.append(_direccion_de(refs[j][0], centro0, f"referencia{j + 1}" if j else "referencia"))
            elif base[j] is None:
                raise ErrorOperacion("Para la cuarta dirección elegí una referencia en el visor.",
                                     campo="referencia4")
            else:
                direcciones.append(base[j])
        pasos = [_paso_de(modo, cantidades[j], distancias[j]) for j in range(4)]
        listas = [_offsets(cantidades[j], pasos[j], si) for j in range(4)]
        combos = [(i,) for i in range(cantidades[0])]
        for j in (1, 2, 3):
            combos = [c + (i,) for c in combos for i in range(cantidades[j])]
        for idx in combos:
            pid = "r_" + "_".join(str(i) for i in idx)
            if mapa_cara is not None:                    # la grilla es de la hoja: cada copia va al lugar de la cara y se gira con ella
                t = _transformacion_en_cara(mapa_cara, marco0, listas[0][idx[0]], listas[1][idx[1]],
                                            num["orientacion"] == "seguir", vuelta)
                if t is None:
                    fuera_de_cara += 1
                else:
                    posiciones.append((pid, t))
                continue
            vec = CERO
            for j, i in enumerate(idx):
                vec = _add(vec, _mul(direcciones[j], listas[j][i]))
            posiciones.append((pid, ("vec", vec)))
    elif patron == "circular":
        if num["cantidad"] is None:
            raise ErrorOperacion("La cantidad no es un número válido: revisá el valor.", campo="cantidad")
        n = int(num["cantidad"])
        if n < 1:
            raise ErrorOperacion("La cantidad tiene que ser al menos 1.", campo="cantidad")
        if n > TOPE_COPIAS:
            raise ErrorOperacion(f"Son {n} copias: el tope es {TOPE_COPIAS}. Bajá la cantidad.", campo="cantidad")
        refs = refs_en
        if not refs:
            raise ErrorOperacion("Para el patrón circular elegí un eje en el visor.", campo="referencia")
        punto_eje, dir_eje = _eje_de_giro(refs[0], "referencia")
        eje_circular = (punto_eje, dir_eje)
        if n > 1 and num["angulo"] is None:
            raise ErrorOperacion("El ángulo no es un número válido: revisá el valor o la expresión.", campo="angulo")
        total_ang = 0.0 if num["angulo"] is None else float(num["angulo"])
        paso_ang = _paso_angular(modo, num["completo"], total_ang, n, num["invertir"], "angulo")
        if num["orientacion"] == "identica" and n > 1:
            rel = _sub(centro0, punto_eje)
            if _len(_sub(rel, _mul(dir_eje, _dot(rel, dir_eje)))) < 1e-6:
                raise ErrorOperacion("La pieza está en el centro del eje: elegí otro eje.",
                                     campo="referencia")
        for i, ang in enumerate(_offsets(n, paso_ang, si)):
            if num["orientacion"] == "identica":
                # copiar girando la posición, pero sin girar la pieza: trasladar el centro girado
                girado = _rotar_punto(centro0, punto_eje, dir_eje, ang)
                posiciones.append((f"c_{i}", ("vec", _sub(girado, centro0))))
            else:
                posiciones.append((f"c_{i}", ("rot", (punto_eje, dir_eje, ang))))
        direcciones = [dir_eje]
    else:                                                     # trayectoria
        if num["cantidad"] is None:
            raise ErrorOperacion("La cantidad no es un número válido: revisá el valor.", campo="cantidad")
        n = int(num["cantidad"])
        if n < 1:
            raise ErrorOperacion("La cantidad tiene que ser al menos 1.", campo="cantidad")
        if n > TOPE_COPIAS:
            raise ErrorOperacion(f"Son {n} copias: el tope es {TOPE_COPIAS}. Bajá la cantidad.", campo="cantidad")
        ents = _resolver(num["trayectoria_ref"], estado, TIPO_TRAY, "trayectoria_ref")
        if not ents and num["referencia"]:
            # Compat invisible: la tarjeta ya no muestra Referencia en trayectoria (1.9.0),
            # pero los pasos viejos (≤1.8.2) y la API pueden traer la curva ahí.
            refs_r = _resolver(num["referencia"], estado, TIPO_REF, "referencia")
            if refs_r and refs_r[0].tipo in ("arista", "curva_boceto"):
                ents = refs_r
            elif refs_r:
                raise ErrorOperacion("Para la trayectoria elegí una curva o una arista en Trayectoria.",
                                     campo="trayectoria_ref")
        if not ents:
            raise ErrorOperacion("Elegí la curva o la arista de la trayectoria en el visor.",
                                 campo="trayectoria_ref")
        ruta = _Ruta([e.forma for e in ents])
        if n > 1 and num["distancia"] is None:
            raise ErrorOperacion("La distancia no es un número válido: revisá el valor o la expresión.",
                                 campo="distancia")
        paso = _paso_de(modo, n, 0.0 if num["distancia"] is None else float(num["distancia"]))
        if n > 1 and abs(paso) < 1e-12:
            raise ErrorOperacion("La distancia entre copias es 0.", campo="distancia")
        if num["inicio"] is None:
            raise ErrorOperacion("El inicio no es un número válido: revisá el valor o la expresión.", campo="inicio")
        inicio = float(num["inicio"])
        base = ruta.total - inicio if num["invertir"] and not _antes_de_4(num) else inicio      # B-2554
        p_ini, _t_ini = ruta.punto_en(base)
        seguir = num["orientacion"] == "seguir"
        for i, off in enumerate(_offsets(n, paso, si)):
            s = inicio + off
            if num["invertir"]:
                s = ruta.total - s
            p_hasta, _t_hasta = ruta.punto_en(s)
            if seguir:
                eje_giro, ang_giro = ruta.rotacion_desde(s, base)
                datos = (p_ini, eje_giro, ang_giro, _sub(p_hasta, p_ini))
            else:
                datos = (p_ini, (1.0, 0.0, 0.0), 0.0, _sub(p_hasta, p_ini))
            posiciones.append((f"t_{i}", ("ruta2", datos)))

    if num.get("patron_b") not in (None, "ninguno"):
        transforms_b = _transforms_b(num, estado, centro0)
        if len(posiciones) * len(transforms_b) > TOPE_COPIAS:
            raise ErrorOperacion(f"Son {len(posiciones) * len(transforms_b)} copias entre los dos patrones: "
                                 f"el tope es {TOPE_COPIAS}. Bajá una cantidad.", campo="patron_b")
        posiciones = _componer_segundo(posiciones, formas, transforms_b)

    # original (no se copia ni se suprime) y duplicados por dirección degenerada.
    # La clave es la transformación, no el centro: girar una pieza centrada en el
    # eje no mueve su centro, pero sí es otra copia.
    centros, unicas, vistas, duplicadas, original = {}, [], set(), 0, None
    for pid, transformacion in posiciones:
        centro = _centro_transformado(centro0, transformacion)
        clase, datos = transformacion
        if clase == "vec":
            clave = ("vec", tuple(round(c, 3) for c in datos))
        elif clase == "rot":
            clave = ("rot", round(datos[2] % 360, 3))
        elif clase == "mat":
            clave = ("mat", tuple(round(c, 3) for c in datos[1]),
                     tuple(round(c, 3) for fila in datos[0] for c in fila))
        elif clase == "matpf":
            clave = ("matpf", tuple((tuple(round(c, 3) for c in datos[j][1]),
                                     tuple(round(c, 3) for fila in datos[j][0] for c in fila))
                                    for j in sorted(datos)))
        else:
            clave = ("ruta2", tuple(round(c, 3) for c in datos[3]),
                     tuple(round(c, 3) for c in datos[1]), round(datos[2], 3))
        es_original = (clase == "vec" and _len(datos) < 1e-9) or \
                      (clase == "rot" and abs(datos[2] % 360) < 1e-9) or \
                      (clase == "ruta2" and _len(datos[3]) < 1e-9 and abs(datos[2]) < 1e-9) or \
                      (clase == "mat" and _es_identidad(datos)) or \
                      (clase == "matpf" and all(_es_identidad(datos[j]) for j in datos))
        if clave in vistas:                                   # duplicada (también si es «el original» otra vez)
            duplicadas += 1
            continue
        vistas.add(clave)
        centros[pid] = centro
        unicas.append((pid, transformacion))
        if es_original:
            original = pid
    return {"origenes": [_cuerpo_copiado(e, estado) for e in entidades],
            "entidades": entidades, "formas": formas, "posiciones": unicas, "centros": centros,
            "original": original, "duplicadas": duplicadas, "plano": plano, "cara_forma": cara_forma,
            "mapa_cara": mapa_cara, "fuera_de_cara": fuera_de_cara,
            "direcciones": direcciones, "ruta": ruta, "centro0": centro0,
            "eje_circular": eje_circular, "op_fuentes": op_fuentes, "op_herramientas": op_herramientas, "agregadas": agregadas}


# Defectos numéricos de PARAMS: completan lo que la tarjeta no trae (claves sin
# campo: cantidad4, inicio, completo…), que llegan ausentes en la previa del
# framework y en el clic de supresión al crear el paso.
_DEFECTOS_NUM = {"cantidad": 3, "cantidad2": 1, "cantidad3": 1, "cantidad4": 1,
                 "distancia": 20.0, "distancia2": 20.0, "distancia3": 20.0, "distancia4": 20.0,
                 "inicio": 0.0, "angulo": 360.0,
                 "cantidad_b": 3, "distancia_b": 20.0, "angulo_b": 360.0, "inicio_b": 0.0}
_DEFECTOS_TXT = {"patron": "rectangular", "en": "auto", "modo": "espaciado",
                 "orientacion": "seguir", "bordes": "dentro", "suprimidas": "",
                 "completo": True, "simetrico": False, "invertir": False, "unir": False,
                 "patron_b": "ninguno", "modo_b": "espaciado", "orientacion_b": "seguir",
                 "completo_b": True, "simetrico_b": False, "invertir_b": False, "version_repetir": 4}


_CANTIDADES = ("cantidad", "cantidad2", "cantidad3", "cantidad4", "cantidad_b")


def _evaluar_valores(valores, evaluar):
    """Valores de la tarjeta a números (mm/grados).

    Una clave ausente usa su defecto; una presente que no evalúa queda `None`
    y `_calcular` la reporta con su campo."""
    salida = {}
    for clave in ("distancia", "inicio", "distancia2", "distancia3", "distancia4", "distancia_b", "inicio_b"):
        salida[clave] = evaluar(valores.get(clave), "longitud") if clave in valores else _DEFECTOS_NUM[clave]
    salida["angulo"] = evaluar(valores.get("angulo"), "angulo") if "angulo" in valores else _DEFECTOS_NUM["angulo"]
    salida["angulo_b"] = (evaluar(valores.get("angulo_b"), "angulo") if "angulo_b" in valores
                          else _DEFECTOS_NUM["angulo_b"])
    for clave in ("patron", "en", "modo", "orientacion", "bordes", "suprimidas",
                  "objetos", "referencia", "referencia2", "referencia3", "referencia4", "trayectoria_ref",
                  "completo", "simetrico", "invertir", "unir",
                  "patron_b", "referencia_b", "trayectoria_ref_b", "modo_b", "orientacion_b",
                  "completo_b", "simetrico_b", "invertir_b", "version_repetir"):
        salida[clave] = valores.get(clave, _DEFECTOS_TXT.get(clave))
    for clave in _CANTIDADES:
        if clave not in valores:
            salida[clave] = _DEFECTOS_NUM[clave]
        else:
            v = valores.get(clave)
            if isinstance(v, str):                   # P-684: «n», «2*3»
                v = evaluar(v, "escalar")
            if isinstance(v, float) and not math.isfinite(v):
                v = None
            if isinstance(v, float) and abs(v - round(v)) > 1e-9:
                raise ErrorOperacion("La cantidad tiene que ser un número entero.", campo=clave)
            salida[clave] = round(v) if type(v) in (int, float) else None
    if not _antes_de_4(salida):
        for clave in ("completo", "simetrico", "invertir", "unir", "completo_b", "simetrico_b", "invertir_b"):
            salida[clave] = _si_o_no(salida[clave], clave)
    return salida


def _si_o_no(valor, campo):
    """B-2554: por API «no» llegaba como texto y contaba como sí."""
    if isinstance(valor, str):
        texto = valor.strip().lower()
        if texto in ("sí", "si", "true", "1"):
            return True
        if texto in ("no", "false", "0", ""):
            return False
        raise ErrorOperacion(f"«{valor[:20]}» no se entiende: {campo} va con sí o no.", campo=campo)
    return bool(valor)


def _misma_pieza(cand, pieza, agregadas=()):
    """B-2254: ¿`cand` es la misma pieza que `pieza`, puesta en otro lado? Mismas medidas y cada cara suya apoya en una
    superficie que `pieza` también tiene: un cilindro que entra en la caja de un cubo no es un cubo. Y al revés, contando
    las herramientas que los pasos le pusieron (`agregadas`, sobre `pieza`): un bloque liso no es la pieza escalonada."""
    # shortcut: en un paso de antes (version_repetir 2) un chaflán o empalme no tiene herramienta y ahí no se mira al revés (un bloque liso pasa por una pieza
    # escalonada de la misma caja); hace falta la pieza de antes del paso, que hoy el núcleo no guarda
    from OCP.BRep import BRep_Tool
    from OCP.BRepTools import BRepTools
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    def caras(forma):
        exp = TopExp_Explorer(forma, TopAbs_FACE)
        while exp.More():
            yield TopoDS.Face(exp.Current())
            exp.Next()

    def en(punto, superficie):
        proyeccion = GeomAPI_ProjectPointOnSurf(punto, superficie)
        return proyeccion.NbPoints() > 0 and proyeccion.LowerDistance() < 0.01

    def apoyan(forma, sobre):       # shortcut: caras × superficies, solo entre piezas de la misma medida; indexar si pesa
        superficies = [BRep_Tool.Surface_s(c) for f in sobre for c in caras(f)]
        for cara in caras(forma):
            u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
            propia = BRep_Tool.Surface_s(cara)
            puntos = [propia.Value(u0 + (u1 - u0) * i, v0 + (v1 - v0) * j)
                      for i in (0.1, 0.45, 0.8) for j in (0.2, 0.55, 0.9)]
            if not any(all(en(q, superficie) for q in puntos) for superficie in superficies):
                return False
        return True

    (a0, a1), (b0, b1) = geo.caja_envolvente(cand), geo.caja_envolvente(pieza)
    if any(abs((a1[i] - a0[i]) - (b1[i] - b0[i])) > 0.01 for i in range(3)):
        return False
    cand = geo.trasladar(cand, [b - a for a, b in zip(a0, b0, strict=True)])
    return apoyan(cand, [pieza]) and (not agregadas or apoyan(pieza, [cand, *agregadas]))


# ------------------------------------------------------------------ operación
@plugin.operacion
class PatronPro(Operacion):
    """Repite lo elegido en filas (varias direcciones), en círculo o por una trayectoria.

    Copia el resultado geométrico de los objetos elegidos (no recalcula pasos
    anteriores): si cambia el original, las copias lo siguen al recalcular.
    """
    TIPO = "plugin_patrones_pro__patron_v1"
    ETIQUETA, ICONO = "Patrones PRO", "P"
    PREVIA_APROXIMADA = True
    PARAMS = {
        "patron": "rectangular", "objetos": [], "en": "auto",   # que_repetir quedó fuera: sin efecto (compat en PARAMS viejos)
        "referencia": None, "modo": "espaciado", "cantidad": 3, "distancia": "20 mm",
        "angulo": "360 deg", "completo": True, "simetrico": False, "invertir": False,
        "orientacion": "seguir", "inicio": "0 mm", "trayectoria_ref": [],
        "cantidad2": 1, "distancia2": "20 mm", "cantidad3": 1, "distancia3": "20 mm",
        "cantidad4": 1, "distancia4": "20 mm", "referencia2": None, "referencia3": None,
        "referencia4": None, "bordes": "dentro", "unir": False, "suprimidas": "",
        "patron_b": "ninguno", "cantidad_b": 3, "distancia_b": "20 mm", "angulo_b": "360 deg",
        "referencia_b": None, "trayectoria_ref_b": [], "modo_b": "espaciado", "completo_b": True,
        "simetrico_b": False, "invertir_b": False, "inicio_b": "0 mm", "orientacion_b": "seguir",
        # 2: un paso que no crea cuerpos se repite con su herramienta si no hay una pieza igual en el lugar
        # 3: lo mismo un chaflán o empalme, con lo que le quitó o agregó a la pieza, y en un cilindro la fila da la vuelta
        # 4: un paso con varios cuerpos se copia cuerpo por cuerpo (B-2551); un plano queda como marco, sin hoja (B-2553)
        # y además: «unir» junta con el original, «invertir» en trayectoria no suma una copia y «no» es no (B-2554)
        "version_repetir": 4,
    }
    PARAMS_AL_ABRIR = {"version_repetir": 1}       # SDK 1.90: un paso guardado sin la clave se calcula como antes
    EXPRESIONES = ("distancia", "angulo", "inicio", "distancia2", "distancia3", "distancia4",
                   "distancia_b", "angulo_b", "inicio_b")
    OPCIONES = {
        "patron": ("rectangular", "circular", "trayectoria"),
        "en": ("auto", "espacio", "cara"), "modo": ("espaciado", "extension"),
        "orientacion": ("identica", "seguir"), "bordes": ("dentro", "recortar", "libre"),
        "patron_b": ("ninguno", "rectangular", "circular", "trayectoria"),
        "modo_b": ("espaciado", "extension"), "orientacion_b": ("identica", "seguir"),
    }

    def dependencias(self):
        deps = set(super().dependencias())
        for clave in ("objetos", "referencia", "referencia2", "referencia3", "referencia4", "trayectoria_ref",
                      "referencia_b", "trayectoria_ref_b"):
            valor = self.p.get(clave)
            deps |= sdk.dependencias_de(valor)
            refs = valor if isinstance(valor, list) else [valor]
            for r in refs:                                   # cuerpos: se guarda solo el id
                if isinstance(r, str) and ".c" in r:
                    deps.add(r.split(".c")[0])
                elif isinstance(r, str) and re.fullmatch(r"op\d+", r):
                    deps.add(r)                              # id de paso (se expande a sus cuerpos al calcular)
        return deps - {self.id}

    def ejecutar(self, estado, ctx):
        p, previa = self.p, bool(getattr(ctx, "previa_aproximada", False))

        valores = _evaluar_valores(p, lambda v, t: num_clave(v, t, p, ctx))
        for campo in _CANTIDADES:
            if valores[campo] is None and isinstance(p.get(campo), str):      # P-684: el motivo de la cuenta
                try:
                    ctx.evaluar(p[campo], "escalar")
                except Exception as motivo:
                    raise ErrorOperacion(str(motivo), campo=campo) from motivo
        try:
            calc = _calcular(valores, estado)
        except ErrorOperacion as exc:
            campo = getattr(exc, "campo", None)
            if campo in self.EXPRESIONES and valores.get(campo) is None:      # P-683: con el motivo («demasiado grande»)
                try:
                    ctx.evaluar(p[campo], "angulo" if campo.startswith("angulo") else "longitud")
                except Exception as motivo:
                    raise ErrorOperacion(str(motivo), campo=campo) from exc
            raise
        suprimidas = _suprimidas(p["suprimidas"])
        if calc["duplicadas"]:
            ctx.aviso(f"Se descartaron {calc['duplicadas']} copia(s) repetida(s).")
        if previa and len(calc["posiciones"]) > 200:
            ctx.aviso("Patrón grande: la vista previa es simplificada.")
        # Sin opción de boceto en Objetos (ver TIPO_OBJETOS): las curvas de boceto
        # quedan solo como Referencia/trayectoria, que no crea cuerpos.

        plano = calc["plano"]
        prisma = None
        if plano is not None and p["bordes"] == "recortar" and not previa:
            prisma = geo.extruir([calc["cara_forma"]], tuple(map(float, plano.normal)), 4000.0, simetrica=True)
        mapa_cara = calc["mapa_cara"]
        en_cara = plano is not None or mapa_cara is not None
        con_prueba = en_cara and p["bordes"] in ("dentro", "recortar") and (
            p["bordes"] == "dentro" or not previa)
        puntos0 = [_puntos_prueba(f) for f, _t, _n in calc["formas"]] if con_prueba else []
        # B-2548: cada punto se baja a la cara (plana o curva); sus (u, v) no son los del `plano`, que tiene otro origen
        en_la_cara = _dentro_de_cara(calc["cara_forma"]) if en_cara and con_prueba else None
        if mapa_cara is not None and con_prueba:      # shortcut: en una cara curva se prueban unos 100 puntos por pieza (cada uno es una proyección de OpenCascade): los 40 primeros (los vértices van primero) y el resto repartido; subir si una saliente fina se escapa
            puntos0 = [pts[:40] + pts[40::max(1, (len(pts) - 40) // 60)] for pts in puntos0]

        def adentro(forma_idx, transformacion):   # la copia queda entera sobre la cara si cada punto suyo cae adentro
            return all(en_la_cara(_centro_transformado(v, transformacion, forma_idx)) for v in puntos0[forma_idx])

        nuevas, fuera = [], calc["fuera_de_cara"]
        contadores = {}                    # nombre simple en el navegador: «Cuerpo1 1», «Cuerpo1 2»…
        reclamados, sin_objeto = set(), 0
        # P-681: si todo lo que se repite corta, los cortes se juntan por pieza y van en una sola booleana. El resultado es
        # el mismo (el orden de los cortes no cambia nada) y cada copia se mide contra la pieza sin las otras.
        juntar = not _antes_de_4(valores) and all(o == "cortar" for suyas, *_ in calc["op_herramientas"].values()
                                                  for _h, o in suyas)
        cortes = {}
        for pid, transformacion in calc["posiciones"]:
            if pid == calc["original"] or pid in suprimidas:
                continue
            for idx, (forma, tipo, nombre) in enumerate(calc["formas"]):
                dentro_ok = con_prueba and adentro(idx, transformacion)
                if en_cara and p["bordes"] == "dentro" and not dentro_ok:
                    fuera += 1
                    continue
                if idx in calc["op_fuentes"]:
                    # Operación en sitio: el objeto que ya está en esta posición recibe el resultado
                    # transformado; no se crea ningún cuerpo nuevo.
                    _oid, fuentes, pieza = calc["op_fuentes"][idx]
                    nueva_forma = _aplicar(pieza, transformacion, idx)
                    # El destino se busca por la caja envolvente, no por el centro de masa: el corte o chaflán
                    # corre el centro del original (que ya lo tiene) y ninguna copia coincidía (bug 1.13.1).
                    # Un paso que cambia la caja (corte que acorta la pieza, saliente) no encuentra destino así.
                    caja_esperada = geo.caja_envolvente(nueva_forma)
                    destino = None
                    for cand in estado.cuerpos.values() if tipo == "solido" else ():   # superficies: sin booleana
                        if cand.id in fuentes or cand.id in reclamados or cand.tipo != "solido":
                            continue
                        caja = geo.caja_envolvente(cand.forma)
                        if caja is not None and caja_esperada is not None and all(
                                abs(a - b) < 0.01 for esq, esq_e in zip(caja, caja_esperada, strict=True)
                                for a, b in zip(esq, esq_e, strict=True)) and (
                                valores["version_repetir"] == 1 or _misma_pieza(
                                    cand.forma, nueva_forma,
                                    [_aplicar(h, transformacion, idx) for h in calc["agregadas"]])):
                            destino = cand
                            break
                    if destino is not None:
                        if prisma is not None:
                            nueva_forma = geo.booleano(nueva_forma, prisma, "intersecar")
                            if geo.caja_envolvente(nueva_forma) is None:
                                fuera += 1
                                continue
                        if not geo.es_valida(nueva_forma):
                            raise ErrorOperacion(f"La copia «{pid}» quedó con geometría inválida.")
                        # En el proceso aislado el cuerpo es una copia: asignar `forma` no llegaba a OmniCAD (bug 1.13.1).
                        # Intersecar deja lo que el paso quitó (agujero, chaflán); si además agregó material, Unir lo suma.
                        sdk.aplicar_resultado(estado, ctx, self.id, nueva_forma, "intersecar", destino.id)
                        v_nueva = geo.volumen(nueva_forma)
                        if not previa and v_nueva - geo.volumen(estado.cuerpos[destino.id].forma) > 1e-6 * v_nueva:
                            sdk.aplicar_resultado(estado, ctx, self.id, nueva_forma, "unir", destino.id)
                        reclamados.add(destino.id)
                        continue
                    if idx not in calc["op_herramientas"]:
                        sin_objeto += 1
                        continue
                if idx in calc["op_herramientas"]:
                    registros, fuentes, iguales = calc["op_herramientas"][idx]
                    aplicada = False
                    for herramienta, operacion in registros:
                        copia = _aplicar(herramienta, transformacion, idx)
                        if prisma is not None and not dentro_ok:
                            copia = geo.booleano(copia, prisma, "intersecar")
                            if geo.caja_envolvente(copia) is None:
                                continue
                        # primero los cuerpos del paso; si la copia no los toca, otra pieza igual. Nunca una distinta, y sin
                        # tocar nada no se aplica: «unir» dejaría un cuerpo en el aire
                        solidos = [c for c in estado.cuerpos.values() if c.tipo == "solido"]
                        destinos = [c for c in solidos if c.id in fuentes and _toca(c.forma, copia)] \
                            or [c for c in solidos if c.id in iguales and _toca(c.forma, copia)]
                        if destinos:
                            if juntar:
                                cortes.setdefault(tuple(c.id for c in destinos), []).append(copia)
                            else:
                                sdk.aplicar_resultado(estado, ctx, self.id, copia, operacion, [c.id for c in destinos])
                            aplicada = True
                    sin_objeto += not aplicada
                    continue
                copia = _aplicar(forma, transformacion, idx)
                if prisma is not None and not dentro_ok:
                    copia = geo.booleano(copia, prisma, "intersecar")
                    if geo.caja_envolvente(copia) is None:
                        fuera += 1
                        continue
                if not geo.es_valida(copia):
                    raise ErrorOperacion(f"La copia «{pid}» quedó con geometría inválida.")
                if getattr(calc["entidades"][idx], "tipo", None) == "plano" and not _antes_de_4(valores):
                    copia = geo.compuesto(_aristas(copia))        # B-2553: el marco; la hoja salía en el STL
                contadores[idx] = contadores.get(idx, 0) + 1
                origen = calc["origenes"][idx]
                de = {"copia_de": origen, "movimiento": _matriz_4x4(transformacion, idx)} if origen else {}
                nuevas.append((copia, tipo, f"{nombre} {contadores[idx]}"[:80], de))
        for destinos, copias in cortes.items():
            # las herramientas que se pisan entre sí no van en un mismo compuesto: de a una
            for herramienta in [geo.compuesto(copias)] if len(copias) > 1 and _separadas(copias) else copias:
                sdk.aplicar_resultado(estado, ctx, self.id, herramienta, "cortar", list(destinos))
        if fuera:
            ctx.aviso(f"{fuera} copia(s) fuera de la cara: no se crearon.")
        if sin_objeto:
            ctx.aviso(f"{sin_objeto} lugar(es) sin pieza: ahí no se aplicó el paso.")

        # colisiones aproximadas (cajas): aviso, nunca error
        tocan, recortado = (0, False) if previa else _colisiones(calc, suprimidas)
        if tocan:
            ctx.aviso(f"{tocan}{'+' if recortado else ''} par(es) de copias se tocan.")

        if valores["unir"] and nuevas and all(t == "solido" for _f, t, _n, _de in nuevas) and not previa:
            if not _antes_de_4(valores):
                _unir_con_el_original(estado, ctx, self.id, calc["origenes"], nuevas)
                return
            unida = geo.unir_todos([f for f, _t, _n, _de in nuevas]) if len(nuevas) > 1 else nuevas[0][0]
            if not geo.es_valida(unida):
                raise ErrorOperacion("Al unir las copias quedó geometría inválida.")
            de = nuevas[0][3] if len(nuevas) == 1 else {}       # varias unidas: ya no es copia de una sola
            estado.nuevo_cuerpo(self.id, unida, "solido", nombre=nuevas[0][2], k=1, **de)
            return
        k = 1
        for forma_nueva, tipo, nombre, de in nuevas:
            estado.nuevo_cuerpo(self.id, forma_nueva, tipo, nombre=nombre, k=k, **de)
            k += 1


def _unir_con_el_original(estado, ctx, op_id, origenes, nuevas):
    """B-2554: «unir» junta cada copia con la pieza original que toca; las que no llegan quedan como cuerpos aparte."""
    originales = [o for o in dict.fromkeys(origenes) if o and estado.cuerpos[o].tipo == "solido"]
    antes = {o: estado.cuerpos[o].forma for o in originales}
    todo = geo.unir_todos([*antes.values(), *(f for f, _t, _n, _de in nuevas)])
    k = 0
    for pieza in _solidos(todo):
        if not geo.es_valida(pieza):
            raise ErrorOperacion("Al unir las copias quedó geometría inválida.")
        duenos = [o for o, forma in antes.items() if geo.se_tocan(forma, pieza)
                  and geo.volumen(geo.booleano(pieza, forma, "intersecar")) > 1e-6]
        if duenos:
            sdk.aplicar_resultado(estado, ctx, op_id, pieza, "unir", duenos)
            continue
        k += 1
        estado.nuevo_cuerpo(op_id, pieza, "solido", nombre=nuevas[min(k, len(nuevas)) - 1][2], k=k,
                            **(nuevas[0][3] if len(nuevas) == 1 else {}))


def _toca(pieza, herramienta):
    """`geo.se_tocan`, con un atajo (P-681): la mitad de una arista de la herramienta adentro de la pieza ya lo prueba y
    cuesta cien veces menos que medir la distancia."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON
    clasificadores = [BRepClass3d_SolidClassifier(s) for s in _solidos(pieza)]
    for arista in _aristas(herramienta) if clasificadores else ():
        if BRep_Tool.Degenerated_s(arista):
            continue
        curva = _adaptador(arista)
        medio = curva.Value((curva.FirstParameter() + curva.LastParameter()) / 2)
        for c in clasificadores:
            c.Perform(medio, 1e-6)
            if c.State() in (TopAbs_IN, TopAbs_ON):
                return True
    return geo.se_tocan(pieza, herramienta)


def _separadas(formas):
    """¿Ningún par de cajas envolventes se cruza ni se toca?"""
    cajas = sorted(geo.caja_envolvente(f) for f in formas)
    for i, (lo, hi) in enumerate(cajas):
        for lo2, hi2 in cajas[i + 1:]:
            if lo2[0] > hi[0] + 1e-6:
                break
            if all(lo2[e] <= hi[e] + 1e-6 and lo[e] <= hi2[e] + 1e-6 for e in (1, 2)):
                return False
    return True


def num_clave(valor, tipo, params, ctx):
    """Evalúa un valor de la tarjeta (número ya dado o expresión) con el contexto."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    try:
        return float(ctx.evaluar(valor, tipo))
    except Exception:
        return None


def _colisiones(calc, suprimidas):
    """(pares que se tocan, ¿quedaron sin mirar?), contando el original (B-2552). Las cajas descartan los lejanos y los
    demás se miden de verdad: dos cajas pueden cruzarse sin que las piezas se toquen."""
    todas = [(pid, tr) for pid, tr in calc["posiciones"] if pid == calc["original"] or pid not in suprimidas]
    posiciones = todas[:500]
    if len(posiciones) < 2:
        return 0, False
    cajas_por_forma = []
    for idx_f, (forma0, _tipo, _nombre) in enumerate(calc["formas"]):
        caja = geo.caja_envolvente(forma0)
        if caja is None:
            continue
        esquinas = [(x, y, z) for x in (caja[0][0], caja[1][0]) for y in (caja[0][1], caja[1][1])
                    for z in (caja[0][2], caja[1][2])]
        cajas = []
        for _pid, transformacion in posiciones:
            pts = [_centro_transformado(c, transformacion, idx_f) for c in esquinas]
            cajas.append((tuple(min(p[i] for p in pts) for i in range(3)),
                          tuple(max(p[i] for p in pts) for i in range(3))))
        cajas_por_forma.append((idx_f, forma0, cajas))

    @functools.cache
    def copia(k, i):
        idx_f, forma0, _cajas = cajas_por_forma[k]
        return _aplicar(forma0, posiciones[i][1], idx_f)

    tocan = medidos = 0
    for i in range(len(posiciones)):
        for j in range(i + 1, len(posiciones)):
            for k, (_idx, _forma, cajas) in enumerate(cajas_por_forma):
                if not all(cajas[i][0][e] < cajas[j][1][e] - 1e-9 and cajas[j][0][e] < cajas[i][1][e] - 1e-9
                           for e in range(3)):
                    continue
                # shortcut: se miden hasta 60 pares (en piezas pesadas cada uno cuesta segundos); después el aviso lleva «+»
                if medidos == 60:
                    return tocan, True
                medidos += 1
                if geo.se_tocan(copia(k, i), copia(k, j)):
                    tocan += 1
                    break
    return tocan, len(todas) > 500


# ------------------------------------------------------------------ previa y resumen
def _dir_de_ref(valores):
    """La dirección en que el programa mide el arrastre de las asas de la 1ª dirección (su `direccion_de`)."""
    ref = valores.get("referencia")
    if isinstance(ref, (list, tuple)):
        ref = ref[0] if ref else None
    if isinstance(ref, dict):
        ref = ref.get("ref", ref)
        nombre = str(ref.get("id", "")).strip("_").upper()
        if ref.get("tipo") == "eje":
            return {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}.get(nombre, (1.0, 0.0, 0.0))
        if ref.get("tipo") == "plano" and nombre in ("XY", "XZ", "YZ"):
            return {"XY": (0.0, 0.0, 1.0), "XZ": (0.0, -1.0, 0.0), "YZ": (1.0, 0.0, 0.0)}[nombre]
        firma = ref.get("firma") or {}
        for clave in ("normal", "eje"):
            if firma.get(clave):
                u = _unit(tuple(float(c) for c in firma[clave]))
                if u is not None:
                    return u
        if firma.get("extremos"):
            a, b = firma["extremos"][0], firma["extremos"][1]
            u = _unit(_sub(tuple(float(c) for c in b), tuple(float(c) for c in a)))
            if u is not None:
                return u
        if _ESCENA["dirs"]:                 # un cuerpo o un punto: hacia él, como el patrón
            return _ESCENA["dirs"][0]
    return (1.0, 0.0, 0.0)


# ------------------------------------------------------------------ asas (fuera de la pieza y de las copias)
# Dónde está la pieza original: la anota la previa, porque `donde` y `dibujos` de un asa no reciben el modelo.
_SIN_ESCENA = {"c0": None, "semi": (10.0, 10.0, 10.0), "dirs": (), "lo": (0.0, 0.0, 0.0), "hi": (0.0, 0.0, 0.0)}
_ESCENA = dict(_SIN_ESCENA)
_PX_ASA, _PX_CUENTA, _PX_PASO, _TOPE_ASA = 44.0, 110.0, 16.0, 100


def _px(valores):
    k = valores.get("_mm_por_pixel")
    return float(k) if isinstance(k, (int, float)) and k > 0 else 0.5


def _semi(direccion):
    """Medio tamaño de la pieza original a lo largo de `direccion`."""
    return sum(abs(direccion[i]) * _ESCENA["semi"][i] for i in range(3))


def _numero(valor, defecto=0.0):
    return float(valor) if isinstance(valor, (int, float)) and not isinstance(valor, bool) else defecto


def _lado(direccion, segunda):
    """(sentido, salto, alineada) de un asa que corre por `direccion`: hacia qué lado va, cuánto tiene que saltar para
    no caer sobre copias y si el arrastre corre por donde se reparten (con una cara o un plano de Referencia, no)."""
    filas = _ESCENA["dirs"]
    if not segunda or len(filas) < 2:
        return 1.0, 0.0, not filas or any(abs(_dot(direccion, f)) > 0.9 for f in filas[:2])
    coseno = _dot(direccion, filas[1])     # la 2ª fila solo se puede arrastrar por Y
    if abs(coseno) > 0.9:
        return math.copysign(1.0, coseno), 0.0, True
    atras, adelante = -_dot(direccion, _ESCENA["lo"]), _dot(direccion, _ESCENA["hi"])
    return (-1.0, atras, False) if atras <= adelante else (1.0, adelante, False)    # el lado con menos copias


def _fila(valores, cuenta, medida, direccion, segunda):
    """(signo, factor, lado, salto): la última copia queda a |medida| × factor del original y el asa, hacia `lado`."""
    signo = -1.0 if _numero(valores.get(medida)) < 0 else 1.0
    sentido, salto, alineada = _lado(direccion, segunda)
    factor = 1.0 if alineada else 0.25
    if valores.get("patron") == "rectangular" and alineada:
        n = max(2, int(_numero(valores.get(cuenta), 2)))
        if valores.get("modo") != "extension":
            factor = float(n - 1)
        if valores.get("simetrico"):
            factor /= 2.0
    return signo, factor, sentido * signo if alineada else sentido, salto


def _asa_distancia(cuenta, medida, direccion, segunda=False):
    """Flecha doble justo después de la última copia: estira la fila."""
    def escala(v):
        g = direccion(v)
        signo, factor, lado, salto = _fila(v, cuenta, medida, g, segunda)
        return signo, factor, lado, salto + _semi(g) + _PX_ASA * _px(v)

    def donde(v):
        _signo, factor, lado, margen = escala(v)
        return lado * (abs(_numero(v.get(medida))) * factor + margen)

    def mover(m, v):
        signo, factor, lado, margen = escala(v)
        paso = 1.0 if _px(v) > 0.02 else 0.1      # P-682: de a 1 mm; de a 0,1 con el zoom muy cerca (1 mm = 50 px o más)
        return {medida: round(signo * max(paso, round((lado * m - margen) / factor / paso) * paso), 2)}

    return donde, mover


def _asa_cuenta(cuenta, medida, direccion, segunda=False):
    """El «+» después de la flecha: arrastrando hacia afuera hay más copias."""
    def escala(v):
        """(lado, base, paso): el asa está en lado × (base + copias × paso)."""
        k = _px(v)
        g = direccion(v)
        _signo, factor, lado, salto = _fila(v, cuenta, medida, g, segunda)
        largo = abs(_numero(v.get(medida))) if v.get("patron") != "circular" else 0.0
        base = salto + _semi(g) + _PX_CUENTA * k
        sigue = v.get("patron") == "rectangular" and _lado(g, segunda)[2]
        if sigue and v.get("modo") != "extension":
            paso = largo * (0.5 if v.get("simetrico") else 1.0)
            if paso >= _PX_PASO * k:                        # sigue a la última copia
                return lado, base - paso, paso
        else:
            base += largo * factor
        return lado, base, _PX_PASO * k

    def donde(v):
        lado, base, paso = escala(v)
        return lado * (base + _numero(v.get(cuenta), 1) * paso)

    def mover(m, v):
        lado, base, paso = escala(v)
        tope = max(_TOPE_ASA, int(_numero(v.get(cuenta), 1)))      # no baja un valor mayor escrito en la tarjeta
        return {cuenta: max(1, min(tope, round((lado * m - base) / paso)))}

    return donde, mover


def _marco(punto, direccion, valores):
    """(centro, u, v) del dibujo del asa: sobre la línea de la fila, aunque el programa la mida desde un eje lejano."""
    punto = tuple(float(c) for c in punto)
    c0 = _ESCENA["c0"]
    if c0 is not None and valores.get("patron") != "circular":
        punto = tuple(_add(c0, _mul(direccion, _dot(_sub(punto, c0), direccion))))
    return punto, direccion, _perpendicular(direccion)


def _forma_plana(marco, k, puntos, color):
    """Relleno con su contorno: la caja del valor esquiva las líneas de las asas, no los rellenos."""
    centro, u, v = marco
    vertices = tuple(tuple(_add(centro, _add(_mul(u, a * k), _mul(v, b * k)))) for a, b in puntos)
    return (sdk.Relleno(vertices, alfa=0.95, color=color), sdk.Polilinea(vertices, cerrada=True, ancho=1.5, color=color))


def _dibujos_distancia(direccion):
    def dibujos(punto, valores):
        m, k = _marco(punto, direccion(valores), valores), _px(valores)
        return (*_forma_plana(m, k, ((-9, -3), (9, -3), (9, 3), (-9, 3)), "acento"),
                *_forma_plana(m, k, ((9, -10), (9, 10), (22, 0)), "acento"),
                *_forma_plana(m, k, ((-9, -10), (-9, 10), (-22, 0)), "acento"))
    return dibujos


def _dibujos_cuenta(direccion):
    def dibujos(punto, valores):
        m, k = _marco(punto, direccion(valores), valores), _px(valores)
        return tuple(d for x in (-16, 1)
                     for d in _forma_plana(m, k, ((x, 13), (x + 7, 13), (x + 17, 0), (x + 7, -13), (x, -13), (x + 10, 0)),
                                           "ok"))
    return dibujos


def _asa(partes, dibujos, direccion, direccion_de=None):
    donde, mover = partes
    return sdk.AsaPropia("objetos", guia="recta", direccion=direccion, direccion_de=direccion_de,
                         donde=donde, mover=mover, dibujos=dibujos, agarre=24)


def _dir_2(_valores):
    return (0.0, 1.0, 0.0)


def _vista(valores, estado):
    """Guías (medida, círculo o ruta), copias fantasma hasta 60 y marcas.

    Nunca rompe la tarjeta: ante cualquier cálculo imposible devuelve ()."""
    def ev(v, tipo):
        if isinstance(v, bool) or v is None:
            return None
        if isinstance(v, (int, float)):
            return float(v)
        return None

    _ESCENA.update(_SIN_ESCENA)            # si la previa falla, las asas no usan la pieza de la anterior
    try:
        num = _evaluar_valores(valores, ev)
        calc = _calcular(num, estado)
    except Exception:
        return ()
    suprimidas = _suprimidas(valores.get("suprimidas"))
    dibujos = []
    original = calc["original"]
    centro0 = tuple(calc["centros"][original]) if original in calc["centros"] else None
    if centro0 is not None:
        cajas = [c for f in calc["formas"] if (c := geo.caja_envolvente(f[0])) is not None]
        if cajas:
            _ESCENA.update(c0=centro0, dirs=tuple(tuple(d) for d in calc["direcciones"]),
                           semi=tuple(max(max(abs(c[0][i] - centro0[i]), abs(c[1][i] - centro0[i])) for c in cajas)
                                      for i in range(3)),
                           lo=tuple(min(c[i] - centro0[i] for c in calc["centros"].values()) for i in range(3)),
                           hi=tuple(max(c[i] - centro0[i] for c in calc["centros"].values()) for i in range(3)))
    # guías: la dirección y la medida entre copias, el círculo del circular, la ruta
    if centro0 is not None and calc["direcciones"]:
        if num["patron"] == "circular" and calc["eje_circular"]:
            punto_eje, dir_eje = calc["eje_circular"]
            rel = _sub(centro0, punto_eje)
            centro_circ = _add(punto_eje, _mul(dir_eje, _dot(rel, dir_eje)))
            radio = _len(_sub(centro0, centro_circ))
            if radio > 1e-6:
                dibujos.append(sdk.Circunferencia(tuple(centro_circ), radio + 1.8 * max(_ESCENA["semi"][:2]),
                                                   normal=tuple(dir_eje),
                                                   color="guia"))
        elif num["patron"] == "trayectoria" and calc["ruta"] is not None:
            pts = calc["ruta"].puntos
            paso_pts = max(1, len(pts) // 200)
            dibujos.append(sdk.Polilinea(tuple(pts[::paso_pts]), ancho=2, color="acento"))
    # copias fantasma (hasta 60 formas; en patrones grandes, solo marcas)
    copias = [(pid, tr) for pid, tr in calc["posiciones"] if pid != original]
    total_formas = len(copias) * len(calc["formas"])
    if 0 < total_formas <= 60:
        for pid, transformacion in copias:
            for idx_f, (forma, _tipo, _nombre) in enumerate(calc["formas"]):
                try:
                    fantasma = sdk.fantasma(_aplicar(forma, transformacion, idx_f), 0.5)
                except Exception:
                    continue
                if pid in suprimidas:
                    dibujos.append(sdk.Fantasma(fantasma.triangulos, alfa=0.07, color="aviso"))
                else:
                    dibujos.append(sdk.Fantasma(fantasma.triangulos, alfa=0.32, color="acento"))
    else:
        activas = [tuple(c) for pid, c in calc["centros"].items()
                   if pid != original and pid not in suprimidas]
        apaga = [tuple(c) for pid, c in calc["centros"].items()
                 if pid != original and pid in suprimidas]
        if activas:
            dibujos.append(sdk.Marcas(tuple(activas[:1000]), tamano=10, color="ok"))
        if apaga:
            dibujos.append(sdk.Marcas(tuple(apaga[:1000]), tamano=10, color="aviso"))
        if centro0 is not None and len(copias) > 60:
            dibujos.append(sdk.Rotulo(tuple(_add(centro0, (0, 0, 10))),
                                       f"{len(copias)} copias: previa simplificada"[:60]))
    return tuple(dibujos)


# ------------------------------------------------------------------ suprimir con clic
_GESTOS = WeakKeyDictionary()


def _centros_desde_tarjeta(tarjeta, doc):
    """Centros de las copias desde los valores de la tarjeta abierta (sin ventana
    la previa dibujada puede no haber corrido: se recalcula acá)."""
    valores = tarjeta.valores

    def ev(v, tipo):
        if isinstance(v, bool) or v is None:
            return None
        if isinstance(v, (int, float)):
            return float(v)
        try:
            return float(doc.parametros.evaluar(v, tipo))
        except Exception:
            return None

    calc = _calcular(_evaluar_valores(valores, ev), doc.estado_final)
    return calc


def _entrada_en_caja(origen, direccion, caja):
    """Distancia a la que el rayo entra en la caja (mínimo, máximo), o None si no la toca."""
    entra, sale = 0.0, math.inf
    for o, d, lo, hi in zip(origen, direccion, *caja, strict=True):
        if abs(d) < 1e-12:
            if not lo <= o <= hi:
                return None
            continue
        a, b = sorted(((lo - o) / d, (hi - o) / d))
        entra, sale = max(entra, a), min(sale, b)
    return entra if entra <= sale else None


def _copia_bajo_rayo(calc, detalle):
    """La copia que se tocó: la primera cuya caja atraviesa el rayo (si delante está el original, ninguna) o, para las
    chicas, la del centro a menos de unos píxeles."""
    origen, direccion = detalle["rayo"]
    o = tuple(map(float, origen))
    d = _unit(tuple(map(float, direccion)))
    if d is None:
        return None
    esquinas = []
    for idx, (forma, _tipo, _nombre) in enumerate(calc["formas"]):
        caja = geo.caja_envolvente(forma)
        if caja is not None:
            esquinas.append((idx, [(x, y, z) for x in (caja[0][0], caja[1][0]) for y in (caja[0][1], caja[1][1])
                                   for z in (caja[0][2], caja[1][2])]))
    tol = max(1.0, 12.0 * float(detalle.get("mm_por_pixel", 1.0)))
    mejor, mejor_t, cerca, mejor_dist = None, math.inf, None, tol
    for pid, transformacion in calc["posiciones"]:
        for idx, puntos in esquinas:
            pts = puntos if pid == calc["original"] else [_centro_transformado(p, transformacion, idx) for p in puntos]
            t = _entrada_en_caja(o, d, [tuple(f(p[i] for p in pts) for i in range(3)) for f in (min, max)])
            if t is not None and t < mejor_t:
                mejor, mejor_t = pid, t
        if pid == calc["original"]:
            continue
        rel = _sub(calc["centros"][pid], o)
        t = _dot(rel, d)
        dist = _len(_sub(rel, _mul(d, t)))
        if t >= 0 and dist < mejor_dist:
            cerca, mejor_dist = pid, dist
    return cerca if cerca is not None else None if mejor == calc["original"] else mejor


def _alternar(tarjeta, pid):
    sup = _suprimidas(tarjeta.valores.get("suprimidas"))
    sup.symmetric_difference_update({pid})
    tarjeta.escribir(suprimidas=_clave_suprimidas(sup))


@plugin.evento("puntero")
def al_puntero(doc, detalle):
    tarjeta = detalle.get("tarjeta")
    if not tarjeta or tarjeta.comando != PatronPro.TIPO or detalle.get("donde") != "vista":
        return False
    tipo = detalle.get("tipo")
    if tipo == "cancelar":
        gesto = _GESTOS.pop(doc, None)
        if gesto:
            try:
                tarjeta.escribir(suprimidas=gesto["previo"])
            except ValueError:
                pass
            return True
        return False
    if tipo == "soltar":
        return _GESTOS.pop(doc, None) is not None
    if tipo == "arrastrar":
        gesto = _GESTOS.get(doc)
        if gesto is None:
            return False
        if "rayo" in detalle:      # los centros se calcularon una vez, al presionar
            pid = _copia_bajo_rayo(gesto["calc"], detalle)
            if pid is not None and pid not in gesto["hechos"]:
                gesto["hechos"].add(pid)
                try:
                    _alternar(tarjeta, pid)
                except ValueError:
                    pass
        return True
    if tipo != "presionar" or "rayo" not in detalle:
        return False
    try:
        calc = _centros_desde_tarjeta(tarjeta, doc)
    except Exception:
        return False
    pid = _copia_bajo_rayo(calc, detalle)
    if pid is None or detalle.get("boton") != "izquierdo":
        return False
    _GESTOS[doc] = {"previo": str(tarjeta.valores.get("suprimidas") or ""), "hechos": {pid}, "calc": calc}
    try:
        _alternar(tarjeta, pid)
    except ValueError:
        _GESTOS.pop(doc, None)
        return False
    return True


# ------------------------------------------------------------------ tarjeta
def _grupo_dir1(valores):
    """Encabezado de la primera dirección: en filas es «Dirección 1», en el resto «Repetición»."""
    return "Dirección 1" if valores.get("patron") == "rectangular" else "Repetición"


def _hint_sin_repeticion(clave):
    """Hint a la derecha del encabezado: «Sin repetición» cuando esa dirección tiene cantidad 1."""
    def _hint(valores):
        return "Sin repetición" if valores.get(clave) == 1 else ""
    return _hint


def _grupo_dir1_b(valores):
    """Encabezado del segundo patrón: «Dirección 1» en filas, «Repetición» en el resto."""
    return "Dirección 1" if valores.get("patron_b") == "rectangular" else "Repetición"


def _etiqueta_distancia_b(valores):
    return "Separación" if valores.get("patron_b") == "rectangular" else "Medida"


def _etiqueta_distancia(valores):
    """La Medida 1 se lee «Separación» en filas y «Medida» en círculo/trayectoria."""
    return "Separación" if valores.get("patron") == "rectangular" else "Medida"


def _hay_fila_2(valores):
    """La separación de la 2ª dirección solo aparece si hay una 2ª fila."""
    cantidad = valores.get("cantidad2")      # una cuenta escrita («n») cuenta como repetición
    return valores.get("patron") == "rectangular" and (isinstance(cantidad, str) or _numero(cantidad, 1) > 1)


def _bordes_visible(valores):
    """«Bordes» solo aparece en «En cara»: rectangular con una cara (plana o curva) como Referencia.
    `valores` llega como hits de la tarjeta, como refs ya guardadas o como params de API."""
    if valores.get("patron") != "rectangular":
        return False
    ref = valores.get("referencia")
    for cand in ref if isinstance(ref, (list, tuple)) else [ref]:
        if not isinstance(cand, dict):
            continue
        r = cand.get("ref", cand)
        if r.get("tipo") == "cara":
            return True
    return False


_CAMPOS = [
    # Una sola tarjeta, sin pasos: los 5 primeros a la vista (el camino corto) y el resto en «Más opciones».
    # Los parámetros profesionales sin campo (completo, invertir, orientacion, inicio, unir,
    # en, referencia2/3/4, cantidad4) siguen vivos por API/MCP y en los pasos ya creados.
    ("patron", "Patrón", "opciones", {"paso": "Patrón", 
        "opciones": {"rectangular": "Rectangular", "circular": "Circular", "trayectoria": "Trayectoria"},
        "iconos": {"rectangular": _ICO_RECTANGULAR, "circular": _ICO_CIRCULAR,
                   "trayectoria": _ICO_TRAYECTORIA},
        "ayuda": "Elegí cómo se reparten las copias."}),
    ("objetos", "Objetos", TIPO_OBJETOS, {"paso": "Patrón", 
        "ayuda": "Tocalos en el modelo: un clic toma la pieza entera (para una sola cara, mantené apretado "
                 "y elegila) o la construcción; o tocá un paso en el timeline (vale su resultado). Podés elegir varios. "
                 "Se copia el resultado geométrico de lo elegido."}),
    ("referencia", "Referencia", TIPO_REF_TARJETA, {"paso": "Patrón", 
        "opcional": True, "visible_si": {"patron": ["rectangular", "circular"]},
        "ayuda": "Un eje o arista recta marca la dirección (en el circular, el eje de giro); un plano acá reparte "
                 "sobre ese plano (1ª dirección su u, 2ª su v; Plano YZ va hacia +Y); un punto o un cuerpo, la "
                 "dirección desde la pieza hacia él. "
                 "Sin elegir, el rectangular va hacia +X. En rectangular, una cara elegida acá (plana, cilindro, cono, esfera o libre) es "
                 "el destino «En cara»; en el circular, una cara redonda marca el eje de giro. "
                 "En trayectoria este campo no va: la curva se elige en Trayectoria."}),
    ("trayectoria_ref", "Trayectoria", TIPO_TRAY, {"paso": "Patrón", 
        "visible_si": {"patron": ["trayectoria"]}, "opcional": True, "ampliar": "cadena", "lista": True, "a_la_vista": True,
        "ayuda": "Curvas o aristas de una cadena tangente; con un clic puede tomarse la cadena completa. "
                 "Se reparte por el largo real."}),
    ("cantidad", "Cantidad", "entero", {"paso": "Patrón", 
        "grupo": _grupo_dir1, "etiqueta_arriba": True, "al_lado": True,
        "minimo": 1, "maximo": 500, "expresion": True, "asa": _asa(_asa_cuenta("cantidad", "distancia", _dir_de_ref), _dibujos_cuenta(_dir_de_ref),
                    (1, 0, 0), "referencia"),
        "ayuda": "Cuenta el original. Arrastrá las puntas verdes del modelo para sumar o sacar copias. "
                 "Tocá una copia en el modelo para prenderla o apagarla."}),
    ("distancia", "Medida", "longitud", {"paso": "Patrón", "visible_si": {"patron": ["rectangular", "trayectoria"]},
        "etiqueta_arriba": True, "etiqueta_si": _etiqueta_distancia,
        "asa": _asa(_asa_distancia("cantidad", "distancia", _dir_de_ref), _dibujos_distancia(_dir_de_ref),
                    (1, 0, 0), "referencia"),
        "ayuda": "En rectangular y trayectoria, en mm (negativa invierte). En circular, usá el ángulo. "
                 "Arrastrá la flecha doble del modelo para separar las copias."}),
    ("modo", "Distancia", "opciones", {"paso": "Patrón", 
        "opciones": {"espaciado": "Entre copias", "extension": "Total"},
        "ayuda": "«Entre copias»: de una a la siguiente. «Total»: del principio al fin (la cantidad "
                 "incluye el original: 5 en 100 mm van cada 25 mm)."}),
    ("angulo", "Ángulo", "angulo", {"paso": "Patrón", 
        "etiqueta_arriba": True, "minimo": 0, "maximo": 360,
        "visible_si": {"patron": ["circular"]}, "asa": sdk.AnilloAngulo("referencia", eje="eje", minimo=1, maximo=360),
        "ayuda": "En «Entre copias» es el paso en grados; en «Total», la extensión. Va de 0° a 360°. "
                 "Arrastrá el anillo en el modelo para ajustar el ángulo."}),
    ("simetrico", "Simétrico", "casilla", {"paso": "Patrón", 
        "ayuda": "Reparte a ambos lados del original (con 5: 2 a cada lado)."}),
    ("bordes", "Bordes", "opciones", {"paso": "Patrón", 
        "visible_si": _bordes_visible,
        "opciones": {"dentro": "Dentro", "recortar": "Recortar", "libre": "Libre"},
        "ayuda": "Solo en «En cara» (elegí una cara como Referencia en rectangular): «Dentro», solo copias "
                 "completas adentro; «Recortar», contra el contorno real (respeta huecos; solo en caras planas); «Libre», también las de afuera."}),
    ("cantidad2", "Cantidad", "entero", {"paso": "Patrón", 
        "grupo": "Dirección 2", "grupo_hint": _hint_sin_repeticion("cantidad2"),
        "etiqueta_arriba": True, "al_lado": True,
        "minimo": 1, "maximo": 500, "expresion": True, "visible_si": {"patron": ["rectangular"]},
        "asa": _asa(_asa_cuenta("cantidad2", "distancia2", _dir_2, True), _dibujos_cuenta(_dir_2), (0, 1, 0)),
        "ayuda": "Segunda dirección (1 = sin repetir). Arrastrá sus puntas verdes para armar una grilla."}),
    ("distancia2", "Separación", "longitud", {"paso": "Patrón", "grupo": "Dirección 2", "etiqueta_arriba": True,
        "visible_si": _hay_fila_2,
        "asa": _asa(_asa_distancia("cantidad2", "distancia2", _dir_2, True), _dibujos_distancia(_dir_2), (0, 1, 0))}),
    ("cantidad3", "Cantidad", "entero", {"paso": "Patrón", 
        "grupo": "Dirección 3", "grupo_hint": _hint_sin_repeticion("cantidad3"),
        "etiqueta_arriba": True, "al_lado": True,
        "minimo": 1, "maximo": 500, "expresion": True, "visible_si": {"patron": ["rectangular"]}}),
    ("distancia3", "Separación", "longitud", {"paso": "Patrón", "grupo": "Dirección 3", "etiqueta_arriba": True,
                                             "visible_si": {"patron": ["rectangular"]}}),
    ("patron_b", "Segundo patrón", "opciones", {
        "paso": "Segundo patrón",
        "opciones": {"ninguno": "Ninguno", "rectangular": "Rectangular", "circular": "Circular",
                     "trayectoria": "Trayectoria"},
        "ayuda": "Un segundo patrón sobre las copias del primero (rectangular → circular, por ejemplo)."}),
    ("cantidad_b", "Cantidad", "entero", {
        "paso": "Segundo patrón", "grupo": _grupo_dir1_b, "etiqueta_arriba": True, "al_lado": True,
        "minimo": 1, "maximo": 500, "expresion": True, "visible_si": {"patron_b": ["rectangular", "circular", "trayectoria"]}}),
    ("distancia_b", "Medida", "longitud", {
        "paso": "Segundo patrón", "etiqueta_arriba": True, "etiqueta_si": _etiqueta_distancia_b,
        "visible_si": {"patron_b": ["rectangular", "trayectoria"]}}),
    ("angulo_b", "Ángulo", "angulo", {
        "paso": "Segundo patrón", "etiqueta_arriba": True,
        "visible_si": {"patron_b": ["circular"]},
        "ayuda": "El ángulo del segundo patrón circular (hasta 360°)."}),
    ("referencia_b", "Referencia", TIPO_REF, {
        "paso": "Segundo patrón", "opcional": True,
        "visible_si": {"patron_b": ["rectangular", "circular", "trayectoria"]},
        "ayuda": "La dirección (rectangular) o el eje de giro (circular) del segundo patrón; "
                 "en trayectoria combinada, la curva si no elegiste Trayectoria."}),
    ("trayectoria_ref_b", "Trayectoria", TIPO_TRAY, {
        "paso": "Segundo patrón", "visible_si": {"patron_b": ["trayectoria"]}, "opcional": True,
        "ampliar": "cadena", "lista": True,
        "ayuda": "Curvas o aristas del segundo patrón por trayectoria."}),
    ("modo_b", "Distancia", "opciones", {
        "paso": "Segundo patrón",
        "opciones": {"espaciado": "Entre copias", "extension": "Total"},
        "visible_si": {"patron_b": ["rectangular", "circular", "trayectoria"]}}),
    ("suprimidas", "Suprimidas", "texto", {"oculto": True}),
]

plugin.comando(PatronPro, _CAMPOS, icono=_ICO_RECTANGULAR,
               ayuda="Repite lo elegido en filas, en círculo o por una trayectoria, "
                     "en el espacio o sobre una cara. Tocá una copia para apagarla.",
               pestana="SÓLIDO", grupo="CREAR", contexto=(), vista=_vista)


# ------------------------------------------------------------------ herramienta para agentes (MCP y CLI)
Expr = float | str
_PATRONES = Literal["rectangular", "circular", "trayectoria"]


def _referencia(sesion, valor):
    """«X», «XY», «O», una referencia ya armada o un cuerpo por id o nombre."""
    if not isinstance(valor, str) or not valor:
        return valor or None
    tipo = {"X": "eje", "Y": "eje", "Z": "eje", "XY": "plano", "XZ": "plano", "YZ": "plano", "O": "punto"}.get(valor)
    return {"tipo": tipo, "id": valor} if tipo else {"tipo": "cuerpo", "cuerpo": sesion.cuerpo(valor).id}


@plugin.herramienta("pattern", "Patrones PRO: repite cuerpos, caras, construcción o pasos en filas (hasta dos direcciones), en "
                    "círculo o por una trayectoria. Es un solo paso del timeline.", modifica=True)
def pattern(sesion, objects: list, pattern: _PATRONES = "rectangular", count: int | str = 3, spacing: Expr = "20 mm",
            reference: dict | str = "", count2: int | str = 1, spacing2: Expr = "20 mm", angle: Expr = "360 deg",
            path: list | None = None, total_distance: bool = False, symmetric: bool = False, join: bool = False,
            suppressed: str = ""):
    """
    objects: qué se repite: ids o nombres de cuerpos, id de un paso («op3», repite lo que hizo) o referencias (caras, planos, ejes, puntos).
    pattern: «rectangular» (filas), «circular» (alrededor de un eje) o «trayectoria» (a lo largo de una curva).
    count: cantidad contando el original, en la primera dirección o en el círculo; número o cuenta con parámetros («n», «2*3»).
    spacing: separación entre copias en mm (rectangular y trayectoria).
    reference: rectangular, la dirección («X», «Y», un plano, una arista o una cara de destino); circular, el eje («Z»).
    count2: cantidad en la segunda dirección (1 = sin repetir; solo rectangular); número o cuenta.
    spacing2: separación de la segunda dirección en mm.
    angle: ángulo del patrón circular en grados: con total_distance es la extensión y sin él, el paso (360 = círculo completo).
    path: referencias a las curvas de boceto o aristas de la trayectoria.
    total_distance: la separación o el ángulo son del primero al último en vez de entre copias.
    symmetric: reparte a ambos lados del original.
    join: une las copias con la pieza original que tocan.
    suppressed: copias apagadas, separadas por coma («r_1_0_0_0», «c_2»).
    """
    objetos = [o if not isinstance(o, str) or re.fullmatch(r"op\d+", o) else sesion.cuerpo(o).id for o in objects]
    params = {"patron": pattern, "objetos": objetos, "referencia": _referencia(sesion, reference), "cantidad": count,
              "distancia": spacing, "cantidad2": count2, "distancia2": spacing2, "angulo": angle,
              "trayectoria_ref": path or [], "modo": "extension" if total_distance else "espaciado",
              "simetrico": symmetric, "unir": join, "suprimidas": suppressed}
    return sdk.llamar(sesion, "run_operation", {"type": PatronPro.TIPO, "params": params})
