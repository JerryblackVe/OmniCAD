//! P-10b-f (R4): términos del solver de bocetos y su jacobiano. `restricciones/solver.py` describe cada término que
//! sabe pasar (`_Sistema._c`) y acá se evalúa con las MISMAS cuentas, en el mismo orden. El jacobiano es el mismo de
//! `_jacobiano` (diferencias finitas hacia adelante con el paso h), así los resultados no cambian: lo que cambia es que
//! no se llama a una función de Python por término y por columna. Un término sin descripción deja el sistema en Python.
use numpy::ndarray::Array2;
use numpy::{IntoPyArray, PyArray1, PyArray2, PyReadonlyArray1, PyReadwriteArray2};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

// Mismos códigos que `solver.py` (_DIF, _DIST, ...).
const DIF: u8 = 0; // s·(a − b) − v
const DIST: u8 = 1; // |p1 − p2| − v
const DIST2: u8 = 2; // |p1 − p2| − |p3 − p4|
const DSIG: u8 = 3; // s·(distancia con signo de p a la recta ab) − v
const PARPERP: u8 = 4; // paralela (k=1) o perpendicular (k=0), en mm
const MEDIO: u8 = 5; // q − (a + b)/2
const SIMET: u8 = 6; // 2 filas: el medio de a–c sobre la recta, a–c perpendicular a ella
const ROT: u8 = 7; // 2 filas: p girado (cos, sen) alrededor de o, menos q
const RK: u8 = 8; // k·R − v
const RDIF: u8 = 9; // R1 − R2
const PCIRC: u8 = 10; // |p − c| − R
const ANG: u8 = 11; // (ángulo entre las dos líneas − v)·escala
const TANG: u8 = 12; // tangentes paralelas en dos extremos de línea, arco o spline de ajuste (G1)
const CURV: u8 = 13; // 2 filas: G1 y curvaturas opuestas en esos extremos (G2)
const TPERP: u8 = 14; // la línea ab perpendicular al radio o–q
const TLA: u8 = 15; // s·(distancia con signo del centro a la recta) − R
const TLC: u8 = 16; // 2 filas: contacto Q(u) sobre el tramo de la línea, en el círculo y perpendicular al radio
const CC: u8 = 17; // |c1 − c2| − (R1 + R2) o − s·(R1 − R2) (tangencia interior)
// Con una spline de ajuste (k[0]: su tipo, `es_spline`; k[1]: sus operandos, los de `_ospline`), t = x[j] y S(t) su punto:
const SPT: u8 = 18; // 2 filas: S(t) − p, t dentro del tramo (`_contacto_punto`)
const SDIST: u8 = 19; // 2 filas: |p − S(t)| − v y (p − S(t))·S'/|S'| (`_distancia_spline`)
const SPERP: u8 = 20; // 2 filas: S(t) sobre la recta ab y ab perpendicular a S' (`_perpendicular_spline`)
// 21: libre (era POLV; desde B-994 el polígono regular va por ROT y TLA)
// Desfases (`separacion`: lado = [tipo 0 recta | 1 radios, banderas de R]; recta: p, a, b; radios: los de la copia y la madre)
const SEPV: u8 = 22; // s·separación − v (la cota de un desfase)
const SEP2: u8 = 23; // s·separación B − separación A (dos desfases con la misma distancia)
const DESL: u8 = 24; // (c − a)·(b − a)/|b − a| con la recta ab: el extremo de la copia a la altura del de la madre
const DESC: u8 = 25; // u × (c − o), u = (a − o)/|a − o|: lo mismo con el centro o de un arco
// Elipses: sus 5 operandos son centro, mayor y radio menor (`_Sistema._oelipse`).
const ELI: u8 = 26; // `sobre_elipse(p)`: residuo radial de p respecto de la elipse
const ELN: u8 = 27; // la recta ab perpendicular a la normal de la elipse en su extremo p (B-561)
const ELT: u8 = 28; // 2 filas: contacto Q(u) sobre el tramo de ab, en la elipse y ab perpendicular a su normal (B-669)
const ELA: u8 = 29; // s·(distancia con signo del centro a ab) − hypot(a·nu, b·nv): tangente a un arco de elipse
const EDES: u8 = 30; // 3 filas: copia de una elipse desfasada (`_desfase_libre`): eje mayor alargado y radio menor
// RS-R4: con una curva cualquiera (`curva_en`; k = [tipo, 0, operandos], sus operandos primero)
const DESN: u8 = 31; // 2 filas: p − C(t) ± lado·distancia·normal de la madre (k[3] = 1: t incógnita; si no, t = k[4])
const CONT: u8 = 32; // 3 filas: contacto general de dos curvas, Ca(ta) = Cb(tb) y tangentes paralelas (`_tangencia`)
const PMA: u8 = 33; // 2 filas: q − punto medio del arco (centro, inicio, fin)
const BORDE: u8 = 34; // s·(distancia al borde de un círculo o arco) − v (la cota en modo «tangente», `_distancia_circulo`)
const MAX_OPS: usize = 12;
const ESCALA_TANGENTE: f64 = 10.0; // `_ESCALA_TANGENTE`
const ESCALA_CURVATURA: f64 = 100.0; // `_ESCALA_CURVATURA`

