"""B-2093: un rótulo de plugin de más de 60 letras se acorta al pintarlo; antes daba error y se perdía la vista previa."""
from omnicad import sdk, sdk_vista


def test_un_rotulo_largo_se_acorta_y_el_resto_se_sigue_dibujando():
    largo = "Ancho útil del soporte " * 5
    dibujos = [sdk.Medida((0, 0, 0), (10, 0, 0), texto=largo), sdk.Rotulo((0, 0, 0), largo), sdk.Rotulo((1, 0, 0), "x" * 60)]
    capas, rotulos = sdk_vista.primitivas(dibujos)
    assert capas and [len(r[1]) for r in rotulos] == [60, 60, 60]
    assert rotulos[0][1] == largo[:59] + "…" and rotulos[2][1] == "x" * 60
