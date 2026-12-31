# -*- coding: utf-8 -*-
"""
Página 3D del diseño en un solo .html sin internet (WebGL2): girar y medir, tocar un punto para pedir un cambio,
cortar, separar las piezas, animar el armado y ver si cada una se puede imprimir (cálculo en `nucleo/revision.py`).
"""
import base64
import html
import json
import re
import time
from pathlib import Path

import numpy as np

from ..nucleo import geometria as geo
from ..nucleo import referencias as refs
from ..nucleo import render_cpu as rc
from ..nucleo import revision as rv
from ..timeline.aspectos_doc import caras_propias
from .exportar import ErrorExportacion, _es_malla, _indexados
from .gltf import _props

CAMAS = (180, 220, 256, 300)
_TOPE_ORDEN_S = 20.0     # s como máximo para calcular el orden de armado
_AREA_FINA = 40.0       # mm² de pared fina a partir de los que se avisa
_LOGO = Path(__file__).resolve().parents[1] / "recursos" / "omnicad.svg"

_PLANTILLA = r"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__T__</title><style>
:root{--fondo:#171b21;--panel:#222830;--boton:#303740;--borde:#353e48;--hover:#3a4350;--texto:#e7ebf0;--tenue:#aab4c0;--apagado:#68737e;--verde:#10b981;--verde2:#34d399;--activo:#173c34;--sobreverde:#0f231e;--aviso:#f59e0b}
html,body{margin:0;height:100%;background:linear-gradient(#78988d,#67887d) fixed;font:15px "Segoe UI",system-ui,sans-serif;color:var(--texto);overflow:hidden;color-scheme:dark;accent-color:var(--verde)}
canvas{position:fixed;inset:0;width:100%;height:100%;touch-action:none;cursor:grab}
#arriba{position:fixed;left:0;right:0;top:0;background:var(--fondo);border-bottom:2px solid var(--verde);padding:8px;display:flex;flex-direction:column;align-items:center;gap:8px}
#abajo{position:fixed;left:0;right:0;bottom:0;display:flex;flex-direction:column;align-items:center;gap:8px;pointer-events:none}
#abajo>*{pointer-events:auto}
#i{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--tenue)}#i svg{width:24px;height:24px}#i b{font-size:16px;color:var(--texto)}
.fila{display:flex;gap:6px;justify-content:center;flex-wrap:wrap;align-items:center}
button,select{font:inherit;padding:8px 14px;border:1px solid var(--borde);border-radius:8px;background:var(--boton);color:var(--texto);cursor:pointer}
button:hover{background:var(--hover)}button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:2px solid var(--verde2)}
button.si{background:var(--activo);border-color:var(--verde)}
button.principal{background:var(--verde);border-color:var(--verde);color:var(--sobreverde);font-weight:600}button.principal:hover{background:var(--verde2)}
button:disabled{color:var(--apagado);background:var(--panel);cursor:default}
#modos button{text-transform:uppercase;font-size:13px;letter-spacing:.03em;background:transparent;border-color:transparent}#modos button:hover{background:var(--hover)}#modos button.si{background:var(--activo);border-color:var(--verde)}
#card{box-sizing:border-box;width:min(640px,calc(100% - 16px));background:var(--panel);border:1px solid var(--borde);border-radius:10px;padding:12px;box-shadow:0 6px 20px #0004;display:flex;flex-direction:column;gap:10px}
#card h2{margin:0;font-size:13px;text-transform:uppercase;letter-spacing:.04em;text-align:center}
#card small{color:var(--tenue);text-align:center}
.id{font-size:11px;background:var(--activo);border-radius:99px;padding:2px 8px;color:var(--verde2);font-weight:400}
#vistas{width:100%;box-sizing:border-box;background:var(--fondo);border-top:1px solid var(--borde);padding:6px}
input[type=range]{width:min(360px,80vw)}
textarea{box-sizing:border-box;width:100%;font:inherit;padding:8px;border:1px solid var(--borde);border-radius:8px;background:var(--boton);color:var(--texto);resize:none}
.aviso{border:1px solid var(--aviso);background:#f59e0b1f;border-radius:8px;padding:8px 10px;text-align:center}
.aviso.bien{border-color:var(--verde);background:#10b9811f}
#card{max-height:44vh;overflow:auto}#card>*{flex:none}
.rot{position:fixed;transform:translate(-50%,-50%);background:var(--fondo);border:1px solid var(--borde);border-radius:6px;padding:1px 7px;font-size:13px;pointer-events:none;white-space:nowrap}
#marca{position:fixed;width:14px;height:14px;margin:-9px;border:2px solid #fff;border-radius:50%;background:var(--verde);pointer-events:none;display:none}
@media (max-width:500px){button,select{padding:6px 9px;font-size:13px}#modos button{padding:6px 7px;font-size:12px}#card{gap:6px;padding:8px;font-size:14px}#abajo{gap:5px}#arriba{gap:5px;padding:6px 4px}}
</style></head><body><canvas id="c"></canvas><div id="rotulos"></div><div id="marca"></div>
<div id="arriba"><div id="i">__LOGO__<b>OmniCAD</b> <span>__T__</span></div><div class="fila" id="modos"></div></div>
<div id="abajo"><div id="card"></div><div class="fila" id="vistas"></div></div>
<script>
const DATOS=__DATOS__,PIEZAS=DATOS.piezas;
const B=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0)).buffer,$=id=>document.getElementById(id),c=$('c'),g=c.getContext('webgl2',{antialias:true});
if(!g)$('i').textContent='Este navegador no puede mostrar 3D (falta WebGL2).';
const V=`#version 300 es
in vec3 p;uniform mat3 M;uniform vec3 t,o,r,u,d;uniform float s;uniform vec4 k;out vec3 e,w;
void main(){w=M*p+t;vec3 q=(w-o)*s;e=vec3(dot(r,q),dot(u,q),dot(d,q));float z=e.z-5.;
gl_Position=vec4(e.x*k.x+k.z*-z,e.y*k.y+k.w*-z,-e.z/6.*-z,-z);}`,
F=`#version 300 es
precision highp float;in vec3 e,w;uniform float l,abierto;uniform vec3 color,cn,lin;uniform float cp;out vec4 o;
void main(){if(dot(w,cn)>cp)discard;if(l>.5){o=vec4(lin,1);return;}
if(abierto>.5&&!gl_FrontFacing){o=vec4(.06,.73,.51,1);return;}
vec3 n=normalize(cross(dFdx(e),dFdy(e)));if(n.z<0.)n=-n;
float a=max(dot(n,normalize(vec3(-.45,.75,.6))),0.),b=max(dot(n,normalize(vec3(.8,-.1,.5))),0.);
o=vec4(color*(.42+.62*a+.22*b),1);}`;
const P=g.createProgram();for(const[t,s]of[[g.VERTEX_SHADER,V],[g.FRAGMENT_SHADER,F]]){const h=g.createShader(t);g.shaderSource(h,s);g.compileShader(h);
if(!g.getShaderParameter(h,g.COMPILE_STATUS))console.error(g.getShaderInfoLog(h));g.attachShader(P,h)}
g.linkProgram(P);g.useProgram(P);const U=n=>g.getUniformLocation(P,n),att=g.getAttribLocation(P,'p');
const buf=(t,d)=>{const b=g.createBuffer();g.bindBuffer(t,b);g.bufferData(t,d,g.STATIC_DRAW);return b};
const E=g.ELEMENT_ARRAY_BUFFER;
const vao=v=>{const a=g.createVertexArray();g.bindVertexArray(a);buf(g.ARRAY_BUFFER,v);g.enableVertexAttribArray(att);g.vertexAttribPointer(att,3,g.FLOAT,false,0,0);return a};
const parche=t=>{if(!t)return null;const v=new Float32Array(B(t));return{vao:vao(v),n:v.length/3}};
for(const q of PIEZAS){q.v=new Float32Array(B(q.p));q.tri=new Uint32Array(B(q.f));q.ar=new Uint32Array(B(q.e));
q.vao=vao(q.v);q.bf=buf(E,q.tri);q.be=buf(E,q.ar);g.bindVertexArray(null);
for(const k of q.caras)k.m=parche(k.t);q.pfino=parche(q.fino);for(const o of Object.values(q.imp))o.m=parche(o.rojo);
q.a=[1e9,1e9,1e9];q.b=[-1e9,-1e9,-1e9];for(let i=0;i<q.v.length;i++){const k=i%3;q.a[k]=Math.min(q.a[k],q.v[i]);q.b[k]=Math.max(q.b[k],q.v[i])}
q.m=[0,1,2].map(k=>(q.a[k]+q.b[k])/2)}
const lo=[0,1,2].map(k=>Math.min(...PIEZAS.map(q=>q.a[k]))),hi=[0,1,2].map(k=>Math.max(...PIEZAS.map(q=>q.b[k])));
const CENTRO=[0,1,2].map(k=>(lo[k]+hi[k])/2),RADIO=Math.hypot(...[0,1,2].map(k=>hi[k]-lo[k]))/2||1;
const ORDEN=DATOS.orden,SOLA=PIEZAS.length<2,ELEGIDA=[.06,.73,.51],I=[1,0,0,0,1,0,0,0,1];
const esc=t=>String(t).replace(/[&<>"']/g,x=>'&#'+x.charCodeAt(0)+';');
let A=-45,H=20,Z=1,X=0,Y=0,q_=0,modo='Ver';
let corte={eje:1,pos:.5,inv:false},sep=.7,paso=PIEZAS.length,t=1,andando=false;
let imp={pieza:Math.max(0,PIEZAS.findIndex(q=>(q.imp.parada||{}).estado==='revisar')),giro:'parada',cama:DATOS.cama,capa:1,rojo:true},elegido=null;

const corre=(q,k)=>q.x.map(v=>v*k);
function puesta(q){ // dónde y cómo va cada pieza según el modo; null = no se ve
  if(modo==='Separar')return{M:I,t:corre(q,sep)};
  if(modo==='Armar'){const i=ORDEN.indexOf(PIEZAS.indexOf(q));if(i>=paso)return null;
    return{M:I,t:corre(q,i===paso-1?1-t:0),nueva:i===paso-1}}
  if(modo==='Imprimir'){if(q!==PIEZAS[imp.pieza])return null;
    const M=DATOS.giros[imp.giro],esq=[];for(const x of[q.a[0],q.b[0]])for(const y of[q.a[1],q.b[1]])for(const z of[q.a[2],q.b[2]])
      esq.push([0,1,2].map(k=>M[k]*x+M[3+k]*y+M[6+k]*z));
    const a=[0,1,2].map(k=>Math.min(...esq.map(p=>p[k]))),b=[0,1,2].map(k=>Math.max(...esq.map(p=>p[k])));
    return{M,t:[-(a[0]+b[0])/2,-(a[1]+b[1])/2,-a[2]],alto:b[2]-a[2],medidas:((q.imp[imp.giro]||{}).medidas)||[0,1,2].map(k=>b[k]-a[k])}}
  return{M:I,t:[0,0,0]}}

function encuadre(k){ // centro y radio de las piezas corridas una fracción k de su recorrido
  const a=[0,1,2].map(i=>Math.min(...PIEZAS.map(q=>q.a[i]+q.x[i]*k))),b=[0,1,2].map(i=>Math.max(...PIEZAS.map(q=>q.b[i]+q.x[i]*k)));
  return[[0,1,2].map(i=>(a[i]+b[i])/2),Math.hypot(...[0,1,2].map(i=>b[i]-a[i]))/2||1]}
function camara(){
  const w=c.clientWidth,h=c.clientHeight,ar=$('arriba').offsetHeight+10,ab=$('abajo').offsetHeight+10,libre=Math.max(.25,(h-ar-ab)/h);
  let o=CENTRO,r=RADIO;
  if(modo==='Separar')[o,r]=encuadre(sep);
  if(modo==='Armar'){[o,r]=encuadre(.3);r*=1.05}
  if(modo==='Imprimir'){const al=puesta(PIEZAS[imp.pieza]).alto;o=[0,0,Math.max(30,al/2)];r=Math.max(imp.cama*.52,al*.75)}
  const m=4.3*Z*Math.min(libre,w/h*.95),a=A*Math.PI/180,y=H*Math.PI/180,S=Math.sin(a),C=Math.cos(a),s1=Math.sin(y),c1=Math.cos(y);
  return{w,h,o,s:1/r,k:[m*h/w,m,X,Y+(ab-ar)/h],r:[-S,C,0],u:[-s1*C,-s1*S,c1],d:[c1*C,c1*S,s1]}}

function proyecta(p,cam){const q=p.map((v,i)=>(v-cam.o[i])*cam.s),dot=b=>b[0]*q[0]+b[1]*q[1]+b[2]*q[2];
  const ex=dot(cam.r),ey=dot(cam.u),ez=dot(cam.d),z=5-ez;
  return[((ex*cam.k[0]/z+cam.k[2])+1)/2*cam.w,(1-(ey*cam.k[1]/z+cam.k[3]))/2*cam.h,ez]}

function plano(){ // [normal, hasta dónde se ve]
  if(modo==='Cortar'){const n=[0,0,0],lado=(corte.eje===1?-1:1)*(corte.inv?-1:1);n[corte.eje]=lado;const v=lo[corte.eje]+(hi[corte.eje]-lo[corte.eje])*corte.pos;return[n,lado*v]}
  if(modo==='Imprimir'&&imp.capa<1){const p=puesta(PIEZAS[imp.pieza]);return[[0,0,1],p.alto*imp.capa]}
  return[[0,0,1],1e9]}

const grillas=new Map;
function lineas(clave,hacer){let q=grillas.get(clave);if(!q){const v=hacer(),e=v.map((_,i)=>i).slice(0,v.length/3);q={vao:g.createVertexArray(),n:e.length};
  g.bindVertexArray(q.vao);buf(g.ARRAY_BUFFER,new Float32Array(v));g.enableVertexAttribArray(att);g.vertexAttribPointer(att,3,g.FLOAT,false,0,0);buf(E,new Uint32Array(e));grillas.set(clave,q)}return q}
function traza(q,col,t){g.bindVertexArray(q.vao);g.uniformMatrix3fv(U('M'),false,I);g.uniform3fv(U('t'),t);g.uniform1f(U('l'),1);g.uniform3fv(U('lin'),col);g.uniform3f(U('cn'),0,0,1);g.uniform1f(U('cp'),1e9);g.drawElements(g.LINES,q.n,g.UNSIGNED_INT,0)}
const grilla=(lado,paso)=>lineas(lado+'/'+paso,()=>{const n=lado/2,v=[];for(let i=-n;i<=n+.1;i+=paso)v.push(i,-n,0,i,n,0,-n,i,0,n,i,0);return v});
const LADO=Math.max(600,Math.ceil(RADIO*6/200)*200),PASO=LADO>600?LADO/30:20,M2=LADO/2;
function piso(){if(H<0)return;if(modo==='Imprimir'){traza(grilla(imp.cama,imp.cama/10),[.9,.94,.92],[0,0,0]);const n=imp.cama/2;
    return traza(lineas('borde'+n,()=>[-n,-n,0,n,-n,0,n,-n,0,n,n,0,n,n,0,-n,n,0,-n,n,0,-n,-n,0]),[.06,.73,.51],[0,0,.2])}
  const z=(modo==='Separar'?Math.min(...PIEZAS.map(q=>q.a[2]+q.x[2]*sep)):lo[2])-.3;traza(grilla(LADO,PASO),[.61,.73,.45],[0,0,z]);
  traza(lineas('ejeX',()=>[-M2,0,0,M2,0,0]),[.86,.26,.26],[0,0,z+.1]);traza(lineas('ejeY',()=>[0,-M2,0,0,M2,0]),[.32,.72,.32],[0,0,z+.1])}

function D(){q_=0;const cam=camara(),x=devicePixelRatio||1;c.width=cam.w*x;c.height=cam.h*x;g.viewport(0,0,c.width,c.height);
  g.enable(g.DEPTH_TEST);g.enable(g.POLYGON_OFFSET_FILL);g.polygonOffset(1,1);g.clearColor(0,0,0,0);g.clear(g.COLOR_BUFFER_BIT|g.DEPTH_BUFFER_BIT);
  g.uniform3fv(U('o'),cam.o);g.uniform1f(U('s'),cam.s);g.uniform3fv(U('r'),cam.r);g.uniform3fv(U('u'),cam.u);g.uniform3fv(U('d'),cam.d);g.uniform4fv(U('k'),cam.k);
  piso();
  const[n,p]=plano();g.uniform3fv(U('cn'),n);g.uniform1f(U('cp'),p);g.uniform1f(U('abierto'),modo==='Cortar'||modo==='Imprimir'?1:0);
  const pinta_parche=(m,col)=>{if(!m)return;g.bindVertexArray(m.vao);g.uniform3fv(U('color'),col);g.drawArrays(g.TRIANGLES,0,m.n)};
  for(const q of PIEZAS){const u=puesta(q);if(!u)continue;const marcada=u.nueva||(modo==='Ver'&&elegido&&elegido.q===q);
    g.bindVertexArray(q.vao);g.uniformMatrix3fv(U('M'),false,u.M);g.uniform3fv(U('t'),u.t);g.uniform3fv(U('color'),marcada?ELEGIDA:q.col);
    g.uniform1f(U('l'),0);g.bindBuffer(E,q.bf);g.drawElements(g.TRIANGLES,q.tri.length,g.UNSIGNED_INT,0);
    g.uniform1f(U('l'),1);g.uniform3f(U('lin'),.09,.11,.13);g.bindBuffer(E,q.be);g.drawElements(g.LINES,q.ar.length,g.UNSIGNED_INT,0);
    g.uniform1f(U('l'),0);
    if(!marcada){g.polygonOffset(0,0);for(const k of q.caras)pinta_parche(k.m,k.col)}
    if(modo==='Imprimir'&&imp.rojo){g.polygonOffset(-1,-2);pinta_parche(q.pfino,[.96,.62,.04]);pinta_parche((q.imp[imp.giro]||{}).m,[.86,.2,.18])}
    g.polygonOffset(1,1)}
  // nombres al separar
  const puestos=[]; // cada nombre baja lo que haga falta para no tapar a otro
  $('rotulos').innerHTML=modo==='Separar'&&sep>.25?PIEZAS.map(q=>{const u=puesta(q);return[q,proyecta([q.b[0]+u.t[0]+6,q.m[1]+u.t[1],q.m[2]+u.t[2]],cam)]})
    .sort((a,b)=>a[1][1]-b[1][1]).map(([q,[x,y]])=>{for(const[px,py]of puestos)if(Math.abs(x-px)<75&&y<py+21&&y>py-21)y=py+21;puestos.push([x,y]);
      return`<div class="rot" style="left:${x+24}px;top:${y}px">${esc(q.n)}</div>`}).join(''):'';
  const m=$('marca');if(modo==='Ver'&&elegido){const[x,y]=proyecta(elegido.p,cam);m.style.cssText=`display:block;left:${x}px;top:${y}px`}else m.style.display='none'}
const R=()=>{q_=q_||requestAnimationFrame(D)};

function toca(px,py){const cam=camara(),[n,lim]=plano();let mejor=null;
  for(const q of PIEZAS){const s=[];for(let i=0;i<q.v.length;i+=3)s.push(proyecta([q.v[i],q.v[i+1],q.v[i+2]],cam));
    for(let i=0;i<q.tri.length;i+=3){const[a,b,d]=[s[q.tri[i]],s[q.tri[i+1]],s[q.tri[i+2]]];
      const det=(b[1]-d[1])*(a[0]-d[0])+(d[0]-b[0])*(a[1]-d[1]);if(!det)continue;
      const u=((b[1]-d[1])*(px-d[0])+(d[0]-b[0])*(py-d[1]))/det,v=((d[1]-a[1])*(px-d[0])+(a[0]-d[0])*(py-d[1]))/det,z=1-u-v;
      if(u<0||v<0||z<0)continue;const prof=u*a[2]+v*b[2]+z*d[2];
      if(!mejor||prof>mejor.prof){const j=[q.tri[i]*3,q.tri[i+1]*3,q.tri[i+2]*3],V3=n=>[0,1,2].map(k=>q.v[j[n]+k]),P0=V3(0),e1=V3(1).map((w,k)=>w-P0[k]),e2=V3(2).map((w,k)=>w-P0[k]);
        const nn=[e1[1]*e2[2]-e1[2]*e2[1],e1[2]*e2[0]-e1[0]*e2[2],e1[0]*e2[1]-e1[1]*e2[0]],L=Math.hypot(...nn)||1;
        mejor={prof,q,n:nn.map(w=>w/L),p:[0,1,2].map(k=>u*q.v[j[0]+k]+v*q.v[j[1]+k]+z*q.v[j[2]+k])}}}}
  return mejor}

// ---------- tarjetas
const boton=(txt,acc,si,extra='')=>`<button data-a="${acc}" class="${si?'si':extra.includes('data-p')?'principal':''}" ${extra}>${txt}</button>`;
const num=(v,d=1)=>{const x=+v.toFixed(d);return String(x===0?0:x)};
const mira=n=>{const k=n.findIndex(v=>Math.abs(v)>.99);return k<0?`mira hacia (${n.map(v=>num(v,2)).join(', ')})`:`mira hacia ${n[k]>0?'+':'−'}${'XYZ'[k]}`};
const mensaje=()=>`Pieza «${elegido.q.n}» (cuerpo ${elegido.q.id}), punto (${elegido.p.map(v=>num(v)).join(', ')}) mm del modelo, en una cara que ${mira(elegido.n)}: ${elegido.texto||'(escribí el cambio)'}`;
const TARJETA={
 Ver:()=>elegido?`<h2>${esc(elegido.q.n)}</h2><small>Punto: ${elegido.p.map(v=>num(v)).join(' · ')} mm · la cara ${mira(elegido.n)}</small>
   <textarea id="pedido" rows="2" placeholder="¿Qué cambiamos acá?">${esc(elegido.texto||'')}</textarea>
   <div class="fila">${boton('Copiar para la IA','copiar',0,'data-p')}${boton('Cerrar','cerrar')}</div><small id="hecho">Lo pegás en Claude, Codex o el que uses.</small>`
  :`<h2>Mirar y pedir cambios</h2><small>Arrastrá para girar · rueda para acercar · <b>tocá un punto</b> para pedir un cambio ahí.<br>Mide ${DATOS.medidas} mm.</small>`,
 Cortar:()=>`<h2>Cortar para ver adentro</h2><div class="fila">${['Costado','Frente','Altura'].map((n,i)=>boton(n,'eje'+i,corte.eje===i)).join('')}${boton('Ver el otro lado','inv',corte.inv)}</div>
   <div class="fila"><input type="range" data-r="corte" min="0" max="100" value="${corte.pos*100}" aria-label="Dónde cortar"></div><small>En verde, lo que el corte abre.</small>`,
 Separar:()=>`<h2>Separar las piezas</h2><div class="fila">Juntas<input type="range" data-r="sep" min="0" max="100" value="${sep*100}" aria-label="Cuánto separar">Separadas</div>`,
 Armar:()=>{const q=PIEZAS[ORDEN[paso-1]];return`<h2>Cómo se arma</h2><div class="fila">${boton('◀ Atrás','menos')}${boton(andando?'Parar':'▶ Armar todo','play',0,'style="" data-p')}${boton('Siguiente ▶','mas')}</div>
   <small>Paso ${paso} de ${ORDEN.length}: <b>${esc(q.n)}</b>${q.trabada?' (revisala: puede ir enroscada, a presión o girando)':''}<br>Orden calculado con movimientos rectos.</small><div class="fila">${boton('Guía con lista de lo que hace falta · más adelante','','',"disabled")}</div>`},
 Imprimir:()=>{const q=PIEZAS[imp.pieza],m=puesta(q).medidas,entra=m[0]<=imp.cama&&m[1]<=imp.cama,o=q.imp[imp.giro]||{estado:'sin',titulo:'No se calculó',lineas:[]};
   return`<h2>¿Se puede imprimir?</h2>
   <div class="fila"><select data-s="pieza" aria-label="Pieza">${PIEZAS.map((x,i)=>`<option value="${i}" ${i===imp.pieza?'selected':''}>${esc(x.n)}</option>`).join('')}</select>
   <select data-s="cama" aria-label="Cama de la impresora">${DATOS.camas.map(v=>`<option value="${v}" ${v===imp.cama?'selected':''}>Cama ${v} mm</option>`).join('')}</select></div>
   <div class="fila">${q.giros.map(k=>boton(k===q.mejor&&!['parada','canto','vuelta'].includes(k)?'La mejor':DATOS.nombres[k],'g_'+k,imp.giro===k)).join('')}${boton('Pintar en rojo','rojo',imp.rojo)}</div>
   <div class="fila">Capa por capa<input type="range" data-r="capa" min="2" max="100" value="${imp.capa*100}" aria-label="Capa"></div>
   <small>${entra?'Entra en la cama':'<b>No entra en la cama</b>'} · ${m.map(v=>Math.round(v)).join(' × ')} mm · en rojo, lo que queda en el aire; en naranja, paredes finas</small>
   <div class="aviso ${o.estado==='ok'&&entra?'bien':''}"><b>${esc(o.titulo)}</b>${o.lineas.map(l=>'<br>'+esc(l)).join('')}</div>`}};
const MODOS=['Ver','Cortar','Separar','Armar','Imprimir'];
function pinta(){$('modos').innerHTML=MODOS.map(m=>boton(m,'m_'+m,m===modo,SOLA&&(m==='Separar'||m==='Armar')?'disabled title="No disponible: hay una sola pieza"':'')).join('');$('card').innerHTML=TARJETA[modo]();R()}
$('vistas').innerHTML=[['3/4','-45,20'],['Frente','-90,0'],['Costado','0,0'],['Arriba','-90,89.9'],['Abajo','-90,-89.9'],['Atrás','135,20']].map(([n,v])=>`<button data-v="${v}">${n}</button>`).join('');

let reloj=null;
function anima(){const ini=performance.now();t=0;const f=ahora=>{t=Math.min(1,(ahora-ini)/700);R();if(t<1&&modo==='Armar')requestAnimationFrame(f)};requestAnimationFrame(f)}
function para(){andando=false;clearInterval(reloj)}
document.body.onclick=e=>{const b=e.target.closest('button');if(!b)return;
  if(b.dataset.v){[A,H]=b.dataset.v.split(',').map(Number);Z=1;X=Y=0;return R()}
  const a=b.dataset.a;if(!a)return;
  if(a.startsWith('m_')){para();modo=a.slice(2);Z=1;X=Y=0;paso=PIEZAS.length;t=1;A=-45;H=20;if(modo==='Imprimir'){A=-60;H=25}}
  else if(a.startsWith('eje'))corte.eje=+a[3];else if(a==='inv')corte.inv=!corte.inv;
  else if(a.startsWith('g_'))imp.giro=a.slice(2);else if(a==='rojo')imp.rojo=!imp.rojo;
  else if(a==='menos'){para();paso=Math.max(1,paso-1);anima()}else if(a==='mas'){para();paso=Math.min(ORDEN.length,paso+1);anima()}
  else if(a==='play'){if(andando)para();else{andando=true;paso=1;anima();reloj=setInterval(()=>{if(paso<ORDEN.length){paso++;anima()}else para();pinta()},1100)}}
  else if(a==='cerrar')elegido=null;
  else if(a==='copiar'){elegido.texto=$('pedido').value;const s=mensaje();
    const listo=ok=>{$('hecho').textContent=ok?'Copiado: '+s:'Copialo a mano: '+s};
    const t=document.createElement('textarea');t.value=s;document.body.appendChild(t);t.select();let ok=false;try{ok=document.execCommand('copy')}catch(x){}t.remove();listo(ok);
    if(!ok&&navigator.clipboard)navigator.clipboard.writeText(s).then(()=>listo(1),()=>{});return}
  pinta()};
document.body.oninput=e=>{const r=e.target.dataset.r;if(!r){if(e.target.id==='pedido')elegido.texto=e.target.value;return}
  const v=e.target.value/100;
if(r==='corte')corte.pos=v;if(r==='sep')sep=v;if(r==='capa')imp.capa=v;R()};
document.body.onchange=e=>{const s=e.target.dataset.s;if(!s)return;imp[s]=+e.target.value;if(s==='pieza'&&!PIEZAS[imp.pieza].giros.includes(imp.giro))imp.giro='parada';pinta()};

const T=new Map;let L=0,ini=null;
c.onpointerdown=e=>{c.setPointerCapture(e.pointerId);T.set(e.pointerId,e);ini=T.size===1?[e.clientX,e.clientY]:null};
c.onpointercancel=e=>{T.delete(e.pointerId);L=0};
c.onpointerup=e=>{T.delete(e.pointerId);L=0;if(modo==='Ver'&&ini&&e.button===0&&Math.hypot(e.clientX-ini[0],e.clientY-ini[1])<6){elegido=toca(e.clientX,e.clientY);pinta()}};
c.onpointermove=e=>{const o=T.get(e.pointerId);if(!o)return;const x=e.clientX-o.clientX,y=e.clientY-o.clientY;T.set(e.pointerId,e);
  if(T.size>1){const[i,j]=[...T.values()],n=Math.hypot(i.clientX-j.clientX,i.clientY-j.clientY);if(L)Z*=n/L;L=n}
  else if(e.buttons&2||e.shiftKey){X+=2*x/c.clientWidth;Y-=2*y/c.clientHeight}else{A-=x*.4;H=Math.max(-89.9,Math.min(89.9,H+y*.4))}R()};
c.oncontextmenu=e=>e.preventDefault();c.onwheel=e=>{e.preventDefault();Z=Math.max(.3,Math.min(20,Z*Math.exp(-e.deltaY*.001)));R()};
onresize=R;pinta();
</script></body></html>"""


def _b64(a):
    return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()


def _sopa(triangulos):
    return _b64(np.asarray(triangulos, "<f4")) if len(triangulos) else ""


def _dibujo(cuerpo, props):
    """Malla, aristas, color y caras pintadas de un cuerpo; None si no tiene triángulos."""
    malla = _es_malla(cuerpo.forma)
    caja = cuerpo.forma.caja() if malla else geo.caja_envolvente(cuerpo.forma)
    deflexion = 0.05 if malla else rc.deflexion_para(cuerpo.forma, caja=caja)
    v, i = _indexados(cuerpo.forma, deflexion)
    if not len(i):
        return None
    puntos, lineas, base = [v], [], len(v)
    for p in [] if malla else geo.polilineas_aristas(cuerpo.forma, deflexion):
        puntos.append(p)
        n = np.arange(base, base + len(p))
        lineas.append(np.column_stack([n[:-1], n[1:]]))
        base += len(p)
    caras = []
    for ref, pintura in [] if malla else caras_propias(props):
        cara = refs.resolver(cuerpo.forma, ref)
        if cara is not None:
            cv, ci = geo.triangulos_indexados(cara, deflexion)
            caras.append({"col": rc.color_y_acabado_cara(cuerpo, props, pintura)[0], "t": _sopa(cv[ci])})
    return {"v": v, "i": i, "caja": caja, "puntos": np.concatenate(puntos), "caras": caras,
            "lineas": np.concatenate(lineas) if lineas else np.zeros((0, 2))}


def _medida(x):
    return f"{x:.1f}".removesuffix(".0").replace(".", ",")


def _resultado(sim, finas, espesor, cerrado):
    """(estado, título, líneas en criollo) de una pieza en una orientación."""
    if not cerrado:
        return "revisar", "Revisar", ["No es un sólido cerrado: así no se puede imprimir."]
    malas, lineas = [], []
    ancho, angosto = sim["apoyo_medidas"]
    apoyo = f"{_medida(ancho)} × {_medida(angosto)} mm"
    if sim["se_cae"]:
        malas.append(f"Se cae: el peso queda fuera de lo que apoya ({apoyo}).")
    for clase, texto in (("isla", "Algo empieza en el aire"), ("grave", "Voladizo sin apoyo")):
        zonas = sorted((z for z in sim["malas"] if z["clase"] == clase), key=lambda z: -z["area"])
        for z in zonas[:2]:
            sale = f", sale {_medida(z['alcance'])} mm" if clase == "grave" else ""
            malas.append(f"{texto} a {_medida(z['z0'])} mm de alto{sale} ({z['area']:.0f} mm²).")
        if len(zonas) > 2:
            malas.append(f"Y {len(zonas) - 2} zona(s) más.")
    if espesor is not None and finas:
        malas.append(f"Pared de {_medida(espesor)} mm: puede salir rota o no salir.")
    rugosas = [z for z in sim["malas"] if z["clase"] == "rugoso"]
    if rugosas:
        lineas.append(f"Sale rugoso desde {_medida(min(z['z0'] for z in rugosas))} mm de alto "
                      f"({sum(z['area'] for z in rugosas):.0f} mm²).")
    puentes = [z for z in sim["zonas"] if z["clase"] == "puente" and z["alcance"] > 2]
    if puentes:
        lineas.append(f"Tiene un puente de {_medida(2 * max(z['alcance'] for z in puentes))} mm: suele salir bien.")
    if sim["borde"]:
        lineas.insert(0, f"Ponele borde: {_medida(sim['alto'])} mm de alto y apoya {apoyo}.")
    if not sim["completa"]:
        lineas.append("Análisis incompleto: se acabó el tiempo.")
    if malas:
        return "revisar", "Revisar", malas + lineas
    if not sim["completa"]:
        return "sin", "No se terminó de calcular", lineas
    if sim["borde"]:
        return "borde", "Se imprime, con borde", lineas
    return "ok", "Se imprime, con zonas rugosas" if rugosas else "Lista para imprimir sin soportes", lineas


def _probar(dibujo, clave, fina, espesor, cerrado, hasta):
    """La simulación de una pieza apoyada como dice `clave`, lista para la página."""
    giro = np.array(rv.ORIENTACIONES[clave][1], float)
    girada = dibujo["v"] @ giro.T
    sim = rv.simular_impresion(girada, dibujo["i"], hasta=hasta) if cerrado else None
    estado, titulo, lineas = _resultado(sim, fina, espesor, cerrado)
    rojo = rv.triangulos_en_zonas(girada, dibujo["i"], sim) @ giro if sim else []
    return {"estado": estado, "titulo": titulo, "lineas": lineas, "rojo": _sopa(rojo),
            "medidas": [round(float(x), 1) for x in np.ptp(girada, axis=0)],
            "cortada": bool(sim and not sim["completa"])}


def _revisar_piezas(piezas, cuerpos, dibujos, espesor_minimo, tope_s):
    """Completa `imp`, `giros`, `mejor` y `fino` de cada pieza. Devuelve los nombres a revisar y si alcanzó el tiempo.
    Primero todas «como están» y en su mejor orientación; lo que sobre del tiempo va a las otras dos."""
    hasta = time.monotonic() + tope_s
    finos, cerrados = [], []
    for pieza, c, d in zip(piezas, cuerpos, dibujos, strict=True):
        informe = None
        if time.monotonic() < hasta:
            try:
                informe = rv.revisar_impresion(c.forma, espesor_minimo=espesor_minimo, muestras=3000, max_problemas=0)
            except Exception:  # noqa: BLE001 — una forma rara no puede impedir que se arme la página
                pass
        puntos = informe["puntos_finos"] if informe else np.zeros((0, 3))
        # unas pocas muestras sueltas son filos o crestas de rosca, no una pared: hace falta un área que se note
        fina = bool(informe) and len(puntos) > 3 and len(puntos) / informe["muestras"] * informe["area"] >= _AREA_FINA
        finos.append((fina, float(np.median(informe["espesores_finos"])) if fina else None))
        cerrados.append(informe["cerrado"] if informe else True)
        if fina:
            from scipy.spatial import cKDTree
            chicos = rv.subdividir(d["v"][d["i"]], 2.0, 120_000)
            lejos = cKDTree(puntos).query(chicos.mean(1), distance_upper_bound=2.0)[0]
            pieza["fino"] = _sopa(chicos[np.isfinite(lejos)][:8000])
        try:
            pieza["mejor"] = rv.mejor_orientacion(d["v"], d["i"]) if time.monotonic() < hasta else "parada"
        except Exception:  # noqa: BLE001
            pieza["mejor"] = "parada"
        pieza["giros"] = list(dict.fromkeys(["parada", "canto", "vuelta", pieza["mejor"]]))
    incompleto = False
    for tanda in (("parada",), ("mejor",), ("canto", "vuelta")):
        for pieza, d, (fina, espesor), cerrado in zip(piezas, dibujos, finos, cerrados, strict=True):
            for clave in tanda:
                clave = pieza["mejor"] if clave == "mejor" else clave
                if clave in pieza["imp"]:
                    continue
                if time.monotonic() >= hasta:
                    pieza["imp"][clave] = {"estado": "sin", "titulo": "No se calculó",
                                           "lineas": ["Se acabó el tiempo de cálculo."], "rojo": ""}
                    incompleto = True
                    continue
                try:
                    pieza["imp"][clave] = _probar(d, clave, fina, espesor, cerrado, hasta)
                    incompleto = incompleto or pieza["imp"][clave].pop("cortada")
                except Exception:  # noqa: BLE001 — se avisa en la página y sigue con las demás
                    pieza["imp"][clave] = {"estado": "sin", "titulo": "No se pudo calcular", "lineas": [], "rojo": ""}
    a_revisar = []
    for pieza in piezas:
        actual, mejor = pieza["imp"]["parada"], pieza["imp"][pieza["mejor"]]
        if actual["estado"] == "revisar":
            a_revisar.append(pieza["n"])
        orden = ("ok", "borde", "revisar", "sin")
        if pieza["mejor"] != "parada" and orden.index(mejor["estado"]) < orden.index(actual["estado"]):
            actual["lineas"] = actual["lineas"] + [f"Mejor: «{rv.ORIENTACIONES[pieza['mejor']][0]}»."]
    return a_revisar, not incompleto


def _separacion(dibujos, orden, direcciones, hueco):
    """Corrimiento de cada pieza en la vista explotada: cada una sale por donde se desarma, sin pisar a las de antes."""
    corrida = [np.zeros(3) for _ in dibujos]
    if not orden:
        return corrida
    base = dibujos[orden[0]]["puntos"]
    fin = {}
    for i in orden[1:]:
        u = np.array(direcciones[i])
        clave = direcciones[i]
        largo = dibujos[i]["puntos"] @ u
        tope = fin.get(clave, float((base @ u).max()))
        paso = max(hueco, tope - float(largo.min()) + hueco)
        corrida[i] = u * paso
        fin[clave] = float(largo.max()) + paso
    return corrida


def escribir_visor(cuerpos, ruta, titulo, propiedades=None, *, simular=True, cama=220, espesor_minimo=0.8,
                   tope_s=60.0):
    """Escribe en `ruta` la página 3D de `cuerpos` (B-rep o malla) y devuelve sus medidas, triángulos, el orden de
    armado y las piezas a revisar antes de imprimir. `propiedades`: las del documento (color y nombre de cada cuerpo).
    `simular=False` saltea el cálculo de impresión; `tope_s` corta ese cálculo y la página lo dice.
    Las aristas son las exactas de los sólidos, como en la ventana: un cuerpo de malla no las tiene."""
    elegidos, dibujos, piezas = [], [], []
    for c in cuerpos:
        props = _props(c, propiedades)
        d = _dibujo(c, props)
        if d is None:
            continue
        elegidos.append(c)
        dibujos.append(d)
        piezas.append({"n": str(props.get("nombre") or getattr(c, "nombre", "") or c.id), "id": str(c.id),
                       "col": rc.color_y_acabado(c, props)[0], "p": _b64(d["puntos"].astype("<f4")),
                       "f": _b64(d["i"].astype("<u4")), "e": _b64(d["lineas"].astype("<u4")), "caras": d["caras"],
                       "fino": "", "imp": {}, "giros": [], "mejor": "parada", "trabada": False, "x": [0, 0, 0]})
    if not piezas:
        raise ErrorExportacion("No hay cuerpos con caras para mostrar.")
    lo = np.min([d["caja"][0] for d in dibujos], axis=0)
    hi = np.max([d["caja"][1] for d in dibujos], axis=0)
    medidas = [round(float(x), 3) for x in hi - lo]
    orden, direcciones, trabadas = rv.orden_de_armado([(d["v"], d["i"]) for d in dibujos],
                                                     hasta=time.monotonic() + _TOPE_ORDEN_S)
    hueco = 0.12 * float(np.linalg.norm(hi - lo))
    for i, (pieza, corrida) in enumerate(zip(piezas, _separacion(dibujos, orden, direcciones, hueco), strict=True)):
        pieza["x"], pieza["trabada"] = [round(float(x), 2) for x in corrida], i in trabadas
    a_revisar, completo = [], True
    if simular:
        a_revisar, completo = _revisar_piezas(piezas, elegidos, dibujos, espesor_minimo, tope_s)
    else:
        for pieza in piezas:
            pieza["giros"] = ["parada", "canto", "vuelta"]
            for k in pieza["giros"]:
                pieza["imp"][k] = {"estado": "sin", "titulo": "No se calculó",
                                   "lineas": ["La página se armó sin la revisión de impresión."], "rojo": ""}
    datos = {"piezas": piezas, "orden": orden, "cama": int(cama), "camas": sorted({*CAMAS, int(cama)}),
             "medidas": " × ".join(_medida(x) for x in medidas),
             "nombres": {k: v[0] for k, v in rv.ORIENTACIONES.items()},       # los giros, por columnas para WebGL
             "giros": {k: [f for columna in zip(*v[1], strict=True) for f in columna]
                       for k, v in rv.ORIENTACIONES.items()}}
    logo = re.sub(r"<title.*?</title>|<!--.*?-->| xmlns=\"[^\"]*\"", "", _LOGO.read_text(encoding="utf-8"), flags=re.S)
    # «<» escapado: un nombre con </script> no puede cerrar el bloque
    cambios = {"__T__": html.escape(titulo), "__LOGO__": logo,
               "__DATOS__": json.dumps(datos, separators=(",", ":")).replace("<", "\\u003c")}
    pagina = re.sub("__T__|__LOGO__|__DATOS__", lambda m: cambios[m[0]], _PLANTILLA)
    Path(ruta).write_text(pagina, encoding="utf-8")
    return {"size_mm": medidas, "triangles": int(sum(len(d["i"]) for d in dibujos)),
            "assembly_order": [piezas[i]["n"] for i in orden], "print_to_review": a_revisar,
            "print_complete": completo}