/// (operandos, constantes, filas) de cada código.
fn forma(tipo: u8) -> Option<(usize, usize, usize)> {
    Some(match tipo {
        DIF => (2, 2, 1),
        DIST => (4, 1, 1),
        DIST2 => (8, 0, 1),
        DSIG => (6, 2, 1),
        PARPERP => (8, 1, 1),
        MEDIO => (3, 0, 1),
        SIMET => (8, 0, 2),
        ROT => (6, 2, 2),
        RK => (4, 3, 1),
        RDIF => (8, 2, 1),
        PCIRC => (8, 1, 1),
        ANG => (8, 4, 1),
        TANG => (0, 6, 1), // operandos: los de cada lado, contados en sus constantes (ver `extremo`)
        CURV => (0, 6, 2),
        TPERP => (8, 0, 1),
        TLA => (10, 2, 1),
        TLC => (11, 1, 2),
        CC => (12, 4, 1),
        SPT | SPERP => (0, 2, 2), // operandos: los puntos de la spline (k[1]), t y p (o la línea)
        SDIST => (0, 3, 2),
        SEPV => (0, 5, 1), // operandos: los del lado (6 u 8, según su tipo)
        SEP2 => (0, 7, 1),
        DESL => (8, 0, 1),
        DESC => (6, 0, 1),
        ELI => (7, 0, 1),
        ELN => (11, 0, 1),
        ELT => (10, 0, 2),
        ELA => (9, 1, 1),
        EDES => (11, 1, 3),
        DESN => (0, 6, 2), // operandos: la madre, t si k[3] = 1, p y la distancia
        CONT => (0, 6, 3),
        PMA => (8, 0, 2),
        BORDE => (0, 5, 1), // operandos: el centro, el otro (punto, línea o centro) y sus radios
        _ => return None,
    })
}

/// `math.hypot(a, b)` y `math.dist` de Python 3.12, bit a bit (`vector_norm` de `Modules/mathmodule.c`: escala
/// exacta, cuadrados y suma sin error, raíz y una corrección). El `hypot` de libm difiere en 1 ulp en ~0,6 % de los
/// casos, y eso dividido por el paso del jacobiano movía el resultado 3e-9 mm.
pub(crate) fn hypot(a: f64, b: f64) -> f64 {
    #[cfg(target_arch = "x86_64")]
    if std::is_x86_feature_detected!("fma") {
        // SAFETY: la CPU tiene FMA. La fma por hardware redondea igual que la de software: mismos bits, sin la llamada.
        return unsafe { hypot_fma(a, b) };
    }
    hypot_base(a, b)
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "fma")]
unsafe fn hypot_fma(a: f64, b: f64) -> f64 {
    hypot_base(a, b)
}

#[inline(always)]
fn hypot_base(a: f64, b: f64) -> f64 {
    let (a, b) = (a.abs(), b.abs());
    let max = a.max(b);
    if max.is_infinite() {
        return max;
    }
    if a.is_nan() || b.is_nan() {
        return f64::NAN;
    }
    if max == 0.0 {
        return 0.0;
    }
    let e = ((max.to_bits() >> 52) & 0x7ff) as i32 - 1022; // frexp(max): max = m·2^e, m en [0,5, 1)
    if e <= -1022 || e > 1021 {
        // shortcut: subnormales o cerca del desborde van por libm (± 1 ulp); un boceto nunca llega ahí
        return a.hypot(b);
    }
    let escala = f64::from_bits(((1023 - e) as u64) << 52); // 2^-e
    let (mut csum, mut frac1, mut frac2) = (1.0f64, 0.0f64, 0.0f64);
    for v in [a, b] {
        let x = v * escala;
        let (hi, lo) = (x * x, x.mul_add(x, -(x * x)));
        let suma = csum + hi;
        frac2 += (csum - suma) + hi;
        csum = suma;
        frac1 += lo;
    }
    let mut h = (csum - 1.0 + (frac1 + frac2)).sqrt();
    let (hi, lo) = (-h * h, (-h).mul_add(h, h * h));
    let suma = csum + hi;
    frac2 += (csum - suma) + hi;
    csum = suma;
    frac1 += lo;
    let x = csum - 1.0 + (frac1 + frac2);
    h += x / (2.0 * h);
    h / escala
}

/// `math.hypot(a, b) or 1e-12` de Python.
fn norma(a: f64, b: f64) -> f64 {
    let n = hypot(a, b);
    if n == 0.0 {
        1e-12
    } else {
        n
    }
}

fn dist_signada(px: f64, py: f64, ax: f64, ay: f64, bx: f64, by: f64) -> f64 {
    let n = norma(bx - ax, by - ay);
    ((bx - ax) * (py - ay) - (by - ay) * (px - ax)) / n
}

/// `_Sistema.R`: el radio guardado (bandera 0) o |inicio − centro| de un arco (bandera 1, operandos cx cy sx sy).
fn radio(bandera: f64, o: &[f64]) -> f64 {
    if bandera == 0.0 {
        o[0]
    } else {
        hypot(o[2] - o[0], o[3] - o[1])
    }
}

/// `_Sistema.separacion` (k: el lado) y cuántos operandos lee.
fn separacion(k: &[f64], o: &[f64]) -> f64 {
    if k[0] == 0.0 {
        dist_signada(o[0], o[1], o[2], o[3], o[4], o[5])
    } else {
        radio(k[1], &o[..4]).abs() - radio(k[2], &o[4..8]).abs()
    }
}

fn ops_separacion(tipo: f64) -> usize {
    if tipo == 0.0 { 6 } else { 8 }
}

/// `_unitario` de Python.
fn unitario(a: f64, b: f64) -> (f64, f64) {
    let n = norma(a, b);
    (a / n, b / n)
}

/// `_Sistema.elipse`: (centro, a, b, ángulo del eje mayor) de los operandos centro, mayor y radio menor.
fn elipse(e: &[f64]) -> (f64, f64, f64, f64, f64) {
    (e[0], e[1], hypot(e[2] - e[0], e[3] - e[1]), e[4], (e[3] - e[1]).atan2(e[2] - e[0]))
}

