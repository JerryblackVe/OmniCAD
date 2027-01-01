# -*- coding: utf-8 -*-
"""
Mover las piezas dentro de «Ver» de la página 3D (`visor_html`): qué se mueve sale de las uniones ya calculadas, sin
accionarlas ni recalcular, y la página lo suma a su código. Sin uniones con movimiento la página no cambia.
"""
import numpy as np

from ..timeline import posicion
from ..timeline.ops_ensamblar import (MOVIMIENTOS, OpUnion, _camino_lazo, cadenas_de_uniones, delta_de_union, principal_de,
                                      valores_de_estudio)

PASO = {"giro": 20.0, "desliz": 10.0}      # cuánto se prueba cada unión para comprobar que todo la sigue en proporción
FINO = 0.05                                # fracción de ese paso con la que se mide (un vínculo puede multiplicar el giro)


def _tornillo(d, delta):
    """El movimiento `d` (4×4) como giro `a` (rad) sobre el eje `e` por `p` más corrida `d` a lo largo, por unidad."""
    r, t = d[:3, :3], d[:3, 3]
    giro = np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]])
    ang = float(np.arctan2(np.linalg.norm(giro) / 2, (np.trace(r) - 1) / 2))
    if ang < 1e-7:
        largo = float(np.linalg.norm(t))
        return {"e": (t / (largo or 1.0)).tolist(), "p": [0, 0, 0], "a": 0.0, "d": largo / delta}
    eje = giro / np.linalg.norm(giro)
    corre = float(eje @ t)
    plano = t - corre * eje
    punto = 0.5 * (plano + np.cross(eje, plano) / np.tan(ang / 2))
    return {"e": eje.tolist(), "p": punto.tolist(), "a": ang / delta, "d": corre / delta}


def _de_tornillo(k, delta):
    """La inversa de `_tornillo` (la misma cuenta que hace la página): el 4×4 de mover `delta` unidades."""
    e, p, a = np.array(k["e"]), np.array(k["p"]), k["a"] * delta
    x = np.array([[0, -e[2], e[1]], [e[2], 0, -e[0]], [-e[1], e[0], 0]])
    m = np.eye(4)
    m[:3, :3] = np.eye(3) + np.sin(a) * x + (1 - np.cos(a)) * (x @ x)
    m[:3, 3] = p - m[:3, :3] @ p + e * k["d"] * delta
    return m


