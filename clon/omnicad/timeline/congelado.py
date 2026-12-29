"""P-404: lo que un paso de plugin hizo fuera de los cuerpos (planos, ejes, bocetos, componentes…), como JSON para el
proyecto y de vuelta, sin el plugin. La receta es un archivo ajeno: solo se rehacen los tipos de esta lista."""
import numpy as np

from ..nucleo import consultas
from ..nucleo import geometria as geo
from ..nucleo.malla import Malla
from ..nucleo.perfiles import detectar_boceto
from ..restricciones import Boceto
from ..restricciones.boceto3d import Resultado3D
from ..restricciones.solver import ResultadoSolver

# Atributos de `EstadoModelo` que se guardan además de los cuerpos: diccionarios, salvo los grupos rígidos (lista).
ATRIBUTOS = ("bocetos", "planos", "ejes", "puntos", "medidas", "componentes", "uniones", "grupos_rigidos", "vinculos",
             "lienzos", "recortes", "roscas")


def empacar(v, forma_a_dict):
    """`v` como JSON; TypeError si tiene algo que no se sabe rehacer."""
    from .operaciones import BocetoResuelto

    def e(x):
        return empacar(x, forma_a_dict)

    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, list):
        return [e(x) for x in v]
    if isinstance(v, tuple):
        return {"~t": [e(x) for x in v]}
    if isinstance(v, dict) and all(isinstance(k, str) and not k.startswith("~") for k in v):
        return {k: e(x) for k, x in v.items()}
    if isinstance(v, np.ndarray) and v.dtype.kind in "fiub":
        return {"~np": v.tolist(), "~d": v.dtype.str}
    if type(v) is geo.Plano:
        return {"~plano": [v.origen.tolist(), v.normal.tolist(), v.u.tolist(), v.nombre]}
    if type(v) is BocetoResuelto:
        s, s3 = v.solver, v.solver3d
        return {"~boceto": {
            "op_id": v.op_id, "nombre": v.nombre, "boceto": v.boceto.a_dict(), "plano": e(v.plano),
            "solver": e([s.estado, s.gdl, s.residuo_max, s.mensaje, sorted(s.determinadas, key=repr)]),
            "solver3d": None if s3 is None else e([s3.ok, s3.gdl, s3.mensaje]), "envuelto": e(v.envuelto),
            "cara": e(v.cara_hoja)}}
    if isinstance(v, Malla) or consultas.es_forma(v):
        return {"~forma": forma_a_dict(v)}
    raise TypeError(type(v).__name__)


def desempacar(d, forma_de):
    """Inverso de `empacar`; `forma_de` rehace el dict de una forma o malla."""
    from .operaciones import BocetoResuelto

    def u(x):
        return desempacar(x, forma_de)

    if isinstance(d, list):
        return [u(x) for x in d]
    if not isinstance(d, dict):
        return d
    if "~t" in d:
        return tuple(u(x) for x in d["~t"])
    if "~np" in d:
        tipo = np.dtype(d["~d"])
        if tipo.kind not in "fiub":
            raise TypeError("tipo")
        return np.array(d["~np"], tipo)
    if "~plano" in d:
        return geo.Plano.desde_marco(*d["~plano"])
    if "~forma" in d:
        return forma_de(d["~forma"])
    if "~boceto" in d:
        b = d["~boceto"]
        boceto, plano = Boceto.desde_dict(b["boceto"]), u(b["plano"])
        br = BocetoResuelto(b["op_id"], b["nombre"], boceto, plano, detectar_boceto(boceto, plano),
                            ResultadoSolver(*u(b["solver"])))
        br.envuelto = u(b.get("envuelto"))        # `get`: fotos anteriores sin la clave
        if br.envuelto and b.get("cara"):         # la hoja sale de la cara guardada, no de la del cuerpo ya cambiado
            try:
                br.poner_hoja(u(b["cara"]))
            except Exception:  # noqa: BLE001 — archivo ajeno: se pierde la hoja, no el paso (lo avisa `OpCongelada`)
                pass
        if b["solver3d"] is not None:
            br.solver3d = Resultado3D(*u(b["solver3d"]))
        return br
    return {k: u(x) for k, x in d.items()}