/// `_Sistema.sobre_elipse`: residuo radial (mm) del punto (px, py).
fn sobre_elipse(px: f64, py: f64, e: &[f64]) -> f64 {
    let (cx, cy, a, b, ang) = elipse(e);
    let (ca, sa) = (ang.cos(), ang.sin());
    let (dx, dy) = (px - cx, py - cy);
    let (qx, qy) = (ca * dx + sa * dy, -sa * dx + ca * dy);
    let r = hypot(qx, qy);
    if r < 1e-12 {
        return -a.min(b);
    }
    let (c, s) = (qx / r, qy / r);
    r - a * b / norma(b * c, a * s)
}

/// `_Sistema._normal_elipse`: normal unitaria de la elipse en la dirección de q.
fn normal_elipse(qx: f64, qy: f64, e: &[f64]) -> (f64, f64) {
    let (ox, oy, ra, rb, ang) = elipse(e);
    let (cs, sn) = (ang.cos(), ang.sin());
    let (du, dv) = (qx - ox, qy - oy);
    let o_1e12 = |v: f64| if v == 0.0 { 1e-12 } else { v };
    let (nu, nv) = ((du * cs + dv * sn) / o_1e12(ra * ra), (-du * sn + dv * cs) / o_1e12(rb * rb));
    unitario(nu * cs - nv * sn, nu * sn + nv * cs)
}

/// `(a1 − a0) % 2π or 2π` (`boceto_geometria._barrido`): el módulo de Python, con el signo del divisor.
fn barrido(a0: f64, a1: f64) -> f64 {
    let m = (a1 - a0).rem_euclid(std::f64::consts::TAU);
    if m == 0.0 {
        std::f64::consts::TAU
    } else {
        m
    }
}

/// `_Sistema.extremo` de una línea (k[0] = 0; o: p1 p2), un arco (k[0] = 1; o: centro inicio fin) o una spline de
/// ajuste (k[0]: su tipo de `spline::interpolar_lado`; o: lo de `_ospline`), en su extremo inicial (k[1] = 1) o final; k[2]:
/// cuántos operandos. Da (tangente unitaria alejándose del extremo, curvatura con signo), con las mismas cuentas que
/// `primitivas_entidad`, `evaluar_primitiva`, `_extremo_spline` (la misma `spline::extremos`) y `_normalizar`.
fn extremo(k: &[f64], o: &[f64], cache: &mut Cache) -> (f64, f64, f64) {
    let ini = k[1] != 0.0;
    let (d1, d2) = if k[0] == 0.0 {
        ((o[2] - o[0], o[3] - o[1]), (0.0, 0.0))
    } else if k[0] >= 2.0 {
        // shortcut: con el sistema singular (puntos repetidos) Python resuelve por mínimos cuadrados y acá sale NaN;
        // solo pasa al encimar dos puntos de ajuste: si molesta, copiar ese camino.
        let d = spline_de(cache, k[0], o).map_or([f64::NAN; 8], |(polos, nudos, p)| crate::spline::extremos_de(polos, nudos, *p));
        if ini {
            ((d[0], d[1]), (d[2], d[3]))
        } else {
            ((d[4], d[5]), (d[6], d[7]))
        }
    } else {
        let (cx, cy) = (o[0], o[1]);
        let r = hypot(o[2] - cx, o[3] - cy);
        let a0 = (o[3] - cy).atan2(o[2] - cx);
        let t = if ini { 0.0 } else { barrido(a0, (o[5] - cy).atan2(o[4] - cx)) };
        let a = t + a0;
        let (c, s) = (a.cos(), a.sin());
        ((-r * s, r * c), (-r * c, -r * s))
    };
    let s = if ini { 1.0 } else { -1.0 };
    let n = norma(d1.0, d1.1);
    (s * d1.0 / n, s * d1.1 / n, s * (d1.0 * d2.1 - d1.1 * d2.0) / n.powf(3.0))
}

/// Las últimas splines interpoladas: los términos de una misma spline (y las columnas del jacobiano que no la mueven)
/// la reusan en vez de volver a resolver su sistema. Clave exacta (tipo y bits de sus operandos): da lo mismo bit a bit.
/// Guarda hasta `SPLINES_EN_CACHE`, así una tangencia entre dos splines no las rearma una a la otra.
type Spline = (Vec<[f64; 2]>, Vec<f64>, usize);
type Cache = Vec<(f64, Vec<u64>, Option<Spline>)>;
const SPLINES_EN_CACHE: usize = 4;

/// La spline de tipo `tipo` y operandos `o` (`spline::interpolar_lado`), de la caché o interpolada; None si es singular.
fn spline_de<'a>(cache: &'a mut Cache, tipo: f64, o: &[f64]) -> Option<&'a Spline> {
    let clave = |c: &(f64, Vec<u64>, Option<Spline>)| c.0 == tipo && c.1.iter().copied().eq(o.iter().map(|v| v.to_bits()));
    let i = match cache.iter().position(clave) {
        Some(i) => i,
        None => {
            if cache.len() == SPLINES_EN_CACHE {
                cache.remove(0);
            }
            cache.push((tipo, o.iter().map(|v| v.to_bits()).collect(), crate::spline::interpolar_lado(tipo as u32, o)));
            cache.len() - 1
        }
    };
    cache[i].2.as_ref()
}

/// Tipos de spline de `_ospline`: 2 cúbica, 3 quíntica, +4 cerrada, +8 con manijas.
fn es_spline(tipo: f64) -> bool {
    tipo.fract() == 0.0 && (2.0..16.0).contains(&tipo) && matches!(tipo as u32 & 3, 2 | 3)
}

