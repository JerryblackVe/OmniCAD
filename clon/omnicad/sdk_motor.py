"""P-396 (SDK 1.15): operaciones de plugin cuyo cálculo lo hace un motor externo (.omplugin), en cualquier lenguaje.

La operación declara su tarjeta como cualquier otra. Acá se arma el pedido (JSON de datos simples, sin objetos de
OmniCAD ni de OpenCascade), se corre la tarea con el aislamiento y los topes del SDK 2.1 y se lee la geometría que
dejó el motor. El protocolo está en docs/plugins/README.md › «Motor externo». Sin Qt."""
import json
from functools import partial

import numpy as np

from . import sdk_datos_nativos as datos_nativos
from .nucleo import consultas, intercambio
from .nucleo import geometria as geo
from .nucleo import malla as ml
from .timeline import entidades as ent
from .timeline.operaciones import (OPERACIONES_CUERPO, ErrorOperacion, Operacion, _exigir_cuerpo_con_volumen,
                                   aplicar_resultado)
from .timeline.parametros import ANGULO, ESCALAR, LONGITUD

PROTOCOLO = 1
PUERTO_PEDIDO, PUERTO_RESULTADO = "pedido", "resultado"
DEFLEXION = 0.02        # mm: cuánto se aparta la malla (o la polilínea) enviada de la geometría exacta
_MAGNITUDES = {"longitud": LONGITUD, "angulo": ANGULO, "escalar": ESCALAR}


def _lista(punto):
    return [float(x) for x in punto]


def _geometria(entidad, tipos):
    """Lo que un motor necesita de una selección: números, listas y textos."""
    dato = {"tipo": entidad.tipo}
    if entidad.plano is not None:
        p = entidad.plano
        dato["plano"] = {"origen": _lista(p.origen), "normal": _lista(p.normal), "x": _lista(p.u)}
    if "eje" in tipos:
        origen, direccion = ent.como_eje(entidad)
        dato["eje"] = {"punto": _lista(origen), "direccion": _lista(direccion)}
    if entidad.punto is not None:
        dato["punto"] = _lista(entidad.punto)
    forma = entidad.forma
    if forma is None or entidad.tipo == "vertice":
        return dato
    if entidad.tipo in ("arista", "curva_boceto"):
        dato["polilineas"] = [[_lista(p) for p in linea] for linea in geo.polilineas_aristas(forma, DEFLEXION)]
        return dato
    if isinstance(forma, ml.Malla):
        vertices, triangulos = forma.vertices, forma.caras
    else:       # sobre una copia: la malla que usa el visor queda como estaba
        copia = consultas.copia_sin_malla(forma)
        vertices, triangulos = geo.triangulos_indexados(copia, DEFLEXION)
        if entidad.plano is not None and entidad.tipo != "cuerpo":
            # Una cara plana va siempre en sentido antihorario vista desde la normal que se informa.
            a, b, c = (vertices[triangulos[:, i]] for i in range(3))
            if (np.cross(b - a, c - a) @ entidad.plano.normal).sum() < 0:
                triangulos = triangulos[:, ::-1]
    dato["vertices"] = [_lista(v) for v in vertices]
    dato["triangulos"] = [[int(i) for i in t] for t in triangulos]
    return dato


def _escribir_exacta(formas, formato, ruta):
    compuesto = geo.compuesto([consultas.copia_sin_malla(f) for f in formas])    # sin la malla del visor
    if formato == "step":
        intercambio.escribir_step(compuesto, ruta)
    elif not intercambio.escribir_brep_exportacion(compuesto, ruta):
        raise OSError("No se pudo escribir el BREP")


