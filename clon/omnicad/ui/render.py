# -*- coding: utf-8 -*-
"""
Espacio de trabajo RENDERIZAR (Fusion › Render): ventana propia con su cinta (CONFIGURAR, RENDERIZAR EN EL
LIENZO, RENDERIZAR, TERMINAR RENDERIZAR), el lienzo con el modelo, «Aspecto» y «Configuración de escena»
como paneles flotantes (como los diálogos de Fusion) y la Galería de renders abajo.

Punto de entrada para la ventana principal:
    ventana = VentanaRender(doc, parent)     # doc: timeline.documento.Documento
    ventana.desde_dict(datos)                # opcional: escena y cámara guardadas con `a_dict()`
    ventana.show()
    datos = ventana.a_dict()                 # {"version", "escena", "camara", "lienzo"}; `cambiado` avisa
Los aspectos se guardan EN EL DOCUMENTO (entran en deshacer y en el proyecto) con las mismas funciones que el panel
Aspecto del espacio Diseño y las herramientas `set_appearance` / `edit_appearance` (`timeline/aspectos_doc.py`): cada
aspecto aplicado entra en «En este diseño» y cada cuerpo (o cara) guarda "apariencia" [r, g, b], "acabado" {nombre,
categoria, metalico, rugosidad, transparencia, barniz, patron, color2} y el id de su aspecto. El lienzo dibuja aparte
cada cara con aspecto propio.

Lienzo (`LienzoRender`, también lo usa ANIMACIÓN): un Visor3D (misma navegación con el ratón y ViewCube)
con un camino GLSL propio: sombreado por píxel (Fresnel + Blinn-Phong según la rugosidad, reflejo del
entorno, barniz, vetas 3D de madera), mapa de sombras con filtrado de Poisson, plano de suelo que recibe
sombras y reflejos, oclusión ambiental en espacio de pantalla y anti-alias (multimuestreo; con «Renderizar en
el lienzo», supermuestreo). Es el mismo modelo que `nucleo.render_cpu`, que hace la imagen cuando no hay
OpenGL o si se elige el motor de CPU. Si el GLSL no compila, el lienzo dibuja como el Visor3D.
"""
import ctypes
import json
import logging
import math
import errno
import io
import os
import time
import weakref
from pathlib import Path

import numpy as np
from OpenGL import GL
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QBrush, QColor, QIcon, QImage, QKeySequence, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap, QRadialGradient, QShortcut)
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QFrame, QHBoxLayout, QLabel, QLayout, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QProgressDialog,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QTabWidget, QToolButton,
                               QVBoxLayout, QWidget)

from .. import NOMBRE_APP, api, deshabilitado
from ..api import atajos
from ..api.herramientas_inspeccion import _distancia, _esquinas
from ..api.herramientas_render import TOPE_PIXELES     # un solo tope de imagen para la ventana y la API (B-2527)
from ..nucleo import aspectos as asp
from ..nucleo import render_cpu as rc
from ..nucleo import render_estilos as rs
from ..nucleo.geometria import ErrorGeometria
from ..nucleo.malla import caja_columnas
from ..timeline import analisis_vista as av
from ..timeline import aspectos_doc as ad
from ..timeline.analisis_vista import cortes_de_cuerpo
from ..timeline.ops_ensamblar import cuerpos_ocultos
from ..timeline.ops_insertar import calcomanias_vigentes
from ..timeline.operaciones import propiedades_cuerpo
from . import estilo_asas, temas
from .comando import ContextoComando, PanelComando, hit_desde_ref, preseleccion
from .comandos.aspecto import Aspecto
from .formulario import NumeroDecimal     # B-202: acepta «0.25» y «0,25»
from .cinta import ESPACIOS, accion_secundaria, grupo_secundario
from .formulario import ANCHOS, Seccion, armar_cabecera, fila_mensaje, poner_mensaje, recordar_en_experto
from .guardar_archivo import con_extension, confirmar_reemplazo, pedir_ruta
from .iconos import _caja, icono
from .superposiciones import AreaVisor
from ..nucleo.render_cpu import ENTORNOS, cielo_de, color_y_acabado, malla_suave, malla_suave_aparte  # noqa: F401 — se re-exportan (tests, animación)
from .visor3d import ConfigVista, Visor3D, aristas_cuerpo, primer_rayo_triangulos, rayo_caja

log = logging.getLogger(__name__)
_F = np.float32


# =============================================================== utilidades


# =============================================================== GLSL
def _glsl_vec2s(pares):
    return ", ".join(f"vec2({a:.4f}, {b:.4f})" for a, b in pares)


def _nucleo_ssao():
    rng = np.random.default_rng(7)               # el mismo núcleo que render_cpu._ssao
    dirs = rng.normal(size=(12, 3))
    dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
    escalas = 0.25 + 0.75 * (np.arange(1, 13) / 12) ** 2
    return (", ".join(f"vec3({a:.4f}, {b:.4f}, {c:.4f})" for a, b, c in dirs),
            ", ".join(f"{e:.4f}" for e in escalas))


_SSAO_DIRS, _SSAO_ESC = _nucleo_ssao()
_COMUN = """
uniform vec3 u_arriba; uniform vec3 u_abajo; uniform float u_int; uniform float u_brillo; uniform float u_exposicion;
uniform vec3 u_luz[3]; uniform vec2 u_tiras[3];
uniform sampler2D u_sombras; uniform mat4 u_luz_mat; uniform int u_con_sombras;
uniform float u_texel; uniform float u_pcf; uniform float u_sesgo;
const vec2 DISCO[16] = vec2[16](%(disco)s);
const float TIRAS[3] = float[3](%(tiras)s);
vec3 a_lineal(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
vec3 a_srgb(vec3 c) { c = clamp(c, 0.0, 1.0); return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
float suave(float a, float b, float x) { float t = clamp((x - a) / (b - a), 0.0, 1.0); return t * t * (3.0 - 2.0 * t); }
vec3 radiancia(vec3 d) {
    vec3 c = mix(a_lineal(u_abajo), a_lineal(u_arriba), suave(-0.25, 0.85, d.z)) * (1.0 - 0.55 * suave(0.05, -0.35, d.z));
    float caja = 5.0 * suave(0.93, 0.975, dot(d, u_luz[0])) + 2.2 * suave(0.95, 0.985, dot(d, u_luz[1]))
               + 2.6 * suave(0.955, 0.988, dot(d, u_luz[2])) + 1.4 * suave(0.90, 0.97, d.z);
    float hxy = length(d.xy);
    if (hxy > 1e-6) {
        vec2 h = d.xy / hxy;
        float banda = suave(-0.75, -0.45, d.z) * (1.0 - suave(0.55, 0.8, d.z));
        for (int i = 0; i < 3; i++) caja += TIRAS[i] * suave(0.985, 0.997, dot(h, u_tiras[i])) * banda;
    }
    return (c + caja * 0.55 * u_int) * u_brillo;
}
vec3 irradiancia(vec3 n) {
    return (mix(a_lineal(u_abajo), a_lineal(u_arriba), 0.5 + 0.5 * n.z) + 0.18 * u_int) * u_brillo * 0.9;
}
vec3 tonos(vec3 c) {
    vec3 x = c * exp2(u_exposicion) * 0.8;
    return a_srgb((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14));
}
float sombra(vec3 p, vec3 n) {
    if (u_con_sombras == 0) return 1.0;
    vec4 q = u_luz_mat * vec4(p + n * u_texel * 1.5, 1.0);
    if (q.x < 0.0 || q.y < 0.0 || q.x > 1.0 || q.y > 1.0) return 1.0;
    float luz = 0.0;
    for (int i = 0; i < 16; i++) {
        float d = texture2D(u_sombras, q.xy + DISCO[i] * u_pcf).r;
        luz += (d >= 0.99999 || q.z <= d + u_sesgo) ? 1.0 : 0.0;
    }
    return luz / 16.0;
}
""" % {"disco": _glsl_vec2s(rc.DISCO_PCF), "tiras": ", ".join(f"{k:.3f}" for _a, k in rc.TIRAS)}

_VS_CUERPO = """#version 120
uniform mat4 u_vp; uniform mat4 u_modelo;
varying vec3 v_pos; varying vec3 v_nor; varying vec3 v_loc;
void main() {
    vec4 p = u_modelo * gl_Vertex;
    v_pos = p.xyz; v_nor = mat3(u_modelo) * gl_Normal; v_loc = gl_MultiTexCoord0.xyz;
    gl_Position = u_vp * p;
}
"""
_FS_CUERPO = """#version 120
%(comun)s
uniform vec3 u_ojo; uniform vec3 u_atras; uniform int u_orto;
uniform vec3 u_color; uniform vec3 u_color2; uniform float u_met; uniform float u_rug; uniform float u_transp;
uniform float u_barniz; uniform int u_madera; uniform int u_modo;
uniform sampler2D u_prof; uniform int u_con_ao; uniform mat4 u_vista; uniform mat4 u_proy; uniform float u_radio_ao;
uniform float u_lejos; uniform float u_z_suelo; uniform int u_emisivo;
varying vec3 v_pos; varying vec3 v_nor; varying vec3 v_loc;
const vec3 NUCLEO[12] = vec3[12](%(dirs)s);
const float ESCALA[12] = float[12](%(esc)s);
const float INTENS[3] = float[3](%(intens)s);
vec3 veta(vec3 q, vec3 c1, vec3 c2) {
    float r = sqrt(q.x * q.x + q.z * q.z);
    float w = r * 0.15 + 0.6 * sin(q.y * 0.02 + q.x * 0.05) + 0.2 * sin(q.y * 0.08 + q.z * 0.11);
    float anillo = pow(0.5 + 0.5 * sin(6.2831853 * w), 3.0);
    float fibra = 0.5 + 0.5 * sin(q.x * 1.7 + sin(q.y * 0.03) * 2.0);
    return mix(c1, c2, clamp(anillo * 0.45 + fibra * 0.10, 0.0, 1.0));
}
float vista_z(vec2 uv) {
    float d = texture2D(u_prof, uv).r;
    if (d >= 1.0) return -1e9;
    float ndc = d * 2.0 - 1.0;
    if (u_orto == 1) return -ndc * u_lejos;
    return -u_proy[3][2] / (ndc + u_proy[2][2]);
}
float oclusion(vec3 p, vec3 n) {
    if (u_con_ao == 0) return 1.0;
    vec3 pv = (u_vista * vec4(p, 1.0)).xyz;
    vec3 nv = normalize(mat3(u_vista) * n);
    float giro = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) * 6.2831853;
    float c = cos(giro), s = sin(giro), occ = 0.0;
    for (int i = 0; i < 12; i++) {
        vec3 d = vec3(c * NUCLEO[i].x - s * NUCLEO[i].y, s * NUCLEO[i].x + c * NUCLEO[i].y, NUCLEO[i].z);
        if (dot(d, nv) < 0.0) d = -d;
        vec3 q = pv + d * u_radio_ao * ESCALA[i];
        vec4 k = u_proy * vec4(q, 1.0);
        vec2 uv = k.xy / k.w * 0.5 + 0.5;
        if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0) continue;
        float zs = vista_z(uv);
        float rango = suave(0.0, 1.0, u_radio_ao / max(abs(zs - pv.z), 1e-6));
        if (zs > q.z + u_radio_ao * 0.02) occ += rango;
    }
    return clamp(1.0 - occ / 12.0 * 1.1, 0.25, 1.0);
}
void main() {
    if (u_modo == 3 && v_pos.z > u_z_suelo) discard;      // reflejo de lo que quedó debajo del suelo
    vec3 n = normalize(v_nor);
    vec3 v = (u_orto == 1) ? u_atras : normalize(u_ojo - v_pos);
    if (dot(n, v) < 0.0) n = -n;
    vec3 base = (u_madera == 1) ? veta(v_loc, u_color, u_color2) : u_color;
    if (u_modo == 2) { gl_FragColor = vec4(mix(vec3(1.0), a_srgb(base), u_transp), 1.0); return; }
    if (u_emisivo == 1) { gl_FragColor = vec4(a_srgb(base), 1.0); return; }     // tapas y líneas del corte: sin luces
    float sh = (u_modo == 3) ? 1.0 : sombra(v_pos, n);
    float ao = (u_modo == 0) ? oclusion(v_pos, n) : 1.0;
    float nv = clamp(dot(n, v), 1e-4, 1.0);
    vec3 f0 = mix(vec3(0.04), base, u_met);
    vec3 fr = f0 + (max(vec3(1.0 - u_rug), f0) - f0) * pow(1.0 - nv, 5.0);
    float a = max(u_rug * u_rug, 0.002);
    float sp = clamp(2.0 / (a * a) - 2.0, 1.0, 4096.0);
    vec3 dif = irradiancia(n) * ao;
    vec3 esp = vec3(0.0);
    for (int i = 0; i < 3; i++) {
        float nl = clamp(dot(n, u_luz[i]), 0.0, 1.0);
        float inten = INTENS[i] * u_int * u_brillo * nl * ((i == 0) ? sh : 1.0);
        dif += vec3(inten);
        vec3 h = normalize(v + u_luz[i]);
        esp += fr * inten * (sp + 2.0) / 25.1327412 * pow(clamp(dot(n, h), 0.0, 1.0), sp);
    }
    vec3 r = 2.0 * nv * n - v;
    vec3 nitido = radiancia(r);
    vec3 env = mix(nitido, irradiancia(r), clamp(u_rug * 1.6, 0.0, 1.0));
    float occl = 0.5 + 0.5 * ao;
    esp += fr * env * occl;
    if (u_barniz > 0.0) {
        float fc = (0.04 + 0.96 * pow(1.0 - nv, 5.0)) * u_barniz;
        esp = esp * (1.0 - fc) + fc * nitido * occl;
        dif *= 1.0 - fc;
    }
    dif *= base * (1.0 - u_met);
    if (u_modo == 4) {
        gl_FragColor = vec4(tonos(dif + esp) * (1.0 - u_transp), 1.0 - u_transp);
    } else if (u_modo == 1) {
        float frm = (fr.x + fr.y + fr.z) / 3.0;
        float cobertura = 1.0 - u_transp * (1.0 - frm);        // lo que tapa el cuerpo; el resto deja ver lo de atrás
        gl_FragColor = vec4(tonos((1.0 - u_transp) * (dif + esp) + u_transp * esp) * cobertura, cobertura);
    } else {
        gl_FragColor = vec4(tonos(dif + esp), 1.0);
    }
}
"""
_VS_SIMPLE = """#version 120
uniform mat4 u_vp; uniform mat4 u_modelo;
varying vec3 v_pos;
void main() { vec4 p = u_modelo * gl_Vertex; v_pos = p.xyz; gl_Position = u_vp * p; }
"""
_FS_PROF = """#version 120
void main() { gl_FragColor = vec4(1.0); }
"""
_FS_SUELO = """#version 120
%(comun)s
uniform vec3 u_centro; uniform float u_rxy; uniform float u_fuerza; uniform sampler2D u_refl; uniform int u_con_refl;
uniform vec2 u_tam; uniform float u_desenfoque;
varying vec3 v_pos;
void main() {
    float fade = 1.0 - suave(u_rxy * 0.9, u_rxy * 3.2, length(v_pos.xy - u_centro.xy));
    float osc = %(oscuridad)s * (1.0 - sombra(v_pos, vec3(0.0, 0.0, 1.0))) * fade;
    vec3 refl = vec3(0.0); float f = 0.0;
    if (u_con_refl == 1) {
        vec2 uv = gl_FragCoord.xy / u_tam;
        vec4 acum = texture2D(u_refl, uv);
        for (int i = 0; i < 16; i++) acum += texture2D(u_refl, uv + DISCO[i] * u_desenfoque / u_tam);
        if (acum.a > 0.001) { refl = acum.rgb / acum.a; f = u_fuerza * fade * acum.a / 17.0; }
    }
    gl_FragColor = vec4(refl * f * (1.0 - osc), 1.0 - (1.0 - f) * (1.0 - osc));
}
"""
_VS_FONDO = """#version 120
uniform mat4 u_inv;
varying vec3 v_dir;
void main() {
    vec4 a = u_inv * vec4(gl_Vertex.xy, -1.0, 1.0); vec4 b = u_inv * vec4(gl_Vertex.xy, 1.0, 1.0);
    v_dir = b.xyz / b.w - a.xyz / a.w;
    gl_Position = vec4(gl_Vertex.xy, 0.9999, 1.0);
}
"""
_FS_FONDO = """#version 120
uniform int u_tipo; uniform vec3 u_color; uniform vec3 u_arriba; uniform vec3 u_abajo;
varying vec3 v_dir;
float suave(float a, float b, float x) { float t = clamp((x - a) / (b - a), 0.0, 1.0); return t * t * (3.0 - 2.0 * t); }
void main() {
    vec3 d = normalize(v_dir);
    gl_FragColor = (u_tipo == 1) ? vec4(u_color, 1.0) : vec4(mix(u_abajo, u_arriba, suave(-0.35, 0.65, d.z)), 1.0);
}
"""
_VS_QUAD = """#version 120
void main() { gl_Position = vec4(gl_Vertex.xy, 0.0, 1.0); }
"""
_FS_REDUCIR = """#version 120
uniform sampler2D u_tex; uniform vec2 u_origen; uniform int u_ss;
void main() {
    vec4 acc = vec4(0.0);
    vec2 base = floor(gl_FragCoord.xy) * float(u_ss);
    for (int j = 0; j < 4; j++) for (int i = 0; i < 4; i++)
        if (i < u_ss && j < u_ss) acc += texture2D(u_tex, (base + vec2(float(i), float(j)) + 0.5) / u_origen);
    gl_FragColor = acc / float(u_ss * u_ss);
}
"""


