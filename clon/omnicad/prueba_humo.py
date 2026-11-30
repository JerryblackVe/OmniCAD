# -*- coding: utf-8 -*-
"""
Prueba de humo de la aplicación completa CON interfaz (sin intervención humana).

Abre la ventana real, carga el ejemplo y prueba la interfaz estilo Fusion: cinta, navegador, ViewCube,
barra de navegación (estilos, entornos, efectos, cámara, órbita, vistas múltiples), timeline,
preferencias y panel de datos. Crea un boceto DENTRO de la vista 3D como en Fusion (elegir el plano
con un clic, dibujar con clics simulados, cota con la entrada en pantalla, entrada dinámica, arco
tangente arrastrando, terminar), lo extruye, cambia un parámetro, edita el boceto (vista retrocedida),
mueve el marcador, guarda, exporta STL/OBJ/STEP, vuelve a abrir y comprueba que el visor dibuja.
Las preferencias van a un .ini temporal: la prueba no toca la configuración del usuario.
Devuelve 0 si todo pasa. Uso:  python OmniCAD.py --prueba-humo
"""
import os
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QWidget

from .io_archivos import exportar as ex
from .io_archivos import proyecto
from .nucleo import geometria as geo
from .timeline.operaciones import OpBoceto, OpExtrusion, OpPlano
from .ui import temas
from .ui.panel_timeline import MARCADOR
from .ui.preferencias import DialogoPreferencias, Preferencias
from .ui.ventana import VentanaPrincipal


class _Registro:
    def __init__(self):
        self.fallas = 0

    def check(self, condicion, texto):
        print(("OK    " if condicion else "FALLA ") + texto, flush=True)
        if not condicion:
            self.fallas += 1


def _colores_distintos(img, paso=7):
    vistos = set()
    for x in range(0, img.width(), paso):
        for y in range(0, img.height(), paso):
            vistos.add(img.pixel(x, y))
    return len(vistos)


def _pixeles_distintos(a, b, paso=3):
    """Cuántos píxeles (muestreados cada `paso`) difieren bastante entre dos capturas de la misma vista."""
    n = 0
    for x in range(0, a.width(), paso):
        for y in range(0, a.height(), paso):
            p, q = a.pixelColor(x, y), b.pixelColor(x, y)
            n += abs(p.red() - q.red()) + abs(p.green() - q.green()) + abs(p.blue() - q.blue()) > 24
    return n


def _interfaz(v, r):
    cinta = v.cinta
    r.check([b.text() for b in cinta.pestanas] == ["SÓLIDO", "SUPERFICIE", "MALLA", "CHAPA", "PLÁSTICO", "ADMINISTRAR",
                                                   "UTILIDADES"], "Cinta: las 7 pestañas de Fusion")
    r.check(all(not a.isEnabled() for a in cinta.no_disponibles), "Cinta: lo no implementado aparece grisado (sin botones muertos)")
    menu_crear = cinta.pila.widget(0).findChildren(__import__("PySide6.QtWidgets", fromlist=["QMenu"]).QMenu)[0]
    activos = [a.text().split("	")[0] for a in menu_crear.actions() if a.isEnabled() and a.text() and a.menu() is None]
    reales = {a.text().split("	")[0] for a in v.acciones.values()}
    r.check({"Crear boceto", "Extruir", "Revolución", "Prisma rectangular"} <= set(activos) <= reales,
            f"CREAR ▾ habilita solo comandos reales: {activos}")
    for i in range(len(cinta.pestanas)):
        cinta.pestanas[i].click()
    r.check(cinta.pestana_actual() == "UTILIDADES", "Las pestañas cambian el contenido de la cinta")
    cinta.pestanas[0].click()
    _tecla_s(v, v.visor)
    caja = v.caja
    fijados = [caja.atajos.item(i).text() for i in range(caja.atajos.count())] if caja else []
    r.check(caja is not None and caja.isVisible() and caja.titulo.text() == "ATAJOS DE DISEÑO"
            and fijados == ["Extruir", "Empalme"], f"Tecla S: caja de herramientas con los atajos de diseño {fijados}")
    QTest.keyClick(caja.campo, Qt.Key_Escape)
    r.check(not caja.isVisible(), "Esc cierra la caja de herramientas")

    # Navegador: ojo de un cuerpo y de la carpeta Origen
    nav, cuerpo = v.navegador, next(iter(v.doc.estado_final.cuerpos))
    r.check(nav.item(cuerpo) is not None and nav.item("__origen__") is not None, "Navegador: cuerpos, bocetos y origen")
    antes = len(v.visor._mallas)
    nav.ojo.emit(cuerpo)
    r.check(len(v.visor._mallas) == antes - 1, "Navegador: el ojo oculta el cuerpo en el visor")
    nav.ojo.emit(cuerpo)
    nav.ojo.emit("__origen__")
    r.check(v.visor.config.origen.get("xy") and nav.item("__xy__") is not None,
            "Navegador: el ojo de Origen muestra O, X, Y, Z, XY, XZ, YZ")
    nav.ojo.emit("__xy__")
    r.check(not v.visor.config.origen.get("xy") and v.visor.config.origen.get("xz"),
            "Navegador: cada elemento del origen tiene su propio ojo")
    nav.ojo.emit("__xy__")
    nav.ojo.emit("__origen__")

    # ViewCube: clic en la cara SUPERIOR
    QTest.qWait(50)
    cubo = v.area.viewcube
    cubo.repaint()
    cara = next(((poli, d) for poli, d in cubo._zonas if d == (0, 0, 1)), None)      # el centro de la cara SUPERIOR
    if cara:
        c = cara[0].boundingRect().center()
        QTest.mouseClick(cubo, Qt.LeftButton, Qt.NoModifier, QPoint(int(c.x()), int(c.y())))
    r.check(cara is not None and v.visor.elevacion > 89, "ViewCube: clic en SUPERIOR pone la vista de arriba")
    QTest.mouseClick(cubo, Qt.LeftButton, Qt.NoModifier, QPoint(8, 8))
    r.check(abs(v.visor.elevacion - 35.264) < 0.01, "ViewCube: la casita vuelve a la vista inicial")

    # Barra de navegación: modo órbita con el botón izquierdo y Esc para salir
    v.barra_nav.modos["encuadre"].trigger()
    objetivo = v.visor.objetivo.copy()
    centro = v.visor.rect().center()
    _presionar(v.visor, centro, Qt.LeftButton)
    _mover(v.visor, centro + QPoint(40, 0), Qt.LeftButton)
    _soltar(v.visor, centro + QPoint(40, 0), Qt.LeftButton)
    r.check(v.visor.modo == "encuadre" and (v.visor.objetivo != objetivo).any(), "Barra de navegación: modo encuadre")
    QTest.keyClick(v.visor, Qt.Key_Escape)
    r.check(v.visor.modo is None and not v.barra_nav.modos["encuadre"].isChecked(), "Esc sale del modo y destilda el botón")
    for estilo in ("sombreado", "sombreado_ocultas", "alambrico", "alambrico_ocultas", "alambrico_visibles"):
        v.barra_nav.estilos[estilo].trigger()
        QTest.qWait(30)
        r.check(v.visor.config.estilo_visual == estilo and _colores_distintos(v.visor.grabFramebuffer()) > 20,
                f"Estilo visual «{estilo}» dibuja")
    v.barra_nav.estilos["sombreado_aristas"].trigger()
    v.cambiar_vista("entorno", "cielo_oscuro")
    r.check(v.visor.config.entorno == "cielo_oscuro" and v.prefs["vista/entorno"] == "cielo_oscuro",
            "Entorno «Cielo oscuro» (se guarda en las preferencias)")
    v.cambiar_vista("entorno", "tema")
    v.cambiar_vista("preset", "calidad")
    ef = v.visor.config.efectos
    QTest.qWait(30)
    r.check(ef["suelo"] and ef["sombra_suelo"] and ef["aa"] and _colores_distintos(v.visor.grabFramebuffer()) > 50,
            "Valor predefinido «Calidad»: plano y sombra en el suelo, anti-aliasing")
    v.cambiar_vista("preset", "rendimiento")
    r.check(not v.visor.config.efectos["aa"] and not v.visor.config.efectos["suelo"], "«Rendimiento» apaga los efectos")
    v.cambiar_vista("efecto:aa", True)
    r.check(v.prefs["graficos/preset"] == "personalizar", "Tocar un efecto pasa el valor predefinido a «Personalizar»")
    v.cambiar_vista("efecto:reflejo", True)
    QTest.qWait(30)
    r.check(_colores_distintos(v.visor.grabFramebuffer()) > 50, "Reflejo en el suelo dibuja")
    v.cambiar_vista("efecto:reflejo", False)

    # F16: iluminación de tres puntos (Preferencias › Gráficos) e indicador del centro de giro al orbitar
    v.visor.vista("iso")
    QTest.qWait(50)
    una = v.visor.grabFramebuffer()
    v.prefs["graficos/luces"] = "tres"
    v.aplicar_preferencias()
    QTest.qWait(50)
    r.check(v.visor.config.luces == "tres" and _pixeles_distintos(una, v.visor.grabFramebuffer()) > 100,
            "F16: la iluminación de tres puntos cambia la vista")
    v.prefs["graficos/luces"] = "una"
    v.aplicar_preferencias()
    centro = v.visor.rect().center()
    QTest.qWait(50)
    quieta = v.visor.grabFramebuffer()
    _presionar(v.visor, centro, Qt.MiddleButton, Qt.ShiftModifier)        # Mayús + medio = órbita (esquema Fusion)
    QTest.qWait(50)
    r.check(v.visor.mostrando_centro_giro() and _pixeles_distintos(quieta, v.visor.grabFramebuffer(), 1) > 10,
            "F16: el centro de giro se dibuja mientras se orbita")
    _soltar(v.visor, centro, Qt.MiddleButton, Qt.ShiftModifier)
    QTest.qWait(50)
    r.check(not v.visor.mostrando_centro_giro() and _pixeles_distintos(quieta, v.visor.grabFramebuffer(), 1) == 0,
            "F16: el centro de giro se oculta al soltar")

    # P9: unidades del documento, imagen en el globo de ayuda y «⋮» del menú «Más»
    v.elegir_unidad("longitud", "in")
    r.check(v.timeline.unidades.text() == "Unidades: in, g  ▾" and v.navegador.item("__unidades__").text(0) == "Unidades: in, g",
            "P9: el menú Unidades cambia las unidades del documento (botón y navegador)")
    v.elegir_unidad("longitud", "mm")
    r.check("vaciado.png" in v.acciones["vaciado"].toolTip(), "P9: el globo de Vaciado lleva su imagen «antes → después»")
    menu = next(m for m in v.findChildren(QMenu) if v.acciones["extruir"] in m.actions() and any(a.menu() for a in m.actions()))
    menu.popup(v.mapToGlobal(QPoint(300, 200)))
    QTest.qWait(80)
    menu.setActiveAction(v.acciones["extruir"])
    QTest.qWait(80)
    zona = v._filtro_mas.zona(menu, v.acciones["extruir"]).center()
    # Foto del widget, no de la pantalla: otra ventana encima o el cursor real sobre el menú (que cambia la fila
    # activa) hacían fallar el paso 1 de cada 2 corridas. La fila se vuelve a fijar justo antes de la foto.
    menu.setActiveAction(v.acciones["extruir"])
    foto = menu.grab().toImage()
    r.check(foto.pixelColor(zona) != foto.pixelColor(zona - QPoint(7, 0)), "P9: la fila activa de un menú muestra el «⋮» de «Más»")
    menu.hide()

    # Cámara: perspectiva con caras ortográficas, órbita libre y restringida
    v.cambiar_vista("camara", "persp_orto_caras")
    v.visor.vista("frente")
    orto_cara = v.visor.ortografica
    v.visor.orbitar(30, 10)
    r.check(orto_cara and not v.visor.ortografica, "Perspectiva con caras ortográficas: orto de frente, perspectiva al orbitar")
    v.cambiar_vista("camara", "perspectiva")
    v.cambiar_vista("tipo_orbita", "restringida")
    v.visor.vista("iso")
    v.visor.orbitar(80, 60)
    r.check(abs(v.visor.R[0][2]) < 1e-9, "Órbita restringida: la vista nunca se inclina")
    v.cambiar_vista("tipo_orbita", "libre")
    v.visor.orbitar(80, 60)
    r.check(abs(float(v.visor.R[0] @ v.visor.R[1])) < 1e-9 and abs(v.visor.R[0][2]) > 1e-6,
            "Órbita libre: la vista puede inclinarse y el marco de la cámara sigue ortonormal")
    v.visor.vista("iso")

    # Vistas múltiples
    v.cambiar_vista("vistas_multiples", True)
    QTest.qWait(150)
    extras = v.area.extras
    r.check(v.area.multiples and len(extras) == 3 and all(e.isVisible() and e.ortografica for e in extras),
            "Vistas múltiples: superior, frontal y derecha (ortográficas) + la principal")
    r.check(all(_colores_distintos(e.grabFramebuffer()) > 20 for e in extras), "Las 4 vistas dibujan el modelo")
    v.cambiar_vista("vistas_multiples", False)

    # Vistas guardadas
    v.doc.vistas["Prueba"] = {"objetivo": [1.0, 2.0, 3.0], "distancia": 77.0, "R": v.visor.R.tolist(), "camara": "perspectiva"}
    v._actualizar()
    v.navegador.vista_ir.emit("Prueba")
    r.check(nav.item("vista:Prueba") is not None and abs(v.visor.distancia - 77.0) < 1e-9,
            "Vistas guardadas: aparece en el navegador y restaura la cámara")
    v._vista_borrar("Prueba")
    v.visor.encuadrar()

    # Timeline: soltar el marcador después del 2.º paso
    filas = v.timeline.claves()
    v.timeline._soltado(MARCADOR, filas.index(v.doc.operaciones[2].id))
    r.check(v.doc.marcador == 2, f"Timeline: arrastrar el marcador lo lleva al paso 2 ({v.doc.marcador})")
    v.doc.mover_marcador(len(v.doc.operaciones))

    # Preferencias: cambiar el aspecto de los cuerpos, aplicar y restablecer
    dlg = DialogoPreferencias(v.prefs, v)
    dlg.aplicado.connect(v.aplicar_preferencias)
    combo = dlg.controles["material/aspecto"]
    combo.setCurrentIndex(combo.findData("paleta"))
    dlg.b_aplicar.click()
    r.check(v.visor.config.aspecto == "paleta" and v.prefs["material/aspecto"] == "paleta",
            "Preferencias: Aplicar cambia el aspecto de los cuerpos")
    dlg.b_restablecer.click()
    r.check(v.visor.config.aspecto == "acero", "Preferencias: Restablecer vuelve a los valores por defecto")
    _temas(v, dlg, r)
    dlg.reject()