/// RS-R4: [C, C'] de una curva en `_en_tramo(prim, t)` (`evaluar_primitiva(prim, t, 1)`), con las mismas cuentas que
/// `primitivas_entidad`. k = [tipo, _, operandos]: 0 línea (p1 p2), 1 arco (centro inicio fin), una spline
/// (`es_spline`), 20 círculo (centro y radio), 21 elipse (`_oelipse`) y 22 arco de elipse (`_oelipse`, inicio, fin).
/// None: spline singular o tipo desconocido.
fn curva_en(k: &[f64], o: &[f64], t: f64, cache: &mut Cache) -> Option<[[f64; 2]; 2]> {
    let tramo = |t: f64, a: f64, z: f64| {
        let t = if a > t { a } else { t }; // min(max(t, a), z) de Python
        if z < t { z } else { t }
    };
    let elipse_en = |e: &[f64], u: f64| {
        let (cx, cy, a, b, ang) = elipse(e);
        let (c, s, ca, sa) = (u.cos(), u.sin(), ang.cos(), ang.sin());
        let (lx, ly, dx, dy) = (a * c, b * s, -a * s, b * c);
        [[ca * lx - sa * ly + cx, sa * lx + ca * ly + cy], [ca * dx - sa * dy, sa * dx + ca * dy]]
    };
    Some(match k[0] {
        0.0 => {
            let t = tramo(t, 0.0, 1.0);
            [[o[0] + t * (o[2] - o[0]), o[1] + t * (o[3] - o[1])], [o[2] - o[0], o[3] - o[1]]]
        }
        1.0 | 20.0 => {
            let (cx, cy) = (o[0], o[1]);
            let (r, a) = if k[0] == 20.0 {
                (o[2], t + 0.0)
            } else {
                let a0 = (o[3] - cy).atan2(o[2] - cx);
                (hypot(o[2] - cx, o[3] - cy), tramo(t, 0.0, barrido(a0, (o[5] - cy).atan2(o[4] - cx))) + a0)
            };
            let (c, s) = (a.cos(), a.sin());
            [[cx + r * c, cy + r * s], [-r * s, r * c]]
        }
        21.0 => elipse_en(o, t + 0.0),
        22.0 => {
            let (cx, cy, a, b, ang) = elipse(o);
            let o_1e12 = |v: f64| if v == 0.0 { 1e-12 } else { v };
            let parametro = |qx: f64, qy: f64| {
                // `parametro_elipse`: q girado −ang alrededor del centro
                let (c, s) = ((-ang).cos(), (-ang).sin());
                let (dx, dy) = (qx - cx, qy - cy);
                ((s * dx + c * dy) / o_1e12(b)).atan2((c * dx - s * dy) / o_1e12(a))
            };
            let (t0, t1) = (parametro(o[5], o[6]), parametro(o[7], o[8]));
            elipse_en(o, tramo(t, 0.0, barrido(t0, t1)) + t0)
        }
        tipo if es_spline(tipo) => {
            let (polos, nudos, p) = spline_de(cache, tipo, o)?;
            let t = tramo(t, nudos[*p], nudos[nudos.len() - p - 1]);
            let [c, d, _] = crate::spline::evaluar(polos, nudos, *p, None, t, 1);
            [c, d]
        }
        _ => return None,
    })
}

/// Cuántos operandos lee una curva de `curva_en` (k = [tipo, _, operandos]); None si la descripción no cierra.
fn ops_curva(k: &[f64]) -> Option<usize> {
    let n = k[2];
    let esperado = match k[0] {
        0.0 => 4.0,
        1.0 => 6.0,
        20.0 => 3.0,
        21.0 => 5.0,
        22.0 => 9.0,
        t if es_spline(t) && n >= 4.0 && n.fract() == 0.0 => n,
        _ => return None,
    };
    (n == esperado).then_some(n as usize)
}