class _Programa:
    """Programa GLSL (PyOpenGL) con caché de ubicaciones de uniformes."""

    def __init__(self, vs, fs):
        self.id = GL.glCreateProgram()
        for fuente, tipo in ((vs, GL.GL_VERTEX_SHADER), (fs, GL.GL_FRAGMENT_SHADER)):
            sh = GL.glCreateShader(tipo)
            GL.glShaderSource(sh, fuente)
            GL.glCompileShader(sh)
            if not GL.glGetShaderiv(sh, GL.GL_COMPILE_STATUS):
                raise RuntimeError(GL.glGetShaderInfoLog(sh).decode(errors="replace"))
            GL.glAttachShader(self.id, sh)
        GL.glLinkProgram(self.id)
        if not GL.glGetProgramiv(self.id, GL.GL_LINK_STATUS):
            raise RuntimeError(GL.glGetProgramInfoLog(self.id).decode(errors="replace"))
        self._locs = {}

    def usar(self):
        GL.glUseProgram(self.id)
        return self

    def _loc(self, nombre):
        if nombre not in self._locs:
            self._locs[nombre] = GL.glGetUniformLocation(self.id, nombre)
        return self._locs[nombre]

    def f(self, nombre, *valores):
        loc = self._loc(nombre)
        if loc >= 0:
            (GL.glUniform1f, GL.glUniform2f, GL.glUniform3f, GL.glUniform4f)[len(valores) - 1](loc, *map(float, valores))

    def i(self, nombre, valor):
        loc = self._loc(nombre)
        if loc >= 0:
            GL.glUniform1i(loc, int(valor))

    def m4(self, nombre, m):
        loc = self._loc(nombre)
        if loc >= 0:
            GL.glUniformMatrix4fv(loc, 1, GL.GL_FALSE, np.ascontiguousarray(np.asarray(m, _F).T))

    def v3(self, nombre, arr):
        loc = self._loc(nombre)
        if loc >= 0:
            a = np.ascontiguousarray(np.asarray(arr, _F).reshape(-1, 3))
            GL.glUniform3fv(loc, len(a), a)


class _FBO:
    """Framebuffer propio: color en textura (o renderbuffer multimuestreado) y profundidad en renderbuffer
    o en textura (para muestrearla: sombras y oclusión)."""

    def __init__(self, ancho, alto, color=True, prof_textura=False, muestras=0):
        self.ancho, self.alto, self.muestras = int(ancho), int(alto), int(muestras)
        self.id = int(GL.glGenFramebuffers(1))
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self.id)
        self.color = self.prof = None
        self.rbs = []
        if color:
            if self.muestras:
                rb = int(GL.glGenRenderbuffers(1))
                GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, rb)
                GL.glRenderbufferStorageMultisample(GL.GL_RENDERBUFFER, self.muestras, GL.GL_RGBA8, self.ancho, self.alto)
                GL.glFramebufferRenderbuffer(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_RENDERBUFFER, rb)
                self.rbs.append(rb)
            else:
                self.color = self._textura(GL.GL_RGBA8, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, GL.GL_LINEAR)
                GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D, self.color, 0)
        if prof_textura:
            self.prof = self._textura(GL.GL_DEPTH_COMPONENT24, GL.GL_DEPTH_COMPONENT, GL.GL_UNSIGNED_INT, GL.GL_NEAREST)
            GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT, GL.GL_TEXTURE_2D, self.prof, 0)
        else:
            rb = int(GL.glGenRenderbuffers(1))
            GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, rb)
            if self.muestras:
                GL.glRenderbufferStorageMultisample(GL.GL_RENDERBUFFER, self.muestras, GL.GL_DEPTH24_STENCIL8,
                                                    self.ancho, self.alto)
            else:
                GL.glRenderbufferStorage(GL.GL_RENDERBUFFER, GL.GL_DEPTH24_STENCIL8, self.ancho, self.alto)
            GL.glFramebufferRenderbuffer(GL.GL_FRAMEBUFFER, GL.GL_DEPTH_STENCIL_ATTACHMENT, GL.GL_RENDERBUFFER, rb)
            self.rbs.append(rb)
        if not color:
            GL.glDrawBuffer(GL.GL_NONE)
            GL.glReadBuffer(GL.GL_NONE)
        self.completo = GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) == GL.GL_FRAMEBUFFER_COMPLETE
        GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, 0)

    def _textura(self, interno, formato, tipo, filtro):
        GL.glActiveTexture(GL.GL_TEXTURE7)          # no tocar las unidades 0-3 que usa la pasada en curso
        t = int(GL.glGenTextures(1))
        GL.glBindTexture(GL.GL_TEXTURE_2D, t)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, interno, self.ancho, self.alto, 0, formato, tipo, None)
        for p, v in ((GL.GL_TEXTURE_MIN_FILTER, filtro), (GL.GL_TEXTURE_MAG_FILTER, filtro),
                     (GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE), (GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)):
            GL.glTexParameteri(GL.GL_TEXTURE_2D, p, v)
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        GL.glActiveTexture(GL.GL_TEXTURE0)
        return t

    def borrar(self):
        GL.glDeleteFramebuffers(1, [self.id])
        texturas = [t for t in (self.color, self.prof) if t]
        if texturas:
            GL.glDeleteTextures(texturas)
        if self.rbs:
            GL.glDeleteRenderbuffers(len(self.rbs), self.rbs)


# =============================================================== lienzo
def _por_procesador(info_gl):
    """¿El OpenGL del visor (`Visor3D.info_gl`) lo dibuja el procesador y no una placa de video?"""
    return any(n in info_gl.lower() for n in ("llvmpipe", "softpipe", "gdi generic"))


def _clave_cara(ref):
    return json.dumps(ref, sort_keys=True, default=str)


_LISO = {"metalico": 0.0, "rugosidad": 1.0, "transparencia": 0.0, "barniz": 0.0, "patron": ""}


def _malla_emisiva(objeto):
    """Una tapa o una línea de sección (`render_estilos.capas_a_objetos`) como malla del lienzo."""
    v = np.ascontiguousarray(objeto["v"], _F)
    return {"v": v, "n": np.ascontiguousarray(objeto["n"], _F), "loc": v, "seg": np.zeros((0, 3), _F), "indice": 0,
            "id": None, "color": tuple(objeto["color"]), "tipo": "solido", "acabado": _LISO, "emisivo": True,
            "caja": tuple(x.astype(float) for x in caja_columnas(v))}


def _cortar(mallas, corte):
    """Las mallas recortadas por las secciones de `corte` (`analisis_vista.combinar`), más sus tapas (B-2526)."""
    salida = []
    for m in mallas:
        cortes = cortes_de_cuerpo(corte["cortes"], corte["cortes_de"], m["id"])
        if not cortes:
            salida.append(m)
            continue
        for o in rs.recortar([{"v": m["v"], "n": m["n"], "local": m["loc"]}], cortes):
            v = np.ascontiguousarray(o["v"], _F)
            salida.append(dict(m, v=v, n=np.ascontiguousarray(o["n"], _F), loc=np.ascontiguousarray(o["local"], _F),
                               seg=np.ascontiguousarray(rs.recortar_segmentos(m["seg"], cortes), _F),
                               caja=tuple(x.astype(float) for x in caja_columnas(v))))
    tapas = [capa for capa in corte["capas"] if capa[0] == "tris"]
    return salida + [_malla_emisiva(o) for o in rs.capas_a_objetos(tapas, None, 1)]


def _coordenadas_veta(v, acabado, cuerpo):
    """Las coordenadas que mira la veta de la madera (`rc.coordenadas_veta`); los demás acabados no las usan."""
    return rc.coordenadas_veta(v, cuerpo).astype(_F) if acabado.get("patron") == "madera" else v