class OperacionMotor(Operacion):
    """Base de una operación que calcula un motor externo. La clase declara `MOTOR = (id_del_omplugin, tarea)` y su
    tarjeta con `plugin.comando`; no escribe `ejecutar` ni `dependencias`. La tarea del .omplugin tiene el puerto de
    entrada «pedido» (json, «source»: «file») y el de salida «resultado» (brep, step, stl o 3mf).
    Con un campo «operacion» (opciones nuevo/unir/cortar/intersecar) y, si se quiere, «objetivos» (cuerpos), la base
    aplica la booleana con el sólido BREP o STEP del motor (SDK 1.25): esos dos campos no viajan en el pedido.
    Si la tarea declara un puerto de entrada brep o step con el nombre de un campo de selección, además de los
    triángulos recibe la geometría exacta (SDK 1.26).
    Con `PREVIA_APROXIMADA = True`, la vista previa de la tarjeta (mientras se arrastra o se tipea) manda además
    «previa»: true en el pedido, para que el motor calcule más grueso y rápido; Aceptar y reconstruir no la mandan
    y piden siempre el resultado exacto (SDK 1.27)."""
    MOTOR = None
    CALCULO_APARTE = True       # su previa, Aceptar y el recálculo no se hacen en el hilo de la ventana

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        motor = cls.MOTOR
        if not (isinstance(motor, tuple) and len(motor) == 2 and all(isinstance(x, str) and x for x in motor)):
            raise TypeError(f"{cls.__name__}: declará MOTOR = (\"id_del_omplugin\", \"tarea\")")

    def _campos(self):
        """(clave, tipo, extras) de los campos de la tarjeta que se ven con los valores de este paso."""
        from . import sdk

        declarado = sdk.COMANDOS_VISUALES.get(self.TIPO)
        if declarado is None:
            raise ErrorOperacion("La operación con motor externo necesita su tarjeta (plugin.comando)")
        campos = declarado[1]
        visibles = sdk._campos_activos(campos, self.p)     # lo gris tampoco viaja
        return [(clave, tipo, extras) for clave, _etiqueta, tipo, extras in map(sdk.partes_campo, campos)
                if clave in visibles and tipo != "calculado"]

    def _booleana(self, campos):
        """P-439: ¿la tarjeta declara «operacion» con las de Fusion? Un «operacion» con otras opciones es del plugin."""
        return any(clave == "operacion" and tipo == "opciones" and set(extras["opciones"]) <= OPERACIONES_CUERPO.keys()
                   for clave, tipo, extras in campos)

    def dependencias(self):
        from . import sdk

        deps = super().dependencias()
        for campo in (sdk.COMANDOS_VISUALES.get(self.TIPO) or (None, ()))[1]:
            if campo[0] in self.p and sdk.tipos_seleccion(campo[2]):
                valor = self.p[campo[0]]
                refs = valor if isinstance(valor, list) else [valor]
                deps |= ent.dependencias_de([{"tipo": "cuerpo", "cuerpo": r} if isinstance(r, str) else r for r in refs])
        return deps

    def pedido(self, estado, ctx):
        """El diccionario que recibe el motor: «protocolo», «operacion» y «valores», un valor por campo de la tarjeta
        (longitudes en mm y ángulos en grados, ya evaluados; las selecciones, como geometría). «previa»: true solo en la
        vista previa de una clase con `PREVIA_APROXIMADA`."""
        from . import sdk

        valores = {}
        campos = self._campos()
        if self._booleana(campos):
            campos = [c for c in campos if c[0] not in ("operacion", "objetivos")]
        for clave, tipo, extras in campos:
            seleccion = sdk.tipos_seleccion(tipo)
            if tipo == "archivo":
                raise ErrorOperacion("Un motor externo corre aislado: no puede leer archivos del usuario")
            if seleccion:
                if extras.get("opcional") and self.p[clave] in (None, "", []):
                    continue
                datos = [_geometria(e, seleccion[0]) for e in sdk.resolver_seleccion(self.p[clave], estado, tipo)]
                valores[clave] = datos if seleccion[1] else datos[0]
            elif tipo in _MAGNITUDES:
                valores[clave] = float(ctx.evaluar(self.p[clave], _MAGNITUDES[tipo]))
            else:
                valores[clave] = self.p[clave]
        pedido = {"protocolo": PROTOCOLO, "operacion": self.TIPO, "valores": valores}
        if ctx.previa_aproximada:       # `previsualizar` ya lo pone en falso si la clase no la admite
            pedido["previa"] = True
        return pedido

    def _exactas(self, tarea, campos, estado):
        """{puerto: escritor} de los puertos brep o step de la tarea que se llaman como un campo de selección: un
        compuesto con un elemento por elegido, en el orden del pedido."""
        from . import sdk

        entradas = {}
        for clave, tipo, extras in campos:
            puerto = tarea.get("inputs", {}).get(clave, {})
            if puerto.get("format") not in ("brep", "step") or not sdk.tipos_seleccion(tipo):
                continue
            if extras.get("opcional") and self.p[clave] in (None, "", []):
                continue
            formas = [e.forma for e in sdk.resolver_seleccion(self.p[clave], estado, tipo)]
            if any(f is None or isinstance(f, ml.Malla) for f in formas):    # sin el archivo: nunca a medias
                if puerto.get("required", True):
                    raise ValueError(f"«{puerto['label']}» pide geometría exacta: lo elegido es una malla o una "
                                     "referencia sin forma")
                continue
            entradas[clave] = partial(_escribir_exacta, formas, puerto["format"])
        return entradas

    def ejecutar(self, estado, ctx):
        from . import sdk
        from . import sdk_ejecutor_nativo as ejecutor
        from . import sdk_gestor_nativo as gestor
        from . import sdk_paquetes_nativos as paquetes
        from . import sdk_puertos_nativos as puertos
        from . import sdk_tareas_nativas as tareas

        plugin, tarea_id = self.MOTOR
        texto = json.dumps(self.pedido(estado, ctx), allow_nan=False)
        campos = self._campos()
        booleana = self._booleana(campos)
        operacion = self.p["operacion"] if booleana else "nuevo"
        if operacion not in OPERACIONES_CUERPO:
            raise ErrorOperacion(f"Operación desconocida: {operacion}")
        objetivos = []          # vacío: los cuerpos que toque (automático)
        if operacion != "nuevo":
            for clave, tipo, _extras in campos:
                if clave == "objetivos" and self.p[clave] not in (None, "", []):
                    objetivos = [e.cuerpo for e in sdk.resolver_seleccion(self.p[clave], estado, tipo)]
        sin_solido = (None if operacion == "nuevo" else
                      f"Motor «{plugin}»: para {OPERACIONES_CUERPO[operacion].lower()} tiene que devolver un sólido "
                      "BREP o STEP (STL y 3MF quedan como malla)")
        try:
            registro = gestor.instalados().get(plugin)
            if sin_solido and registro is not None:      # se sabe por el manifiesto: no correr el motor para nada
                salidas = registro["manifest"]["tasks"].get(tarea_id, {}).get("outputs", {})
                if salidas.get(PUERTO_RESULTADO, {}).get("format") in ("stl", "3mf"):
                    raise ErrorOperacion(sin_solido)
            if registro is not None and "aplicar_resultados" not in registro["manifest"]["permissions"]:
                raise PermissionError("su paquete no pide permiso para cambiar el documento")
            enviados = [c for c in campos if not (booleana and c[0] in ("operacion", "objetivos"))]
            entradas = ({} if registro is None else
                        self._exactas(registro["manifest"]["tasks"].get(tarea_id, {}), enviados, estado))
            entradas[PUERTO_PEDIDO] = lambda ruta: ruta.write_text(texto, encoding="utf-8")
            ejecucion = ejecutor.iniciar_tarea(plugin, tarea_id, entradas=entradas)
        except (ValueError, PermissionError, OSError) as exc:
            raise ErrorOperacion(f"Motor «{plugin}»: {exc}") from exc
        try:
            estado_motor = ejecucion.esperar()
            lineas = ejecucion.salida_motor.splitlines()
            if estado_motor != "terminado":
                detalle = next((s[6:] for s in reversed(lineas) if s.startswith("ERROR ")), ejecucion.mensaje)
                raise ErrorOperacion(f"Motor «{plugin}»: {detalle[:300]}")
            try:
                salida = puertos.leer_salidas(ejecucion.carpeta, registro["manifest"]["tasks"][tarea_id],
                                              paquetes.EXTENSIONES, tareas.TOPE_RESULTADO, tareas.leer_resultado)
                resultado = salida[PUERTO_RESULTADO]["resultado"]
            except (ValueError, KeyError, OSError) as exc:
                raise ErrorOperacion(f"Motor «{plugin}»: no dejó un resultado válido ({exc})") from exc
        finally:
            ejecucion.cancelar()        # sin efecto si ya terminó
            ejecucion.esperar()
            ejecucion.descartar()
        for linea in lineas:
            if linea.startswith("AVISO "):
                ctx.aviso(linea[6:300])
        if isinstance(resultado, datos_nativos.Datos):
            raise ErrorOperacion(f"Motor «{plugin}»: el resultado tiene que ser geometría (brep, step, stl o 3mf)")
        solido = not isinstance(resultado, ml.Malla) and bool(geo.solidos(resultado))
        if sin_solido and not solido:       # un BREP o STEP sin sólidos (solo caras)
            raise ErrorOperacion(sin_solido)
        if isinstance(resultado, ml.Malla):
            estado.nuevo_cuerpo(self.id, resultado, "malla")
        else:
            afectados = aplicar_resultado(estado, ctx, self.id, resultado, operacion, objetivos,
                                          tipo="solido" if solido else "superficie")
            self._registrar_usados(afectados)
            _exigir_cuerpo_con_volumen(estado, afectados)