/// Las filas de un término. `o`: valores de sus operandos; `k`: sus constantes.
fn evaluar(tipo: u8, o: &[f64], k: &[f64], f: &mut [f64], cache: &mut Cache) {
    match tipo {
        DIF => f[0] = k[0] * (o[0] - o[1]) - k[1],
        DIST => f[0] = hypot(o[0] - o[2], o[1] - o[3]) - k[0],
        DIST2 => f[0] = hypot(o[0] - o[2], o[1] - o[3]) - hypot(o[4] - o[6], o[5] - o[7]),
        DSIG => f[0] = k[0] * dist_signada(o[0], o[1], o[2], o[3], o[4], o[5]) - k[1],
        PARPERP => {
            let (u0, u1) = (o[2] - o[0], o[3] - o[1]);
            let (v0, v1) = (o[6] - o[4], o[7] - o[5]);
            let (nu, nv) = (norma(u0, u1), norma(v0, v1));
            let escala = (nu + nv) / 2.0;
            f[0] = if k[0] != 0.0 {
                (u0 * v1 - u1 * v0) / (nu * nv) * escala
            } else {
                (u0 * v0 + u1 * v1) / (nu * nv) * escala
            };
        }
        MEDIO => f[0] = o[0] - (o[1] + o[2]) / 2.0,
        SIMET => {
            let (pa0, pa1, pc0, pc1) = (o[0], o[1], o[2], o[3]);
            let (ax, ay, bx, by) = (o[4], o[5], o[6], o[7]);
            let (dx, dy) = (bx - ax, by - ay);
            let n = norma(dx, dy);
            let (m0, m1) = ((pa0 + pc0) / 2.0, (pa1 + pc1) / 2.0);
            f[0] = dist_signada(m0, m1, ax, ay, bx, by);
            f[1] = ((pc0 - pa0) * dx + (pc1 - pa1) * dy) / n;
        }
        ROT => {
            let (px, py, qx, qy, ox, oy) = (o[0], o[1], o[2], o[3], o[4], o[5]);
            let (ca, sa) = (k[0], k[1]);
            f[0] = ox + ca * (px - ox) - sa * (py - oy) - qx;
            f[1] = oy + sa * (px - ox) + ca * (py - oy) - qy;
        }
        RK => f[0] = k[1] * radio(k[0], o) - k[2],
        RDIF => f[0] = radio(k[0], &o[..4]) - radio(k[1], &o[4..]),
        PCIRC => f[0] = hypot(o[0] - o[2], o[1] - o[3]) - radio(k[0], &o[4..]),
        ANG => {
            let (s0, s1, v, escala) = (k[0], k[1], k[2], k[3]);
            let (u0, u1) = (s0 * (o[2] - o[0]), s0 * (o[3] - o[1]));
            let (w0, w1) = (s1 * (o[6] - o[4]), s1 * (o[7] - o[5]));
            f[0] = (((u0 * w1 - u1 * w0).abs()).atan2(u0 * w0 + u1 * w1) - v) * escala;
        }
        TANG | CURV => {
            let na = k[2] as usize;
            let (ta0, ta1, ka) = extremo(&k[..3], &o[..na], cache);
            let (tb0, tb1, kb) = extremo(&k[3..], &o[na..], cache);
            f[0] = (ta0 * tb1 - ta1 * tb0) * ESCALA_TANGENTE;
            if tipo == CURV {
                f[1] = (ka + kb) * ESCALA_CURVATURA;
            }
        }
        TPERP => {
            let (u0, u1) = unitario(o[2] - o[0], o[3] - o[1]);
            let (v0, v1) = unitario(o[4] - o[6], o[5] - o[7]);
            f[0] = (u0 * v0 + u1 * v1) * ESCALA_TANGENTE;
        }
        TLA => f[0] = k[0] * dist_signada(o[0], o[1], o[2], o[3], o[4], o[5]) - radio(k[1], &o[6..]),
        TLC => {
            let (ax, ay, bx, by, ox, oy) = (o[0], o[1], o[2], o[3], o[4], o[5]);
            let u = if 0.0 > o[6] { 0.0 } else { o[6] }; // min(max(x[j], 0.0), 1.0) de Python
            let u = if 1.0 < u { 1.0 } else { u };
            let (q0, q1) = (ax + u * (bx - ax) - ox, ay + u * (by - ay) - oy);
            let (d0, d1) = unitario(bx - ax, by - ay);
            f[0] = hypot(q0, q1) - radio(k[0], &o[7..]);
            f[1] = q0 * d0 + q1 * d1;
        }
        ELI => f[0] = sobre_elipse(o[0], o[1], &o[2..]),
        DESN => {
            let nm = k[2] as usize;
            let (t, r) = if k[3] != 0.0 { (o[nm], &o[nm + 1..]) } else { (k[4], &o[nm..]) };
            let Some([q, d]) = curva_en(k, &o[..nm], t, cache) else {
                f.iter_mut().for_each(|v| *v = f64::NAN);
                return;
            };
            let (u0, u1) = if k[3] != 0.0 {
                unitario(d[0], d[1])
            } else {
                // `_normales` (B-710) divide por el `np.hypot` de libm, no por `_unitario`
                let n = d[0].hypot(d[1]);
                let n = if n == 0.0 { 1.0 } else { n };
                (d[0] / n, d[1] / n)
            };
            let ld = k[5] * r[2];
            f[0] = r[0] - q[0] + ld * u1;
            f[1] = r[1] - q[1] - ld * u0;
        }
        CONT => {
            let (na, nb) = (k[2] as usize, k[5] as usize);
            let (ja, jb) = (o[na + nb], o[na + nb + 1]);
            let (Some([ca, da]), Some([cb, db])) = (curva_en(&k[..3], &o[..na], ja, cache),
                                                    curva_en(&k[3..], &o[na..na + nb], jb, cache)) else {
                f.iter_mut().for_each(|v| *v = f64::NAN);
                return;
            };
            let ((ua0, ua1), (ub0, ub1)) = (unitario(da[0], da[1]), unitario(db[0], db[1]));
            f[0] = ca[0] - cb[0];
            f[1] = ca[1] - cb[1];
            f[2] = (ua0 * ub1 - ua1 * ub0) * ESCALA_TANGENTE;
        }
        BORDE => {
            // k = [s, v, caso (0 punto, 1 línea, 2 círculo afuera, 3 círculo anidado), bandera R1, bandera R2]
            let d = match k[2] {
                0.0 => hypot(o[2] - o[0], o[3] - o[1]) - radio(k[3], &o[4..]),
                1.0 => dist_signada(o[0], o[1], o[2], o[3], o[4], o[5]).abs() - radio(k[3], &o[6..]),
                caso => {
                    let d = hypot(o[0] - o[2], o[1] - o[3]);
                    let (r1, r2) = (radio(k[3], &o[4..8]), radio(k[4], &o[8..]));
                    if caso == 3.0 { (r1 - r2).abs() - d } else { d - r1 - r2 }
                }
            };
            f[0] = k[0] * d - k[1];
        }
        PMA => {
            // `evaluar_primitiva` del arco en `dominio / 2`, con las mismas cuentas
            let (cx, cy) = (o[2], o[3]);
            let a0 = (o[5] - cy).atan2(o[4] - cx);
            let a = barrido(a0, (o[7] - cy).atan2(o[6] - cx)) / 2.0 + a0;
            let r = hypot(o[4] - cx, o[5] - cy);
            f[0] = o[0] - (cx + r * a.cos());
            f[1] = o[1] - (cy + r * a.sin());
        }
        EDES => {
            let a1 = hypot(o[2] - o[0], o[3] - o[1]);
            let kk = 1.0 + k[0] * o[10] / if a1 == 0.0 { 1e-12 } else { a1 };
            f[0] = (o[7] - o[5]) - kk * (o[2] - o[0]);
            f[1] = (o[8] - o[6]) - kk * (o[3] - o[1]);
            f[2] = o[9] - o[4] - k[0] * o[10];
        }
        ELN => {
            let (u0, u1) = unitario(o[2] - o[0], o[3] - o[1]);
            let (n0, n1) = normal_elipse(o[4], o[5], &o[6..]);
            f[0] = (u0 * n0 + u1 * n1) * ESCALA_TANGENTE;
        }
        ELT => {
            let (ax, ay, bx, by) = (o[0], o[1], o[2], o[3]);
            let u = if 0.0 > o[4] { 0.0 } else { o[4] }; // min(max(x[j], 0.0), 1.0) de Python
            let u = if 1.0 < u { 1.0 } else { u };
            let (qx, qy) = (ax + u * (bx - ax), ay + u * (by - ay));
            let (n0, n1) = normal_elipse(qx, qy, &o[5..]);
            let (d0, d1) = unitario(bx - ax, by - ay);
            f[0] = sobre_elipse(qx, qy, &o[5..]);
            f[1] = (d0 * n0 + d1 * n1) * ESCALA_TANGENTE;
        }
        ELA => {
            let (_, _, a, b, ang) = elipse(&o[4..]);
            let (n0, n1) = unitario(-(o[3] - o[1]), o[2] - o[0]);
            let nu = n0 * ang.cos() + n1 * ang.sin();
            let nv = -n0 * ang.sin() + n1 * ang.cos();
            f[0] = k[0] * dist_signada(o[4], o[5], o[0], o[1], o[2], o[3]) - hypot(a * nu, b * nv);
        }
        CC => {
            let d = hypot(o[0] - o[2], o[1] - o[3]);
            let (r1, r2) = (radio(k[0], &o[4..8]), radio(k[1], &o[8..]));
            f[0] = if k[2] != 0.0 { d - k[3] * (r1 - r2) } else { d - (r1 + r2) };
        }
        SEPV => f[0] = k[0] * separacion(&k[2..5], o) - k[1],
        SEP2 => f[0] = k[0] * separacion(&k[4..7], &o[ops_separacion(k[1])..]) - separacion(&k[1..4], o),
        DESL => {
            let (d0, d1) = unitario(o[2] - o[0], o[3] - o[1]);
            f[0] = (o[6] - o[4]) * d0 + (o[7] - o[5]) * d1;
        }
        DESC => {
            let (u0, u1) = unitario(o[2] - o[0], o[3] - o[1]);
            f[0] = u0 * (o[5] - o[1]) - u1 * (o[4] - o[0]);
        }
        SPT | SDIST | SPERP => {
            let np = k[1] as usize;
            // shortcut: sistema singular (puntos de ajuste encimados) da NaN, como en `extremo`.
            let Some((polos, nudos, p)) = spline_de(cache, k[0], &o[..np]) else {
                f.iter_mut().for_each(|v| *v = f64::NAN);
                return;
            };
            let p = *p;
            let (t, r) = (o[np], &o[np + 1..]);
            let t = if tipo == SDIST {
                t
            } else {
                // `_en_tramo`: min(max(t, a), z) de Python
                let (a, z) = (nudos[p], nudos[nudos.len() - p - 1]);
                let t = if a > t { a } else { t };
                if z < t { z } else { t }
            };
            let [c, d, _] = crate::spline::evaluar(polos, nudos, p, None, t, if tipo == SPT { 0 } else { 1 });
            match tipo {
                SPT => {
                    f[0] = c[0] - r[0];
                    f[1] = c[1] - r[1];
                }
                SDIST => {
                    let (w0, w1) = (r[0] - c[0], r[1] - c[1]);
                    f[0] = hypot(w0, w1) - k[2];
                    f[1] = (w0 * d[0] + w1 * d[1]) / norma(d[0], d[1]);
                }
                _ => {
                    let (v0, v1) = unitario(d[0], d[1]);
                    let (u0, u1) = unitario(r[2] - r[0], r[3] - r[1]);
                    f[0] = dist_signada(c[0], c[1], r[0], r[1], r[2], r[3]);
                    f[1] = (u0 * v0 + u1 * v1) * ESCALA_TANGENTE;
                }
            }
        }
        _ => unreachable!("código validado al armar la cinta"),
    }
}