def mecanismos(doc, ids):
    """(mecanismos, cadenas, avisos) de las piezas `ids`. Un mecanismo por cada unión que se acciona sola (las que mueve
    un vínculo siguen a la suya). `cadenas` = {cuerpo: [[nº de mecanismo, tornillo], …]} de la raíz a la hoja: la página
    compone en ese orden el giro de cada unión, así salen las cadenas y los vínculos entre piezas encadenadas."""
    estado = doc.estado_final
    ops = {o.id: o for o in doc.operaciones if isinstance(o, OpUnion)}
    cadena_de = cadenas_de_uniones(estado)
    cuerpos = {i: estado.cuerpos[i].componente or "" for i in ids}
    de_componente = {}
    for i, comp in cuerpos.items():
        de_componente.setdefault(comp, []).append(i)
    nombre = lambda k: str(estado.componentes.get(k, {}).get("nombre") or k)       # noqa: E731
    lazos = set()
    for cid, c in estado.uniones.items():
        if c.get("cierra_lazo"):
            lazos.update(_camino_lazo(estado, c["comp1"], c["comp2"], sin_cierres=True), [cid])
    hallados, avisos = [], []
    for uid, u in estado.uniones.items():
        if uid not in ops or not any(MOVIMIENTOS[u["tipo"]]):
            continue
        clave = principal_de(u["tipo"])
        vinculo = u.get("vinculo")
        if vinculo and vinculo["union1"] != uid:
            continue
        if not vinculo and estado.vinculos.get(uid, uid) != uid:       # vínculo de un diseño viejo: suma, no reemplaza
            avisos.append(f"«{u['nombre']}» la mueve un vínculo de una versión vieja: en la página no se mueve sola.")
            continue
        ini = float(u["valores"].get(clave, 0.0))
        mn, mx = (float(x) if np.isfinite(x) else None for x in posicion._limites(doc, uid, clave))
        sube = mx is None or mx - ini > 1e-6
        if not sube and not (mn is None or ini - mn > 1e-6):
            continue                                              # trabada: mínimo = máximo
        paso = PASO["giro" if clave.startswith("giro") else "desliz"]
        delta = min(paso, mx - ini) if sube and mx is not None else paso if sube else -paso
        if not sube and mn is not None:
            delta = max(delta, mn - ini)
        fino = valores_de_estudio(estado, {uid: {clave: ini + delta * FINO}})
        lleno = valores_de_estudio(estado, {uid: {clave: ini + delta}})
        cambian = [k for k, w in estado.uniones.items() if not w.get("cierra_lazo") and fino[k] != w["valores"]]
        if lazos.intersection(cambian):
            avisos.append(f"«{u['nombre']}» forma parte de un lazo cerrado: en la página queda quieta.")
            continue
        giros = {}
        for k in cambian:
            w = estado.uniones[k]
            d = delta_de_union(w, fino[k])
            t = _tornillo(d, delta * FINO)
            if (np.allclose(_de_tornillo(t, delta * FINO), d, atol=1e-6)
                    and np.allclose(_de_tornillo(t, delta), delta_de_union(w, lleno[k]), atol=1e-4)):
                giros[k] = t
            else:
                avisos.append(f"«{w['nombre']}» no sigue a «{u['nombre']}» en proporción: en la página queda quieta.")
        mueve = {i for comp, cadena in cadena_de.items() if giros.keys() & set(cadena) for i in de_componente.get(comp, ())}
        if not mueve:
            continue
        siguen = [{"n": nombre(w["comp1"]), "u": "°" if principal_de(w["tipo"]).startswith("giro") else "mm",
                   "v0": w["valores"].get(principal_de(w["tipo"]), 0.0),
                   "r": (fino[k][principal_de(w["tipo"])] - w["valores"].get(principal_de(w["tipo"]), 0.0)) / (delta * FINO)}
                  for k, w in estado.uniones.items() if k != uid and any(MOVIMIENTOS[w["tipo"]]) and not w.get("cierra_lazo")
                  and abs(fino[k].get(principal_de(w["tipo"]), 0.0) - w["valores"].get(principal_de(w["tipo"]), 0.0)) > 1e-9]
        hallados.append((len(mueve), giros, {"n": nombre(u["comp1"]), "u": "°" if clave.startswith("giro") else "mm",
                                             "v0": ini, "min": mn, "max": mx,
                                             "asa": de_componente.get(u["comp1"], []), "siguen": siguen}))
    hallados.sort(key=lambda h: -h[0])                 # el que arrastra más piezas va primero
    cadenas = {}
    for comp, suyos in de_componente.items():
        pasos = [[n, giros[k]] for k in cadena_de.get(comp, ()) for n, (_, giros, _) in enumerate(hallados) if k in giros]
        if pasos:
            cadenas.update(dict.fromkeys(suyos, pasos))
    return [m for _, _, m in hallados], cadenas, avisos


