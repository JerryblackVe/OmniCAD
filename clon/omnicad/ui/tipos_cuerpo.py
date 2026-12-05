"""Tipo visual de los cuerpos, compartido por el navegador y las tarjetas."""
from weakref import WeakKeyDictionary


ICONOS_CUERPO = {"solido": "cuerpo", "superficie": "cuerpo_superficie", "malla": "cuerpo_malla"}
_CIERRES = WeakKeyDictionary()


def icono_cuerpo(tipo):
    return ICONOS_CUERPO.get(tipo, "cuerpo")


def _superficie_cerrada(forma):
    """Una superficie sin bordes libres; no implica que se pueda convertir en sólido."""
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS_Shell

    cascarones = TopExp_Explorer(forma, TopAbs_SHELL)
    tiene_caras = False
    while cascarones.More():
        cascaron = cascarones.Current()
        if not TopExp_Explorer(cascaron, TopAbs_FACE).More() or not BRep_Tool.IsClosed_s(cascaron):
            return False
        tiene_caras = True
        cascarones.Next()
    # Una esfera puede ser una cara suelta, no un cascarón.
    caras = TopExp_Explorer(forma, TopAbs_FACE, TopAbs_SHELL)
    constructor = BRep_Builder()
    while caras.More():
        cascaron = TopoDS_Shell()
        constructor.MakeShell(cascaron)
        constructor.Add(cascaron, caras.Current())
        if not BRep_Tool.IsClosed_s(cascaron):
            return False
        tiene_caras = True
        caras.Next()
    return tiene_caras


def superficie_cerrada(forma):
    """Calcula una vez por forma viva; reemplazar la forma invalida el dato."""
    try:
        return _CIERRES[forma]
    except KeyError:
        pass
    except TypeError:
        return _superficie_cerrada(forma)
    cerrado = _superficie_cerrada(forma)
    try:
        _CIERRES[forma] = cerrado
    except TypeError:
        pass
    return cerrado


def detalle_cuerpo(cuerpo):
    if cuerpo.tipo == "superficie":
        return "Superficie cerrada" if superficie_cerrada(cuerpo.forma) else "Superficie abierta"
    if cuerpo.tipo == "malla":
        n = len(cuerpo.forma.caras)
        return f"Malla · {n} {'triángulo' if n == 1 else 'triángulos'}"
    return "Cuerpo sólido" if cuerpo.tipo == "solido" else "Cuerpo"