/// La copia de un patrón que el solver deriva de su original (`_Sistema._copia`): giro alrededor de un centro (ops
/// px, py, ox, oy; k = cos, sen) o traslación (ops px, py; k = dx, dy).
struct Copia {
    giro: bool,
    ops: [i64; 4],
    k: [f64; 2],
}

/// Los términos de un sistema del solver. Operando 0 ≤ j < n: la incógnita x[j]; j ≥ n: la coordenada derivada j − n (dos
/// por copia, en orden); j < 0: la constante `fijos[-j-1]`.
#[pyclass(frozen)]
pub struct CintaBoceto {
    tipos: Vec<u8>,
    ops: Vec<i64>,
    ini_ops: Vec<usize>,
    ks: Vec<f64>,
    ini_ks: Vec<usize>,
    fila: Vec<usize>,
    nf: Vec<usize>, // filas de cada término
    filas: usize,
    n: usize,
    fijos: Vec<f64>,
    copias: Vec<Copia>,
    por_columna: Vec<Vec<usize>>, // términos que leen cada incógnita
}

impl CintaBoceto {
    fn termino(&self, t: usize, x: &[f64], f: &mut [f64], cache: &mut Cache) {
        let ops = &self.ops[self.ini_ops[t]..self.ini_ops[t + 1]];
        let (mut corto, mut largo) = ([0.0; MAX_OPS], Vec::new());
        let o: &mut [f64] = if ops.len() <= MAX_OPS {
            &mut corto[..ops.len()]
        } else {
            largo.resize(ops.len(), 0.0);
            &mut largo
        };
        for (v, &j) in o.iter_mut().zip(ops) {
            *v = self.valor(x, j);
        }
        evaluar(self.tipos[t], o, &self.ks[self.ini_ks[t]..self.ini_ks[t + 1]],
                &mut f[self.fila[t]..self.fila[t] + self.nf[t]], cache);
    }