def _temas(v, dlg, r):
    """Temas: elegir otro cambia al instante el QSS de la aplicación y el fondo de la vista 3D; Restablecer vuelve."""
    dlg.tema_elegido.connect(v.aplicar_tema)
    app, combo = QApplication.instance(), dlg.controles["general/tema"]
    r.check(temas.clave_activa() == "oscuro_moderno" and temas.color("fondo") in app.styleSheet(),
            "Temas: arranca con «Oscuro moderno» (QSS de la aplicación generado desde el tema)")
    combo.setCurrentIndex(combo.findData("claro_moderno"))
    claro = temas.INCLUIDOS["claro_moderno"]["colores"]
    esquina = v.visor.grabFramebuffer().pixelColor(2, 2)
    esperado = [round(c * 255) for c in temas.rgb_f(claro["visor_arriba"])]
    r.check(temas.clave_activa() == "claro_moderno" and claro["fondo"] in app.styleSheet()
            and not v.visor.config.oscuro() and v.prefs["general/tema"] == "oscuro_moderno",
            "Temas: elegir «Claro moderno» lo aplica al instante (vista previa) sin tocar lo guardado")
    r.check(all(abs(a - b) <= 12 for a, b in zip((esquina.red(), esquina.green(), esquina.blue()), esperado, strict=True)),
            f"Temas: el fondo de la vista 3D cambia con el tema (esquina {esquina.name()}, esperado {esperado})")
    dlg.b_aplicar.click()
    r.check(v.prefs["general/tema"] == "claro_moderno", "Temas: Aplicar guarda el tema elegido")
    dlg.b_restablecer.click()
    r.check(temas.clave_activa() == "oscuro_moderno" and v.prefs["general/tema"] == "oscuro_moderno"
            and temas.INCLUIDOS["oscuro_moderno"]["colores"]["fondo"] in app.styleSheet(),
            "Temas: Restablecer vuelve al tema de fábrica")


def _punto_del_plano(visor, nombre):
    """Un punto de pantalla donde el clic elige el plano de origen pedido (sin otro plano delante)."""
    L = visor._tam_planos()
    for fu in (0.5, 0.75, 0.9, 0.25, 0.1):
        for fv in (0.5, 0.75, 0.9, 0.25, 0.1):
            q = visor.proyectar(visor.planos_elegibles()[("XY", "XZ", "YZ").index(nombre)][1].a_3d(L * fu, L * fv))
            if q is not None:
                hit = visor.elegir(q)
                if hit and hit["ref"] == nombre:
                    return q.toPoint()
    return None


def _tecla_s(v, w):
    """Tecla S sobre `w`. El atajo es de la ventana y Qt solo lo dispara con la ventana ACTIVA: Windows le niega el foco
    a un proceso de fondo y la caja no abría (B-72: 1 de cada 3 corridas). Sin foco, se dispara la acción del atajo."""
    if _activar_ventana(v):
        QTest.keyClick(w, Qt.Key_S)
    else:
        if _modo_ventana() == "minimizada":
            # Sin foco real de Windows el atajo de teclado no llega: se usa la acción directa (mismo camino que el
            # fallback de visible). Se avisa para no silenciar la diferencia.
            print("⚠ _tecla_s: ventana sin foco real de Windows en «minimizada»; el atajo de teclado S no se "
                  "ejercita (se dispara la acción directa)", flush=True)
        v.acciones["caja_herramientas"].trigger()


