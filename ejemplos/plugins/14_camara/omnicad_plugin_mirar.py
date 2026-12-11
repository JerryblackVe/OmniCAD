"""Plugin de ejemplo «mirar»: orienta la vista a la cara elegida con las herramientas de cámara
(docs/plugins/README.md › «Cámara y navegación»)."""
from omnicad import sdk

plugin = sdk.Plugin(1, sdk_minimo="1.21", descripcion="Pone de frente la cara que elijas.")


@plugin.accion("de_frente", "Mirar de frente", [("cara", "Cara", "plano")], icono="plano",
               ayuda="Elegí una cara plana: la vista gira hasta verla de frente.")
def de_frente(sesion, valores):
    """Solo cambia la cámara: ni pasos en el timeline ni nada que deshacer."""
    return sdk.llamar(sesion, "look_at_face", {"face": valores["cara"]})