    fn valor(&self, x: &[f64], j: i64) -> f64 {
        if j >= 0 { x[j as usize] } else { self.fijos[(-j - 1) as usize] }
    }

    /// Recalcula las coordenadas derivadas (la cola de `x`), cada copia después de la que lee.
    fn derivar(&self, x: &mut [f64]) {
        for (i, c) in self.copias.iter().enumerate() {
            let (px, py) = (self.valor(x, c.ops[0]), self.valor(x, c.ops[1]));
            let (qx, qy) = if c.giro {
                let (ox, oy) = (self.valor(x, c.ops[2]), self.valor(x, c.ops[3]));
                let [ca, sa] = c.k;
                (ox + ca * (px - ox) - sa * (py - oy), oy + sa * (px - ox) + ca * (py - oy))
            } else {
                (px + c.k[0], py + c.k[1])
            };
            x[self.n + 2 * i] = qx;
            x[self.n + 2 * i + 1] = qy;
        }
    }

    /// x seguido de las coordenadas derivadas: lo que leen los términos.
    fn extendido(&self, x: &[f64]) -> Vec<f64> {
        let mut xe = x.to_vec();
        xe.resize(self.n + 2 * self.copias.len(), 0.0);
        self.derivar(&mut xe);
        xe
    }

    fn todos(&self, x: &[f64], cache: &mut Cache) -> Vec<f64> {
        let mut f = vec![0.0; self.filas];
        for t in 0..self.tipos.len() {
            self.termino(t, x, &mut f, cache);
        }
        f
    }

    fn x<'a>(&self, x: &'a PyReadonlyArray1<'_, f64>) -> PyResult<&'a [f64]> {
        let x = x.as_slice()?;
        if x.len() != self.n {
            return Err(PyValueError::new_err("La cinta del solver espera otro número de incógnitas."));
        }
        Ok(x)
    }
}

#[pymethods]
impl CintaBoceto {
    #[new]
    #[pyo3(signature = (tipos, ops, ks, fijos, n, copias=Vec::new()))]
    fn nueva(tipos: Vec<u8>, ops: Vec<i64>, ks: Vec<f64>, fijos: Vec<f64>, n: usize,
             copias: Vec<(bool, Vec<i64>, f64, f64)>) -> PyResult<Self> {
        let fuera = || PyValueError::new_err("Operando del solver fuera de rango.");
        // De qué incógnitas depende cada operando: una incógnita, de sí misma; una constante, de ninguna.
        let columnas = |j: i64, derivadas: &[Vec<usize>]| -> Option<Vec<usize>> {
            match usize::try_from(j) {
                Ok(j) if j < n => Some(vec![j]),
                Ok(j) => derivadas.get(j - n).cloned(),
                Err(_) => ((-j - 1) as usize).lt(&fijos.len()).then(Vec::new),
            }
        };
        let mut derivadas: Vec<Vec<usize>> = Vec::with_capacity(2 * copias.len());
        let mut lista = Vec::with_capacity(copias.len());
        for (giro, ops_copia, a, b) in copias {
            let no = if giro { 4 } else { 2 };
            if ops_copia.len() != no {
                return Err(PyValueError::new_err("Copia de patrón del solver mal descrita."));
            }
            let mut leidas = Vec::new();
            for &j in &ops_copia {
                leidas.extend(columnas(j, &derivadas).ok_or_else(fuera)?);
            }
            leidas.sort_unstable();
            leidas.dedup();
            derivadas.push(leidas.clone());
            derivadas.push(leidas);
            let mut o = [0; 4];
            o[..no].copy_from_slice(&ops_copia);
            lista.push(Copia { giro, ops: o, k: [a, b] });
        }
        let (mut ini_ops, mut ini_ks, mut fila) = (vec![0], vec![0], Vec::with_capacity(tipos.len()));
        let mut nfs = Vec::with_capacity(tipos.len());
        let mut filas = 0;
        let mut por_columna = vec![Vec::new(); n];
        for (t, &tipo) in tipos.iter().enumerate() {
            let (mut no, nk, nf) = forma(tipo).ok_or_else(|| PyValueError::new_err("Término del solver desconocido."))?;
            if ini_ks[t] + nk > ks.len() {
                return Err(PyValueError::new_err("Cinta del solver incompleta."));
            }
            let k = &ks[ini_ks[t]..ini_ks[t] + nk];
            let mal = |que: &str| PyValueError::new_err(format!("{que} del solver mal descrito."));
            if matches!(tipo, SPT | SDIST | SPERP) {
                if !es_spline(k[0]) || !(k[1] >= 4.0 && k[1].fract() == 0.0) {
                    return Err(mal("Término de spline"));
                }
                no = k[1] as usize + if tipo == SPERP { 5 } else { 3 };
            } else if tipo == DESN {
                if !(k[3] == 0.0 || k[3] == 1.0) {
                    return Err(mal("Desfase"));
                }
                no = ops_curva(k).ok_or_else(|| mal("Desfase"))? + 3 + k[3] as usize;
            } else if tipo == CONT {
                no = ops_curva(&k[..3]).zip(ops_curva(&k[3..])).map(|(a, b)| a + b + 2).ok_or_else(|| mal("Contacto"))?;
            } else if tipo == BORDE {
                no = match k[2] {
                    0.0 => 8,
                    1.0 => 10,
                    2.0 | 3.0 => 12,
                    _ => return Err(mal("Cota al borde")),
                };
            } else if matches!(tipo, SEPV | SEP2) {
                let lados: &[f64] = if tipo == SEPV { &k[2..] } else { &k[1..] };
                no = 0;
                for lado in lados.as_chunks::<3>().0 {
                    if !(lado[0] == 0.0 || lado[0] == 1.0) {
                        return Err(PyValueError::new_err("Desfase del solver mal descrito."));
                    }
                    no += ops_separacion(lado[0]);
                }
            } else if no == 0 {
                // TANG y CURV: cada lado dice su tipo y cuántos operandos lee (línea 4, arco 6, spline 2 por punto)
                for lado in [&k[..3], &k[3..]] {
                    if !(lado[0] < 16.0 && ops_curva(lado).is_some()) {
                        return Err(PyValueError::new_err("Extremo del solver mal descrito."));
                    }
                }
                no = (k[2] + k[5]) as usize;
            }
            let (a, b) = (ini_ops[t], ini_ops[t] + no);
            if b > ops.len() {
                return Err(PyValueError::new_err("Cinta del solver incompleta."));
            }
            for &j in &ops[a..b] {
                for c in columnas(j, &derivadas).ok_or_else(fuera)? {
                    if por_columna[c].last() != Some(&t) {
                        por_columna[c].push(t);
                    }
                }
            }
            ini_ops.push(b);
            ini_ks.push(ini_ks[t] + nk);
            fila.push(filas);
            nfs.push(nf);
            filas += nf;
        }
        if ini_ops[tipos.len()] != ops.len() || ini_ks[tipos.len()] != ks.len() {
            return Err(PyValueError::new_err("Cinta del solver con datos de más."));
        }
        Ok(CintaBoceto { tipos, ops, ini_ops, ks, ini_ks, fila, nf: nfs, filas, n, fijos, copias: lista, por_columna })
    }

