# -*- coding: utf-8 -*-
"""Auditoría de UX de las tarjetas (docs/protocolo_ux.md): arma cada comando de `CATALOGO` en una ventana sin pantalla y
lista las tarjetas que (a) pasan de 5 campos a la vista (UX-5), (b) dejan Aceptar activo con una selección obligatoria
vacía (UX-7), (c) muestran un mensaje de más de 1 renglón o de más de 60 caracteres (UX-9) o (d) muestran un código
(color #rrggbb, 0x…, nombre_con_guion_bajo) a la persona (UX-1) o (e) abren un cuadro aparte además de la tarjeta (UX-4).

Uso, desde `clon/`:  PYTHONPATH=. QT_QPA_PLATFORM=offscreen .venv/bin/python ../scripts/auditoria_tarjetas.py [clave ...]
Sin claves recorre todo el catálogo. Sale con 0 siempre: es un informe (`--markdown` lo deja listo para el seguimiento).
"""
import re
import sys
import tempfile
import time

TOPE_CAMPOS = 5            # UX-5
TOPE_MENSAJE = 60          # UX-9
TAMANO = (1400, 900)       # ventana en la que se arman las tarjetas
_CODIGO = re.compile(r"#[0-9a-fA-F]{6}\b|\b0x[0-9a-fA-F]+\b|\b[a-z]+_[a-z0-9_]+\b")


def _codigos(*textos):
    return sorted({m for t in textos if t for m in _CODIGO.findall(str(t))})


PAUSA = 0.02       # segundos entre vueltas de eventos al abrir cada tarjeta; el test de VENT-24 la pone en 0


def medir(panel):
    """Lo que dice cada regla de una tarjeta ya armada. Devuelve {'campos': [...], 'aceptar_sin_datos': [...],
    'mensaje': str, 'codigos': [...]}."""
    from omnicad.ui.comando import Info, Seleccion, _cuantos
    visibles = [c for c in panel.campos if not isinstance(c, Info) and not getattr(c, "oculta", False)
                and not getattr(c, "es_accion", False) and panel._a_la_vista(c)]
    sin_datos = []
    if panel.boton_ok.isEnabled() and panel.comando.TEXTO_ACEPTAR != "Cerrar":     # «Cerrar» no necesita datos
        sin_datos = [c.clave for c in visibles if isinstance(c, Seleccion) and c.minimo >= 1
                     and _cuantos(panel.valores.get(c.clave)) < c.minimo]
    mensaje = panel.mensaje.text()
    textos = [c.etiqueta for c in visibles] + [mensaje]
    return {"campos": [c.clave for c in visibles], "aceptar_sin_datos": sin_datos, "mensaje": mensaje,
            "codigos": _codigos(*textos)}


def violaciones(m):
    """Las reglas que rompe una medición `medir`: lista de (letra, texto corto)."""
    v = []
    if len(m["campos"]) > TOPE_CAMPOS:
        v.append(("a", f"{len(m['campos'])} campos a la vista (tope {TOPE_CAMPOS}): {', '.join(m['campos'])}"))
    if m["aceptar_sin_datos"]:
        v.append(("b", f"Aceptar activo sin elegir: {', '.join(m['aceptar_sin_datos'])}"))
    if "\n" in m["mensaje"] or len(m["mensaje"]) > TOPE_MENSAJE:
        v.append(("c", f"mensaje de {len(m['mensaje'])} caracteres: «{m['mensaje'][:70]}»"))
    if m["codigos"]:
        v.append(("d", f"códigos a la vista: {', '.join(m['codigos'])}"))
    return v


def _documento_con_malla_y_ensamble():
    """Documento de prueba para los comandos que piden malla (MALLA), componentes (ENSAMBLAR) o dos uniones."""
    from omnicad import api
    s = api.Sesion()

    def llamar(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], (nombre, r)
        return r["result"]
    ids = [llamar("create_box", length=50, width=50, height=10, x=x)["bodies_created"][0]["id"] for x in (0, 100, 200)]
    for i, nombre in enumerate(("Base", "Brazo", "Pieza")):
        llamar("create_component", bodies=[ids[i]], name=nombre, grounded=i == 0)
    llamar("create_joint", origin1="<Z", body1=ids[1], origin2=">Z", body2=ids[0], joint_type="revolute", name="U1")
    llamar("create_joint", origin1="<Z", body1=ids[2], origin2=">Z", body2=ids[1], joint_type="revolute", name="U2")
    llamar("tessellate", bodies=[ids[0]], keep_original=True)
    return s.doc