CSS = """
.asa{position:fixed;transform:translate(-50%,-50%);display:none;align-items:center;justify-content:center;gap:4px;box-sizing:border-box;height:30px;min-width:30px;padding:0 6px;border-radius:99px;background:#fff;color:var(--sobreverde);border:2px solid var(--verde);font-size:13px;font-weight:600;pointer-events:none;white-space:nowrap;box-shadow:0 2px 8px #0006}
.asa svg{width:16px;height:16px;flex:none}.asa.si{background:var(--verde2)}.asa.tope{border-color:var(--aviso);background:#fde68a}
.asa.late{animation:late 1.3s infinite}@keyframes late{50%{box-shadow:0 0 0 9px #10b98150}}
"""
JS = r"""
// ---------- Mover dentro de Ver: un mecanismo por cada unión que se acciona sola
const MECS=__MECS__,DE=__CADENAS__,TACTIL=matchMedia('(pointer:coarse)').matches;let activo=0,agarre=null,solo=0,usado=0,porEncajar=1;
const MANO='<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M8 1.5v13M1.5 8h13M8 1.5 6 3.5M8 1.5l2 2M8 14.5l-2-2M8 14.5l2-2M1.5 8l2-2M1.5 8l2 2M14.5 8l-2-2M14.5 8l-2 2"/></svg>';
const ap=(u,p)=>[0,1,2].map(i=>u.M[i]*p[0]+u.M[3+i]*p[1]+u.M[6+i]*p[2]+u.t[i]);
MECS.forEach((m,i)=>{m.v=m.v0;m.lo=m.min??m.v0-(m.u==='°'?180:RADIO/2);m.hi=m.max??m.v0+(m.u==='°'?180:RADIO/2);
  if(m.u==='mm'){m.min=m.lo;m.max=m.hi} // una corredera sin tope no se va de la pantalla
  m.asaQ=PIEZAS.filter(q=>m.asa.includes(q.id));const q=m.asaQ[0];if(!q)return;const k=((DE[q.id]||[]).find(x=>x[0]===i)||[0,{a:0}])[1];m.pa=q.m;
  if(k.a){let lejos=-1;for(let j=0;j<q.v.length;j+=3){const w=[q.v[j]-k.p[0],q.v[j+1]-k.p[1],q.v[j+2]-k.p[2]],s=w[0]*k.e[0]+w[1]*k.e[1]+w[2]*k.e[2],
    d=Math.hypot(w[0]-s*k.e[0],w[1]-s*k.e[1],w[2]-s*k.e[2]);if(d>lejos){lejos=d;m.pa=[q.v[j],q.v[j+1],q.v[j+2]]}}}});
$('asas').innerHTML=MECS.map((m,i)=>`<div class="asa" id="asa${i}">${MANO}<span></span></div>`).join('');
function tornillo(k,dv){const[x,y,z]=k.e,a=k.a*dv,C=Math.cos(a),S=Math.sin(a),D=1-C,P=k.p,s=k.d*dv;
  const M=[C+x*x*D,y*x*D+z*S,z*x*D-y*S, x*y*D-z*S,C+y*y*D,z*y*D+x*S, x*z*D+y*S,y*z*D-x*S,C+z*z*D];
  return{M,t:[0,1,2].map(i=>P[i]-(M[i]*P[0]+M[3+i]*P[1]+M[6+i]*P[2])+k.e[i]*s)}}
const junta=(A,B)=>({M:[0,1,2].flatMap(j=>[0,1,2].map(i=>A.M[i]*B.M[3*j]+A.M[3+i]*B.M[3*j+1]+A.M[6+i]*B.M[3*j+2])),t:ap(A,B.t)}); // primero B, después A
function movida(q){let u={M:I,t:[0,0,0],mov:0};for(const[i,k]of DE[q.id]||[]){const m=MECS[i];if(m.v!==m.v0){u=junta(u,tornillo(k,m.v-m.v0));u.mov=1}}return u}
const mecDe=q=>{const l=DE[q.id];return l?MECS[l[l.length-1][0]]:null}; // en una cadena, la pieza mueve su unión más cercana
const lectura=m=>`<b>${esc(m.n)} ${num(m.v)}${m.u==='°'?'°':' mm'}</b>${m.siguen.slice(0,2).map(f=>` · ${esc(f.n)} ${num(f.v0+f.r*(m.v-m.v0))}${f.u==='°'?'°':' mm'}`).join('')}${m.siguen.length>2?` · y ${m.siguen.length-2} más`:''}${m.tope?' · <b>llegó al tope</b>':''}`;
const pos=m=>(m.v-m.lo)/(m.hi-m.lo)*1000;
const posicion=()=>{const l=MECS.filter(m=>m.v!==m.v0).map(m=>`${m.n} a ${num(m.v)}${m.u==='°'?'°':' mm'}`);return l.length?` [al tocar: ${l.join(', ')}; el punto está medido con todo en su lugar]`:''};
function pone(m,v){if(m.min!=null)v=Math.max(m.min,v);if(m.max!=null)v=Math.min(m.max,v);m.tope=m.min!==m.max&&(v===m.min||v===m.max);m.v=v;usado=1;
  const i=MECS.indexOf(m);if(i!==activo){activo=i;if(!elegido&&modo==='Ver')return pinta()}
  const l=$('lectura'),r=document.querySelector('[data-r=mec]');if(l){l.innerHTML=lectura(m);l.className='aviso'+(m.tope?'':' bien')}if(r&&document.activeElement!==r)r.value=pos(m);R()}
function empuje(m,q,p,dx,dy){ // cuánto cambia el mecanismo para que el punto agarrado siga al dedo
  const cam=camara(),v=m.v,h=m.u==='°'?1:.5,en=w=>{m.v=w;return proyecta(ap(movida(q),p),cam)},a=en(v-h),b=en(v+h);m.v=v;
  const d=[(b[0]-a[0])/(2*h),(b[1]-a[1])/(2*h)],n=d[0]*d[0]+d[1]*d[1],rg=m.hi-m.lo,eje=Math.abs(d[0])>Math.abs(d[1])?0:1;
  if(n*rg*rg<64)return(eje?dy:dx)*(Math.sign(d[eje])||-1)*rg/200; // casi no se mueve en pantalla (va hacia el ojo): 200 px son todo el recorrido
  return Math.max(-rg/4,Math.min(rg/4,(dx*d[0]+dy*d[1])/n))}
function agarra(x,y){let m=null,d=24;for(const k of MECS){const r=k.xy?Math.hypot(x-k.xy[0],y-k.xy[1]):99;if(r<d){d=r;m=k}}if(m)return{m,q:m.asaQ[0],p:m.pa,asa:1}; // el asa más cercana al dedo
  const h=toca(x,y);m=h&&mecDe(h.q);return m?{m,q:h.q,p:h.p}:null}
function asas(cam){MECS.forEach((m,i)=>{const b=$('asa'+i);if(modo!=='Ver'||!m.asaQ.length){b.style.display='none';m.xy=null;return}
  m.xy=proyecta(ap(movida(m.asaQ[0]),m.pa),cam);b.style.cssText=`display:flex;left:${m.xy[0]}px;top:${m.xy[1]}px`;
  b.className='asa'+(i===activo?' si':'')+(m.tope&&i===activo?' tope':'')+(usado?'':' late');b.lastChild.textContent=i===activo?`${m.n} ${num(m.v)}${m.u==='°'?'°':' mm'}`:''})}
function fantasma(q){g.uniformMatrix3fv(U('M'),false,I);g.uniform3f(U('t'),0,0,0);g.uniform1f(U('l'),1);g.uniform3f(U('lin'),.88,.96,.92);g.bindBuffer(E,q.be);g.drawElements(g.LINES,q.ar.length,g.UNSIGNED_INT,0);g.uniform1f(U('l'),0)}
function probar(){cancelAnimationFrame(solo);const m=MECS[activo],P=[m.v,m.hi,m.lo,m.v0].filter((v,i,a)=>!i||v!==a[i-1]),ini=performance.now();
  const f=ah=>{const s=(ah-ini)/900,i=Math.floor(s);if(i>=P.length-1||modo!=='Ver')return pone(m,m.v0);const k=s-i;pone(m,P[i]+(P[i+1]-P[i])*k*k*(3-2*k));solo=requestAnimationFrame(f)};solo=requestAnimationFrame(f)}
function encaja(){if(modo!=='Ver'&&modo!=='Cortar')return;Z=1;const cam=camara(),ar=$('arriba').offsetHeight,ab=$('abajo').offsetHeight,cx=cam.w/2,cy=(ar+cam.h-ab)/2;let mx=1,my=1; // que la pieza llene el lugar libre
  for(let k=0;k<8;k++){const[x,y]=proyecta([k&1?lo[0]:hi[0],k&2?lo[1]:hi[1],k&4?lo[2]:hi[2]],cam);mx=Math.max(mx,Math.abs(x-cx));my=Math.max(my,Math.abs(y-cy))}
  Z=Math.max(1,Math.min(2.5,.42*Math.min(cam.w/mx,(cam.h-ar-ab)/my)))}
function volver(){cancelAnimationFrame(solo);for(const m of MECS){m.v=m.v0;m.tope=0}}
function verLibre(){const m=MECS[activo],gira=TACTIL?'un dedo gira, dos dedos acercan y corren':'arrastrá para girar, rueda para acercar';
  if(!m)return`<h2>Mirar y pedir cambios</h2><small>${gira[0].toUpperCase()+gira.slice(1)} · <b>tocá un punto</b> para pedir un cambio ahí.<br>Mide ${DATOS.medidas} mm.</small>`;
  return`<h2>Mirar, mover y pedir cambios</h2><small><b>Arrastrá una pieza con ${MANO.replace('<svg','<svg style="width:14px;height:14px;vertical-align:-2px"')} para moverla.</b> Afuera, ${gira}. <b>Tocá un punto</b> para pedir un cambio.</small>
  <div class="fila">${MECS.length>1?`<select data-m="1" aria-label="Qué mover">${MECS.map((x,i)=>`<option value="${i}" ${i===activo?'selected':''}>${esc(x.n)}</option>`).join('')}</select>`:''}<input type="range" data-r="mec" min="0" max="1000" value="${pos(m)}" aria-label="Recorrido de ${esc(m.n)}" style="width:min(300px,52vw)"></div>
  <div class="fila">${boton('▶ Probar','probar',0,'data-p')}${boton('↺ Volver','volver')}</div>
  <div class="aviso${m.tope?'':' bien'}" id="lectura">${lectura(m)}</div>`}
"""
PUNTEROS = r"""c.onpointerdown=e=>{c.setPointerCapture(e.pointerId);T.set(e.pointerId,e);ini=T.size===1?[e.clientX,e.clientY]:null;
  agarre=modo==='Ver'&&T.size===1&&e.button===0&&!e.shiftKey?agarra(e.clientX,e.clientY):null;if(agarre)c.style.cursor='grabbing'};
c.onpointercancel=e=>{T.delete(e.pointerId);L=0;agarre=null;c.style.cursor=''};
c.onpointerup=e=>{T.delete(e.pointerId);L=0;const ag=agarre;agarre=null;c.style.cursor='';
  if(modo==='Ver'&&ini&&e.button===0&&!(ag&&ag.movio)&&Math.hypot(e.clientX-ini[0],e.clientY-ini[1])<6){if(ag&&ag.asa){activo=MECS.indexOf(ag.m);elegido=null}else elegido=toca(e.clientX,e.clientY);pinta()}};
c.onpointermove=e=>{const o=T.get(e.pointerId);if(!o)return;const x=e.clientX-o.clientX,y=e.clientY-o.clientY;T.set(e.pointerId,e);
  if(T.size>1){agarre=null;c.style.cursor='';const[i,j]=[...T.values()],n=Math.hypot(i.clientX-j.clientX,i.clientY-j.clientY);if(L)Z=Math.max(.3,Math.min(20,Z*n/L));L=n;X+=x/c.clientWidth;Y-=y/c.clientHeight}
  else if(agarre){const ya=agarre.movio;if(!ya&&Math.hypot(e.clientX-ini[0],e.clientY-ini[1])<6)return;agarre.movio=1;cancelAnimationFrame(solo); // al pasar de toque a arrastre cuenta todo lo recorrido
    return pone(agarre.m,agarre.m.v+empuje(agarre.m,agarre.q,agarre.p,ya?x:e.clientX-ini[0],ya?y:e.clientY-ini[1]))}
  else if(e.buttons&2||e.shiftKey){X+=2*x/c.clientWidth;Y-=2*y/c.clientHeight}else{A-=x*.4;H=Math.max(-89.9,Math.min(89.9,H+y*.4))}R()};
"""
TOCA = r"""function toca(px,py){const cam=camara(),o=cam.o,S=cam.s,r=cam.r,u=cam.u,d=cam.d,k=cam.k,W=cam.w/2,Hh=cam.h/2;let mejor=null,mp=-1e9;
  for(const q of PIEZAS){const ub=puesta(q);if(!ub)continue;let x0=1e9,x1=-1e9,y0=1e9,y1=-1e9; // primero la caja: casi todas las piezas quedan afuera del dedo
    for(let i=0;i<8;i++){const[x,y]=proyecta(ap(ub,[i&1?q.a[0]:q.b[0],i&2?q.a[1]:q.b[1],i&4?q.a[2]:q.b[2]]),cam);x0=Math.min(x0,x);x1=Math.max(x1,x);y0=Math.min(y0,y);y1=Math.max(y1,y)}
    if(px<x0-1||px>x1+1||py<y0-1||py>y1+1)continue;
    const M=ub.M,t=ub.t,v=q.v,n=v.length,s=q.s||(q.s=new Float32Array(n)); // sin crear una lista por vértice
    for(let j=0;j<n;j+=3){const x=v[j],y=v[j+1],z=v[j+2],a=(M[0]*x+M[3]*y+M[6]*z+t[0]-o[0])*S,b=(M[1]*x+M[4]*y+M[7]*z+t[1]-o[1])*S,e=(M[2]*x+M[5]*y+M[8]*z+t[2]-o[2])*S,
      ez=d[0]*a+d[1]*b+d[2]*e,w=5-ez;s[j]=((r[0]*a+r[1]*b+r[2]*e)*k[0]/w+k[2]+1)*W;s[j+1]=(1-((u[0]*a+u[1]*b+u[2]*e)*k[1]/w+k[3]))*Hh;s[j+2]=ez}
    const f=q.tri;for(let i=0;i<f.length;i+=3){const i0=f[i]*3,i1=f[i+1]*3,i2=f[i+2]*3,ax=s[i0],ay=s[i0+1],bx=s[i1],by=s[i1+1],dx=s[i2],dy=s[i2+1];
      if(px<ax&&px<bx&&px<dx||px>ax&&px>bx&&px>dx||py<ay&&py<by&&py<dy||py>ay&&py>by&&py>dy)continue;
      const det=(by-dy)*(ax-dx)+(dx-bx)*(ay-dy);if(!det)continue;
      const uu=((by-dy)*(px-dx)+(dx-bx)*(py-dy))/det,vv=((dy-ay)*(px-dx)+(ax-dx)*(py-dy))/det,zz=1-uu-vv;if(uu<0||vv<0||zz<0)continue;
      const prof=uu*s[i0+2]+vv*s[i1+2]+zz*s[i2+2];if(prof>mp){mp=prof;mejor={q,j:[i0,i1,i2],w:[uu,vv,zz]}}}}
  if(!mejor)return null;const{q,j,w}=mejor,V3=n=>[0,1,2].map(i=>q.v[j[n]+i]),P0=V3(0),e1=V3(1).map((x,i)=>x-P0[i]),e2=V3(2).map((x,i)=>x-P0[i]);
  const nn=[e1[1]*e2[2]-e1[2]*e2[1],e1[2]*e2[0]-e1[0]*e2[2],e1[0]*e2[1]-e1[1]*e2[0]],L=Math.hypot(...nn)||1;
  return{q,n:nn.map(x=>x/L),p:[0,1,2].map(i=>w[0]*q.v[j[0]+i]+w[1]*q.v[j[1]+i]+w[2]*q.v[j[2]+i])}}
"""

