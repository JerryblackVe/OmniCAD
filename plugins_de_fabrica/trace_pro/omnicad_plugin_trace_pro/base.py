"""Base compartida del motor: error, umbrales de ajuste y formato de puntos."""
from dataclasses import dataclass, replace


class ErrorTrazado(ValueError):
    """Error de trazado con mensaje de una línea para la persona."""


def _una_linea(texto):
    return " ".join(str(texto).split())[:300]


@dataclass(frozen=True)
class Umbrales:
    """Todos los cortes del ajuste, derivados de la tolerancia de la calidad en un solo lugar."""
    tol: float
    tol_linea: float
    tol_arco: float
    tol_tangencia: float
    tol_spline: float
    hueco_arco: float = 50.0
    barrido_min: float = 15.0
    barrido_min_ext: float = 5.0
    factor_arco: float = 1.25
    ventana: float = 0.0
    angulo_esquina: float = 55.0
    grupo_esquina: float = 1.5
    cobertura_circulo: float = 330.0
    tope_esquina: float = 0.0
    tope_tangente: float = 0.0
    recorte_pca: float = 0.12
    acept_frac: float = 0.6
    acept_max: int = 10
    acept_peso: float = 0.3
    giro_suave: float = 2.0       # grados: una unión interna que gira más quiebra la curva…
    giro_poligono: float = 20.0   # …salvo recta-recta desde acá (esquina de polígono de verdad)

    def mas_fino(self, escala):
        """Los mismos cortes con las tolerancias del ajuste multiplicadas por `escala` (las esquinas se buscan igual)."""
        return replace(self, tol_linea=self.tol_linea * escala, tol_arco=self.tol_arco * escala,
                       tol_tangencia=self.tol_tangencia * escala, tol_spline=self.tol_spline * escala)

    @classmethod
    def desde_tol(cls, tol):
        return cls(tol=tol, tol_linea=2.0 * tol, tol_arco=1.6 * tol, tol_tangencia=3.0 * tol,
                   tol_spline=0.35 * tol,
                   ventana=3.0 * tol, tope_esquina=max(1.5, 15 * tol), tope_tangente=max(3.0, 30 * tol))


def _pt(p):
    return [round(float(p[0]), 5), round(float(p[1]), 5)]
