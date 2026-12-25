"""B-2107: un aviso flotante que sale en Inicio se ve ahí, no se apaga solo y acompaña al primer diseño."""
from test_sdk_campos import ventana  # noqa: F401 (es el fixture)


def test_en_inicio_queda_y_pasa_al_diseno(ventana):  # noqa: F811
    ventana.mostrar_inicio()
    ventana.aviso_flotante("No cargó «roto»: ver Archivo › Administrar plugins", detalle="roto: falta algo")
    ventana.aviso_flotante("Tu placa de video no mostraba la ventana.")
    aviso = ventana._aviso_inicio
    assert aviso.isVisible() and not aviso._t.isActive() and not ventana.area.toast.isVisible()
    assert "roto: falta algo" in aviso._detalle and "placa" in aviso._detalle
    ventana._volver_al_diseno()
    toast = ventana.area.toast
    assert aviso.isHidden() and toast.isVisible() and toast.texto.text() == "Tu placa de video no mostraba la ventana."
    assert "roto: falta algo" in toast._detalle


def test_cerrado_en_inicio_no_vuelve(ventana):  # noqa: F811
    ventana.mostrar_inicio()
    ventana.aviso_flotante("Algo pasó")
    ventana._aviso_inicio.hide()
    ventana._volver_al_diseno()
    assert not ventana.area.toast.isVisible()


def test_en_un_diseno_se_apaga_solo_como_siempre(ventana):  # noqa: F811
    ventana.aviso_flotante("Algo pasó")
    assert ventana.area.toast.isVisible() and ventana.area.toast._t.isActive()