def _cambiar(h, viejo, nuevo):
    assert h.count(viejo) == 1, viejo
    return h.replace(viejo, nuevo)


def _entre(h, desde, hasta, nuevo):
    assert h.count(desde) == 1, desde
    a = h.index(desde)
    return h[:a] + nuevo + h[h.index(hasta, a) + len(hasta):]


def con_mover(h):
    """La plantilla `h` (sin datos todavía) con el movimiento sumado; quedan por llenar __MECS__ y __CADENAS__."""
    h = _cambiar(h, "</style>", CSS + "</style>")
    h = _cambiar(h, '<div id="marca"></div>', '<div id="marca"></div><div id="asas"></div>')
    h = _cambiar(h, "  return{M:I,t:[0,0,0]}}\n", "  return movida(q)}\n")  # Ver y Cortar: cada pieza donde quedó
    h = _cambiar(h, "const corre=(q,k)=>", JS + "const corre=(q,k)=>")
    h = _entre(h, "function toca(px,py){", "  return mejor}\n", TOCA)
    h = _cambiar(h, "const[x,y]=proyecta(elegido.p,cam);", "const[x,y]=proyecta(ap(puesta(elegido.q),elegido.p),cam);")
    h = _cambiar(h, "    g.polygonOffset(1,1)}\n  // nombres al separar",
                "    g.polygonOffset(1,1);if(u.mov&&modo==='Ver')fantasma(q)}\n  asas(cam);\n  // nombres al separar")
    h = _cambiar(h, "c.width=cam.w*x;c.height=cam.h*x;",                                      # sin rehacer el lienzo en cada cuadro
                "if(c.width!==Math.round(cam.w*x)||c.height!==Math.round(cam.h*x)){c.width=cam.w*x;c.height=cam.h*x}")
    h = _entre(h, "  :`<h2>Mirar y pedir cambios</h2>", "mm.</small>`,", "  :verLibre(),")
    h = _cambiar(h, "${elegido.texto||'(escribí el cambio)'}`;", "${elegido.texto||'(escribí el cambio)'}${posicion()}`;")
    h = _cambiar(h, "  else if(a==='cerrar')elegido=null;",
                "  else if(a==='probar'){probar();return}else if(a==='volver')volver();\n  else if(a==='cerrar')elegido=null;")
    h = _cambiar(h, "if(r==='corte')corte.pos=v;",
                "if(r==='mec'){cancelAnimationFrame(solo);const m=MECS[activo];return pone(m,m.lo+(m.hi-m.lo)*v/10)}\nif(r==='corte')corte.pos=v;")
    h = _cambiar(h, "document.body.onchange=e=>{const s=e.target.dataset.s;",
                "document.body.onchange=e=>{if(e.target.dataset.m){activo=+e.target.value;return pinta()}const s=e.target.dataset.s;")
    h = _cambiar(h, "$('card').innerHTML=TARJETA[modo]();R()}", "$('card').innerHTML=TARJETA[modo]();if(porEncajar){porEncajar=0;encaja()}R()}")
    h = _cambiar(h, "if(a.startsWith('m_')){para();", "if(a.startsWith('m_')){para();porEncajar=1;")
    h = _cambiar(h, "Z=1;X=Y=0;return R()}", "Z=1;X=Y=0;encaja();return R()}")
    return _entre(h, "c.onpointerdown=e=>", "R()};\n", PUNTEROS)