class _Marco(QWidget):
    """Sobre el lienzo: lo que queda afuera de la foto, oscurecido, y el borde de la imagen final (P-666)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.aspecto = None                 # ancho / alto de la imagen final; None: sin marco

    def hueco(self):
        """El rectángulo de la foto: el más grande con esa forma que entra en el lienzo."""
        ancho = min(self.width(), self.height() * self.aspecto)
        alto = ancho / self.aspecto
        return QRectF((self.width() - ancho) / 2, (self.height() - alto) / 2, ancho, alto)

    def paintEvent(self, _e):
        if self.aspecto is None:
            return
        p, h = QPainter(self), self.hueco()
        fuera = QPainterPath()
        fuera.addRect(QRectF(self.rect()))
        fuera.addRect(h)                    # regla par-impar: la foto queda sin tapar
        sombra = QColor(temas.color("fondo"))
        sombra.setAlpha(140)
        p.fillPath(fuera, sombra)
        p.setPen(QPen(QColor(temas.color("acento")), 2))
        p.drawRect(h.adjusted(1, 1, -1, -1))


class LienzoRender(Visor3D):
    """Visor3D con aspectos, entorno, sombras, suelo y oclusión (ver el docstring del módulo). Admite una
    matriz 4x4 por cuerpo (`set_transformaciones`) y opacidad por cuerpo (`opacidad`), para la animación."""
    navegacion_terminada = Signal()
    estado_render = Signal(str)
    marco = None                            # el _Marco; Visor3D ya pide las matrices antes de que exista

    def __init__(self, parent=None, escena=None):
        config = ConfigVista()
        config.estilo_visual = "sombreado"
        config.rejilla = False
        config.visibilidad = {k: False for k in config.visibilidad}
        config.efectos = {"cupula": True, "suelo": False, "sombra_suelo": False, "reflejo": False, "aa": True}
        super().__init__(parent, config)
        self.escena = rc.escena_normalizada(escena)
        self.alta_calidad = False           # «Renderizar en el lienzo»
        self.supermuestreo = 2              # del render en el lienzo
        self.secciones = None               # Análisis de sección visibles, ya combinados (B-2526)
        self.aristas = False                # dibujar las aristas encima (como «Sombreado con aristas visibles»)
        self.deflexion = 0.04
        self.objetos = {}                   # id de cuerpo → {"v0", "n0", "seg0", "color", "acabado", …}
        self.transformaciones = {}          # id de cuerpo → matriz 4x4 (animación)
        self.z_suelo = 0.0
        self._cache_mallas = {}             # id(forma) → (forma, v, n, aristas)
        self._gl = None                     # recursos GL (programas, fbos, vbos) o None
        self.gl_error = None
        self.ultimo_motor = None
        self._t_rueda = QTimer(self, singleShot=True, interval=350)
        self._t_rueda.timeout.connect(self.navegacion_terminada.emit)
        self.marco = _Marco(self)
        self.set_escena(self.escena)

    def set_marco(self, aspecto):
        self.marco.aspecto = aspecto
        self.marco.update()
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.marco.resize(self.size())

    # ------------------------------------------------------------ escena y modelo
    def set_escena(self, escena):
        self.escena = rc.escena_normalizada(escena)
        self.fov = rc.focal_a_fov(self.escena["focal"])
        self.config.camara = "ortografica" if self.escena["camara"] == "ortografica" else "perspectiva"
        self.config.entorno = self.escena["entorno"] if self.escena["entorno"] in ENTORNOS else "fotomaton"
        self.update()

    def cielo(self):
        return cielo_de(self.escena["entorno"])

    def _malla(self, forma, estado, caras=()):
        """(clave, (forma, v, n, aristas, {referencia: (v, n)})) del cuerpo sin sus caras con aspecto propio y de cada
        una de ellas. `caras`: [(referencia de la cara, sus propiedades)]; una que ya no existe no se dibuja."""
        refs = {_clave_cara(r): r for r, _p in caras}
        clave = (id(forma), tuple(sorted(refs)))
        if clave not in self._cache_mallas:
            pintadas = {k: c for k, r in refs.items() if (c := ad.cara_de(estado, r)) is not None}
            if pintadas:
                v, n, partes = malla_suave_aparte(forma, list(pintadas.values()), self.deflexion)
            else:
                (v, n), partes = malla_suave(forma, self.deflexion), []
            seg = aristas_cuerpo(forma) if self.aristas else np.zeros((0, 3), _F)
            self._cache_mallas[clave] = (forma, v, n, seg, dict(zip(pintadas, partes, strict=True)))
        return clave, self._cache_mallas[clave]

    def cargar(self, estado, propiedades=None, ocultos=()):
        """Muestra un estado del modelo con los aspectos de `propiedades` (las de `Documento.propiedades`), también
        los de las caras con aspecto propio (cada una se dibuja aparte, con su color y su acabado)."""
        propiedades = propiedades or {}
        self._estado, self._ocultos, self._excluir_bocetos = estado, frozenset(ocultos), ()
        objetos, formas, cache = {}, {}, {}
        for i, c in enumerate(estado.cuerpos.values()):
            props = propiedades_cuerpo(propiedades, c)
            caras = ad.caras_propias(props)
            clave, (forma, v, n, seg, aparte) = self._malla(c.forma, estado, caras)
            cache[clave] = self._cache_mallas[clave]
            partes = []
            for r, p in caras:
                cara = aparte.get(_clave_cara(r))
                if cara is not None and len(cara[0]):
                    cc, ac = rc.color_y_acabado_cara(c, props, p)
                    partes.append({"v0": cara[0], "n0": cara[1], "seg0": np.zeros((0, 3), _F), "color": cc,
                                   "acabado": ac, "loc0": _coordenadas_veta(cara[0], ac, v)})
            if c.id in ocultos or not (len(v) or partes):
                continue
            color, acabado = color_y_acabado(c, props)
            objetos[c.id] = {"v0": v, "n0": n, "seg0": seg, "color": color, "acabado": acabado, "indice": i,
                             "loc0": _coordenadas_veta(v, acabado, v),
                             "tipo": getattr(c, "tipo", "solido"), "nombre": propiedades.get(c.id, {}).get("nombre")
                             or c.nombre, "caras": partes}
            formas[c.id] = c.forma
        self._cache_mallas, self.objetos, self._formas = cache, objetos, formas
        vivos = {id(c.forma) for c in estado.cuerpos.values()}
        self._pick = {k: x for k, x in self._pick.items() if k in vivos}      # lo de formas que ya no existen se suelta
        self._pick_aristas = {k: x for k, x in self._pick_aristas.items() if k in vivos}
        self._pick_paquete = {k: x for k, x in self._pick_paquete.items() if k in vivos}
        self._bocetos = np.zeros((0, 3), _F)
        zs = [float(p["v0"][:, 2].min()) for o in objetos.values() for p in (o, *o["caras"]) if len(p["v0"])]
        self.z_suelo = min(zs) if zs else 0.0
        self._aplicar()

    def set_modelo(self, estado, ocultos=frozenset(), excluir_bocetos=(), apariencias=None):
        """Compatibilidad con Visor3D: colores sueltos (sin acabado)."""
        props = {cid: {"apariencia": list(c)} for cid, c in (apariencias or {}).items()}
        self.cargar(estado, props, ocultos)

    def set_transformaciones(self, matrices):
        self.transformaciones = {k: np.asarray(m, float) for k, m in (matrices or {}).items()}
        self._aplicar()

    def _aplicar(self):
        mallas = []
        # Lo transformado en el cuadro anterior, por parte y matriz: un cuerpo que no se movió conserva sus arreglos
        # (y su búfer en la placa de video, que se cachea por arreglo) en vez de recalcularlos y subirlos cada cuadro.
        anteriores, self._transformados = getattr(self, "_transformados", {}), {}
        for cid, o in self.objetos.items():
            M = self.transformaciones.get(cid)
            for parte in (o, *o["caras"]):               # el cuerpo y, aparte, sus caras con aspecto propio
                v, n, seg = parte["v0"], parte["n0"], parte["seg0"]
                if not len(v):
                    continue
                if M is not None and not np.allclose(M, np.identity(4)):
                    clave = (id(parte), M.tobytes())
                    hecho = anteriores.get(clave)
                    if hecho is None or hecho[0] is not parte:
                        R, t = M[:3, :3], M[:3, 3]
                        hecho = (parte, (v @ R.T + t).astype(_F), (n @ R.T).astype(_F),
                                 (seg @ R.T + t).astype(_F) if len(seg) else seg)
                    self._transformados[clave] = hecho
                    v, n, seg = hecho[1:]
                caja = anteriores.get(("caja", id(v)))
                if caja is None or caja[0] is not v:      # la caja también, por arreglo (retenido en la entrada)
                    caja = (v, tuple(x.astype(float) for x in caja_columnas(v)))
                self._transformados[("caja", id(v))] = caja
                mallas.append({"v": np.ascontiguousarray(v, _F), "n": np.ascontiguousarray(n, _F),
                               "seg": np.ascontiguousarray(seg, _F), "loc": parte["loc0"], "indice": o["indice"],
                               "id": cid, "color": tuple(parte["color"]), "tipo": o["tipo"],
                               "acabado": parte["acabado"], "caja": caja[1]})
        self._mallas = _cortar(mallas, self.secciones) if self.secciones else mallas
        self._hover_ent = None
        self.update()

    def objetos_render(self):
        """Los cuerpos visibles en el formato de `render_cpu.renderizar`."""
        return [{"v": m["v"], "n": m["n"], "local": m["loc"], "color": list(m["color"]), "acabado": m["acabado"],
                 "opacidad": float(self.opacidad.get(m["id"], 1.0)), "emisivo": m.get("emisivo", False)}
                for m in self._mallas]

    # ------------------------------------------------------------ cámara
    def camara_dict(self):
        return rc.camara(self.R, self.objetivo, self.distancia, self.fov, self.ortografica)

    def aplicar_camara(self, cam):
        if not cam:
            return
        R = np.asarray(cam["R"], float)
        u, b = R[1], R[2] / max(np.linalg.norm(R[2]), 1e-12)
        d = np.cross(u, b)
        d /= max(np.linalg.norm(d), 1e-12)
        self.R = np.array([d, np.cross(b, d), b])
        self.objetivo = np.asarray(cam["objetivo"], float)
        self.distancia = max(0.5, float(cam["distancia"]))
        self.update()

    def _matrices_tam(self, ancho, alto):
        return rc.matrices_camara(self.camara_dict(), max(ancho, 1) / max(alto, 1))

    def _matrices(self):
        """Las del lienzo. La foto usa el mismo alto de vista: si es más ancha que el lienzo, se abre el encuadre
        para que entre entera (solo en pantalla; la cámara guardada no cambia)."""
        ancho, alto = max(self.width(), 1), max(self.height(), 1)
        cam = self.camara_dict()
        if self.marco and self.marco.aspecto and self.marco.aspecto > ancho / alto:
            t = math.tan(math.radians(cam["fov"]) / 2) * self.marco.aspecto * alto / ancho
            cam["fov"] = math.degrees(2 * math.atan(t))
        return rc.matrices_camara(cam, ancho / alto)

    # ------------------------------------------------------------ selección de cuerpos y caras
    def triangulos_cuerpo(self, cid):
        """Todos los triángulos del cuerpo, también los de sus caras con aspecto propio."""
        partes = [m["v"] for m in self._mallas if m["id"] == cid]
        return np.concatenate(partes) if partes else np.zeros((0, 3), _F)

    def elegir_entidad(self, pos, filtros=None, a_traves=False):   # misma firma que Visor3D (cuerpos y caras)
        filtros = set(filtros if filtros is not None else (self.filtro or ()))
        if "cara" in filtros and not self.transformaciones:     # las caras las elige el visor, sobre la forma
            if filtros == {"cara"} or not QApplication.keyboardModifiers() & Qt.ShiftModifier:
                cara = super().elegir_entidad(pos, {"cara"}, a_traves)
                if cara is not None:
                    return cara
        if "cuerpo" not in filtros:
            return None
        o, d = self.rayo(pos)
        mejor = (np.inf, None)
        for m in self._mallas:
            if (m.get("emisivo") or self.opacidad.get(m["id"], 1.0) < 0.05 or not len(m["v"])
                    or rayo_caja(o, d, *m["caja"]) >= mejor[0]):
                continue
            t, _i = primer_rayo_triangulos(o, d, m["v"].reshape(-1, 3, 3), m, "bvh")
            if t < mejor[0]:
                mejor = (t, m)
        if mejor[1] is None:
            return None
        t, m = mejor
        return {"tipo": "cuerpo", "ref": {"tipo": "cuerpo", "cuerpo": m["id"]},
                "dibujo": [("tris", self.triangulos_cuerpo(m["id"]), None, 0.35)],
                "t": t, "punto": o + d * t, "cuerpo": m["id"]}

    def mousePressEvent(self, e):
        self._camara_al_apretar = self.camara_dict()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        navegando = self._accion in ("orbita", "encuadre", "zoom")
        super().mouseReleaseEvent(e)
        if navegando and self.camara_dict() != self._camara_al_apretar:
            self.navegacion_terminada.emit()

    def wheelEvent(self, e):
        super().wheelEvent(e)
        self._t_rueda.start()

    # ------------------------------------------------------------ OpenGL
    def initializeGL(self):
        super().initializeGL()
        try:
            disco = {"comun": _COMUN, "dirs": _SSAO_DIRS, "esc": _SSAO_ESC, "oscuridad": f"{rc.OSCURIDAD_SOMBRA:.3f}",
                     "intens": ", ".join(f"{k:.3f}" for k in rc.INTENSIDAD_LUCES)}
            self._gl = {"cuerpo": _Programa(_VS_CUERPO, _FS_CUERPO % disco),
                        "prof": _Programa(_VS_SIMPLE, _FS_PROF),
                        "suelo": _Programa(_VS_SIMPLE, _FS_SUELO % disco),
                        "fondo": _Programa(_VS_FONDO, _FS_FONDO),
                        "reducir": _Programa(_VS_QUAD, _FS_REDUCIR),
                        "fbos": {}}
            GL.glUseProgram(0)
            self.gl_error = None
        except Exception as e:  # noqa: BLE001 — sin GLSL el lienzo dibuja como el Visor3D
            self._gl = None
            self.gl_error = str(e)
            log.warning("Render en el lienzo sin GLSL: %s", e)

    def gl_disponible(self):
        return self._gl is not None and self.isValid() and self.context() is not None

    def _fbo(self, clave, ancho, alto, **kw):
        fbos = self._gl["fbos"]
        f = fbos.get(clave)
        if f is None or (f.ancho, f.alto) != (int(ancho), int(alto)) or f.muestras != kw.get("muestras", 0):
            if f is not None:
                f.borrar()
            f = fbos[clave] = _FBO(ancho, alto, **kw)
            if not f.completo:
                raise RuntimeError(f"Framebuffer incompleto ({clave} {ancho}×{alto}).")
        return f

    def _dibujar_malla(self, m, normales=True):
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._buffer_gl(m["v"]))
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
        if normales:
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._buffer_gl(m["n"]))
            GL.glNormalPointer(GL.GL_FLOAT, 0, ctypes.c_void_p(0))
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._buffer_gl(m["loc"]))
            GL.glTexCoordPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(m["v"]))

    def _clasificar(self):
        opacos, transp = [], []
        for m in self._mallas:
            op = float(self.opacidad.get(m["id"], 1.0))
            if op <= 0.01 or not len(m["v"]):
                continue
            (opacos if op >= 0.999 and m["acabado"]["transparencia"] < 0.02 else transp).append(m)
        return opacos, transp

    def _luz(self, mallas):
        """Matrices de la luz principal (clip y [0,1]³) ajustadas a la esfera de los cuerpos."""
        mn, mx = self._caja_mallas(mallas)
        c = (mn + mx) / 2
        r = max(float(np.linalg.norm(mx - mn)) / 2, 1e-6) * 1.02
        atras = rc.luces(self.escena["rotacion"])[0]
        arriba = (0.0, 0.0, 1.0) if abs(atras[2]) < 0.95 else (0.0, 1.0, 0.0)
        der = np.cross(arriba, atras)
        der /= np.linalg.norm(der)
        arr = np.cross(atras, der)
        m = np.identity(4)              # profundidad: de r (hacia la luz) a -3r (el suelo) → [-1, 1]
        m[0, :3], m[1, :3], m[2, :3] = der / r, arr / r, -atras / (2 * r)
        m[0, 3], m[1, 3], m[2, 3] = -der @ c / r, -arr @ c / r, (atras @ c) / (2 * r) - 0.5
        sesgo = np.identity(4) * 0.5
        sesgo[3, 3] = 1.0
        sesgo[:3, 3] = 0.5
        return m, sesgo @ m, r

    def _uniformes_comunes(self, p, luz01, r_luz, res_sombras, con_sombras):
        arriba, abajo, inten = self.cielo()
        e = self.escena
        p.f("u_arriba", *arriba)
        p.f("u_abajo", *abajo)
        p.f("u_int", inten)
        p.f("u_brillo", e["brillo"])
        p.f("u_exposicion", e["exposicion"])
        p.v3("u_luz", rc.luces(e["rotacion"]))
        loc = p._loc("u_tiras")
        if loc >= 0:
            tiras = [(math.cos(math.radians(a + e["rotacion"])), math.sin(math.radians(a + e["rotacion"])))
                     for a, _k in rc.TIRAS]
            GL.glUniform2fv(loc, 3, np.asarray(tiras, _F))
        p.i("u_sombras", 0)
        p.i("u_con_sombras", 1 if con_sombras else 0)
        if con_sombras:
            texel = 2 * r_luz / res_sombras
            p.m4("u_luz_mat", luz01)
            p.f("u_texel", texel)
            p.f("u_pcf", rc.SOMBRA_BLANDO / 2)
            p.f("u_sesgo", 1.5 * texel / (4 * r_luz) * 3.0)

    def _pintar(self, destino, ancho, alto, lienzo=True, ss=1, transparente=False, res_sombras=2048):
        """Dibuja la escena con el camino GLSL en el framebuffer `destino` (ancho × alto)."""
        g, e = self._gl, self.escena
        GL.glUseProgram(0)
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_STENCIL_TEST)
        opacos, transp = self._clasificar()
        todos = opacos + transp
        W, H = ancho * ss, alto * ss
        proy, vista = self._matrices() if lienzo else self._matrices_tam(ancho, alto)
        vp = proy @ vista
        identidad = np.identity(4)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glClientActiveTexture(GL.GL_TEXTURE0)

        # 1) mapa de sombras de la luz principal
        casters = [m for m in todos if not m.get("emisivo") and max(        # como `render_cpu`: lo casi invisible no
            m["acabado"]["transparencia"], 1.0 - float(self.opacidad.get(m["id"], 1.0))) < 0.6]          # da sombra
        con_sombras = bool(e["sombras"] and casters)
        luz01, r_luz = identidad, 1.0
        if con_sombras:
            luz_clip, luz01, r_luz = self._luz(casters)
            f = self._fbo("sombras", res_sombras, res_sombras, color=False, prof_textura=True)
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, f.id)
            GL.glViewport(0, 0, res_sombras, res_sombras)
            GL.glClear(GL.GL_DEPTH_BUFFER_BIT)
            GL.glEnable(GL.GL_DEPTH_TEST)
            p = g["prof"].usar()
            p.m4("u_vp", luz_clip)
            p.m4("u_modelo", identidad)
            for m in casters:
                self._dibujar_malla(m, normales=False)
        # 2) profundidad de la cámara (oclusión ambiental)
        con_ao = bool(e["oclusion"] and opacos and (self.alta_calidad or not lienzo))
        if con_ao:
            f = self._fbo("prof", W, H, color=False, prof_textura=True)
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, f.id)
            GL.glViewport(0, 0, W, H)
            GL.glClear(GL.GL_DEPTH_BUFFER_BIT)
            GL.glEnable(GL.GL_DEPTH_TEST)
            p = g["prof"].usar()
            p.m4("u_vp", vp)
            p.m4("u_modelo", identidad)
            for m in opacos:
                self._dibujar_malla(m, normales=False)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glBindTexture(GL.GL_TEXTURE_2D, g["fbos"]["sombras"].prof if con_sombras else 0)
        GL.glActiveTexture(GL.GL_TEXTURE1)
        GL.glBindTexture(GL.GL_TEXTURE_2D, g["fbos"]["prof"].prof if con_ao else 0)
        GL.glActiveTexture(GL.GL_TEXTURE0)
        ojo = self.ojo()

        def _cuerpo(modo, modelo=identidad, ao=False):
            p = g["cuerpo"].usar()
            self._uniformes_comunes(p, luz01, r_luz, res_sombras, con_sombras and modo != 3)
            p.m4("u_vp", vp)
            p.m4("u_modelo", modelo)
            p.f("u_ojo", *ojo)
            p.f("u_atras", *self.R[2])
            p.i("u_orto", 1 if self.ortografica else 0)
            p.i("u_modo", modo)
            p.i("u_prof", 1)
            p.i("u_con_ao", 1 if ao else 0)
            p.m4("u_vista", vista)
            p.m4("u_proy", proy)
            p.f("u_radio_ao", self._radio_escena(todos) * 0.07)
            p.f("u_lejos", self.distancia * 20 + 1000)
            p.f("u_z_suelo", self.z_suelo + 1e-4 * self._radio_escena(todos))
            return p

        def _material(p, m):
            a = m["acabado"]
            p.f("u_color", *rc.srgb_a_lineal(m["color"]))
            c2 = rc.srgb_a_lineal(a["color2"]) if a.get("color2") else rc.srgb_a_lineal(m["color"]) * 0.6
            p.f("u_color2", *c2)
            p.f("u_met", a["metalico"])
            p.f("u_rug", a["rugosidad"])
            p.f("u_transp", max(a["transparencia"], 1.0 - float(self.opacidad.get(m["id"], 1.0))))
            p.f("u_barniz", a["barniz"])
            p.i("u_madera", 1 if a["patron"] == "madera" else 0)
            p.i("u_emisivo", 1 if m.get("emisivo") else 0)

        # 3) reflejos en el suelo: los cuerpos espejados en una textura
        con_refl = bool(e["suelo"] and e["reflejos"] and opacos)
        if con_refl:
            f = self._fbo("refl", ancho, alto)
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, f.id)
            GL.glViewport(0, 0, ancho, alto)
            GL.glClearColor(0, 0, 0, 0)
            GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDisable(GL.GL_BLEND)
            espejo = np.identity(4)
            espejo[2, 2], espejo[2, 3] = -1.0, 2 * self.z_suelo
            p = _cuerpo(3, espejo)
            for m in opacos:
                _material(p, m)
                self._dibujar_malla(m)

        # 4) la escena (multimuestreo en el lienzo; supermuestreo con «Renderizar en el lienzo» o en el render)
        muestras = 4 if ss == 1 else 0
        escena = self._fbo("escena", W, H, muestras=muestras)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, escena.id)
        GL.glViewport(0, 0, W, H)
        GL.glClearColor(0, 0, 0, 0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_BLEND)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        quad = np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], _F)
        if not transparente:
            p = g["fondo"].usar()
            p.m4("u_inv", np.linalg.inv(vp))
            p.i("u_tipo", 1 if e["fondo"] == "color" else 0)
            p.f("u_color", *e["color_fondo"])
            arriba, abajo, _l = self.cielo()
            p.f("u_arriba", *arriba)
            p.f("u_abajo", *abajo)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, quad)
            GL.glDrawArrays(GL.GL_QUADS, 0, 4)
        if e["suelo"] and todos:
            mn, mx = self._caja_mallas(todos)
            c = (mn + mx) / 2
            rxy = max(float(np.linalg.norm(mx[:2] - mn[:2])) / 2, self._radio_escena(todos) * 0.3)
            ext = rxy * 4.0
            z = self.z_suelo
            suelo = np.array([[c[0] - ext, c[1] - ext, z], [c[0] + ext, c[1] - ext, z], [c[0] + ext, c[1] + ext, z],
                              [c[0] - ext, c[1] + ext, z]], _F)
            p = g["suelo"].usar()
            self._uniformes_comunes(p, luz01, r_luz, res_sombras, con_sombras)
            p.m4("u_vp", vp)
            p.m4("u_modelo", identidad)
            p.f("u_centro", *c)
            p.f("u_rxy", rxy)
            p.f("u_fuerza", 0.42 * (1 - e["rugosidad_suelo"]) ** 1.5)
            p.i("u_refl", 2)
            p.i("u_con_refl", 1 if con_refl else 0)
            p.f("u_tam", W, H)
            p.f("u_desenfoque", e["rugosidad_suelo"] * 0.012 * max(W, H))
            if con_refl:
                GL.glActiveTexture(GL.GL_TEXTURE2)
                GL.glBindTexture(GL.GL_TEXTURE_2D, g["fbos"]["refl"].color)
                GL.glActiveTexture(GL.GL_TEXTURE0)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, suelo)
            GL.glDrawArrays(GL.GL_QUADS, 0, 4)
            GL.glDisable(GL.GL_BLEND)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthFunc(GL.GL_LESS)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        if self.aristas:
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(1.0, 1.0)
        p = _cuerpo(0, ao=con_ao)
        for m in opacos:
            _material(p, m)
            self._dibujar_malla(m)
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        GL.glUseProgram(0)
        if self.aristas:
            GL.glColor4f(0.10, 0.11, 0.13, 1.0)
            GL.glLineWidth(1.2 * ss)
            GL.glMatrixMode(GL.GL_PROJECTION)
            GL.glLoadMatrixf(proy.T.astype(_F))
            GL.glMatrixMode(GL.GL_MODELVIEW)
            GL.glLoadMatrixf(vista.T.astype(_F))
            for m in opacos:
                if len(m["seg"]):
                    GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, m["seg"])
                    GL.glDrawArrays(GL.GL_LINES, 0, len(m["seg"]))
        if self.config.lienzos:
            self._pintar_calcomanias(proy, vista)
        if transp:
            GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glDepthMask(GL.GL_FALSE)
            GL.glEnable(GL.GL_BLEND)
            orden = sorted(transp, key=lambda m: -float(np.linalg.norm(m["v"].mean(0) - ojo)))
            p = _cuerpo(1)
            for m in orden:
                _material(p, m)
                if m["acabado"]["transparencia"] < 0.02:  # cuerpo opaco que se desvanece (animación)
                    p.i("u_modo", 4)
                    GL.glBlendFunc(GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
                    self._dibujar_malla(m)
                    continue
                p.i("u_modo", 2)                         # tinte: multiplica lo de atrás
                GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_FALSE)
                GL.glBlendFunc(GL.GL_ZERO, GL.GL_SRC_COLOR)
                self._dibujar_malla(m)
                p.i("u_modo", 1)                         # reflejo + transmisión (premultiplicado)
                GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
                GL.glBlendFunc(GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
                self._dibujar_malla(m)
            GL.glDepthMask(GL.GL_TRUE)
            GL.glDisable(GL.GL_BLEND)
            GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
            GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

        # 5) al destino: resolver el multimuestreo o reducir el supermuestreo
        if muestras:
            res = self._fbo("resuelto", W, H)
            GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, escena.id)
            GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, res.id)
            GL.glBlitFramebuffer(0, 0, W, H, 0, 0, W, H, GL.GL_COLOR_BUFFER_BIT, GL.GL_NEAREST)
            fuente = res
        else:
            fuente = escena
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, destino)
        GL.glViewport(0, 0, ancho, alto)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_BLEND)
        p = g["reducir"].usar()
        GL.glActiveTexture(GL.GL_TEXTURE3)
        GL.glBindTexture(GL.GL_TEXTURE_2D, fuente.color)
        p.i("u_tex", 3)
        p.f("u_origen", W, H)
        p.i("u_ss", ss)
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, quad)
        GL.glDrawArrays(GL.GL_QUADS, 0, 4)
        for unidad in (3, 2, 1, 0):
            GL.glActiveTexture(GL.GL_TEXTURE0 + unidad)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        GL.glUseProgram(0)
        GL.glEnable(GL.GL_DEPTH_TEST)
        self._barrer_buffers()          # búferes de la placa: los comparte con Visor3D
        return proy, vista

    def _pintar_calcomanias(self, proy, vista):
        """Las calcomanías (INSERTAR › Calcomanía) pegadas a su cara, con la tubería fija y la profundidad de los
        cuerpos opacos. Antes solo las dibujaba el visor de Diseño: en RENDERIZAR no aparecían."""
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadMatrixf(proy.T.astype(_F))
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadMatrixf(vista.T.astype(_F))
        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)           # sobre la cara, sin parpadeo
        GL.glPolygonOffset(-2.0, -2.0)
        self._dibujar_lienzos()
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glDepthFunc(GL.GL_LESS)
        GL.glDisable(GL.GL_BLEND)

    @staticmethod
    def _caja_mallas(mallas):
        return (np.min([m["caja"][0] for m in mallas], axis=0), np.max([m["caja"][1] for m in mallas], axis=0))

    def _radio_escena(self, mallas):
        if not mallas:
            return 1.0
        mn, mx = self._caja_mallas(mallas)
        return max(float(np.linalg.norm(mx - mn)) / 2, 1.0)

    def paintGL(self):
        if not self.gl_disponible():
            super().paintGL()
            return
        dpr = self.devicePixelRatioF()
        ancho, alto = max(1, int(round(self.width() * dpr))), max(1, int(round(self.height() * dpr)))
        try:
            ss = max(1, int(self.supermuestreo)) if self.alta_calidad else 1
            proy, vista = self._pintar(self.defaultFramebufferObject(), ancho, alto, True, ss)
        except Exception as e:  # noqa: BLE001 — si algo del camino GLSL falla, el lienzo sigue andando
            sin_placa = _por_procesador(self.info_gl)
            if sin_placa:                    # esperado en esa PC: un solo aviso en el registro, sin traza
                log.warning("Lienzo de render sin placa de video (%s): %s", self.info_gl, e)
            else:
                log.exception("Lienzo de render: %s", e)
            self.gl_error = str(e)
            self._gl = None
            GL.glUseProgram(0)
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self.defaultFramebufferObject())
            GL.glViewport(0, 0, ancho, alto)
            super().paintGL()
            self.estado_render.emit(deshabilitado.SIN_PLACA_DE_VIDEO if sin_placa else
                                    f"El render en el lienzo no está disponible ({e}); se usa la vista estándar.")
            return
        # superposiciones (selección y cursor) con la tubería fija, tapadas por los cuerpos opacos
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadMatrixf(proy.T.astype(_F))
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadMatrixf(vista.T.astype(_F))
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        if self._capas or self._hover_ent is not None:
            GL.glClear(GL.GL_DEPTH_BUFFER_BIT)
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)       # el contorno (líneas sobre la superficie) no parpadea con ella
            GL.glPolygonOffset(1.0, 1.0)
            for m in self._clasificar()[0]:
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, m["v"])
                GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(m["v"]))
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
        for nombre, prims in self._capas.items():
            if nombre == "seleccion":
                self._dibujar_primitivas(prims, estilo_asas.rgb("seleccion"), opacidad=estilo_asas.opacidad("seleccion"))
            else:
                self._dibujar_primitivas(prims, (0.95, 0.66, 0.30))
        if self._hover_ent is not None:
            self._dibujar_primitivas(self._hover_ent["dibujo"], estilo_asas.rgb("resaltado"),
                                     opacidad=estilo_asas.opacidad("resaltado"))
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        self._avisar_camara()

    # ------------------------------------------------------------ imagen final
    def renderizar_imagen(self, ancho, alto, supermuestreo=2, motor="gl", fondo_transparente=False, progreso=None):
        """`_imagen` más las líneas de las secciones: miran a la cámara y miden en píxeles de la imagen pedida."""
        mallas = self._mallas
        if self.secciones:
            lineas = [capa for capa in self.secciones["capas"] if capa[0] != "tris"]
            self._mallas = mallas + [_malla_emisiva(o) for o in
                                     rs.capas_a_objetos(lineas, self.camara_dict(), max(1, int(alto)))]
        try:
            return self._imagen(ancho, alto, supermuestreo, motor, fondo_transparente, progreso)
        finally:
            self._mallas = mallas

    def _imagen(self, ancho, alto, supermuestreo, motor, fondo_transparente, progreso):
        """Imagen RGBA uint8 (alto, ancho, 4) de la vista actual a la resolución pedida. motor "gl" usa el camino
        GLSL en un framebuffer propio (si no hay OpenGL cae al de CPU); "cpu" usa `render_cpu.renderizar`."""
        ancho, alto, ss = int(ancho), int(alto), max(1, int(supermuestreo))
        self.ultimo_ss = ss
        if ancho < 1 or alto < 1:
            raise ErrorGeometria("La imagen debe medir al menos 1 × 1 píxel.")
        if motor == "gl" and self.gl_disponible():
            try:
                img = self._renderizar_gl(ancho, alto, ss, fondo_transparente)
                self.ultimo_motor = "OpenGL"
                return img
            except Exception as e:  # noqa: BLE001
                log.warning("Render OpenGL falló (%s); se usa el de CPU.", e)
        self.ultimo_motor = "CPU"
        res = int(min(2048, max(512, 2 ** math.ceil(math.log2(max(ancho, alto) * ss * 1.5)))))
        return rc.renderizar(self.objetos_render(), self.camara_dict(), self.escena, ancho, alto, ss, cielo=self.cielo(),
                             fondo_transparente=fondo_transparente, z_suelo=self.z_suelo, progreso=progreso,
                             res_sombras=res, calcomanias=[d for _i, d in self.config.lienzos])

    def _renderizar_gl(self, ancho, alto, ss, transparente):
        self.makeCurrent()
        try:
            maximo = int(GL.glGetIntegerv(GL.GL_MAX_RENDERBUFFER_SIZE))
            while ss > 1 and max(ancho, alto) * ss > maximo:
                ss -= 1
            if max(ancho, alto) > maximo:
                raise ErrorGeometria(f"La imagen supera el máximo GL ({maximo} px).")
            self.ultimo_ss = ss
            final = self._fbo("final", ancho, alto)
            res = 4096 if ss >= 3 else 2048
            self._pintar(final.id, ancho, alto, lienzo=False, ss=ss, transparente=transparente, res_sombras=res)
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, final.id)
            GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
            datos = GL.glReadPixels(0, 0, ancho, alto, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)
            img = np.frombuffer(datos, np.uint8).reshape(alto, ancho, 4)[::-1].copy()
            for clave in ("final", "escena", "prof", "refl", "resuelto"):
                f = self._gl["fbos"].pop(clave, None)
                if f is not None:
                    f.borrar()
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self.defaultFramebufferObject())
        finally:
            self.doneCurrent()
        self.update()
        if transparente:
            a = img[..., 3:].astype(np.float64) / 255.0
            rgb = np.where(a > 0, img[..., :3] / np.maximum(a, 1e-6), 0)
            img[..., :3] = np.clip(rgb + 0.5, 0, 255).astype(np.uint8)
        else:
            img[..., 3] = 255
        return img


# =============================================================== íconos propios
def _icono_pintado(funcion, tam=32):
    ico = QIcon()
    for escala in (1, 2):
        pm = QPixmap(tam * escala, tam * escala)
        pm.setDevicePixelRatio(escala)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(tam / 32, tam / 32)
        funcion(p)
        p.end()
        ico.addPixmap(pm)
    return ico


def _esfera(p, cx, cy, r, base, brillo=True):
    g = QRadialGradient(cx - r * 0.35, cy - r * 0.4, r * 1.4)
    g.setColorAt(0, QColor(base).lighter(170))
    g.setColorAt(0.5, QColor(base))
    g.setColorAt(1, QColor(base).darker(220))
    p.setPen(QPen(QColor(base).darker(260), 1))
    p.setBrush(QBrush(g))
    p.drawEllipse(QPointF(cx, cy), r, r)
    if brillo:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 210))
        p.drawEllipse(QPointF(cx - r * 0.38, cy - r * 0.42), r * 0.18, r * 0.13)


def _d_escena(p):
    p.setPen(QPen(QColor("#e0a020"), 2))
    p.setBrush(QColor("#f6c343"))
    p.drawEllipse(QPointF(22, 9), 5, 5)
    for k in range(8):
        a = k * math.pi / 4
        p.drawLine(QPointF(22 + 7 * math.cos(a), 9 + 7 * math.sin(a)), QPointF(22 + 9 * math.cos(a), 9 + 9 * math.sin(a)))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 60))
    p.drawEllipse(QPointF(13, 27), 10, 2.5)
    _esfera(p, 12, 19, 7, "#4a9be0")


def _d_lienzo(p):
    p.setPen(QPen(QColor("#6b6b6b"), 1.5))
    p.setBrush(QColor("#f4f4f4"))
    p.drawRoundedRect(QRectF(3, 5, 26, 20), 2, 2)
    _esfera(p, 16, 15, 7, "#d64545")
    p.setPen(QPen(QColor("#2fa84f"), 2))
    p.drawLine(QPointF(10, 28), QPointF(22, 28))


def _d_galeria(p):
    for k, color in enumerate(("#bcd7ef", "#7fb3e2", "#4a9be0")):
        p.setPen(QPen(QColor("#3c6f9f"), 1))
        p.setBrush(QColor(color))
        p.drawRect(QRectF(4 + k * 4, 6 + k * 4, 18, 14))
    p.setPen(QPen(QColor("#ffffff"), 1.5))
    p.drawLine(QPointF(15, 27), QPointF(19, 21))
    p.drawLine(QPointF(19, 21), QPointF(23, 25))


def _d_camara(p):
    p.setPen(QPen(QColor("#4d4d4d"), 1.5))
    p.setBrush(QColor("#9a9a9a"))
    p.drawRoundedRect(QRectF(3, 10, 19, 14), 2, 2)
    p.drawPolygon([QPointF(22, 14), QPointF(29, 10), QPointF(29, 24), QPointF(22, 20)])
    p.setBrush(QColor("#d64545"))
    p.drawEllipse(QPointF(8, 7), 2.5, 2.5)


def _d_explosion(p, todos=False):
    for x, y, c in ((6, 6, "#9fcff5"), (18, 6, "#4a9be0"), (6, 18, "#4a9be0"), (18, 18, "#2b78c2")):
        p.setPen(QPen(QColor("#1d5a94"), 1))
        p.setBrush(QColor(c))
        p.drawRect(QRectF(x, y, 8, 8))
    p.setPen(QPen(QColor("#ef9a2a"), 1.6))
    for a, b in (((15, 15), (10, 10)), ((17, 15), (22, 10)), ((15, 17), (10, 22)), ((17, 17), (22, 22))):
        p.drawLine(QPointF(*a), QPointF(*b))
    if todos:
        p.setBrush(QColor("#ef9a2a"))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(27, 27), 4, 4)


def _d_anotacion(p):
    p.setPen(QPen(QColor("#2b78c2"), 1.5))
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(QRectF(10, 4, 19, 12), 2, 2)
    p.drawLine(QPointF(12, 16), QPointF(6, 26))
    p.setBrush(QColor("#d64545"))
    p.drawEllipse(QPointF(6, 26), 2.5, 2.5)
    p.drawLine(QPointF(13, 8), QPointF(26, 8))
    p.drawLine(QPointF(13, 12), QPointF(22, 12))


def _d_guion(p):
    p.setPen(QPen(QColor("#4d4d4d"), 1.5))
    p.setBrush(QColor("#9fcff5"))
    p.drawRect(QRectF(3, 7, 22, 16))
    p.setBrush(QColor("#4d4d4d"))
    for x in (5, 10, 15, 20):
        p.drawRect(QRectF(x, 8.5, 2.5, 2))
        p.drawRect(QRectF(x, 19.5, 2.5, 2))
    p.setPen(QPen(QColor("#2fa84f"), 2.5))
    p.drawLine(QPointF(26, 21), QPointF(26, 29))
    p.drawLine(QPointF(22, 25), QPointF(30, 25))


def _d_video(p):
    p.setPen(QPen(QColor("#4d4d4d"), 1.5))
    p.setBrush(QColor("#e6e6e6"))
    p.drawRect(QRectF(3, 6, 20, 20))
    p.setBrush(QColor("#2fa84f"))
    p.setPen(Qt.NoPen)
    p.drawPolygon([QPointF(9, 11), QPointF(18, 16), QPointF(9, 21)])
    p.setPen(QPen(QColor("#2b78c2"), 2.2))
    p.drawLine(QPointF(25, 10), QPointF(25, 24))
    p.drawLine(QPointF(25, 10), QPointF(21.5, 13.5))
    p.drawLine(QPointF(25, 10), QPointF(28.5, 13.5))


def _d_invertir(p):
    p.setPen(QPen(QColor("#2b78c2"), 2))
    p.drawLine(QPointF(5, 11), QPointF(27, 11))
    p.drawLine(QPointF(27, 11), QPointF(23, 7))
    p.drawLine(QPointF(5, 21), QPointF(27, 21))
    p.drawLine(QPointF(5, 21), QPointF(9, 25))


def _d_pausa(p):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#4d4d4d"))
    p.drawRect(QRectF(9, 7, 5, 18))
    p.drawRect(QRectF(18, 7, 5, 18))


def _d_vista(p, cara):
    """Cubo en isométrica con la cara de la vista en azul y las otras en gris; «iso» enseña las tres (P-663)."""
    azul, gris = ("#9fcff5", "#4a9be0", "#2b78c2"), ("#dfe7ef", "#a9b6c4", "#8494a6")
    colores = [azul[i] if cara in (nombre, "iso") else gris[i]
               for i, nombre in enumerate(("arriba", "frente", "derecha"))]
    _caja(p, 14, 14, 14, 16, 16, 1.0, [QColor(c) for c in colores], QColor("#1d5a94" if cara == "iso" else "#4a5563"))


def _d_foto(p):
    """Foto de la pieza: un marco de foto con la pieza adentro."""
    p.setPen(QPen(QColor("#4a5563"), 1.25))
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(QRectF(2, 5, 28, 22), 2.5, 2.5)
    _caja(p, 10, 10, 8, 16, 15)


_DIBUJOS = {"foto": _d_foto, **{f"vista_{c}": lambda p, c=c: _d_vista(p, c) for c in ("iso", "frente", "arriba", "derecha")},
            "pausa": _d_pausa, "escena": _d_escena, "lienzo": _d_lienzo, "galeria": _d_galeria, "camara": _d_camara,
            "explosion": _d_explosion, "explosion_todos": lambda p: _d_explosion(p, True), "anotacion": _d_anotacion,
            "guion": _d_guion, "video": _d_video, "invertir": _d_invertir}
_ICONOS = {}


def icono_render(nombre):
    """Ícono de los espacios RENDERIZAR/ANIMACIÓN: los propios de acá o, si no, los de `iconos.py`."""
    if nombre not in _ICONOS:
        _ICONOS[nombre] = _icono_pintado(_DIBUJOS[nombre]) if nombre in _DIBUJOS else icono(nombre)
    return _ICONOS[nombre]


def icono_entorno(clave, tam=40):
    _n, arriba, abajo, _l = ENTORNOS[clave]
    pm = QPixmap(tam * 2, tam * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, 0, tam)
    g.setColorAt(0, QColor.fromRgbF(*arriba))
    g.setColorAt(1, QColor.fromRgbF(*abajo))
    p.setPen(QPen(QColor("#9a9a9a"), 1))
    p.setBrush(QBrush(g))
    p.drawRoundedRect(QRectF(1, 1, tam - 2, tam - 2), 3, 3)
    _esfera(p, tam / 2, tam * 0.55, tam * 0.22, "#b8bcc2")
    p.end()
    return QIcon(pm)


# =============================================================== cinta de un espacio de trabajo
SEP = "-"


class CintaEspacio(QWidget):
    """Cinta de un espacio de trabajo (como la de DIBUJO): selector «ESPACIO ▾», una pestaña y grupos con botones
    grandes y un título desplegable. Un ítem ("texto",) es un comando no implementado (grisado)."""
    ir_a_diseno = Signal()

    def __init__(self, espacio, pestana, grupos, acciones, parent=None, nombres=False):
        super().__init__(parent)
        self.nombres = nombres
        self.setObjectName("cinta")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.acciones = acciones
        self.no_disponibles = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 0)
        lay.setSpacing(10)
        self.espacio = QToolButton(objectName="espacio_trabajo", text=f"{espacio}  ▾")
        self.espacio.setFixedHeight(62)
        self.espacio.setMinimumWidth(max(108, 36 + 10 * len(espacio)))   # crece con la letra grande (B-1375)
        self.espacio.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.espacio)
        for nombre in ESPACIOS:
            a = menu.addAction(nombre)
            if nombre == espacio:
                a.setCheckable(True)
                a.setChecked(True)
            elif nombre == "DISEÑO":
                a.triggered.connect(self.ir_a_diseno.emit)
            else:
                a.setEnabled(False)
        self.espacio.setMenu(menu)
        lay.addWidget(self.espacio, 0, Qt.AlignVCenter)
        derecha = QVBoxLayout()
        derecha.setSpacing(0)
        fila = QHBoxLayout()
        boton = QToolButton(objectName="pestana", text=pestana, checkable=True)
        boton.setChecked(True)
        fila.addWidget(boton)
        fila.addStretch(1)
        derecha.addLayout(fila)
        filas = QHBoxLayout()
        filas.setContentsMargins(0, 0, 0, 0)
        filas.setSpacing(4)
        for n, (titulo, rapidos, items) in enumerate(grupos):
            if n:
                sep = QFrame(objectName="separador_grupo")
                sep.setFixedWidth(1)
                filas.addWidget(sep)
            filas.addWidget(self._grupo(titulo, rapidos, items))
        filas.addStretch(1)
        derecha.addLayout(filas)
        lay.addLayout(derecha, 1)

    def _accion(self, ref):
        return accion_secundaria(self, self.acciones, self.no_disponibles, ref)

    def _grupo(self, titulo, rapidos, items):
        return grupo_secundario(self, self.acciones, self.no_disponibles, titulo, rapidos, items, self.nombres)


class PanelFlotante(QFrame):
    """Diálogo flotante sobre el lienzo (a la derecha, debajo del ViewCube), como los de Fusion."""
    cerrado = Signal()

    def __init__(self, titulo, parent=None):
        super().__init__(parent)
        self.setObjectName("panel_flotante")
        self.setFixedWidth(ANCHOS["normal"])
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 6)
        v.setSpacing(4)
        v.setSizeConstraint(QLayout.SetFixedSize)
        self._cabecera, icono_titulo, rotulo = armar_cabecera(self, self.cerrar, tooltip_cerrar="Cerrar")     # la cabecera movible común
        icono_titulo.hide()
        rotulo.setText(titulo.upper())
        v.addWidget(self._cabecera)
        self.cuerpo = QVBoxLayout()
        self.cuerpo.setContentsMargins(8, 2, 8, 2)
        self.cuerpo.setSpacing(6)
        pagina = QWidget()
        pagina.setLayout(self.cuerpo)
        # UI-1: en una ventana de render baja el cuerpo se desplaza con una barra y la cabecera (con su ✕) queda a la vista.
        self.desplazador = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        self.desplazador.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)      # solo si un widget propio no entra: no se recorta en silencio
        self.desplazador.setFocusPolicy(Qt.NoFocus)  # B-733: Tab desde el último campo no cae en el área (Enter no aceptaba)
        self.desplazador.setWidget(pagina)
        self.desplazador.setFixedWidth(ANCHOS["normal"])
        v.addWidget(self.desplazador)

    def ajustar_alto(self, disponible):
        """El cuerpo toma su alto natural o, si el panel no entra en `disponible` (el alto del lienzo), el que deja: se desplaza."""
        natural = self.desplazador.widget().sizeHint().height() + 2 * self.desplazador.frameWidth()
        layout = self.layout()
        otros = sum(item.sizeHint().height() for i in range(layout.count())
                    if (item := layout.itemAt(i)).widget() is not self.desplazador)
        otros += layout.spacing() * (layout.count() - 1) + layout.contentsMargins().bottom()
        self.desplazador.setFixedHeight(max(80, min(natural, disponible - otros)))
        self.adjustSize()

    def cerrar(self):
        self.hide()
        self.cerrado.emit()


def _seccion(texto):
    lb = QLabel(texto)
    temas.poner_rol(lb, "seccion")
    return lb


TAMANO_MINIATURA = (320, 200)
TOPE_MINIATURA_TRIANGULOS = 300_000     # más, y cada cambio dejaría la ventana sin responder más de un segundo


class _Deslizador(QWidget):
    """Deslizador + casilla numérica enlazados (valor real)."""
    cambiado = Signal(float)

    def __init__(self, minimo, maximo, decimales=2, sufijo="", parent=None):
        super().__init__(parent)
        self.k = 10 ** decimales
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(int(minimo * self.k), int(maximo * self.k))
        self.caja = NumeroDecimal()                 # B-202: acepta «0.5» y «0,5»
        self.caja.setRange(minimo, maximo)
        self.caja.setDecimals(decimales)
        self.caja.setSingleStep({0: 1.0, 1: 0.1}.get(decimales, 0.05))
        self.caja.setSuffix(sufijo)
        self.caja.setFixedWidth(100)
        h.addWidget(self.slider, 1)
        h.addWidget(self.caja)
        self.slider.valueChanged.connect(lambda v: self._fijar(v / self.k, desde_slider=True))
        self.caja.valueChanged.connect(lambda v: self._fijar(v))
        self._bloqueo = False

    def _fijar(self, valor, desde_slider=False):
        if self._bloqueo:
            return
        self._bloqueo = True
        if desde_slider:
            self.caja.setValue(valor)
        else:
            self.slider.setValue(int(round(valor * self.k)))
        self._bloqueo = False
        self.cambiado.emit(float(valor))

    def valor(self):
        return float(self.caja.value())

    def set_valor(self, valor):
        self._bloqueo = True
        if self.caja.value() != float(valor):       # B-2522: reescribirlo mientras se teclea «1.5» dejaba 1.00
            self.caja.setValue(float(valor))
        self.slider.setValue(int(round(float(valor) * self.k)))
        self._bloqueo = False


_EN_MAS_OPCIONES = (("reflejos", "Reflejos"), ("rugosidad_suelo", "Rugosidad"), ("sombras", "Sombras"),
                    ("camara", "Cámara"), ("focal", "Distancia focal"), ("exposicion", "Exposición"),
                    ("oclusion", "Oclusión ambiental"))


class PanelEscena(PanelFlotante):
    """CONFIGURAR › Configuración de escena [GUID-5646B2CB]: pestañas Configuración y Biblioteca de entornos."""
    escena_cambiada = Signal(dict)

    def __init__(self, parent=None):
        super().__init__("Configuración de escena", parent)
        self._escena = rc.escena_normalizada()
        self._cargando = False
        self.miniatura = QLabel(alignment=Qt.AlignCenter, wordWrap=True)    # P-667: solo sin placa de video
        self.miniatura.setFixedSize(*TAMANO_MINIATURA)
        temas.poner_rol(self.miniatura, "tenue")
        self.miniatura.hide()
        self.cuerpo.addWidget(self.miniatura, 0, Qt.AlignHCenter)
        pestanas = QTabWidget()
        self.cuerpo.addWidget(pestanas)
        conf = QWidget()
        f = QFormLayout(conf)
        f.setContentsMargins(4, 4, 4, 4)
        f.setVerticalSpacing(4)           # el estilo nativo no fija el alto del formulario
        f.setLabelAlignment(Qt.AlignLeft)
        self.lb_entorno = QLabel()
        self.preset = QComboBox()
        self.preset.addItem("Personalizado", "custom")
        for clave, (nombre, ayuda) in rc.PRESET_NOMBRES.items():
            self.preset.addItem(nombre, clave)
            self.preset.setItemData(self.preset.count() - 1, ayuda, Qt.ToolTipRole)
        f.addRow("Preajuste", self.preset)
        f.addRow("Estilo actual", self.lb_entorno)
        self.brillo = _Deslizador(0.0, 4.0, 2, " ×")
        self.rotacion = _Deslizador(-180.0, 180.0, 0, "°")
        f.addRow("Brillo", self.brillo)
        f.addRow("Posición (giro)", self.rotacion)
        self.fondo = QComboBox()
        self.fondo.addItem("Entorno", "entorno")
        self.fondo.addItem("Color sólido", "color")
        self.boton_color = QPushButton()
        self.boton_color.setFixedWidth(60)
        self.boton_color.clicked.connect(self._elegir_color)
        fila = QHBoxLayout()
        fila.addWidget(self.fondo, 1)
        fila.addWidget(self.boton_color)
        f.addRow("Fondo", fila)
        self.suelo = QCheckBox("Plano de suelo")
        self.reflejos = QCheckBox("Reflejos")
        self.sombras = QCheckBox("Sombras")
        self.rugosidad = _Deslizador(0.0, 1.0, 2)
        f.addRow(self.suelo)
        self.mas = Seccion("Más opciones")                  # UX-5: a la vista quedan 5 controles (P-661)
        f.addRow(self.mas)
        dentro = QWidget()
        self.mas.grilla.addWidget(dentro, 0, 0, 1, 2)
        m = QFormLayout(dentro)
        m.setContentsMargins(0, 0, 0, 0)
        m.setVerticalSpacing(4)
        m.setLabelAlignment(Qt.AlignLeft)
        m.addRow(self.reflejos)
        m.addRow("Rugosidad", self.rugosidad)
        m.addRow(self.sombras)
        self.camara = QComboBox()
        self.camara.addItem("Perspectiva", "perspectiva")
        self.camara.addItem("Ortográfica", "ortografica")
        self.focal = _Deslizador(8.0, 300.0, 0, " mm")
        self.exposicion = _Deslizador(-6.0, 6.0, 1, " EV")
        m.addRow("Cámara", self.camara)
        m.addRow("Distancia focal", self.focal)
        m.addRow("Exposición", self.exposicion)
        self.oclusion = QCheckBox("Oclusión ambiental")
        m.addRow(self.oclusion)
        pestanas.addTab(conf, "Configuración")
        bib = QWidget()
        vb = QVBoxLayout(bib)
        vb.setContentsMargins(4, 4, 4, 4)
        vb.addWidget(QLabel("Hacé clic en un entorno para usarlo:"))
        self.lista_entornos = QListWidget()
        self.lista_entornos.setIconSize(QSize(40, 40))
        for clave, (nombre, *_r) in ENTORNOS.items():
            it = QListWidgetItem(icono_entorno(clave), nombre)
            it.setData(Qt.UserRole, clave)
            self.lista_entornos.addItem(it)
        for senal in (self.lista_entornos.itemClicked, self.lista_entornos.itemActivated):      # un clic o Enter (P-661)
            senal.connect(self._usar_entorno)
        vb.addWidget(self.lista_entornos)
        pestanas.addTab(bib, "Biblioteca de entornos")
        self.brillo.cambiado.connect(lambda v: self._cambiar("brillo", v))
        self.rotacion.cambiado.connect(lambda v: self._cambiar("rotacion", v % 360.0))
        self.fondo.currentIndexChanged.connect(lambda _i: self._cambiar("fondo", self.fondo.currentData()))
        for clave, chk in (("suelo", self.suelo), ("reflejos", self.reflejos), ("sombras", self.sombras),
                           ("oclusion", self.oclusion)):
            chk.toggled.connect(lambda v, c=clave: self._cambiar(c, bool(v)))
        self.rugosidad.cambiado.connect(lambda v: self._cambiar("rugosidad_suelo", v))
        self.camara.currentIndexChanged.connect(lambda _i: self._cambiar("camara", self.camara.currentData()))
        self.focal.cambiado.connect(lambda v: self._cambiar("focal", v))
        self.exposicion.cambiado.connect(lambda v: self._cambiar("exposicion", v))
        self.preset.currentIndexChanged.connect(self._cambiar_preset)
        for clase in (QSlider, QAbstractSpinBox, QComboBox):        # P-661: la rueda desplaza el panel, no cambia
            for w in self.findChildren(clase):                      # un valor que nadie tocó
                w.setFocusPolicy(Qt.StrongFocus)
                w.installEventFilter(self)
        QShortcut(Qt.Key_Escape, self, activated=self.cerrar)
        for w, ayuda in (
                (self.preset, "Un conjunto de valores ya armado."),
                (self.brillo, "Cuánta luz da el entorno."),
                (self.rotacion, "Gira las luces alrededor de la pieza."),
                (self.fondo, "Qué se ve detrás de la pieza: el entorno o un color."),
                (self.boton_color, "Elegir el color de fondo."),
                (self.suelo, "Un piso debajo de la pieza."),
                (self.reflejos, "La pieza se refleja en el piso."),
                (self.rugosidad, "Cuánto se borronean los reflejos."),
                (self.sombras, "La pieza proyecta sombra en el piso."),
                (self.camara, "Perspectiva: como una foto. Ortográfica: sin deformar las medidas."),
                (self.focal, "Como el zoom de una cámara: más mm acercan y deforman menos."),
                (self.exposicion, "Aclara u oscurece toda la imagen."),
                (self.oclusion, "Oscurece un poco los rincones.")):
            w.setToolTip(ayuda)

    def eventFilter(self, w, e):
        if e.type() == QEvent.Wheel and not w.hasFocus():
            e.ignore()
            return True
        return super().eventFilter(w, e)

    def _usar_entorno(self, it):
        if it.data(Qt.UserRole) != self._escena["entorno"]:
            self._cambiar("entorno", it.data(Qt.UserRole))

    def set_escena(self, escena):
        self._cargando = True
        e = self._escena = rc.escena_normalizada(escena)
        self.lb_entorno.setText(ENTORNOS.get(e["entorno"], ENTORNOS["fotomaton"])[0])
        self.brillo.set_valor(e["brillo"])
        rot = e["rotacion"]
        self.rotacion.set_valor(rot - 360 if rot > 180 else rot)
        self.fondo.setCurrentIndex(self.fondo.findData(e["fondo"]))
        self.boton_color.setStyleSheet(f"background: {QColor.fromRgbF(*e['color_fondo']).name()};")
        self.boton_color.setEnabled(e["fondo"] == "color")
        self.suelo.setChecked(e["suelo"])
        self.reflejos.setChecked(e["reflejos"])
        self.reflejos.setEnabled(e["suelo"])
        self.rugosidad.set_valor(e["rugosidad_suelo"])
        self.rugosidad.setEnabled(e["suelo"] and e["reflejos"])
        self.sombras.setChecked(e["sombras"])
        self.camara.setCurrentIndex(self.camara.findData(e["camara"]))
        self.focal.set_valor(e["focal"])
        self.focal.setEnabled(e["camara"] == "perspectiva")
        self.exposicion.set_valor(e["exposicion"])
        self.oclusion.setChecked(e["oclusion"])
        for i in range(self.lista_entornos.count()):
            it = self.lista_entornos.item(i)
            it.setSelected(it.data(Qt.UserRole) == e["entorno"])
        self.preset.setCurrentIndex(self.preset.findData(rc.preset_de(e)))
        cambiado = [nombre for clave, nombre in _EN_MAS_OPCIONES if e[clave] != rc.ESCENA_DEFECTO[clave]]
        self.mas.set_resumen("Cambiado: " + ", ".join(cambiado).lower() if cambiado else "")
        self._cargando = False

    def _cambiar(self, clave, valor):
        if self._cargando:
            return
        e = dict(self._escena)
        e[clave] = valor
        self.set_escena(e)
        self.escena_cambiada.emit(dict(self._escena))

    def _cambiar_preset(self, _i):
        """Elegir un preajuste aplica sus valores; «Personalizado» no cambia nada."""
        if self._cargando or self.preset.currentData() == "custom":
            return
        self.set_escena({**self._escena, **rc.PRESETS_RENDER[self.preset.currentData()]})
        self.escena_cambiada.emit(dict(self._escena))

    def _elegir_color(self):
        c = QColorDialog.getColor(QColor.fromRgbF(*self._escena["color_fondo"]), self, "Color de fondo")
        if c.isValid():
            self._cambiar("color_fondo", [c.redF(), c.greenF(), c.blueF()])


# =============================================================== diálogos
PRESETS = [("Web (1024 × 768)", 1024, 768), ("HD (1280 × 720)", 1280, 720), ("Full HD (1920 × 1080)", 1920, 1080),
           ("Cuadrado (1080 × 1080)", 1080, 1080), ("Impresión (3000 × 2000)", 3000, 2000),
           ("Tamaño de la ventana", 0, 0), ("Personalizado", -1, -1)]
CALIDADES = [("Borrador (1×)", 1), ("Estándar (2×)", 2), ("Final (3×)", 3)]
MPX_LENTO = 16          # megapíxeles desde los que el diálogo avisa que el render tarda


FILTRO_IMAGEN = "Imagen PNG (*.png);;Imagen JPG (*.jpg *.jpeg)"


def _texto_enorme(ancho, alto):
    return (f"{ancho * alto / 1e6:.0f} megapíxeles: el máximo es {TOPE_PIXELES // 10**6} (por ejemplo 5000 × 5000). "
            "Achicá el tamaño.")


class _Render(dict):
    """Un render de la galería. La imagen se guarda como PNG en memoria (B-2527: entera eran 4 bytes por píxel) y se
    vuelve a abrir al pedir r["imagen"]."""

    def __init__(self, datos):
        buf = io.BytesIO()
        Image.fromarray(datos["imagen"]).save(buf, "PNG", compress_level=1)
        super().__init__(datos, imagen=buf.getvalue())

    def __getitem__(self, clave):
        valor = super().__getitem__(clave)
        return np.asarray(Image.open(io.BytesIO(valor))) if clave == "imagen" else valor


def _motivo_guardado(e):
    """Por qué no se pudo escribir la imagen, en castellano (el texto del sistema viene en inglés)."""
    if not isinstance(e, OSError):
        if e.__cause__ is None:
            return str(e)               # ya viene en castellano (un JPG no guarda transparencia)
        e = e.__cause__                 # `guardar_png` envuelve el OSError
    return {errno.EACCES: "no hay permiso para escribir ahí", errno.EPERM: "no hay permiso para escribir ahí",
            errno.EROFS: "ese lugar es de solo lectura", errno.ENOSPC: "no queda espacio en el disco",
            errno.EISDIR: "la ruta es una carpeta y falta el nombre del archivo",
            errno.EEXIST: "parte de la ruta es un archivo, no una carpeta",
            errno.ENOTDIR: "parte de la ruta es un archivo, no una carpeta",
            errno.ENOENT: "la carpeta no existe"}.get(getattr(e, "errno", None), "la ruta o la unidad no sirven")


class DialogoRenderizar(QDialog):
    """RENDERIZAR › Renderizar [GUID-AFA42779] (renderizador local) y Capturar imagen [GUID-BF31CE62]."""

    def __init__(self, parent, tam_ventana, ruta_defecto, captura=False, sin_gl=False, ajustes=None, elegidos=0):
        super().__init__(parent)
        self.ajustes = ajustes              # QSettings donde se recuerda lo último (P-662); None: no se recuerda
        self.setWindowTitle("Capturar imagen" if captura else "Configuración de render")
        self.setFixedWidth(ANCHOS["ancho"])               # los textos de los combos (resolución, renderizador) son largos
        self.tam_ventana = tam_ventana
        f = QFormLayout(self)
        f.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.preset = QComboBox()
        for texto, w, h in PRESETS:
            self.preset.addItem(texto, (w, h))
        self.ancho, self.alto = QSpinBox(), QSpinBox()
        for s in (self.ancho, self.alto):
            s.setRange(16, 8000)
            s.setSuffix(" px")
        self.bloquear = QCheckBox("Bloquear relación de aspecto")
        self.bloquear.setChecked(True)
        tam = QHBoxLayout()
        tam.addWidget(self.ancho)
        tam.addWidget(QLabel("×"))
        tam.addWidget(self.alto)
        f.addRow(_seccion("Tamaño de la imagen"))
        f.addRow("Tamaño", self.preset)
        f.addRow("", tam)
        f.addRow("", self.bloquear)
        self.motor = QComboBox()
        self.motor.addItem("Local — OpenGL (rápido)", "gl")
        self.motor.addItem("Local — CPU (software, sin placa de video)", "cpu")
        if sin_gl:                                  # B-2530: lo que no anda, en gris con su motivo (regla 16)
            self.motor.setItemText(0, "Local — OpenGL: No disponible: sin placa de video")
            self.motor.model().item(0).setEnabled(False)
            self.motor.setCurrentIndex(1)
        self.calidad = QComboBox()
        for texto, ss in CALIDADES:
            self.calidad.addItem(texto, ss)
        self.calidad.setCurrentIndex(1)
        for c in (self.preset, self.motor, self.calidad):        # el texto más largo no ensancha el diálogo: ocupan lo que sobra
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            c.setMinimumContentsLength(12)
            c.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.transparente = QCheckBox("Fondo transparente")
        f.addRow(_seccion("Calidad"))
        f.addRow("Renderizador", self.motor)
        f.addRow("Calidad", self.calidad)
        f.addRow("", self.transparente)
        self.solo = QCheckBox("Solo el cuerpo elegido" if elegidos == 1 else f"Solo los {elegidos} cuerpos elegidos")
        self.solo.setToolTip("En la imagen sale solo lo que elegiste en la vista.")
        if elegidos:                    # sin nada elegido no hay de qué hablar: el diálogo queda como siempre
            f.addRow("", self.solo)
        self.ruta = QLineEdit(str(ruta_defecto))
        examinar = QToolButton(text="…")
        examinar.clicked.connect(self._examinar)
        self._confirmada = ""                # la que ya se aceptó reemplazar en el diálogo de «…»
        fila = QHBoxLayout()
        fila.addWidget(self.ruta, 1)
        fila.addWidget(examinar)
        f.addRow(_seccion("Salida"))
        f.addRow("Guardar en", fila)
        zona, self.icono_mensaje, self.mensaje = fila_mensaje(ANCHOS["ancho"])
        f.addRow(zona)
        botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.aceptar = botones.button(QDialogButtonBox.Ok)
        self.aceptar.setText("Capturar" if captura else "Renderizar")
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        f.addRow(botones)
        self._relacion = 4 / 3
        self._carpeta_ausente = None
        self.preset.currentIndexChanged.connect(self._preset)
        self.ancho.valueChanged.connect(lambda v: self._mantener("ancho", v))
        self.alto.valueChanged.connect(lambda v: self._mantener("alto", v))
        self.transparente.toggled.connect(self._revisar)
        self.ancho.valueChanged.connect(self._revisar)
        self.alto.valueChanged.connect(self._revisar)
        self._t_ruta = QTimer(self, singleShot=True, interval=300)       # la carpeta se mira al dejar de teclear, no en cada tecla
        self._t_ruta.timeout.connect(self._mirar_carpeta)
        self.ruta.textChanged.connect(lambda _t: self._t_ruta.start())
        self.preset.setCurrentIndex(5 if captura else 2)
        self._preset()
        if ajustes is not None:
            self._recordar()
        self._mirar_carpeta()

    def _recordar(self):
        """Lo que se usó la última vez: tamaño, calidad y motor (la carpeta la pone quien arma la ruta propuesta)."""
        leer = self.ajustes.value
        tam = leer("render/tamano", "", type=str)
        i = next((i for i in range(self.preset.count()) if "x".join(map(str, self.preset.itemData(i))) == tam), -1)
        if i >= 0:
            self.preset.setCurrentIndex(i)
            if self.preset.itemData(i)[0] < 0:
                self.bloquear.setChecked(False)
                self.ancho.setValue(leer("render/ancho", self.ancho.value(), type=int))
                self.alto.setValue(leer("render/alto", self.alto.value(), type=int))
                self.bloquear.setChecked(True)
                self._relacion = self.ancho.value() / max(self.alto.value(), 1)
        i = self.calidad.findData(leer("render/calidad", 0, type=int))
        if i >= 0:
            self.calidad.setCurrentIndex(i)
        i = self.motor.findData(leer("render/motor", "", type=str))
        if i >= 0 and self.motor.model().item(i).isEnabled():
            self.motor.setCurrentIndex(i)

    def _mirar_carpeta(self):
        """Mira el disco (una vez por pausa al teclear): guarda la carpeta de destino si no existe, o None."""
        carpeta = Path(self.ruta.text().strip()).expanduser().parent if self.ruta.text().strip() else None
        self._carpeta_ausente = carpeta if carpeta is not None and not carpeta.is_dir() else None
        self._revisar()

    def _revisar(self, *_):
        """Avisos que no impiden renderizar: la carpeta de destino no existe (la imagen se haría y no se podría guardar) o
        la imagen es tan grande que tarda y gasta memoria."""
        mpx = self.ancho.value() * self.alto.value() / 1e6
        nivel = "aviso"
        enorme = self.ancho.value() * self.alto.value() > TOPE_PIXELES
        sin_alfa = self.transparente.isChecked() and self.ruta.text().strip().lower().endswith(rc.EXTENSIONES_JPG)
        self.aceptar.setEnabled(not (enorme or sin_alfa))
        if enorme:
            texto, nivel = _texto_enorme(self.ancho.value(), self.alto.value()), "error"
        elif sin_alfa:
            texto, nivel = "El JPG no guarda el fondo transparente: usá PNG.", "error"
        elif self._carpeta_ausente is not None:
            carpeta = str(self._carpeta_ausente)
            if len(carpeta) > 40:                  # una ruta larga no tiene dónde cortar la línea: ensancharía el diálogo (letra grande)
                carpeta = carpeta[:18] + "…" + carpeta[-21:]
            texto = f"La carpeta «{carpeta}» no existe: la imagen se renderiza pero no se puede guardar."
        elif mpx > MPX_LENTO:
            texto = f"{mpx:.0f} megapíxeles: tarda y usa mucha memoria."
        else:
            texto = ""
        poner_mensaje(self.icono_mensaje, self.mensaje, texto, nivel)

    def _preset(self):
        w, h = self.preset.currentData()
        if w == 0:
            w, h = self.tam_ventana
        if w > 0:
            self._bloqueado = True
            self.ancho.setValue(w)
            self.alto.setValue(h)
            self._bloqueado = False
            self._relacion = w / max(h, 1)
        manual = self.preset.currentData()[0] < 0
        self.ancho.setEnabled(manual)
        self.alto.setEnabled(manual)
        self.bloquear.setEnabled(manual)

    def _mantener(self, cual, valor):
        if getattr(self, "_bloqueado", False):
            return
        if self.bloquear.isChecked():
            self._bloqueado = True
            if cual == "ancho":
                self.alto.setValue(max(16, round(valor / self._relacion)))
            else:
                self.ancho.setValue(max(16, round(valor * self._relacion)))
            self._bloqueado = False
        else:
            self._relacion = self.ancho.value() / max(self.alto.value(), 1)

    def _examinar(self):
        ruta, _f = pedir_ruta(self, "Guardar imagen", self.ruta.text(), FILTRO_IMAGEN)
        if ruta:
            self._confirmada = ruta
            self.ruta.setText(ruta)

    def accept(self):
        """La ruta tecleada se completa con «.png» y no pisa un archivo sin preguntar (B-947)."""
        ruta = self.ruta.text().strip()
        if ruta:
            ruta = con_extension(ruta, FILTRO_IMAGEN)
            if ruta != self._confirmada and Path(ruta).is_file() and not confirmar_reemplazo(self, [Path(ruta)]):
                return
            self.ruta.setText(ruta)
        if self.ajustes is not None:
            guardar = self.ajustes.setValue
            guardar("render/tamano", "x".join(map(str, self.preset.currentData())))
            guardar("render/ancho", self.ancho.value())
            guardar("render/alto", self.alto.value())
            guardar("render/calidad", self.calidad.currentData())
            guardar("render/motor", self.motor.currentData())
            if ruta:
                guardar("render/carpeta", str(Path(ruta).expanduser().absolute().parent))
        super().accept()

    def valores(self):
        return {"ancho": self.ancho.value(), "alto": self.alto.value(), "motor": self.motor.currentData(),
                "supermuestreo": self.calidad.currentData(), "fondo_transparente": self.transparente.isChecked(),
                "ruta": self.ruta.text().strip()}


class DialogoLienzo(QDialog):
    """RENDERIZAR EN EL LIENZO › Configuración [RND-IN-CANVAS-SETTINGS]."""

    def __init__(self, parent, supermuestreo, oclusion):
        super().__init__(parent)
        self.setWindowTitle("Configuración del render en el lienzo")
        self.setFixedWidth(ANCHOS["normal"] + 40)
        f = QFormLayout(self)
        f.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.calidad = QComboBox()
        for texto, ss in CALIDADES:
            self.calidad.addItem(texto, ss)
        self.calidad.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.calidad.setMinimumContentsLength(12)
        self.calidad.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.calidad.setCurrentIndex(max(0, self.calidad.findData(supermuestreo)))
        self.oclusion = QCheckBox("Oclusión ambiental")
        self.oclusion.setChecked(oclusion)
        f.addRow("Calidad (suavizado)", self.calidad)
        f.addRow("", self.oclusion)
        nota = QLabel("Más calidad = más lento al orbitar. El render final se configura en RENDERIZAR.")
        nota.setWordWrap(True)
        temas.poner_rol(nota, "tenue")
        f.addRow(nota)
        b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        b.accepted.connect(self.accept)
        b.rejected.connect(self.reject)
        f.addRow(b)


def imagen_a_qimage(img):
    img = np.ascontiguousarray(img, np.uint8)
    h, w = img.shape[:2]
    q = QImage(img.data, w, h, 4 * w, QImage.Format_RGBA8888)
    return q.copy()


class VisorImagen(QDialog):
    """Visor de la Galería: la imagen a tamaño de la ventana y «Guardar como…»."""

    def __init__(self, parent, render):
        super().__init__(parent)
        self.render = render
        self.setWindowTitle(f"{render['nombre']} — {render['ancho']} × {render['alto']}")
        v = QVBoxLayout(self)
        area = QScrollArea()
        area.setAlignment(Qt.AlignCenter)
        lb = QLabel()
        pm = QPixmap.fromImage(imagen_a_qimage(render["imagen"]))
        lb.setPixmap(pm.scaled(1200, 760, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                     if pm.width() > 1200 or pm.height() > 760 else pm)
        area.setWidget(lb)
        v.addWidget(area, 1)
        info = QLabel(f"{render['motor']} · {render['segundos']:.1f} s" + (f" · {render['ruta']}" if render.get("ruta") else ""))
        temas.poner_rol(info, "tenue")
        v.addWidget(info)
        b = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        b.button(QDialogButtonBox.Save).setText("Guardar como…")
        b.accepted.connect(self._guardar)
        b.rejected.connect(self.reject)
        v.addWidget(b)
        self.resize(min(pm.width() + 40, 1240), min(pm.height() + 90, 860))

    def _guardar(self):
        ventana = self.parent()                     # un solo camino de guardado para la galería (B-2525)
        ventana.guardar_render(next(i for i, r in enumerate(ventana.renders) if r is self.render))


class GaleriaRender(QFrame):
    """RENDERIZAR › Galería de renders [GUID-8C205185]: miniaturas de los renders de la sesión."""
    abrir = Signal(int)
    guardar = Signal(int)
    volver = Signal(int)
    borrar = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("galeria_render")
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 4, 8, 4)
        titulo = QLabel("GALERÍA DE\nRENDERS")
        temas.poner_rol(titulo, "encabezado")
        h.addWidget(titulo)
        self.lista = QListWidget()
        self.lista.setViewMode(QListWidget.IconMode)
        self.lista.setFlow(QListWidget.LeftToRight)
        self.lista.setWrapping(False)
        self.lista.setIconSize(QSize(120, 72))
        self.lista.setFixedHeight(112)
        self.lista.setMovement(QListWidget.Static)
        self.lista.setSpacing(4)
        self.lista.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista.customContextMenuRequested.connect(self._menu)
        self.lista.itemDoubleClicked.connect(lambda it: self.abrir.emit(self.lista.row(it)))
        h.addWidget(self.lista, 1)
        self.vacio = QLabel("Los renders de esta sesión aparecen acá (RENDERIZAR › Renderizar).")
        temas.poner_rol(self.vacio, "tenue")
        h.addWidget(self.vacio)

    def actualizar(self, renders):
        self.lista.clear()
        for r in renders:
            pm = QPixmap.fromImage(imagen_a_qimage(r["imagen"])).scaled(120, 72, Qt.KeepAspectRatio,
                                                                        Qt.SmoothTransformation)
            it = QListWidgetItem(QIcon(pm), f"{r['nombre']}\n{r['ancho']}×{r['alto']}")
            it.setToolTip(f"{r['nombre']} — {r['motor']}, {r['segundos']:.1f} s. Doble clic para abrir.")
            self.lista.addItem(it)
        self.vacio.setVisible(not renders)
        self.lista.setVisible(bool(renders))

    def _menu(self, pos):
        it = self.lista.itemAt(pos)
        if it is None:
            return
        i = self.lista.row(it)
        m = QMenu(self)
        m.addAction("Abrir", lambda: self.abrir.emit(i))
        m.addAction("Guardar como…", lambda: self.guardar.emit(i))
        m.addAction("Volver a renderizar", lambda: self.volver.emit(i))
        m.addSeparator()
        m.addAction("Eliminar de la galería", lambda: self.borrar.emit(i))
        m.exec(self.lista.mapToGlobal(pos))


# =============================================================== ventana
NOMBRES_BOTON = {"aspecto": "Aspecto", "escena": "Escena", "lienzo": "En el lienzo", "capturar": "Capturar",
                 "renderizar": "Renderizar", "foto": "Foto", "terminar": "Terminar"}
GRUPOS_RENDER = [
    ("CONFIGURAR", ["aspecto", "escena"], ["aspecto", "escena", SEP, "vista_iso", "vista_frente", "vista_arriba",
                                           "vista_derecha", SEP, ("Calcomanía",), ("Mapeo de texturas",)]),
    ("RENDERIZAR EN EL LIENZO", ["lienzo", "capturar"], ["lienzo", "config_lienzo", "capturar"]),
    ("RENDERIZAR", ["renderizar", "foto"], ["renderizar", "foto", "galeria"]),
    ("TERMINAR RENDERIZAR", ["terminar"], ["terminar"]),
]


def _resaltar_cuerpos(lienzo, seleccion, extra=()):
    """Resalta los cuerpos elegidos en el lienzo (capa «seleccion» semitransparente); lo usan RENDER y ANIMACIÓN.
    `extra`: otras primitivas a dibujar en la misma capa (las caras elegidas)."""
    prims = [("tris", m["v"], None, 0.30) for m in lienzo._mallas if m["id"] in seleccion]
    lienzo.set_capa("seleccion", prims + list(extra))


class _Oyente:
    """Suscripción al documento que no mantiene viva la ventana (el documento no tiene «desuscribir»)."""

    def __init__(self, ventana):
        self.ref = weakref.ref(ventana)

    def __call__(self):
        v = self.ref()
        if v is not None:
            try:
                v._modelo_cambio()
            except RuntimeError:     # el objeto de Qt ya se destruyó
                pass


class VentanaRender(QMainWindow):
    """Espacio de trabajo RENDERIZAR para el documento `doc` (ver el docstring del módulo)."""
    cambiado = Signal()

    def __init__(self, doc, parent=None):
        super().__init__(parent)
        app = QApplication.instance()
        if app is not None and not app.styleSheet():
            temas.aplicar_a_app(app)
        self.doc = doc
        self.prefs = getattr(parent, "prefs", None)
        self.setWindowTitle(f"{doc.nombre} — Renderizar — {NOMBRE_APP}")
        self.resize(1400, 900)
        self.renders = []                  # galería de la sesión
        self.seleccion = []                # ids de cuerpos elegidos en el lienzo
        self.caras_elegidas = []           # [(id de cuerpo, referencia de la cara, primitivas del resalte)]
        self.panel_aspecto = None
        self._tramo_escena = None         # último cambio de escena de la persona: (campos, cuándo, su paso de deshacer)
        self._previa_aspecto = {}
        self._programado = self._pendiente = False
        self.lienzo = LienzoRender()
        self.lienzo.set_marco(self._marco_recordado())
        self.area = AreaVisor(self.lienzo)
        self.acciones = self._crear_acciones()
        self._aplicar_atajos()
        self._atajos_historial = {}
        if getattr(parent, "doc", None) is doc:
            for clave in ("deshacer", "rehacer"):
                accion = parent.acciones[clave]
                atajo = QShortcut(accion.shortcut(), self)
                atajo.activated.connect(lambda a=accion: self._activar_historial(a))
                accion.changed.connect(self._sincronizar_atajos_historial)
                self._atajos_historial[accion] = atajo
            self._sincronizar_atajos_historial()
        self.cinta = CintaEspacio("RENDERIZAR", "RENDERIZAR", GRUPOS_RENDER, self.acciones, self, nombres=True)
        self.cinta.ir_a_diseno.connect(self.close)
        for a in self.cinta.no_disponibles:             # P-660: existe, pero se agrega desde Diseño
            if a.text() == "Calcomanía":
                a.setToolTip("<b>Calcomanía</b><br>No disponible acá: se agrega desde Diseño › Insertar › Calcomanía "
                             "y el render la muestra.")
        self.galeria = GaleriaRender(self)
        self.galeria.abrir.connect(self.abrir_render)
        self.galeria.guardar.connect(self.guardar_render)
        self.galeria.volver.connect(self.volver_a_renderizar)
        self.galeria.borrar.connect(self._borrar_render)
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.cinta)
        lay.addWidget(self.area, 1)
        lay.addWidget(self.galeria)
        self.setCentralWidget(central)
        self.panel_escena = PanelEscena()
        self.panel_escena.escena_cambiada.connect(self.cambiar_escena)
        recordar_en_experto(self.panel_escena.mas, self.prefs, "render_escena")
        self.panel_escena.mas.plegada.connect(           # cuando el layout ya tiene el alto nuevo: si no, no crece
            lambda _a: QTimer.singleShot(0, self.area, self.area.reubicar))
        self.panel_escena.cerrado.connect(lambda: self._panel_cerrado(self.panel_escena))
        self.panel_escena.hide()
        self._t_miniatura = QTimer(self, singleShot=True, interval=300)    # al soltar el control, no mientras se arrastra
        self._t_miniatura.timeout.connect(self._pintar_miniatura)
        self.cambiado.connect(self._t_miniatura.start)
        self.lienzo.set_filtro({"cuerpo"})
        self.lienzo.entidad_elegida.connect(self._clic_cuerpo)
        self.lienzo.clic_vacio.connect(self._clic_vacio)
        self.lienzo.estado_render.connect(self._estado_del_lienzo)
        self.lienzo.navegacion_terminada.connect(self.cambiado)      # B-2524: la cámara se guarda con solo moverla
        self.panel_escena.set_escena(self.lienzo.escena)
        self.galeria.actualizar(self.renders)
        doc.suscribir(_Oyente(self))
        self.actualizar()
        QTimer.singleShot(0, self.lienzo, self.lienzo.encuadrar)   # con contexto: no corre si el lienzo ya no existe
        self.indicar("Elegí un cuerpo y un aspecto (CONFIGURAR › Aspecto); ajustá la escena y RENDERIZAR.")

    # ------------------------------------------------------------ acciones
    def _sincronizar_atajos_historial(self):
        for accion, atajo in self._atajos_historial.items():
            atajo.setKey(accion.shortcut())
            atajo.setEnabled(accion.isEnabled())

    def _activar_historial(self, accion):
        # Diseño puede haber cambiado de documento sin cerrar esta ventana.
        if self.parent().doc is self.doc:
            accion.trigger()

    def _crear_acciones(self):
        definicion = [
            ("aspecto", "Aspecto", "aspecto", self.mostrar_aspecto, False),
            ("escena", "Configuración de escena", "escena", self.mostrar_escena, False),
            ("lienzo", "Renderizar en el lienzo", "lienzo", self.alternar_lienzo, True),
            *((f"vista_{clave}", f"Vista {texto}", f"vista_{clave}", lambda _=False, c=clave: self.mirar_desde(c), False)
              for clave, texto in (("iso", "isométrica"), ("frente", "de frente"),
                                   ("arriba", "de arriba"), ("derecha", "de la derecha"))),
            ("config_lienzo", "Configuración del render en el lienzo…", "configurar", self.configurar_lienzo, False),
            ("capturar", "Capturar imagen…", "captura", self.dialogo_capturar, False),
            ("renderizar", "Renderizar…", "render", self.dialogo_renderizar, False),
            ("foto", "Foto de la pieza", "foto", self.foto_pieza, False),
            ("galeria", "Galería de renders", "galeria", lambda: self.galeria.setVisible(not self.galeria.isVisible()),
             False),
            ("terminar", "Terminar renderizar", "terminar", self.close, False),
        ]
        acciones = {}
        for clave, texto, ico, funcion, marcable in definicion:
            a = QAction(icono_render(ico), texto, self)
            a.setToolTip(texto.rstrip("…"))
            a.setCheckable(marcable)
            a.triggered.connect(funcion)
            acciones[clave] = a
            if clave in NOMBRES_BOTON:
                a.setIconText(NOMBRES_BOTON[clave])
        self.addActions(list(acciones.values()))        # las que solo están en un menú también responden a su tecla
        return acciones

    def _aplicar_atajos(self):
        """Las teclas elegidas en Preferencias › Atajos (P-671). «Aspecto» usa la misma que en Diseño."""
        prefs = self.prefs
        teclas = atajos.efectivos(atajos.leer(prefs["atajos/teclas"] if prefs is not None else "{}"))
        for clave, a in self.acciones.items():
            tecla = teclas.get("aspecto" if clave == "aspecto" else f"render_{clave}", "")
            a.setShortcut(QKeySequence(tecla))

    def indicar(self, texto):
        self.statusBar().showMessage(texto)

    def _estado_del_lienzo(self, texto):
        if texto == deshabilitado.SIN_PLACA_DE_VIDEO:        # lo que no anda, en gris con su motivo (regla 16)
            for clave in ("lienzo", "config_lienzo"):
                accion = self.acciones[clave]
                accion.setEnabled(False)
                accion.setChecked(False)
                accion.setToolTip(f"<b>{accion.text().rstrip('…')}</b><br>{texto}")
        self.indicar(texto)

    # ------------------------------------------------------------ modelo
    def actualizar(self):
        """Vuelve a cargar el lienzo con el documento vigente."""
        self._programado = self._pendiente = False
        self._cancelar_aspecto()                  # no conservar una edición basada en otro estado del documento
        self.caras_elegidas = []                 # el modelo pudo cambiar: el resalte de las caras ya no vale
        self._vista()
        self.setWindowTitle(f"{self.doc.nombre} — Renderizar — {NOMBRE_APP}")

    def _vista(self):
        self._refrescar_previa_aspecto()
        self.lienzo.config.lienzos = [(i, d) for i, d in calcomanias_vigentes(self.doc, self.doc.estado_final)
                                      if d.get("calcomania")]        # las imágenes de referencia no se renderizan
        self.seleccion = [c for c in self.seleccion if c in self.lienzo.objetos]
        self._resaltar()
        self._t_miniatura.start()           # P-667: el diseño cambió, la vista previa también

    def _refrescar_previa_aspecto(self, ocultos=None):
        """Traduce la previa compartida de Aspecto a las propiedades que dibuja el lienzo de Renderizar."""
        previa = self._previa_aspecto
        props = previa.get("propiedades", self.doc.propiedades).copy()
        for cid, rgb in previa.get("cuerpos", {}).items():
            props[cid] = dict(props.get(cid, {}), apariencia=rgb, acabado=previa["acabados"][cid])
        caras = {}
        for cid, clave in previa.get("quitar_caras", ()):
            caras.setdefault(cid, {})[clave] = None
        for cid, ref, rgb in previa.get("caras", ()):
            clave = _clave_cara(ref)
            caras.setdefault(cid, {})[clave] = dict(ref=ref, apariencia=rgb, acabado=previa["acabados_caras"][cid, clave])
        for cid, cambios in caras.items():
            cuerpo = props.get(cid, {})
            propias = {_clave_cara(r): p for r, p in ad.caras_propias(cuerpo)} | cambios
            props[cid] = dict(cuerpo, caras=[p for p in propias.values() if p is not None])
        ocultos = self._ocultos() if ocultos is None else ocultos
        self.lienzo.secciones = self._secciones(ocultos)
        self.lienzo.opacidad = self._opacidades()
        self._firma_vista = self._firma(ocultos)
        self.lienzo.cargar(self.doc.estado_final, props, ocultos)

    def _opacidades(self):
        """La opacidad de cada cuerpo, la misma que usa `render_image` (B-2526)."""
        return {c: float(a) for c in self.doc.estado_final.cuerpos
                if (a := self.doc.propiedad(c, "opacidad", 1.0)) != 1.0}

    def _analisis_de_seccion(self):
        return [(n, a) for n, a in self.doc.analisis.items() if a["tipo"] == "seccion" and a.get("visible", True)]

    def _secciones(self, ocultos):
        """Los Análisis de sección visibles combinados, o None."""
        propiedades = dict(self.doc.propiedades, __navegador__={"ocultos": sorted(ocultos)})
        resultados = []
        for nombre, a in self._analisis_de_seccion():
            try:
                resultados.append(av.calcular(a["tipo"], a["params"], self.doc.estado_final, propiedades))
            except Exception as e:  # noqa: BLE001 — como Diseño: uno que perdió su referencia no rompe la vista
                log.warning("Análisis %s: %s", nombre, e)
                self.indicar(f"«{nombre}» no se ve: falta lo que usaba. Editalo.")
        return av.combinar(resultados) if resultados else None

    def _firma(self, ocultos):
        """Lo que Diseño cambia sin recalcular nada: el ojo, la opacidad y las secciones."""
        return ocultos, self._opacidades(), repr(self._analisis_de_seccion())

    def _ocultos(self):
        """Los cuerpos con el ojo cerrado (B-2523): los que no muestra Diseño, o los del archivo si no hay ventana."""
        estado = self.doc.estado_final
        principal = self.parent()
        if getattr(principal, "doc", None) is self.doc:
            return frozenset(principal._ocultos_efectivos(estado))
        return frozenset(cuerpos_ocultos(estado, self.doc.propiedad("__navegador__", "ocultos", [])))

    def _releer_vista(self):
        """Nada de esto recalcula: al volver a esta ventana se mira de nuevo."""
        if self._firma(self._ocultos()) != self._firma_vista:
            self._vista()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.ActivationChange and self.isActiveWindow():
            self._aplicar_atajos()          # se cambian desde la ventana de Diseño
            self._releer_vista()

    @staticmethod
    def _cambio_aparte(funcion, _al_terminar):
        # Aspecto solo edita propiedades, sin lanzar un cálculo geométrico.
        funcion()
        return True

    def _modelo_cambio(self):
        if not self.isVisible():
            self._pendiente = True
            return
        if not self._programado:
            self._programado = True
            QTimer.singleShot(0, self, self.actualizar)

    def showEvent(self, e):
        super().showEvent(e)
        if self._pendiente:
            self.actualizar()
        else:
            self._releer_vista()

    # ------------------------------------------------------------ selección y aspectos
    def _clic_cuerpo(self, hit):
        if self.panel_aspecto is not None:        # PanelComando maneja la selección mientras se edita.
            return
        cid = hit.get("cuerpo")
        cara = (cid, hit["ref"], hit.get("dibujo") or []) if hit.get("tipo") == "cara" else None
        mods = QApplication.keyboardModifiers()
        sumar = bool(mods & Qt.ControlModifier)
        if cara:
            ya = any(x[:2] == cara[:2] for x in self.caras_elegidas)
            self.caras_elegidas = ([x for x in self.caras_elegidas if x[:2] != cara[:2]] + ([] if ya else [cara])
                                   if sumar else [cara])
            if not sumar:
                self.seleccion = []
            self._resaltar()
            self.indicar(f"{len(self.caras_elegidas)} cara(s) elegida(s).")
        elif sumar:
            self.seleccionar([c for c in self.seleccion if c != cid] + ([] if cid in self.seleccion else [cid]),
                             conservar_caras=True)
        else:
            self.seleccionar([cid])

    def seleccionar(self, ids, conservar_caras=False):
        self.seleccion = [c for c in ids if c in self.lienzo.objetos]
        if not conservar_caras:
            self.caras_elegidas = []
        self._resaltar()
        if self.seleccion:
            nombres = ", ".join(self.lienzo.objetos[c]["nombre"] for c in self.seleccion)
            self.indicar(f"Seleccionado: {nombres}")

    def _resaltar(self):
        _resaltar_cuerpos(self.lienzo, self.seleccion, [p for _c, _r, prims in self.caras_elegidas for p in prims])

    def _clic_vacio(self):
        if self.panel_aspecto is None:
            self.seleccionar([])

    def aplicar_aspecto(self, aspecto, ids=(), caras=()):
        """Aplica un aspecto a cuerpos (`ids`) o a caras (`caras`: [(id de cuerpo, referencia de cara)]) y lo suma a «En este
        diseño». `aspecto`: su nombre (del diseño, de «Mis aspectos» o de la biblioteca) o su dict. Devuelve si aplicó."""
        existentes = self.doc.estado_final.cuerpos
        ids, caras = [c for c in ids if c in existentes], [(c, r) for c, r in caras if c in existentes]
        if not ids and not caras:
            self.indicar("Elegí los cuerpos o las caras en el lienzo.")
            return False
        if isinstance(aspecto, str):
            nombre = aspecto
            aspecto = next((a for a in ad.lista(self.doc) if a["nombre"].casefold() == nombre.strip().casefold()), None)
            aspecto = aspecto or asp.buscar(nombre)
            if aspecto is None:
                self.indicar(f"No existe el aspecto «{nombre}».")
                return False
        try:
            with api.Sesion(self.doc).transaccion():
                ad.aplicar_panel(self.doc, None, aspecto, ids, caras)
        except ErrorGeometria as e:
            self.indicar(str(e))
            return False
        self.actualizar()
        destinos = [f"{len(ids)} cuerpo(s)"] if ids else []
        destinos += [f"{len(caras)} cara(s)"] if caras else []
        self.indicar(f"Aspecto «{aspecto['nombre']}» aplicado a {' y '.join(destinos)}.")
        self.cambiado.emit()
        return True

    def quitar_aspecto(self, ids=(), caras=()):
        """Saca el aspecto de los cuerpos (queda el color de su material) y de las caras (vuelven al del cuerpo)."""
        existentes = self.doc.estado_final.cuerpos
        ids, caras = [c for c in ids if c in existentes], [(c, r) for c, r in caras if c in existentes]
        if not ids and not caras:
            self.indicar("Elegí los cuerpos o las caras a los que querés quitarles el aspecto.")
            return
        ad.quitar(self.doc, ids, caras, quitar_caras=True)     # un cuerpo vuelve entero a su material (H-73)
        self.actualizar()
        self.cambiado.emit()

    # ------------------------------------------------------------ escena y paneles
    def _mostrar_panel(self, panel):
        self.area.set_panel(panel)          # cambia el padre (eso lo oculta): mostrar después
        panel.show()
        self.area.reubicar()

    def _panel_cerrado(self, panel):
        if self.area.panel is panel:
            self.area.set_panel(None)

    def _cancelar_aspecto(self):
        if self.panel_aspecto is not None:
            self.panel_aspecto.cancelar()

    def _cerrar_aspecto(self, _op=None):
        panel, self.panel_aspecto = self.panel_aspecto, None
        self._panel_cerrado(panel)
        panel.deleteLater()
        self.lienzo.ventana_libre, self.lienzo.ventana_en_comando = True, False
        self.lienzo.set_filtro({"cuerpo"})
        self._resaltar()

    def closeEvent(self, e):
        if self.lienzo._t_rueda.isActive():      # se cierra antes de que venza la espera de la rueda
            self.lienzo._t_rueda.stop()
            self.cambiado.emit()
        self._cancelar_aspecto()
        super().closeEvent(e)

    def mostrar_escena(self):
        self._cancelar_aspecto()
        self.panel_escena.set_escena(self.lienzo.escena)
        self._mostrar_panel(self.panel_escena)
        self._t_miniatura.start()

    def _pintar_miniatura(self):
        """Sin placa de video el lienzo no muestra luces, sombras ni entorno: una foto chica por CPU en el panel."""
        if self.panel_escena.isHidden() or self.lienzo.gl_disponible():
            return
        if any(s.isSliderDown() for s in self.panel_escena.findChildren(QSlider)):
            self._t_miniatura.start()
            return
        etiqueta = self.panel_escena.miniatura
        if sum(len(m["v"]) // 3 for m in self.lienzo._mallas) > TOPE_MINIATURA_TRIANGULOS:
            etiqueta.setText("Vista previa no disponible: la pieza es muy grande.")
        else:
            try:
                img = self.lienzo.renderizar_imagen(*TAMANO_MINIATURA, supermuestreo=1, motor="cpu")
                etiqueta.setPixmap(QPixmap.fromImage(imagen_a_qimage(img)))
            except (ErrorGeometria, MemoryError) as e:
                etiqueta.setText(f"Vista previa no disponible: {e}")
        if etiqueta.isHidden():
            etiqueta.show()
            self.area.reubicar()

    def mostrar_aspecto(self):
        if self.panel_aspecto is not None:
            return
        comando = Aspecto()
        ctx = ContextoComando(self.doc, self)
        if motivo := comando.verificar(ctx):
            self.indicar(motivo)
            return
        refs = [{"tipo": "cuerpo", "cuerpo": cid} for cid in self.seleccion]
        refs += [ref for _, ref, _ in self.caras_elegidas]
        mallas = {cid: self.lienzo.triangulos_cuerpo(cid) for cid in self.seleccion}
        hits = [hit_desde_ref(ref, ctx.estado, mallas) for ref in refs]
        valores = preseleccion(comando.campos(ctx), hits)
        panel = PanelComando(comando, ctx, self.lienzo, valores, self.area)
        panel.aceptado.connect(self._cerrar_aspecto)
        panel.cancelado.connect(self._cerrar_aspecto)
        QShortcut(Qt.Key_Escape, panel, activated=panel.cancelar)
        self.panel_aspecto = panel
        self.lienzo.ventana_libre = False
        self.lienzo.ventana_en_comando = False   # Renderizar no tiene selección por región.
        self.panel_escena.hide()
        self._mostrar_panel(panel)
        panel.pie_y, panel._tam_padre = panel.y() + panel.height(), self.area.size()
        self.lienzo.setFocus()

    def cambiar_escena(self, escena):
        """La persona cambia la escena: es un paso de deshacer (B-2520). Arrastrar un deslizador o teclear un valor
        cambia el mismo campo muchas veces seguidas: todo eso es un solo paso."""
        campos = {k for k, v in escena.items() if self.lienzo.escena.get(k) != v}
        if not campos:
            return
        pila, ahora, previo = self.doc._deshacer, time.monotonic(), self._tramo_escena
        arrastra = any(s.isSliderDown() for s in self.panel_escena.findChildren(QSlider))
        if not (previo and previo[0] == campos and (arrastra or ahora - previo[1] < 1.0)
                and pila and pila[-1] is previo[2]):
            self.doc.espacios["render"] = self.a_dict()      # al deshacer vuelve la escena de recién, no una más vieja
            self.doc._guardar_para_deshacer()
        self._tramo_escena = (campos, ahora, pila[-1])
        self.set_escena(escena)

    def set_escena(self, escena):
        self.lienzo.set_escena(escena)
        if not self.panel_escena.isHidden():
            self.panel_escena.set_escena(self.lienzo.escena)
        self.cambiado.emit()

    def mirar_desde(self, vista):
        """Vista estándar del ViewCube para la foto; queda guardada como cuando se orbita."""
        self.lienzo.vista(vista)
        self.cambiado.emit()

    def alternar_lienzo(self, activo=None):
        """RENDERIZAR EN EL LIENZO › Renderizar en el lienzo [GUID-C8057393]: suavizado y oclusión."""
        activo = (not self.lienzo.alta_calidad) if activo is None else bool(activo)
        self.acciones["lienzo"].setChecked(activo)
        self.lienzo.alta_calidad = activo
        self.lienzo.update()
        if activo:
            if not self.lienzo.gl_disponible():
                self.indicar("Sin OpenGL: el render en el lienzo no está disponible (RENDERIZAR usa la CPU).")
            else:
                self.indicar(f"Render en el lienzo: suavizado {self.lienzo.supermuestreo}×"
                             f"{', oclusión ambiental' if self.lienzo.escena['oclusion'] else ''}.")
        else:
            self.indicar("Render en el lienzo desactivado.")

    def configurar_lienzo(self):
        d = DialogoLienzo(self, self.lienzo.supermuestreo, self.lienzo.escena["oclusion"])
        if d.exec() == QDialog.Accepted:
            self.lienzo.supermuestreo = d.calidad.currentData()
            e = dict(self.lienzo.escena)
            e["oclusion"] = d.oclusion.isChecked()
            self.cambiar_escena(e)
            self.panel_escena.set_escena(self.lienzo.escena)

    # ------------------------------------------------------------ renderizar
    def _ruta_defecto(self, sufijo="render", carpeta=""):
        base = Path(self.doc.ruta).parent if getattr(self.doc, "ruta", None) else Path.home()
        if carpeta and Path(carpeta).is_dir():
            base = Path(carpeta)
        n = len(self.renders) + 1
        nombre = "".join(c if c.isalnum() or c in " -_" else "_" for c in self.doc.nombre).strip() or "render"
        while (base / f"{nombre}_{sufijo}{n}.png").exists():      # B-947: lo propuesto no pide reemplazar nada
            n += 1
        return base / f"{nombre}_{sufijo}{n}.png"

    def _tam_ventana(self):
        return max(16, self.lienzo.width()), max(16, self.lienzo.height())

    def _marco_recordado(self):
        """La forma de la próxima foto según lo último elegido en Renderizar (Full HD si nunca se usó); None si es
        «Tamaño de la ventana», que sale igual a lo que se ve."""
        ajustes = getattr(self.prefs, "q", None)
        if ajustes is None:
            return 16 / 9
        try:
            ancho, alto = map(int, ajustes.value("render/tamano", "1920x1080", type=str).split("x"))
        except ValueError:                  # preferencia editada a mano: la ventana abre igual
            return 16 / 9
        if ancho < 0:                       # personalizado
            ancho, alto = ajustes.value("render/ancho", 1920, type=int), ajustes.value("render/alto", 1080, type=int)
        return ancho / alto if ancho and alto else None

    def dialogo_renderizar(self):
        ajustes = getattr(self.prefs, "q", None)
        carpeta = ajustes.value("render/carpeta", "", type=str) if ajustes is not None else ""
        d = DialogoRenderizar(self, self._tam_ventana(), self._ruta_defecto(carpeta=carpeta),
                              sin_gl=not self.lienzo.gl_disponible(), ajustes=ajustes, elegidos=len(self.seleccion))
        if d.exec() == QDialog.Accepted:
            v = d.valores()
            if d.solo.isChecked():
                v["solo"] = list(self.seleccion)
            ventana_entera = d.preset.currentData()[0] == 0
            self.lienzo.set_marco(None if ventana_entera else v["ancho"] / v["alto"])
            self.renderizar(**v)

    def foto_pieza(self):
        """«Foto de la pieza» en un clic (P-668): 1600 × 1200, fondo claro y encuadre con margen desde donde se mira."""
        cajas = [m["caja"] for m in self.lienzo._mallas]
        if not cajas:
            self.indicar("No hay cuerpos para la foto.")
            return None
        ancho, alto = rc.TAMANO_FOTO
        fov = self.lienzo.fov
        distancia, centro = _distancia(self.lienzo.R, _esquinas(cajas), ancho / alto, fov)
        camara = rc.camara(self.lienzo.R, centro, distancia * rc.MARGEN_FOTO, fov, self.lienzo.ortografica)
        ajustes = getattr(self.prefs, "q", None)
        carpeta = ajustes.value("render/carpeta", "", type=str) if ajustes is not None else ""
        return self.renderizar(ancho, alto, ruta=str(self._ruta_defecto("foto", carpeta)), camara=camara,
                               escena={**self.lienzo.escena, **rc.ESCENA_FOTO})

    def dialogo_capturar(self):
        marco = self.lienzo.marco.aspecto
        self.lienzo.set_marco(None)         # la captura es de lo que se ve: sin marco mientras se elige
        d = DialogoRenderizar(self, self._tam_ventana(), self._ruta_defecto("captura"), captura=True,
                              sin_gl=not self.lienzo.gl_disponible())
        if d.exec() == QDialog.Accepted:
            v = d.valores()
            self.renderizar(**v, a_galeria=False)
        self.lienzo.set_marco(marco)

    def renderizar(self, ancho=1920, alto=1080, motor="gl", supermuestreo=2, fondo_transparente=False, ruta=None,
                   a_galeria=True, camara=None, escena=None, solo=None, callado=False):
        """Genera la imagen final; la guarda en PNG si hay `ruta` y la suma a la Galería. Devuelve el dict del
        render ({"nombre", "imagen", "ancho", "alto", "motor", "segundos", "escena", "camara", "ruta"}). `solo`: ids de los únicos cuerpos que salen; `callado`: los errores
        se lanzan en vez de mostrarse en un cartel (lo usa un agente, que no puede cerrarlo)."""
        cuerpos = self.doc.estado_final.cuerpos
        if solo is not None and not set(solo) & set(cuerpos):
            self._avisar("Esos cuerpos ya no están en el diseño.", "Renderizar")
            return None
        if int(ancho) * int(alto) > TOPE_PIXELES:
            self._avisar(_texto_enorme(int(ancho), int(alto)), "Renderizar")
            return None
        # El suavizado multiplica los píxeles que se calculan: se baja lo justo para entrar en el mismo tope.
        ss = next(s for s in range(max(1, int(supermuestreo)), 0, -1) if int(ancho) * int(alto) * s * s <= TOPE_PIXELES
                  or s == 1)
        cam_previa, esc_previa = self.lienzo.camara_dict(), self.lienzo.escena
        if solo is not None:
            self._refrescar_previa_aspecto(frozenset(cuerpos) - set(solo))
            config = self.lienzo.config          # las calcomanías de los que no salen no quedan flotando
            config.lienzos = [(i, d) for i, d in config.lienzos if d.get("cuerpo") in solo]
        if camara:
            self.lienzo.aplicar_camara(camara)
        if escena:
            self.lienzo.set_escena(escena)
        progreso = None
        dlg = None
        if self.isVisible():
            dlg = QProgressDialog("Renderizando…", "Cancelar", 0, 100, self)
            dlg.setWindowTitle("Renderizar")
            dlg.setWindowModality(Qt.WindowModal)
            dlg.setMinimumDuration(300)

            def progreso(f):
                dlg.setValue(int(f * 100))
                QApplication.processEvents()
                return not dlg.wasCanceled()
        t0 = time.perf_counter()
        try:
            img = self.lienzo.renderizar_imagen(ancho, alto, ss, motor, fondo_transparente, progreso)
        except rc.RenderCancelado:
            self.indicar("Render cancelado.")
            return None
        except (ErrorGeometria, MemoryError) as e:
            if callado:
                raise
            self._avisar(str(e) or "no alcanzó la memoria", "Renderizar", "No se pudo renderizar: ")
            return None
        finally:
            if dlg is not None:
                dlg.close()
            if camara:
                self.lienzo.aplicar_camara(cam_previa)
            if escena:
                self.lienzo.set_escena(esc_previa)
            if solo is not None:
                self._vista()
        segundos = time.perf_counter() - t0
        usado = self.lienzo.ultimo_motor or "CPU"
        sin_nombre = ruta is not None and not str(ruta).strip()   # el diálogo aceptó con la ruta vacía
        ruta = os.path.expanduser(ruta) if ruta and not sin_nombre else None      # «~/x.png» es la carpeta personal, no una carpeta «~»
        render = {"nombre": f"Render {len(self.renders) + 1}" if a_galeria else "Captura", "imagen": img,
                  "ancho": int(ancho), "alto": int(alto), "motor": f"Local ({usado}, {self.lienzo.ultimo_ss}×)",
                  "motor_pedido": motor, "segundos": segundos, "escena": dict(escena or esc_previa), "camara": camara or cam_previa,
                  "supermuestreo": supermuestreo, "fondo_transparente": fondo_transparente, "ruta": ruta, "solo": solo}
        motivo = "no escribiste dónde guardarla" if sin_nombre else None
        if ruta:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
                rc.guardar_png(img, ruta)
            except (ErrorGeometria, OSError) as e:
                render["ruta"] = None
                motivo = _motivo_guardado(e)
        perdida = not a_galeria and not render["ruta"]          # B-2521: una captura sin archivo no se descarta
        if perdida:
            render["nombre"] = f"Captura {len(self.renders) + 1}"
        if a_galeria or perdida:
            render = _Render(render)
            self.renders.append(render)
            self.galeria.actualizar(self.renders)
        texto = f"{render['nombre']}: {ancho} × {alto} en {segundos:.1f} s ({usado})"
        if self.lienzo.ultimo_ss < supermuestreo:
            texto += f", suavizado bajado a {self.lienzo.ultimo_ss}× para no quedarse sin memoria"
        if motivo:
            self.galeria.setVisible(True)
            self._avisar(f"No se pudo guardar la imagen: {motivo}. Quedó en la Galería: guardala desde ahí.")
        else:
            self.indicar(texto + (f" — guardado en {render['ruta']}" if render["ruta"] else ""))
        return render

    def _avisar(self, texto, titulo="Guardar imagen", prefijo=""):
        """En la barra de estado y, si la ventana está a la vista, en un cartel."""
        self.indicar(prefijo + texto)
        if self.isVisible():
            QMessageBox.warning(self, titulo, texto)

    def abrir_render(self, i):
        VisorImagen(self, self.renders[i]).exec()

    def guardar_render(self, i, ruta=None):
        r = self.renders[i]
        if ruta is None:
            ruta, _f = pedir_ruta(self, "Guardar imagen", r.get("ruta") or f"{r['nombre']}.png", FILTRO_IMAGEN)
        if ruta:
            ruta = con_extension(ruta, FILTRO_IMAGEN)
            try:
                rc.guardar_png(r["imagen"], ruta)
            except (ErrorGeometria, OSError) as e:
                self._avisar(f"No se pudo guardar la imagen: {_motivo_guardado(e)}. Sigue en la Galería.")
                return
            r["ruta"] = ruta
            self.indicar(f"Guardado: {ruta}")

    def volver_a_renderizar(self, i):
        """Galería › Volver a renderizar [RND-RERENDER-IMAGE]: misma cámara, escena, tamaño y motor. Si el original está en
        un archivo, el nuevo se guarda al lado con otro nombre."""
        r = self.renders[i]
        ruta = None
        if r["ruta"]:
            base, n = Path(r["ruta"]), 2
            while (ruta := base.with_stem(f"{base.stem}_{n}")).exists():
                n += 1
        return self.renderizar(r["ancho"], r["alto"], r["motor_pedido"], r["supermuestreo"], r["fondo_transparente"],
                               None if ruta is None else str(ruta),
                               camara=r["camara"], escena=r["escena"], solo=r.get("solo"))

    def _borrar_render(self, i):
        del self.renders[i]
        self.galeria.actualizar(self.renders)

    # ------------------------------------------------------------ persistencia
    def a_dict(self):
        """Escena, cámara y opciones del lienzo (JSON) para guardarlas con el documento."""
        cam = self.lienzo.camara_dict()
        return {"version": 1, "escena": dict(self.lienzo.escena), "camara": cam,
                "lienzo": {"alta_calidad": bool(self.lienzo.alta_calidad), "supermuestreo": int(self.lienzo.supermuestreo)}}

    def desde_dict(self, datos):
        datos = datos or {}
        self.set_escena(datos.get("escena"))
        self.panel_escena.set_escena(self.lienzo.escena)
        lz = datos.get("lienzo") or {}
        self.lienzo.supermuestreo = int(lz.get("supermuestreo", 2))
        self.acciones["lienzo"].setChecked(bool(lz.get("alta_calidad", False)))
        self._t_miniatura.start()
        self.lienzo.alta_calidad = bool(lz.get("alta_calidad", False))
        if datos.get("camara"):
            self.lienzo.aplicar_camara(datos["camara"])