    /// Los residuos en x (las filas de `_Sistema.residuos`).
    fn residuos<'py>(&self, py: Python<'py>, x: PyReadonlyArray1<'_, f64>) -> PyResult<Bound<'py, PyArray1<f64>>> {
        let x = self.x(&x)?;
        Ok(PyArray1::from_vec(py, self.todos(&self.extendido(x), &mut Vec::new())))
    }

    /// El jacobiano de `_jacobiano(sis, x, h)`: (f(x + h·e_j) − f(x)) / h, solo en las filas que leen la columna j.
    /// Con `out` (C contiguo, n columnas y al menos `filas` filas) lo escribe en sus primeras filas y devuelve None:
    /// solo pisa las casillas del patrón, así que el resto de esas filas tiene que llegar en cero.
    #[pyo3(signature = (x, h, out=None))]
    fn jacobiano<'py>(&self, py: Python<'py>, x: PyReadonlyArray1<'_, f64>, h: f64,
                      out: Option<PyReadwriteArray2<'_, f64>>) -> PyResult<Option<Bound<'py, PyArray2<f64>>>> {
        let x = self.x(&x)?;
        let (m, n) = (self.filas, self.n);
        let mut propio = Vec::new();
        let mut out = out;
        let j: &mut [f64] = match out.as_mut() {
            Some(o) => {
                let (fo, co) = o.as_array().dim();
                if co != n || fo < m {
                    return Err(PyValueError::new_err("El bloque del jacobiano no tiene la forma de la cinta."));
                }
                &mut o.as_slice_mut()?[..m * n]
            }
            None => {
                propio.resize(m * n, 0.0);
                &mut propio
            }
        };
        let mut cache = Vec::new();
        let mut xp = self.extendido(x);
        let f0 = self.todos(&xp, &mut cache);
        let mut f = f0.clone();
        for c in 0..n {
            xp[c] = x[c] + h;
            self.derivar(&mut xp); // todas, desde xp: pisa lo que dejó la columna anterior
            for &t in &self.por_columna[c] {
                self.termino(t, &xp, &mut f, &mut cache);
                for fi in self.fila[t]..self.fila[t] + self.nf[t] {
                    j[fi * n + c] = (f[fi] - f0[fi]) / h;
                    f[fi] = f0[fi];
                }
            }
            xp[c] = x[c];
        }
        if out.is_some() {
            return Ok(None);
        }
        let j = Array2::from_shape_vec((m, n), propio).map_err(|e| PyValueError::new_err(e.to_string()))?;
        Ok(Some(j.into_pyarray(py)))
    }

    #[getter]
    fn filas(&self) -> usize {
        self.filas
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn dist_signada_y_norma_como_python() {
        assert_eq!(norma(0.0, 0.0), 1e-12);
        assert_eq!(dist_signada(0.0, 1.0, 0.0, 0.0, 2.0, 0.0), 1.0);
        let mut f = [0.0];
        evaluar(DIST, &[0.0, 0.0, 3.0, 4.0], &[5.0], &mut f, &mut Vec::new());
        assert_eq!(f[0], 0.0);
        evaluar(PARPERP, &[0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0], &[0.0], &mut f, &mut Vec::new());
        assert_eq!(f[0], 0.0);
    }
}
