"""Plugin de ejemplo «torsion» (SDK 1.15): una extrusión que gira mientras sube, calculada por un motor externo.

Acá está solo la tarjeta. La geometría la hace el paquete «motor_torsion» (.omplugin), escrito en Rust
(../rust) o en Python (../python): los dos leen el mismo pedido y devuelven lo mismo (docs/plugins/README.md)."""
from omnicad import sdk

plugin = sdk.Plugin(1, sdk_minimo="1.15", descripcion="Extruye caras planas girándolas; calcula un motor externo.")


@plugin.operacion
class ExtrusionTorcida(sdk.OperacionMotor):
    """Levanta perfiles de boceto o caras planas girándolos a la vez. En Fusion: Crear › Extruir con torsión no existe.

    Por MCP y CLI, run_operation recibe las caras como [{"sketch": "Boceto1", "profile": 0}]. El resultado es una
    malla. Necesita el paquete «motor_torsion» instalado y autorizado."""
    TIPO = "plugin_torsion__extrusion_v1"
    ETIQUETA, ICONO = "Extrusión torcida", "T"
    PARAMS = {"caras": [], "altura": "30 mm", "giro": "90 deg"}
    EXPRESIONES = ("altura", "giro")
    MOTOR = ("motor_torsion", "calcular")


plugin.comando(ExtrusionTorcida, [
    ("caras", "Caras", ("perfiles", "caras_planas"), {"ayuda": "Perfiles de boceto o caras planas."}),
    ("altura", "Altura", "longitud", {"asa": sdk.Flecha("caras")}),
    ("giro", "Giro", "angulo", {"asa": sdk.Angulo("caras", minimo=-720.0, maximo=720.0),
                                "ayuda": "Cuánto gira la punta respecto de la base."}),
], icono="extruir", ayuda="Extruye girando: calcula un motor externo.",
   pestana="SÓLIDO", grupo="CREAR", contexto=("perfil",))
