//! Motor del ejemplo 11 en Rust, sin crates externas. Lee el pedido de OmniCAD y escribe un STL binario.
//!
//! Uso: `motor_torsion calcular <pedido.json> <resultado.stl>`. La versión en Python (../python) hace las mismas
//! cuentas: lo que cambia de un lenguaje a otro es solo esto, no la tarjeta ni el pedido.
mod json;

use json::Json;
use std::collections::BTreeSet;
use std::io::Write;
use std::process::ExitCode;

const PASO: f64 = 5.0; // grados de giro por capa
const CAPAS_MAXIMAS: usize = 360;

type P = [f64; 3];

fn resta(a: P, b: P) -> P {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn cruz(a: P, b: P) -> P {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}

fn punto(valor: &Json) -> Result<P, String> {
    match valor.lista()? {
        [x, y, z] => Ok([x.numero()?, y.numero()?, z.numero()?]),
        _ => Err("un punto no tiene 3 coordenadas".into()),
    }
}

/// Los triángulos de la cara extruida `altura` mm y girada `angulo` radianes.
fn torcer(cara: &Json, altura: f64, angulo: f64, capas: usize) -> Result<Vec<[P; 3]>, String> {
    let v = cara.campo("vertices")?.lista()?.iter().map(punto).collect::<Result<Vec<P>, _>>()?;
    let mut t = Vec::new();
    for tri in cara.campo("triangulos")?.lista()? {
        let i = punto(tri)?.map(|x| x as usize);
        if i.iter().any(|&k| k >= v.len()) {
            return Err("un triángulo apunta a un vértice que no existe".into());
        }
        t.push(i);
    }
    let n = punto(cara.campo("plano")?.campo("normal")?)?;
    let largo = n.iter().map(|x| x * x).sum::<f64>().sqrt();
    if largo == 0.0 {
        return Err("la normal de la cara es nula".into());
    }
    let n = n.map(|x| x / largo);

    let (mut areas, mut centro) = (0.0, [0.0; 3]);
    for &[a, b, c] in &t {
        let area = cruz(resta(v[b], v[a]), resta(v[c], v[a])).iter().map(|x| x * x).sum::<f64>().sqrt();
        areas += area;
        for i in 0..3 {
            centro[i] += area * (v[a][i] + v[b][i] + v[c][i]) / 3.0;
        }
    }
    if areas == 0.0 {
        return Err("una cara no tiene área".into());
    }
    let centro = centro.map(|x| x / areas);

    let niveles: Vec<Vec<P>> = (0..=capas)
        .map(|k| {
            let f = k as f64 / capas as f64;
            let (seno, coseno) = (angulo * f).sin_cos();
            v.iter()
                .map(|&p| {
                    let d = resta(p, centro);
                    let lado = cruz(n, d);
                    let eje = n[0] * d[0] + n[1] * d[1] + n[2] * d[2];
                    std::array::from_fn(|i| {
                        centro[i] + d[i] * coseno + lado[i] * seno + n[i] * (eje * (1.0 - coseno) + altura * f)
                    })
                })
                .collect()
        })
        .collect();

    let (base, techo) = (&niveles[0], &niveles[capas]);
    let mut salida = Vec::new();
    let mut aristas = BTreeSet::new();
    for &[a, b, c] in &t {
        salida.push([base[a], base[c], base[b]]);
        salida.push([techo[a], techo[b], techo[c]]);
        aristas.extend([(a, b), (b, c), (c, a)]);
    }
    for &(x, y) in aristas.iter().filter(|&&(x, y)| !aristas.contains(&(y, x))) {
        for par in niveles.windows(2) {
            let (abajo, arriba) = (&par[0], &par[1]);
            // Pared en 4 triángulos desde su centro: partida en 2 por una diagonal, al girar pierde volumen.
            let esquinas = [abajo[x], abajo[y], arriba[y], arriba[x]];
            let medio: P = std::array::from_fn(|i| esquinas.iter().map(|p| p[i]).sum::<f64>() / 4.0);
            for k in 0..4 {
                salida.push([esquinas[k], esquinas[(k + 1) % 4], medio]);
            }
        }
    }
    if altura < 0.0 {
        for tri in &mut salida {
            tri.swap(1, 2);
        }
    }
    Ok(salida)
}

fn calcular(entrada: &str, destino: &str) -> Result<(), String> {
    let texto = std::fs::read_to_string(entrada).map_err(|e| format!("no se pudo leer el pedido: {e}"))?;
    let pedido = json::leer(&texto)?;
    if pedido.campo("protocolo")?.numero()? != 1.0 {
        return Err("versión de protocolo desconocida".into());
    }
    let valores = pedido.campo("valores")?;
    let altura = valores.campo("altura")?.numero()?;
    let giro = valores.campo("giro")?.numero()?;
    if altura.abs() < 1e-6 {
        return Err("la altura no puede ser cero".into());
    }
    let mut capas = ((giro.abs() / PASO).ceil() as usize).max(1);
    if capas > CAPAS_MAXIMAS {
        capas = CAPAS_MAXIMAS;
        println!("AVISO Giro muy grande: la superficie sale facetada");
    }
    let mut triangulos = Vec::new();
    for cara in valores.campo("caras")?.lista()? {
        triangulos.extend(torcer(cara, altura, giro.to_radians(), capas)?);
    }
    let mut datos = vec![0u8; 80];
    datos.extend((triangulos.len() as u32).to_le_bytes());
    for tri in &triangulos {
        datos.extend([0u8; 12]);
        for x in tri.iter().flatten() {
            datos.extend((*x as f32).to_le_bytes());
        }
        datos.extend([0u8; 2]);
    }
    std::fs::File::create(destino)
        .and_then(|mut f| f.write_all(&datos))
        .map_err(|e| format!("no se pudo escribir el resultado: {e}"))
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let resultado = match args.as_slice() {
        [modo, entrada, destino] if modo == "calcular" => calcular(entrada, destino),
        _ => Err("uso: calcular <pedido.json> <resultado.stl>".into()),
    };
    match resultado {
        Ok(()) => ExitCode::SUCCESS,
        Err(mensaje) => {
            println!("ERROR {mensaje}");
            ExitCode::FAILURE
        }
    }
}