def _en_boceto(ventana):
    """Abre un boceto en la ventana (para los comandos que solo andan con un boceto abierto)."""
    from omnicad import api
    s = api.Sesion(ventana.doc)
    r = api.llamar(s, "sketch_from_spec", {"name": "BocetoAuditoria", "entities": [
        {"type": "rectangle", "corner1": [0, 0], "corner2": [10, 10]}]})
    assert r["ok"], r
    ventana.editar_operacion(s.paso("BocetoAuditoria").id)


def auditar(claves=None):
    """{clave: {'violaciones': [...], 'error': str | None}} de cada comando pedido (todos si no se piden). Los que no
    abren con el ejemplo se reintentan con un documento de malla y ensamble y, los de boceto, con un boceto abierto."""
    res = _auditar(claves, None)
    for contexto in (_documento_con_malla_y_ensamble, _en_boceto):
        pend = [k for k, r in res.items() if r["error"] == "no abrió tarjeta"]
        if pend:
            res.update(_auditar(pend, contexto))
    return res


def _auditar(claves, contexto):
    from PySide6.QtCore import QSettings, QTimer
    from PySide6.QtWidgets import QApplication

    from omnicad.ejemplo import crear_documento_ejemplo
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication([])
    carpeta = tempfile.mkdtemp()
    doc = contexto() if contexto is not None and contexto is not _en_boceto else crear_documento_ejemplo()
    ventana = VentanaPrincipal(doc, prefs=Preferencias(QSettings(carpeta + "/p.ini", QSettings.IniFormat)))
    ventana.resize(*TAMANO)
    ventana.show()
    if contexto is _en_boceto:
        contexto(ventana)
    resultado = {}
    modales = []

    def cerrar_modal():       # un comando que abre un cuadro modal (archivo, aviso) bloquearía el recorrido
        w = app.activeModalWidget()
        if w is not None:
            modales.append(type(w).__name__)
            w.close()

    vigia = QTimer(interval=1500)
    vigia.timeout.connect(cerrar_modal)
    vigia.start()
    for clave in claves or sorted(CATALOGO):
        modales.clear()
        print(f"… {clave}", file=sys.stderr, flush=True)
        try:
            ventana.ejecutar_comando(CATALOGO[clave]())
            for _ in range(15):
                app.processEvents()
                time.sleep(PAUSA)
            panel = ventana.panel
            if panel is None:
                resultado[clave] = {"violaciones": [], "error": "no abrió tarjeta"}
                continue
            resultado[clave] = {"violaciones": violaciones(medir(panel)), "error": None}
            if modales:
                resultado[clave]["violaciones"].append(("e", f"abrió un cuadro aparte: {', '.join(modales)}"))
            panel.cancelar()
        except Exception as e:  # noqa: BLE001 — un comando que no se arma se informa y sigue el recorrido
            resultado[clave] = {"violaciones": [], "error": f"{type(e).__name__}: {e}"[:120]}
            try:
                if ventana.panel is not None:
                    ventana.panel.cancelar()
            except Exception:  # noqa: BLE001
                pass
        app.processEvents()
    vigia.stop()
    ventana.doc.modificado = False       # cerrar sin preguntar si se guarda
    ventana.close()
    app.processEvents()
    return resultado


def main(argv):
    markdown = "--markdown" in argv
    claves = [a for a in argv if not a.startswith("--")] or None
    res = auditar(claves)
    for clave, r in res.items():
        for letra, texto in r["violaciones"]:
            print(f"{clave}\t({letra})\t{texto}")
        if r["error"]:
            print(f"{clave}\t(!)\t{r['error']}")
    malos = sum(bool(r["violaciones"]) for r in res.values())
    print(f"\n{len(res)} tarjetas, {malos} con violaciones, {sum(bool(r['error']) for r in res.values())} que no se armaron.",
          file=sys.stderr)
    if markdown:
        print("\n(markdown: copiar las líneas de arriba a una fila por comando o familia en docs/seguimiento/bugs.md)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