def _mover(w, pos, botones=Qt.NoButton, mods=Qt.NoModifier):
    """Movimiento del ratón SIMULADO, enviado al widget (SIN mover el cursor REAL de Windows). QTest.mouseMove mueve
    el cursor REAL: si la persona usa el ratón mientras corre la prueba gana el suyo, el boceto no ve el movimiento y
    «Entrada dinámica» fallaba (2026-10-09: falló 3 de 5 corridas, con y sin la caja de herramientas). `botones`
    lleva el estado de botones que el código bajo prueba espera durante un arrastre (el visor y el lienzo comprueban
    `e.buttons()`)."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    local = QPointF(pos)
    QApplication.sendEvent(w, QMouseEvent(QEvent.MouseMove, local, w.mapToGlobal(local), Qt.NoButton, botones,
                                          mods))


def _presionar(w, pos, boton, mods=Qt.NoModifier):
    """Presión del ratón SIMULADA, enviada al widget (SIN mover el cursor REAL de Windows)."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    local = QPointF(pos)
    QApplication.sendEvent(w, QMouseEvent(QEvent.MouseButtonPress, local, w.mapToGlobal(local), boton, boton, mods))


def _soltar(w, pos, boton, mods=Qt.NoModifier):
    """Soltar el ratón SIMULADO, enviado al widget (SIN mover el cursor REAL de Windows)."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    local = QPointF(pos)
    QApplication.sendEvent(w, QMouseEvent(QEvent.MouseButtonRelease, local, w.mapToGlobal(local), boton,
                                          Qt.NoButton, mods))


def _modo_ventana():
    """«visible» (por defecto) o «minimizada», según OMNICAD_PRUEBA_VENTANA."""
    modo = os.environ.get("OMNICAD_PRUEBA_VENTANA", "visible").strip().lower() or "visible"
    if modo not in ("visible", "minimizada"):
        raise ValueError(f"OMNICAD_PRUEBA_VENTANA debe ser «visible» o «minimizada», no «{modo}»")
    return modo


def _preparar_invisible(widget):
    """Transparente y sin foco ni clics, pero con el GL activo (como arnes.py › mostrar)."""
    widget.setAttribute(Qt.WA_ShowWithoutActivating)
    widget.setWindowFlags(widget.windowFlags() | Qt.Tool | Qt.WindowTransparentForInput
                          | Qt.WindowDoesNotAcceptFocus)
    widget.setWindowOpacity(0.0)


class _VentanasInvisibles(QObject):
    """Incluye menús y espacios auxiliares antes de mostrarlos; la opacidad no se hereda del padre."""

    def eventFilter(self, widget, evento):
        if evento.type() == QEvent.Polish and isinstance(widget, QWidget) and widget.isWindow():
            _preparar_invisible(widget)
        return False


def _mostrar_ventana(widget):
    """Muestra la ventana del humo; en «minimizada» queda transparente, sin foco ni clics."""
    if _modo_ventana() == "minimizada":
        _preparar_invisible(widget)
    widget.show()


def _activar_ventana(widget):
    """Activa la ventana con el foco real de Windows (hasta 2 s) y dice si quedó activa. En «minimizada» no lo pide:
    hasta `QApplication.setActiveWindow` le pedía el foco a Windows (medido: 2 robos por corrida), y los pasos que lo
    esperan usan su respaldo."""
    if _modo_ventana() == "minimizada":
        return False
    widget.activateWindow()
    widget.raise_()
    return QTest.qWaitForWindowActive(widget, 2000)


def _clic(lz, u, v):
    _mover(lz, lz.a_px(u, v))
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, lz.a_px(u, v).toPoint())


def _gizmo_calcomania(v, r, carpeta):
    """Usa cada asa con eventos al visor y guarda su captura, sin mover el ratón del sistema."""
    import math
    import numpy as np
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from .ui import manipuladores as mp

    p, visor = v.panel, v.visor
    g = p.manipuladores
    inicial = dict(p.valores)

    def manip(clave):
        if clave == "libre":
            return next(m for m in g.manips if isinstance(m, mp.PosicionCalcomania))
        return next(m for m in g.manips if getattr(m, "clave", None) == clave)

    def tirar(desde, hasta):
        xy, ok = g.pantalla([desde, hasta])
        assert ok.all()
        # Con píxeles enteros, tres gestos seguidos acumulan error de redondeo en mm.
        a, b = (QPointF(*q) for q in xy)
        _mover(visor, a)
        QApplication.sendEvent(visor, QMouseEvent(QEvent.MouseButtonPress, a, visor.mapToGlobal(a),
                                                 Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
        _mover(visor, b, Qt.LeftButton)
        QApplication.sendEvent(visor, QMouseEvent(QEvent.MouseButtonRelease, b, visor.mapToGlobal(b),
                                                 Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
        p._calcular_previa()

    for clave in ("dx", "dy"):
        m = manip(clave)
        a, b = m.puntos(g)
        tirar((a + b) / 2, (a + b) / 2 + m.direccion * 2)
        r.check(abs(g.valor(clave) - p.ctx.evaluar(inicial[clave]) - 2) < 0.1,
                f"Calcomanía: flecha {clave[-1].upper()} desplaza 2 mm")
    m = manip("libre")
    tirar(m.punto, m.punto + m.u * 3 + m.v * 4)
    r.check(abs(g.valor("dx") - p.ctx.evaluar(inicial["dx"]) - 5) < 0.1
            and abs(g.valor("dy") - p.ctx.evaluar(inicial["dy"]) - 6) < 0.1,
            f"Calcomanía: cuadrado central desplaza X/Y (3 y 4 mm; finales {g.valor('dx')}, {g.valor('dy')})")
    m = manip("angulo")
    origen = m._origen_arco(g)
    d = m.asa(g) - origen
    tirar(m.asa(g), origen + d * math.cos(math.pi / 6) + np.cross(m.eje, d) * math.sin(math.pi / 6))
    r.check(abs(g.valor("angulo") - p.ctx.evaluar(inicial["angulo"], "angulo") - 30) < 1,
            "Calcomanía: manija superior gira 30 grados")
    grados = g.cajas["angulo"]
    _mover(visor, grados.geometry().center())
    grados.setText("45")
    g.aplicar_caja(grados)      # B-468: Enter ahora también acepta el comando; acá solo se aplica el valor
    p._calcular_previa()
    m = manip("angulo")
    esperado = m._origen_arco(g) + (m.u + m.v) * m._r(g) / math.sqrt(2)
    r.check(g.valor("angulo") == 45 and p.widgets["angulo"].text() == "45 deg" and grados.isVisible()
            and np.allclose(m.asa(g), esperado), "Calcomanía: caja permanente de grados gira imagen y manija a 45")
    m = manip("ancho")
    _, asa = m.puntos(g)
    tirar(asa, m.origen + (asa - m.origen) * 1.5)
    r.check(abs(g.valor("escala") - 1.5) < 0.03, "Calcomanía: codo azul escala uniformemente a 1.50")
    caja = g.cajas["escala"]
    caja.setText("2.00")
    g.aplicar_caja(caja)
    r.check(g.valor("escala") == 2, "Calcomanía: la caja editable aplica 2.00 al panel")
    for clave in ("voltear", "voltear_v"):
        for _ in range(2):
            m = manip(clave)
            punto = g.pantalla([m._geom(g)[0]])[0][0]
            q = QPointF(*punto).toPoint()
            previo = p.valores[clave]
            _mover(visor, q)
            QTest.mouseClick(visor, Qt.LeftButton, Qt.NoModifier, q)
            r.check(p.valores[clave] is not previo, f"Calcomanía: clic en {clave} alterna su casilla")
    for clave in ("dx", "dy", "angulo", "escala", "voltear", "voltear_v"):
        p.set_valor(clave, inicial[clave])
    visor.setFocus()
    p._calcular_previa()
    _mover(visor, QPoint(5, 5))
    QTest.qWait(100)
    r.check(v.grab().save(str(carpeta / "gizmo_calcomania.png")), "Calcomanía: captura del gizmo guardada")


def _boceto_en_3d(v, r):
    # Linux (WSLg): al cerrar los diálogos de las fases anteriores la ventana queda sin activar y los atajos de
    # teclado (la S de abajo) no le llegan; en Windows la activación vuelve sola.
    _activar_ventana(v)
    v.crear_boceto()
    r.check(v.visor.modo == "elegir_plano" and v.area.aviso.isVisible(),
            "Crear boceto pide elegir un plano o una cara plana (planos de origen visibles)")
    q = _punto_del_plano(v.visor, "XY")
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, q)
    QTest.qWait(150)
    mb = v.modo_boceto
    r.check(mb.activo and v.cinta.pestana_actual() == "BOCETO" and mb.paleta.isVisible() and mb.lienzo.isVisible(),
            "Clic en el plano XY: entra al boceto (pestaña BOCETO, paleta y lienzo sobre la vista 3D)")
    r.check(abs(float(v.visor.R[2] @ (0, 0, 1)) - 1) < 1e-9, "La cámara mira el plano del boceto («Mirar a» automático)")
    lz = mb.lienzo
    _tecla_s(v, lz)
    QTest.keyClicks(v.caja.campo, "linea")
    hallados = [v.caja.resultados.item(i).data(Qt.UserRole) for i in range(v.caja.resultados.count())]
    r.check(v.caja.isVisible() and v.caja.titulo.text() == "ATAJOS DE BOCETO" and "sk_linea" in hallados,
            f"Tecla S dentro del boceto: atajos de boceto y sus herramientas en la búsqueda {hallados[:3]}")
    QTest.keyClick(v.caja.campo, Qt.Key_Escape)
    r.check(not v.caja.isVisible() and mb.activo, "Esc cierra la caja sin salir del boceto")
    v.acciones["sk_rectangulo"].trigger()
    r.check(lz.herramienta == "rectangulo", "La cinta BOCETO elige la herramienta (Rectángulo de 2 puntos, R)")
    _clic(lz, 0, 0)
    _clic(lz, 30, 20)
    lineas = [c for c in lz.b.curvas.values() if c.tipo == "linea"]
    origen = [rr for rr in lz.b.restricciones.values() if rr.datos.get("origen")]
    r.check(len(lineas) == 4 and len(lz.b.restricciones) == 5 and len(origen) == 1,
            f"Rectángulo dibujado con el ratón EN LA VISTA 3D: 4 líneas + 2 H + 2 V + esquina pegada al origen "
            f"({len(lineas)})")
    mb.herramienta("circulo")
    _clic(lz, 15, 10)
    _clic(lz, 19, 10)
    r.check(any(c.tipo == "circulo" for c in lz.b.curvas.values()), "Círculo de centro y diámetro")
    abajo = min(lineas, key=lambda c: sum(lz.b.coords(p)[1] for p in c.puntos()))
    mb.herramienta("cota")
    _clic(lz, 15, 0)
    _clic(lz, 15, -8)
    r.check(lz.entrada is not None, "Cota de boceto (D): clic en la línea y clic para ubicar abre la entrada en pantalla")
    lz.entrada.campos[0].setText("ancho")
    QTest.keyClick(lz.entrada.campos[0], Qt.Key_Return)
    r.check(abs(lz.b.medir_cota("distancia", [abajo.id]) - 60) < 1e-6,
            "La cota con el parámetro «ancho» lleva la línea a 60 mm")
    derecha = max(lineas, key=lambda c: sum(lz.b.coords(p)[0] for p in c.puntos()))
    antes = len(lz.b.restricciones)
    ok = lz.aplicar_cambio(lambda: lz.b.agregar_restriccion("horizontal", [derecha.id]))
    r.check(not ok and len(lz.b.restricciones) == antes, "Una restricción en conflicto se rechaza y se deshace")
    # Entrada dinámica: escribir la longitud mientras se dibuja una línea
    mb.herramienta("linea")
    _clic(lz, 0, -40)
    _mover(lz, lz.a_px(20, -40))
    QTest.keyClick(lz, Qt.Key_2)
    r.check(lz.entrada is not None, "Entrada dinámica: escribir un número abre el campo de longitud")
    lz.entrada.campos[0].setText("25")
    QTest.keyClick(lz.entrada.campos[0], Qt.Key_Return)
    nueva = max(lz.b.curvas)
    r.check(lz.b.tipo_de(nueva) == "linea" and abs(lz.b.medir_cota("distancia", [nueva]) - 25) < 1e-6
            and any(c.expresion == "25" for c in lz.b.cotas.values()),
            "…crea la línea de 25 mm con su cota (como Fusion)")
    # Arco tangente arrastrando desde el último punto
    fin = lz.b.curvas[nueva].p2
    p_fin = lz.a_px(*lz.b.coords(fin)).toPoint()
    _presionar(lz, p_fin, Qt.LeftButton)
    _mover(lz, lz.a_px(35, -30).toPoint(), Qt.LeftButton)
    _mover(lz, lz.a_px(40, -25).toPoint(), Qt.LeftButton)
    _soltar(lz, lz.a_px(40, -25).toPoint(), Qt.LeftButton)
    arcos = [c for c in lz.b.curvas.values() if c.tipo == "arco"]
    tangente = any(rr.tipo == "tangente" and nueva in rr.entidades for rr in lz.b.restricciones.values())
    r.check(len(arcos) == 1 and tangente, "Arrastrar desde el final de la línea crea un arco tangente")
    QTest.keyClick(lz, Qt.Key_Escape)
    for _ in range(2):                          # se deshacen el arco y la línea con su cota (quedan fuera del perfil)
        lz.deshacer()
    r.check(not any(c.tipo == "arco" for c in lz.b.curvas.values()), "Ctrl+Z dentro del boceto deshace")
    deter = lz.resultado.determinadas
    arriba = max(lineas, key=lambda c: sum(lz.b.coords(p)[1] for p in c.puntos()))
    r.check(arriba.id not in deter and abajo.id in deter,
            "Colores: lo libre queda azul y lo determinado (pegado al origen + cota) cambia de color")
    mb.terminar()
    QTest.qWait(100)
    sk = v.doc.operaciones[-1]
    r.check(not mb.activo and isinstance(sk, OpBoceto) and sk.p["plano"] == "XY" and v.cinta.pestana_actual() == "SÓLIDO",
            "Terminar boceto: guarda el paso en el timeline y vuelve a SÓLIDO")
    return sk


def _editar_boceto(v, r, sk):
    indice = v.doc.indice(sk.id)
    v.navegador.editar.emit(sk.id)
    QTest.qWait(100)
    previo = v.doc.estado_en(indice)
    r.check(v.modo_boceto.activo and len(v.visor._mallas) == len(previo.cuerpos),
            "Editar boceto: el modelo se ve como estaba en ese paso (lo posterior se oculta)")
    v.modo_boceto.terminar()
    r.check(all(x.estado == "ok" for x in v.doc.resultados), "Al terminar la edición todo se recalcula OK")


def _fase3d(v, r):
    """Comandos estilo Fusion de la fase 3d en la ventana real: preselección + diálogo, selección por
    ventana, análisis, ensamblaje y espacio DIBUJO."""
    import numpy as np

    from .nucleo import referencias as refs
    estado = v.doc.estado_final
    cid = next(c for c, cu in estado.cuerpos.items() if cu.tipo == "solido")
    forma = estado.cuerpos[cid].forma
    v.visor.vista("iso")
    v.visor.encuadrar()
    QTest.qWait(150)
    hit = None
    for a in sorted(refs.subformas(forma, "arista"), key=lambda a: -refs.firma_arista(a)["largo"]):
        f = refs.firma_arista(a)
        q = v.visor.proyectar(np.array(f["medio"])) if f["geom"] == "linea" else None
        h = v.visor.elegir_entidad(q, {"arista"}) if q is not None else None
        if h is not None and h["ref"]["firma"]["medio"] == f["medio"]:
            hit = h
            break
    r.check(hit is not None, "Elegir una arista con el ratón en la vista 3D")
    v._clic_en_vista(hit)
    r.check(len(v.seleccion) == 1, "Clic sin comando: la arista queda preseleccionada")
    v.acciones["empalme_3d"].trigger()
    QTest.qWait(400)
    panel = v.panel
    r.check(panel is not None and len(panel.valores.get("aristas") or []) == 1,
            "Empalme (F) toma la arista preseleccionada en su diálogo")
    n = len(v.doc.operaciones)
    if panel is not None:
        panel.set_valor("radio", "1 mm")
        panel.aceptar()
        fin = time.monotonic() + 60     # FL-3b: con el cálculo aparte, el paso se aplica al cerrarse la barra
        while v.panel is not None and time.monotonic() < fin:
            QTest.qWait(50)
    r.check(len(v.doc.operaciones) == n + 1 and v.doc.resultados[-1].estado == "ok" and v.panel is None,
            "Aceptar el diálogo agrega el empalme al timeline (OK)")
    v.acciones["sel_ventana"].trigger()
    w, h = v.visor.width(), v.visor.height()
    v._seleccion_region([(0, 0), (w, 0), (w, h), (0, h)], False)
    v.visor.set_modo(None)
    r.check(_cuerpos_elegidos(v) == len(v.doc.estado_final.cuerpos), "Selección en ventana: elige todos los cuerpos")
    v._seleccionar([])
    v.doc.agregar_analisis("seccion", {"plano": {"tipo": "plano", "id": "XZ"}, "desfase_mm": 0.0})
    QTest.qWait(200)
    r.check(bool(v.visor.cortes) and v.navegador.item("analisis:Sección1") is not None,
            "Análisis de sección: corta la vista y aparece en el navegador")
    v.doc.quitar_analisis("Sección1")
    r.check(not v.visor.cortes, "Quitar el análisis restaura la vista")
    dibujo = v.abrir_espacio("dibujo", vista_base=False)   # sin el diálogo modal de vista base
    QTest.qWait(300)
    r.check(dibujo is not None and dibujo.isVisible(), "DISEÑO ▾ › DIBUJO abre el espacio de dibujo")
    if dibujo is not None:
        dibujo.close()


def _cuerpos_elegidos(v):
    """Cuántos cuerpos tiene la selección: la ventana elige también los perfiles de los bocetos visibles (B-268, como
    Fusion), así que el total de la selección no es el de cuerpos."""
    return sum(1 for h in v.seleccion if h["ref"]["tipo"] == "cuerpo")


def _fase_interaccion(v, r):
    """Manipulación como en el video de Fusion: ventana al arrastrar, menú radial y gestos, "Seleccionar otro"
    manteniendo apretado, medidas de lo elegido, avisos flotantes y planos del origen ocultos."""
    v.set_documento(__import__("omnicad.ejemplo", fromlist=["x"]).crear_documento_ejemplo())
    v.visor.vista("iso")
    v.visor.encuadrar()
    QTest.qWait(200)
    w, h = v.visor.width(), v.visor.height()
    v._seleccionar([])
    _presionar(v.visor, QPoint(4, 4), Qt.LeftButton)
    for k in range(1, 6):
        _mover(v.visor, QPoint(4 + (w - 8) * k // 5, 4 + (h - 8) * k // 5), Qt.LeftButton)
    banda = v.visor._banda
    r.check(banda is not None and banda.isVisible() and not banda.cruce,
            "Arrastrar en la vista dibuja la ventana de selección (naranja, de izquierda a derecha)")
    _soltar(v.visor, QPoint(w - 4, h - 4), Qt.LeftButton)
    r.check(_cuerpos_elegidos(v) == len(v.doc.estado_final.cuerpos),
            "La ventana elige los cuerpos que quedan adentro, sin elegir antes la herramienta")
    v._seleccionar([h for h in v.seleccion if h["ref"]["tipo"] == "cuerpo"])     # con perfiles mezclados solo cuenta objetos
    r.check("Volumen:" in v.timeline.estado.toolTip(), "Abajo a la derecha se ven las medidas de lo elegido")
    v._seleccionar([])
    hit = v.visor.elegir_entidad(v.visor.proyectar(__import__("numpy").array([2.0, 2.0, 0.0])), {"plano"})
    r.check(hit is None or hit["tipo"] != "plano", "Los planos del origen ocultos no se eligen con un clic suelto")
    menu = v._menu_vista(None, v.visor.mapToGlobal(QPoint(w // 2, h // 2)))
    QTest.qWait(200)
    textos = [i.texto if i else None for i in menu.items]
    r.check(menu.isVisible() and textos[2] == "Rehacer" and textos[4] == "Boceto" and textos[6] == "Deshacer",
            "Clic derecho abre el menú radial de Fusion (Repetir, Pulsar/tirar, Rehacer, Agujero, Boceto…)")
    menu.close()
    n = len(v.doc.operaciones)
    centro = QPoint(w // 2, h // 2)
    _presionar(v.visor, centro, Qt.RightButton)
    _mover(v.visor, centro + QPoint(-90, 0), Qt.RightButton)
    _soltar(v.visor, centro + QPoint(-90, 0), Qt.RightButton)
    for _ in range(50):         # B-468: el deshacer corre aparte y bajo carga tarda más de 200 ms
        QTest.qWait(100)
        if len(v.doc.operaciones) == n - 1:
            break
    r.check(len(v.doc.operaciones) == n - 1, "Gesto: clic derecho y arrastrar a la izquierda = Deshacer")
    v.doc.rehacer()
    QTest.qWait(200)
    cid = next(iter(v.doc.estado_final.cuerpos))
    import numpy as np
    caja = geo.caja_envolvente(v.doc.estado_final.cuerpos[cid].forma)
    punto = v.visor.proyectar((np.array(caja[0]) + np.array(caja[1])) / 2)
    _presionar(v.visor, punto.toPoint(), Qt.LeftButton)
    QTest.qWait(800)
    otro = getattr(v, "_menu_otro", None)
    r.check(otro is not None and otro.isVisible() and len(otro.actions()) >= 2,
            "Mantener apretado el clic abre «Seleccionar otro» con lo que hay bajo el cursor")
    if otro is not None:
        accion = [a for a in otro.actions() if not a.isSeparator()][-1]
        accion.trigger()
        otro.hide()
        QTest.qWait(100)
        r.check(len(v.seleccion) == 1, "Elegir una fila de «Seleccionar otro» la selecciona")
    _soltar(v.visor, punto.toPoint(), Qt.LeftButton)
    v._seleccionar([])
    v.aviso_flotante("Las restricciones o las cotas se han eliminado durante la operación.")
    QTest.qWait(100)
    r.check(v.area.toast.isVisible() and "advertencia" in v.area.toast.titulo.text(),
            "Aviso flotante «1 advertencia(s)» abajo a la derecha")
    v.area.toast.hide()
    from PySide6.QtWidgets import QLineEdit
    cid = next(iter(v.doc.estado_final.cuerpos))
    item = v.navegador.item(cid)
    r.check(item is not None and v.navegador.renombrar_en_linea(item), "Doble clic / F2 renombra en el navegador")
    editor = v.navegador.arbol.findChild(QLineEdit)
    if editor is not None:
        editor.setText("Base")
        QTest.keyClick(editor, Qt.Key_Return)
        QTest.qWait(150)
    r.check(v.nombre_cuerpo(v.doc.estado_final.cuerpos[cid]) == "Base", "El nombre escrito en el lugar queda en el cuerpo")
    v.comentarios.agregar("Revisar el espesor")
    QTest.qWait(100)
    r.check(v.doc.comentarios and v.comentarios.isVisible() and v.comentarios.lista.count() == 1,
            "COMENTARIOS (abajo a la izquierda) agrega notas al diseño")
    from .restricciones import Boceto
    v._iniciar_boceto(Boceto(), geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(150)
    lz = v.modo_boceto.lienzo
    v.modo_boceto.acciones["sk_linea"].trigger()
    centro_lz = lz.rect().center()
    v._menu_radial = None                    # el de un paso anterior ya está borrado
    QTest.mouseClick(lz, Qt.RightButton, Qt.NoModifier, centro_lz)
    QTest.qWait(200)
    r.check(lz.herramienta == "seleccionar" and v._menu_radial is None,
            "En el boceto, clic derecho con una herramienta y nada a medias sale a Seleccionar (como Esc)")
    QTest.mouseClick(lz, Qt.RightButton, Qt.NoModifier, centro_lz)
    QTest.qWait(200)
    radial = v._menu_radial
    r.check(radial is not None and radial.isVisible() and radial.items[2].texto == "Rehacer"
            and radial.items[6].texto == "Deshacer" and lz.herramienta == "seleccionar",
            "En el boceto, en Seleccionar, clic derecho abre el menú radial (con una herramienta, Aceptar / Cancelar "
            "quedan en el gesto del clic derecho arrastrado)")
    if radial is not None:
        radial.close()
    v.modo_boceto.cancelar()
    QTest.qWait(100)
    caja = v.ayuda_comando(v.acciones["empalme_3d"])
    QTest.qWait(100)
    r.check(caja is not None and caja.isVisible() and "Empalme" in caja.windowTitle(),
            "Ctrl+/ sobre un comando muestra su ayuda")
    if caja is not None:
        caja.close()


def _fase_asistente(v, r):
    """Asistente IA (IA-4 y IA-5): el botón abre el panel, un pedido con el proveedor falso (sin red ni gasto) muestra la
    tarjeta de plan, Aplicar crea la caja por el puente de la ventana, los puntos «•••» se ven mientras trabaja (IA-15),
    la línea de la herramienta aparece solo si la casilla de Preferencias lo pide, «Deshacer este pedido» la saca y el
    panel se cierra."""
    from .asistente import historial
    from .asistente.proveedores.base import PedidoHerramienta, ProveedorFalso, Respuesta
    from .timeline.documento import Documento
    os.environ.setdefault(historial.VAR_CARPETA, tempfile.mkdtemp(prefix="omnicad_humo_chats_"))  # no al del usuario
    v.set_documento(Documento())
    v.acciones["asistente"].trigger()
    QTest.qWait(50)
    p = v.asistente
    r.check(p is not None and p.isVisible() and p.campo.isVisible(),
            "Asistente: el botón abre el panel acoplado con el campo «Preguntale al Asistente»")
    caja = PedidoHerramienta("h1", "create_box", {"length": 30, "width": 20, "height": 10})
    p.crear_proveedor = lambda _cfg: ProveedorFalso([Respuesta(herramientas=[caja]), Respuesta(texto="Listo.")])
    p.modo.setCurrentIndex(p.modo.findData("hacer"))
    p.campo.setPlainText("hace una caja de 30 x 20 x 10")
    QTest.keyClick(p.campo, Qt.Key_Return)
    tarjeta, puntos = None, p.pensando.isVisible()
    for _ in range(250):
        if not p.trabajando:
            break
        if p.tarjeta is not None:
            tarjeta = p.tarjeta
            r.check(not v.doc.operaciones, "Asistente: la tarjeta de plan aparece antes de cambiar el documento")
            QTest.mouseClick(tarjeta.b_aplicar, Qt.LeftButton)
        QTest.qWait(20)
    from PySide6.QtWidgets import QPushButton, QToolButton
    lineas = [b.text() for b in p.lista.findChildren(QToolButton, "herramienta_asistente")]
    esperadas = ["✓ create_box → op1"] if v.prefs["asistente/ver_herramientas"] else []
    r.check(tarjeta is not None and not p.trabajando and len(v.doc.operaciones) == 1 and lineas == esperadas,
            f"Asistente: Aplicar en la tarjeta crea la caja en la ventana; línea de herramienta según Preferencias "
            f"({lineas})")
    r.check(puntos and not p.pensando.isVisible(), "Asistente: los puntos «•••» se ven mientras trabaja y se van al "
            "terminar")
    deshacer = p.lista.findChildren(QPushButton, "deshacer_pedido")
    if deshacer:
        QTest.mouseClick(deshacer[-1], Qt.LeftButton)
    r.check(len(deshacer) == 1 and not v.doc.operaciones, "Asistente: «Deshacer este pedido» saca la caja")
    v.acciones["asistente"].trigger()
    r.check(not p.isVisible() and not v.acciones["asistente"].isChecked(), "Asistente: el mismo botón cierra el panel")
    v.doc.modificado = False


def _fase_puente(v, r, carpeta):
    """Puente para agentes IA (MCP en vivo) con la ventana real: conectar, create_box aparece en el navegador,
    deshacer lo saca y un token incorrecto se rechaza. El puente.json va a la carpeta temporal de la prueba."""
    import json
    import os
    import time

    from PySide6.QtNetwork import QAbstractSocket, QHostAddress, QTcpSocket

    from .api import protocolo_puente as proto
    from .timeline.documento import Documento
    os.environ[proto.VARIABLE_CARPETA] = str(carpeta)
    v.set_documento(Documento())
    r.check(v.encender_puente() and proto.leer_info() is not None, "Puente IA: escucha en 127.0.0.1 y escribe puente.json")
    info = proto.leer_info() or {"port": 0, "token": ""}

    def conectar():
        s = QTcpSocket()
        s.connectToHost(QHostAddress(QHostAddress.SpecialAddress.LocalHost), info["port"])
        return s

    def pedir(s, tool, args=None, token=None):          # sin bloquear el hilo de Qt: espera procesando eventos
        s.write(proto.linea({"id": 1, "token": token or info["token"], "tool": tool, "args": args or {}}))
        buffer, limite = b"", time.time() + 20
        while b"\n" not in buffer and time.time() < limite:
            QTest.qWait(5)
            buffer += bytes(s.readAll())
        return json.loads(buffer.partition(b"\n")[0] or b"{}")

    s = conectar()
    r.check(pedir(s, "ping").get("ok") is True and "Agente IA conectado" in v.puente.indicador.text(),
            "Puente IA: el agente conecta y la barra muestra «Agente IA conectado»")
    creado = pedir(s, "create_box", {"length": 30, "width": 20, "height": 10})
    cid = next(iter(v.doc.estado_final.cuerpos), None)
    r.check(creado.get("ok") is True and cid is not None and v.navegador.item(cid) is not None,
            "Puente IA: create_box del agente aparece en el navegador de la ventana")
    r.check("Agente IA: create_box" in v.timeline.estado.toolTip(), "Puente IA: la barra de estado avisa «Agente IA: …»")
    deshecho = pedir(s, "undo")
    r.check(deshecho.get("ok") is True and not v.doc.estado_final.cuerpos and v.navegador.item(cid) is None,
            "Puente IA: undo del agente lo saca de la ventana")
    s.disconnectFromHost()
    malo = conectar()
    rechazo = pedir(malo, "get_scene_info", token="token-falso")
    limite = time.time() + 5
    while malo.state() != QAbstractSocket.SocketState.UnconnectedState and time.time() < limite:
        QTest.qWait(5)
    r.check(rechazo.get("error_kind") == "UNAUTHORIZED" and malo.state() == QAbstractSocket.SocketState.UnconnectedState,
            "Puente IA: un token incorrecto se rechaza y se cierra la conexión")
    v._puente_sesion = False
    v._aplicar_puente()
    r.check(proto.leer_info() is None, "Puente IA: al apagarlo se borra puente.json")
    os.environ.pop(proto.VARIABLE_CARPETA, None)


def ejecutar():
    # Los checks llevan ▾, «» y tildes: con la salida redirigida a un archivo, Windows usa cp1252 y la prueba se caía
    # (la app instalada ignora PYTHONIOENCODING). Sin consola (OmniCAD.exe), stdout es None y print no hace nada.
    for flujo in (sys.stdout, sys.stderr):
        if flujo is not None and hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    _app = QApplication.instance() or QApplication([])  # mantiene viva la app
    filtro = _VentanasInvisibles()
    if _modo_ventana() == "minimizada":
        # Qt anima los menús con otra ventana opaca, aunque el menú sea transparente.
        for efecto in (Qt.UI_AnimateMenu, Qt.UI_FadeMenu):
            _app.setEffectEnabled(efecto, False)
        _app.installEventFilter(filtro)
    from .nucleo import motor
    if motor.motor_activo() == "omnikernel":
        # Los pasos que OmniKernel todavía no hace quedan con error y la ventana avisa con un cartel modal: acá se
        # anota (cuenta como FALLA en el check de ese paso) en vez de esperar a alguien que lo cierre.
        QMessageBox.warning = lambda _padre, titulo, texto, *a, **k: print(f"AVISO  {titulo}: {texto}"[:300],
                                                                          flush=True)
    r = _Registro()
    carpeta = Path(tempfile.mkdtemp(prefix="omnicad_humo_"))
    prefs = Preferencias(QSettings(str(carpeta / "preferencias.ini"), QSettings.IniFormat))
    v = VentanaPrincipal(prefs=prefs)
    _mostrar_ventana(v)
    QTest.qWait(300)
    r.check(v.isVisible(), "La ventana principal se muestra")

    # 1) Ejemplo completo + visor
    v.set_documento(__import__("omnicad.ejemplo", fromlist=["x"]).crear_documento_ejemplo())
    QTest.qWait(400)
    estados = [x.estado for x in v.doc.resultados]
    r.check(estados == ["ok"] * len(estados), f"Ejemplo: {len(estados)} pasos del timeline en OK")
    img = v.visor.grabFramebuffer()
    r.check(_colores_distintos(img) > 50, f"El visor 3D dibuja el modelo ({_colores_distintos(img)} colores distintos)")
    r.check(v.timeline.lista.count() == len(v.doc.operaciones) + 1, "La barra de timeline muestra todos los pasos + marcador")
    for vista in ("frente", "arriba", "derecha", "iso"):
        v.visor.vista(vista)
    v.visor.set_ortografica(True)
    QTest.qWait(100)
    r.check(_colores_distintos(v.visor.grabFramebuffer()) > 50, "Vista ortográfica y vistas estándar dibujan")
    v.visor.set_ortografica(False)

    # 2) Órbita / zoom / pan con el ratón (esquema de Fusion: Mayús + botón del medio orbita)
    az0, d0 = v.visor.azimut, v.visor.distancia
    centro = v.visor.rect().center()
    _presionar(v.visor, centro, Qt.MiddleButton, Qt.ShiftModifier)
    _mover(v.visor, centro + QPoint(60, 20), Qt.MiddleButton, Qt.ShiftModifier)
    _soltar(v.visor, centro + QPoint(60, 20), Qt.MiddleButton, Qt.ShiftModifier)
    r.check(v.visor.azimut != az0, "Órbita con Mayús + botón del medio (como Fusion)")
    v.visor.distancia = d0 * 0.5
    v.visor.encuadrar()
    r.check(abs(v.visor.distancia - d0) / d0 < 0.5, "Encuadrar recupera la distancia de la cámara")

    # 2b) Interfaz estilo Fusion
    _interfaz(v, r)
    _fase3d(v, r)
    _fase_interaccion(v, r)
    _fase_puente(v, r, carpeta)
    _fase_asistente(v, r)
    v.set_documento(__import__("omnicad.ejemplo", fromlist=["x"]).crear_documento_ejemplo())
    QTest.qWait(200)

    # 3) Boceto dentro de la vista 3D, como en Fusion
    sk = _boceto_en_3d(v, r)

    # 4) Extrusión del anillo del boceto nuevo
    perfiles = v.doc.estado_final.bocetos[sk.id].perfiles
    r.check(len(perfiles) == 2, f"El boceto nuevo da 2 perfiles (anillo y disco): {len(perfiles)}")
    anillo = max(perfiles, key=lambda p: p.area)
    v._agregar(OpExtrusion(v.doc.nuevo_id(), "Extrusión humo", boceto=sk.id,
                           perfiles=[OpExtrusion.referencia_perfil(anillo)], distancia="5 mm"))
    r.check(v.doc.resultados[-1].estado == "ok", "Extrusión desde el boceto nuevo: OK")
    QTest.qWait(100)

    # 5) Parámetro → todo el modelo se recalcula
    tabla = type(v.doc.parametros).desde_lista(v.doc.parametros.a_lista())
    tabla.modificar("ancho", "80 mm")
    v.doc.aplicar_parametros(tabla)
    placa = v.doc.estado_final.cuerpos["op2.c1"]
    (x0, _, _), (x1, _, _) = geo.caja_envolvente(placa.forma)
    malos = [(o.nombre, x.estado, x.mensaje) for o, x in zip(v.doc.operaciones, v.doc.resultados, strict=True) if x.estado != "ok"]
    r.check(abs((x1 - x0) - 80) < 1e-3 and not malos,
            f"Cambiar «ancho» a 80 mm recalcula todo el timeline (ancho medido {x1 - x0:.3f}) {malos if malos else ''}")
    (n0, _, _), (n1, _, _) = geo.caja_envolvente(v.doc.estado_final.cuerpos[f"{v.doc.operaciones[-1].id}.c1"].forma)
    r.check(abs((n1 - n0) - 80) < 1e-3,
            f"…incluida la extrusión nueva, que usa el mismo parámetro (ancho {n1 - n0:.3f})")

    # 5b) Editar el boceto (vista retrocedida) y plano de construcción
    _editar_boceto(v, r, sk)
    v._agregar(OpPlano(v.doc.nuevo_id(), base="XY", distancia="40 mm"))
    plano_id = v.doc.operaciones[-1].id
    r.check(v.navegador.item(plano_id) is not None and any(p[0] == plano_id for p in v.visor.config.planos_usuario),
            "Plano de desfase: aparece en Construcción y en la vista")
    v.doc.eliminar(plano_id)

    # 6) Marcador, suprimir, deshacer
    v.doc.mover_marcador(2)
    QTest.qWait(50)
    r.check(len(v.doc.estado_final.cuerpos) == 1, "Marcador en el paso 2: solo queda la placa")
    v.doc.mover_marcador(len(v.doc.operaciones))
    n = len(v.doc.operaciones)
    v.doc.deshacer()
    r.check(len(v.doc.operaciones) == n + 1, "Deshacer revierte el último cambio (el plano borrado vuelve)")
    v.doc.rehacer()

    # 7) Guardar / exportar / reabrir
    ruta = carpeta / "humo.omnicad"
    r.check(v._guardar_en(str(ruta)) and ruta.exists(), "Guardar proyecto .omnicad")
    r.check(proyecto.leer_miniatura(ruta) is not None, "El proyecto incluye la miniatura del visor")
    r.check(v.panel_datos.lista.count() >= 1, "El proyecto guardado aparece en «Mis datos recientes»")
    for formato in ex.FORMATOS:
        destino = carpeta / f"humo.{formato}"
        ex.exportar(v.doc.estado_final.cuerpos.values(), destino)
        r.check(destino.exists() and destino.stat().st_size > 1000, f"Exportar {formato.upper()} ({destino.stat().st_size:,} bytes)")
    v.doc.modificado = False
    v.abrir_ruta(str(ruta))
    QTest.qWait(200)
    r.check(v.doc.ruta == str(ruta) and all(x.estado == "ok" for x in v.doc.resultados), "Reabrir el proyecto recalcula todo OK")
    r.check(_colores_distintos(v.visor.grabFramebuffer()) > 50, "El visor dibuja el proyecto reabierto")
    volumen = sum(geo.volumen(c.forma) for c in v.doc.estado_final.cuerpos.values())
    for formato in ("step", "iges"):          # Archivo › Abrir de un archivo de intercambio: documento nuevo
        v.abrir_ruta(str(carpeta / f"humo.{formato}"))
        QTest.qWait(100)
        abierto = sum(geo.volumen(c.forma) for c in v.doc.estado_final.cuerpos.values())
        r.check(v.doc.ruta is None and len(v.doc.operaciones) == 1 and v.doc.resultados[0].estado == "ok"
                and abs(abierto - volumen) < 1e-3 * volumen,
                f"Abrir {formato.upper()}: documento nuevo con 1 paso y el mismo volumen ({abierto:.1f} mm³)")
    v.abrir_ruta(str(ruta))
    QTest.qWait(100)

    # PL8: las copias ligeras (instancias) se dibujan cada una en su lugar
    from . import api
    inst = api.Sesion()
    caja = api.llamar(inst, "create_box", {"length": 10, "width": 10, "height": 10})["result"]["bodies_created"][0]["id"]
    api.llamar(inst, "rectangular_pattern", {"bodies": [caja], "x_count": 3, "x_spacing": 30, "lightweight": True})
    v.set_documento(inst.doc)
    QTest.qWait(80)
    centros = sorted(float(v.visor.triangulos_cuerpo(cid)[:, 0].mean()) for cid in inst.doc.estado_final.cuerpos)
    r.check(len(centros) == 3 and all(abs(c - e) < 1.0 for c, e in zip(centros, (0.0, 30.0, 60.0), strict=True)),
            f"PL8: las copias ligeras se dibujan cada una en su lugar ({[round(c, 1) for c in centros]})")
    r.check(_colores_distintos(v.visor.grabFramebuffer()) > 50, "PL8: el visor dibuja las copias ligeras")

    # P23: la vista y el navegador se marcan mutuamente; menús contextuales del grupo y del boceto; panel de calcomanía
    from .restricciones import Boceto
    from .timeline.documento import Documento
    from .timeline.operaciones import OpPrimitiva
    from .ui.navegador import ROL_CLAVE
    doc23 = Documento()
    for i in range(3):
        doc23.agregar(OpPrimitiva(doc23.nuevo_id(), f"Pieza {i + 1}", forma="caja", x=i * 40, ancho=20, largo=20,
                                  alto=20))
    v.set_documento(doc23)
    QTest.qWait(80)
    piezas = list(doc23.estado_final.cuerpos)
    nav = v.navegador
    v._seleccionar(v._hits_cuerpos(piezas[:1]))
    r.check({it.data(0, ROL_CLAVE) for it in nav.arbol.selectedItems()} == {piezas[0]},
            "P23a: elegir un cuerpo en la vista lo marca en el navegador")
    nav.arbol.clearSelection()
    for cid in piezas:
        nav.item(cid).setSelected(True)
    QTest.qWait(30)
    r.check(sorted(h["ref"]["cuerpo"] for h in v.seleccion) == sorted(piezas),
            "P23b: la selección múltiple del navegador se marca en la vista")
    grupo = api.llamar(api.Sesion(doc23), "manage_browser", {"action": "create_group", "name": "Grupo1",
                                                             "items": piezas})["result"]["id"]
    v._actualizar()
    menu = nav.menu_elemento(nav.item(grupo))
    textos = [a.text().split("\t")[0] for a in menu.actions() if not a.isSeparator()]
    r.check(textos == ["Desplazar al grupo", "Nuevo grupo", "Crear conjunto de selección", "Propiedades", "Copiar",
                       "Cortar", "Suprimir", "Cambiar nombre", "Mostrar/ocultar", "Mostrar todo"],
            "P23c: el menú del grupo tiene las opciones de Fusion")
    menu.popup(nav.mapToGlobal(nav.rect().center()))
    QTest.qWait(80)
    r.check(not menu.grab().isNull(), "P23c: el menú del grupo se dibuja")
    next(a for a in menu.actions() if a.text().startswith("Mostrar/ocultar")).trigger()
    menu.close()
    r.check(set(piezas) <= v.ocultos, "P23c: Mostrar/ocultar del grupo oculta sus cuerpos")
    from PySide6.QtGui import QColor, QImage
    foto = QImage(80, 40, QImage.Format_RGB32)
    foto.fill(QColor("orange"))
    imagen = carpeta / "calcomania_humo.png"
    foto.save(str(imagen))
    api.llamar(api.Sesion(doc23), "set_browser_visibility", {"visible": True})
    r23 = api.llamar(api.Sesion(doc23), "set_decal", {"image": str(imagen), "face": ">Z", "body": piezas[1]})
    v.editar_operacion(doc23.operaciones[-1].id)
    QTest.qWait(80)
    claves = set(v.panel.widgets) if v.panel is not None else set()
    r.check(r23["ok"] and {"archivo", "plano", "encadenar", "opacidad", "mantener_proporcion", "ancho", "alto", "dx",
                           "dy", "angulo", "voltear", "voltear_v"} <= claves and not v.panel.grab().isNull(),
            "P23d: el panel de la calcomanía trae todas sus opciones")
    v.visor.vista("arriba")
    v.panel._calcular_previa()
    _gizmo_calcomania(v, r, carpeta)
    v.panel.cancelar()
    b = Boceto()
    b.agregar_rectangulo((50, 20), (70, 30))
    sk23 = doc23.nuevo_id()
    doc23.agregar(OpBoceto(sk23, "Boceto1", plano="XY", boceto=b))
    QTest.qWait(50)
    menu = nav.menu_elemento(nav.item(sk23))
    textos = [a.text().split("\t")[0] for a in menu.actions() if not a.isSeparator()]
    r.check(len(textos) == 19 and textos[0] == "Desplazar al grupo" and textos[-1] == "Buscar en la secuencia temporal",
            f"P23e: el menú del boceto tiene las 19 opciones de Fusion ({len(textos)})")
    next(a for a in menu.actions() if a.text() == "Buscar en la ventana").trigger()
    r.check(abs(v.visor.objetivo[0] - 60) < 1e-6 and abs(v.visor.objetivo[1] - 25) < 1e-6,
            "P23e: «Buscar en la ventana» encuadra el boceto")
    # P24: la calcomanía en el navegador (carpeta, menú de Fusion) y atada a su cuerpo
    deco = r23["result"]["feature"]["id"]
    v.ocultos.clear()
    v._refrescar_visibilidad()
    carpeta_c = nav.item("__calcomanias__")
    r.check(carpeta_c is not None and nav.item(deco) is not None and nav.item(deco).parent() is carpeta_c
            and carpeta_c.isExpanded(), "P24a: la calcomanía está en la carpeta «Calcomanías» del navegador")
    menu = nav.menu_elemento(nav.item(deco))
    textos = [a.text().split("	")[0] for a in menu.actions() if not a.isSeparator()]
    r.check(len(textos) == 8 and textos[1] == "Editar calcomanía" and textos[2] == "Reemplazar archivo de imagen"
            and textos[-1] == "Buscar en la secuencia temporal",
            f"P24b: el menú de la calcomanía tiene las 8 opciones de Fusion ({len(textos)})")
    menu.popup(nav.mapToGlobal(nav.rect().center()))
    QTest.qWait(80)
    r.check(not menu.grab().isNull(), "P24b: el menú de la calcomanía se dibuja")
    menu.close()
    r.check(deco in [i for i, _ in v.visor.config.lienzos], "P24c: la calcomanía se ve con su cuerpo")
    v._ojo(piezas[1])
    r.check(deco not in [i for i, _ in v.visor.config.lienzos], "P24c: ocultar el cuerpo oculta su calcomanía")
    v._ojo(piezas[1])
    next(a for a in menu.actions() if a.text() == "Editar calcomanía").trigger()
    QTest.qWait(80)
    r.check(v.panel is not None and v.panel.comando.CLAVE == "calcomania",
            "P24d: «Editar calcomanía» reabre su panel")
    v.panel.cancelar()
    # P25: panel Aspecto (biblioteca, «En este diseño», caras, selector rápido, editor): lo elegido se ve en vivo y
    # Cancelar lo descarta; Aceptar lo aplica en un paso
    import os as _os
    _os.environ["OMNICAD_ASPECTOS"] = str(carpeta / "aspectos_humo.json")      # nunca el archivo del usuario
    from .nucleo import aspectos as aspectos_core
    from .timeline import aspectos_doc
    from .ui.comando import hit_desde_ref
    from .ui.comandos import CATALOGO as _CATALOGO
    v.ocultos.clear()
    v.ejecutar_comando(_CATALOGO["aspecto"]())
    QTest.qWait(80)
    p25 = v.panel
    w25 = p25.widgets["aspecto"]
    r.check(w25.grilla.count() >= 10 and w25.pestanas.count() == 6 and not p25.grab().isNull(),
            "P25a: el panel Aspecto trae la grilla y los filtros por material")
    p25.set_valor("objetos", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": piezas[0]}, doc23.estado_final)])
    antes_color = v._apariencias(doc23.estado_final).get(piezas[0])
    w25.elegir(aspectos_core.buscar("Hormigón - Liso"), desde_biblioteca=True)
    p25._t_previa.stop()
    p25._calcular_previa()
    hormigon = aspectos_core.BIBLIOTECA["Hormigón - Liso"]["color"]
    en_vivo = v._apariencias(doc23.estado_final).get(piezas[0])
    r.check(en_vivo is not None and max(abs(a - b) for a, b in zip(en_vivo, hormigon, strict=True)) < 1e-6
            and piezas[0] not in doc23.propiedades, "P25b: el aspecto elegido se ve en el modelo al instante, sin Aceptar")
    p25.cancelar()
    r.check(v._apariencias(doc23.estado_final).get(piezas[0]) == antes_color and not aspectos_doc.lista(doc23),
            "P25b: Cancelar descarta lo elegido")
    v.ejecutar_comando(_CATALOGO["aspecto"]())
    QTest.qWait(80)
    p25 = v.panel
    w25 = p25.widgets["aspecto"]
    from .api import selectores as _sl
    (cuerpo_c, elem_c), = _sl.elegir(api.Sesion(doc23), ">Z", "cara", piezas[2])
    cara_hit = hit_desde_ref(_sl.referencia(cuerpo_c, elem_c), doc23.estado_final)
    p25.set_valor("objetos", [cara_hit])
    w25.elegir(aspectos_core.buscar("Pintura - Brillante (Rojo)"), desde_biblioteca=True)
    p25._t_previa.stop()
    p25._calcular_previa()
    r.check(len(v.visor.caras_pintadas) == 1 and v.visor.caras_pintadas[0][0] == piezas[2],
            "P25c: Aspecto pinta solo la cara elegida, en vivo")
    p25.aceptar()
    r.check(len(doc23.propiedades.get(piezas[2], {}).get("caras", [])) == 1 and len(v.visor.caras_pintadas) == 1,
            "P25c: Aceptar guarda la cara pintada (un paso de deshacer)")
    doc23.deshacer()
    r.check(not v.visor.caras_pintadas, "P25c: deshacer quita la cara pintada")
    v.ejecutar_comando(_CATALOGO["aspecto"]())
    QTest.qWait(80)
    w25 = v.panel.widgets["aspecto"]
    selector = w25.editar_de_biblioteca(aspectos_core.buscar("Acero - Pulido"))
    QTest.qWait(60)
    selector.cambiado.emit({"color": [0.2, 0.3, 0.8]})
    selector.avanzada.emit()
    QTest.qWait(60)
    r.check(w25.editor is not None and not w25.editor.grab().isNull() and w25.elegido["color"] == [0.2, 0.3, 0.8],
            "P25d: el selector rápido y el Editor de materiales abren y cambian el aspecto en vivo")
    w25.editor.close()
    v.panel.cancelar()
    # P25e: la misma tarjeta en RENDERIZAR guarda al aceptar (cuerpos y caras, un paso de deshacer).
    rv = v.abrir_espacio("render")
    QTest.qWait(120)
    rv.seleccionar([piezas[0]])
    rv.mostrar_aspecto()
    QTest.qWait(60)
    pa = rv.panel_aspecto
    wa = pa.widgets["aspecto"]
    r.check(rv.isVisible() and wa.arbol.topLevelItemCount() >= 10 and wa.pestanas.count() == 6
            and not pa.grab().isNull(), "P25e: RENDERIZAR › Aspecto trae la biblioteca por familias y las seis pestañas")
    # P24e: la calcomanía también está en RENDERIZAR (antes solo la dibujaba el visor de Diseño)
    r.check(deco in [i for i, _ in rv.lienzo.config.lienzos], "P24e: RENDERIZAR recibe la calcomanía del diseño")
    if rv.lienzo.gl_disponible():
        import numpy as _np
        rv.lienzo.encuadrar()
        con = rv.lienzo.renderizar_imagen(240, 160, 1, "gl").astype(int)
        puestas, rv.lienzo.config.lienzos = rv.lienzo.config.lienzos, []
        sin = rv.lienzo.renderizar_imagen(240, 160, 1, "gl").astype(int)
        rv.lienzo.config.lienzos = puestas
        r.check(int((_np.abs(con - sin).sum(axis=2) > 60).sum()) > 50, "P24e: el render GL pinta la calcomanía sobre su cara")
    wa.elegir(aspectos_core.buscar("Hormigón - Liso"), desde_biblioteca=True)
    pa.boton_ok.click()
    lista_r = aspectos_doc.lista(doc23)
    rv.seleccionar([])
    rv.mostrar_aspecto()
    pa = rv.panel_aspecto
    wa = pa.widgets["aspecto"]
    r.check(len(lista_r) == 1 and doc23.propiedades[piezas[0]].get("aspecto") == lista_r[0]["id"]
            and wa.diseno == lista_r and rv.lienzo.objetos[piezas[0]]["acabado"]["nombre"] == "Hormigón - Liso",
            "P25e: Aceptar en RENDERIZAR crea la entrada en «En este diseño» y se ve en el lienzo")
    rv.lienzo.encuadrar()
    ancho_l, alto_l = rv.lienzo.width(), rv.lienzo.height()
    hit_r = next((h for fx in (0.5, 0.45, 0.55, 0.4, 0.6, 0.35, 0.65)
                  if (h := rv.lienzo.elegir_entidad(QPoint(int(ancho_l * fx), alto_l // 2), {"cara"}))), None)
    r.check(hit_r is not None and hit_r["tipo"] == "cara", "P25e: el lienzo de RENDERIZAR elige caras")
    if hit_r is not None:
        rv.lienzo.entidad_elegida.emit(hit_r)
        wa.elegir(aspectos_core.buscar("Pintura - Brillante (Rojo)"), desde_biblioteca=True)
        pa.boton_ok.click()
        cuerpo_r = hit_r["cuerpo"]
        r.check(len(doc23.propiedades[cuerpo_r].get("caras", [])) == 1
                and len([m for m in rv.lienzo._mallas if m["id"] == cuerpo_r]) == 2,
                "P25e: Aceptar pinta solo la cara elegida en el lienzo de RENDERIZAR")
    else:
        pa.cancelar()
    for _ in range(2 if hit_r is not None else 1):          # cada Aceptar es UN paso de deshacer
        doc23.deshacer()
    rv.actualizar()
    r.check(not aspectos_doc.lista(doc23) and not any(doc23.propiedades.get(c) for c in piezas),
            "P25e: deshacer saca lo aplicado en RENDERIZAR (un paso por Aceptar)")
    rv.close()
    doc23.modificado = False
    v.doc.modificado = False
    v.abrir_ruta(str(ruta))
    QTest.qWait(100)

    # 8) Autoguardado
    v.doc.modificado = True
    v.autoguardar()
    proyecto.esperar_autoguardado()                          # el ZIP se escribe en un hilo
    auto = proyecto.ruta_autoguardado(v.doc)
    r.check(auto.exists(), f"Autoguardado escrito: {auto.name}")
    # 8b) Recuperación y alerta de cambios sin guardar (revisión del 2026-10-17)
    sin_titulo = Documento()
    sin_titulo.modificado = True
    huerfana = proyecto.autoguardar(sin_titulo)
    rec = proyecto.abrir_recuperado(huerfana)
    r.check(rec.modificado and rec.nombre == "Recuperado" and proyecto.ruta_autoguardado(rec) == huerfana,
            "Recuperar una copia «Sin título» la deja como documento «Recuperado» con la misma copia")
    proyecto.guardar(rec, carpeta / "recuperado.omnicad")
    proyecto.borrar_autoguardado(rec)
    r.check(not huerfana.exists(), "Guardar un recuperado borra la copia original (no vuelve a ofrecerse)")
    exec_real = QMessageBox.exec
    QMessageBox.exec = lambda self: 0                        # como cerrar el cartel con Esc o con la X
    try:
        elegido = v._preguntar("¿Guardar los cambios?", ("Guardar", "No guardar", "Cancelar"))
    finally:
        QMessageBox.exec = exec_real
    r.check(elegido == 2, "Esc en «¿Guardar los cambios?» elige Cancelar, no «No guardar»")
    v.doc.modificado = True
    v.autoguardar()
    proyecto.borrar_autoguardado(v.doc)
    v.doc.modificado = False
    v.close()
    _app.removeEventFilter(filtro)
    print(f"\nResultado: {'TODO OK' if r.fallas == 0 else f'{r.fallas} FALLA(S)'} — archivos en {carpeta}")
    return 0 if r.fallas == 0 else 1
