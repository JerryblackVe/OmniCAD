# -*- coding: utf-8 -*-
"""Página 3D de una pieza en un solo .html sin internet (WebGL2): girar, acercar, mover, 6 vistas y medidas."""
import base64
import html
from pathlib import Path

import numpy as np

from ..nucleo import geometria as geo
from ..nucleo import render_cpu as rc
from .exportar import ErrorExportacion, _es_malla, _indexados

_PLANTILLA = r"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__T__</title><style>
html,body{margin:0;height:100%;background:#e9ebee;font:16px system-ui,sans-serif;color:#1d2227;overflow:hidden}
canvas{position:fixed;inset:0;width:100%;height:100%;touch-action:none;cursor:grab}
#i{position:fixed;left:16px;top:12px;pointer-events:none}#i b{font-size:18px}
#b{position:fixed;left:0;right:0;bottom:16px;display:flex;gap:8px;justify-content:center;flex-wrap:wrap}
button{font:inherit;padding:10px 16px;border:1px solid #b5bbc2;border-radius:8px;background:#fff;color:inherit;cursor:pointer}
button:hover{background:#f3f5f7}button:focus-visible{outline:3px solid #2b6cb0}
</style></head><body><canvas id="c"></canvas>
<div id="i"><b>__T__</b><br>__M__ mm<br>Arrastrá para girar · rueda para acercar · botón derecho para mover</div>
<div id="b"><button data-v="-45,30">3/4</button><button data-v="-90,0">Frente</button><button data-v="0,0">Costado</button><button data-v="-90,89.9">Arriba</button><button data-v="-90,-89.9">Abajo</button><button data-v="135,30">Atrás</button></div>
<script>
const B=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0)).buffer,c=document.getElementById('c'),g=c.getContext('webgl2',{antialias:true});
if(!g)document.getElementById('i').textContent='Este navegador no puede mostrar 3D (falta WebGL2).';
const V=`#version 300 es
in vec3 p;uniform vec3 r,u,d;uniform vec4 k;out vec3 e;
void main(){e=vec3(dot(r,p),dot(u,p),dot(d,p));float z=e.z-5.;
gl_Position=vec4(e.x*k.x+k.z*-z,e.y*k.y+k.w*-z,(-z-5.)/1.5*-z,-z);}`,
F=`#version 300 es
precision highp float;in vec3 e;uniform float l;out vec4 o;
void main(){if(l>.5){o=vec4(.09,.11,.13,1);return;}
vec3 n=normalize(cross(dFdx(e),dFdy(e)));if(n.z<0.)n=-n;
float a=max(dot(n,normalize(vec3(-.45,.75,.6))),0.),b=max(dot(n,normalize(vec3(.8,-.1,.5))),0.);
o=vec4(vec3(.55,.63,.72)*(.42+.62*a+.22*b),1);}`;
const P=g.createProgram();for(const[t,s]of[[g.VERTEX_SHADER,V],[g.FRAGMENT_SHADER,F]]){const h=g.createShader(t);g.shaderSource(h,s);g.compileShader(h);
if(!g.getShaderParameter(h,g.COMPILE_STATUS))console.error(g.getShaderInfoLog(h));g.attachShader(P,h)}
g.linkProgram(P);g.useProgram(P);const U=n=>g.getUniformLocation(P,n);
const buf=(t,d)=>{const b=g.createBuffer();g.bindBuffer(t,b);g.bufferData(t,d,g.STATIC_DRAW);return b};
buf(g.ARRAY_BUFFER,B("__P__"));const a=g.getAttribLocation(P,'p');g.enableVertexAttribArray(a);g.vertexAttribPointer(a,3,g.FLOAT,false,0,0);
const E=g.ELEMENT_ARRAY_BUFFER,f=buf(E,B("__F__")),s=buf(E,B("__E__"));
g.enable(g.DEPTH_TEST);g.enable(g.POLYGON_OFFSET_FILL);g.polygonOffset(1,1);
let A=-45,H=30,Z=1,X=0,Y=0,q=0;
function D(){q=0;const w=c.clientWidth,h=c.clientHeight,x=devicePixelRatio||1;c.width=w*x;c.height=h*x;g.viewport(0,0,c.width,c.height);
g.clearColor(.914,.922,.933,1);g.clear(g.COLOR_BUFFER_BIT|g.DEPTH_BUFFER_BIT);
const t=A*Math.PI/180,y=H*Math.PI/180,S=Math.sin(t),C=Math.cos(t),s1=Math.sin(y),c1=Math.cos(y),m=4*Z*Math.min(1,w/h);
g.uniform3f(U('r'),-S,C,0);g.uniform3f(U('u'),-s1*C,-s1*S,c1);g.uniform3f(U('d'),c1*C,c1*S,s1);g.uniform4f(U('k'),m*h/w,m,X,Y);
g.uniform1f(U('l'),0);g.bindBuffer(E,f);g.drawElements(g.TRIANGLES,__NF__,g.UNSIGNED_INT,0);
g.uniform1f(U('l'),1);g.bindBuffer(E,s);g.drawElements(g.LINES,__NE__,g.UNSIGNED_INT,0)}
const R=()=>{q=q||requestAnimationFrame(D)},T=new Map;let L=0;
c.onpointerdown=e=>{c.setPointerCapture(e.pointerId);T.set(e.pointerId,e)};c.onpointerup=c.onpointercancel=e=>{T.delete(e.pointerId);L=0};
c.onpointermove=e=>{const o=T.get(e.pointerId);if(!o)return;const x=e.clientX-o.clientX,y=e.clientY-o.clientY;T.set(e.pointerId,e);
if(T.size>1){const[i,j]=[...T.values()],n=Math.hypot(i.clientX-j.clientX,i.clientY-j.clientY);if(L)Z*=n/L;L=n}
else if(e.buttons&2||e.shiftKey){X+=2*x/c.clientWidth;Y-=2*y/c.clientHeight}else{A-=x*.4;H=Math.max(-89.9,Math.min(89.9,H+y*.4))}R()};
c.oncontextmenu=e=>e.preventDefault();c.onwheel=e=>{e.preventDefault();Z=Math.max(.3,Math.min(20,Z*Math.exp(-e.deltaY*.001)));R()};
document.querySelectorAll('button').forEach(b=>b.onclick=()=>{[A,H]=b.dataset.v.split(',').map(Number);Z=1;X=Y=0;R()});onresize=R;R();
</script></body></html>"""


def _b64(a):
    return base64.b64encode(a.tobytes()).decode()


def escribir_visor(cuerpos, ruta, titulo):
    """Escribe en `ruta` la página 3D de `cuerpos` (B-rep o malla) y devuelve sus medidas y triángulos.
    Las aristas son las exactas de los sólidos, como en la ventana: un cuerpo de malla no las tiene."""
    puntos, caras, lineas, cajas, base = [], [], [], [], 0
    for c in cuerpos:
        malla = _es_malla(c.forma)
        caja = c.forma.caja() if malla else geo.caja_envolvente(c.forma)
        deflexion = 0.05 if malla else rc.deflexion_para(c.forma, caja=caja)
        v, i = _indexados(c.forma, deflexion)
        if not len(i):
            continue
        cajas.append(caja)
        puntos.append(v)
        caras.append(i + base)
        base += len(v)
        for p in [] if malla else geo.polilineas_aristas(c.forma, deflexion):
            puntos.append(p)
            n = np.arange(base, base + len(p))
            lineas.append(np.column_stack([n[:-1], n[1:]]))
            base += len(p)
    if not caras:
        raise ErrorExportacion("No hay cuerpos con caras para mostrar.")
    lo = np.min([caja[0] for caja in cajas], axis=0)
    hi = np.max([caja[1] for caja in cajas], axis=0)
    medidas = [round(float(x), 3) for x in hi - lo]
    centro, radio = (lo + hi) / 2, np.linalg.norm(hi - lo) / 2 or 1.0
    f = np.concatenate(caras).astype("<u4")
    e = (np.concatenate(lineas) if lineas else np.zeros((0, 2))).astype("<u4")
    pagina = _PLANTILLA
    for clave, valor in {"__P__": _b64(((np.concatenate(puntos) - centro) / radio).astype("<f4")), "__F__": _b64(f),
                         "__E__": _b64(e), "__NF__": str(f.size), "__NE__": str(e.size),
                         "__M__": " × ".join(f"{x:.1f}".removesuffix(".0").replace(".", ",") for x in medidas),
                         "__T__": html.escape(titulo)}.items():    # el título va último: puede traer cualquier texto
        pagina = pagina.replace(clave, valor)
    Path(ruta).write_text(pagina, encoding="utf-8")
    return {"size_mm": medidas, "triangles": len(f)}
