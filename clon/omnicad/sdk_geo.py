"""P-501 · Parte de `sdk.geo` que no vive en el núcleo: una cara plana desde puntos y arcos, y chaflán y empalme sobre una
forma suelta (sin timeline ni boceto). Sin Qt."""
from .nucleo import geometria as geo, referencias
from .nucleo.contornos import cara_plana  # noqa: F401  (sdk.geo la expone)
from .nucleo import solidos_modificar as modificar


def _aristas(forma, aristas):
    """Las aristas de la forma que elige `aristas`: None son todas, un texto es un selector de `find_edges`."""
    if aristas is None:
        return referencias.subformas(forma, "arista")
    if not isinstance(aristas, str):
        raise geo.ErrorGeometria("«aristas» es None (todas) o un selector de texto, p. ej. «|Z» o «<Z».")
    from .api import selectores as sl
    from .api.errores import ErrorAPI
    try:
        return [e.sub for e in sl.evaluar(aristas, sl.listar(forma, "arista"), "arista")]
    except ErrorAPI as e:
        raise geo.ErrorGeometria(getattr(e, "mensaje", str(e))) from e


def chaflan(forma, distancia, aristas=None):
    """Chaflán de distancia igual en las aristas elegidas de una forma (Modificar › Chaflán de Fusion).
    aristas: None (todas) o un selector de `find_edges`, p. ej. «|Z» o «<Z». Falla con un mensaje claro si la distancia no entra."""
    return modificar.chaflan(forma, [{"aristas": _aristas(forma, aristas), "distancia": float(distancia)}])


def empalme(forma, radio, aristas=None):
    """Empalme de radio constante en las aristas elegidas de una forma (Modificar › Empalme de Fusion).
    aristas: None (todas) o un selector de `find_edges`, p. ej. «|Z» o «<Z»."""
    return modificar.empalme(forma, [{"aristas": _aristas(forma, aristas), "radio": float(radio)}])
