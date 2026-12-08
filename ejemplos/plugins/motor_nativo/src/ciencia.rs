//! Campos científicos de STL y trayectoria de ejemplo, sin bibliotecas externas.
use std::f64::consts::PI;
use std::fs::File;
use std::io::{self, BufWriter, Write};

const SEGMENTOS: usize = 72;
const EXTRUSION: f64 = 0.05;
const TOPE_CAPAS: usize = 20_000;

fn error_io(e: io::Error) -> String {
    e.to_string()
}

fn vertices(triangulo: &[u8]) -> [[f64; 3]; 3] {
    let mut puntos = [[0.0; 3]; 3];
    for (i, p) in puntos.iter_mut().enumerate() {
        for (j, v) in p.iter_mut().enumerate() {
            let k = 12 + 4 * (3 * i + j);
            *v = f32::from_le_bytes(triangulo[k..k + 4].try_into().unwrap()) as f64;
        }
    }
    puntos
}

fn area(p: [[f64; 3]; 3]) -> f64 {
    let u = [p[1][0] - p[0][0], p[1][1] - p[0][1], p[1][2] - p[0][2]];
    let v = [p[2][0] - p[0][0], p[2][1] - p[0][1], p[2][2] - p[0][2]];
    let cruz = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
                u[0] * v[1] - u[1] * v[0]];
    0.5 * cruz.iter().map(|x| x * x).sum::<f64>().sqrt()
}

// Recorre el STL validado varias veces; no duplica los vértices en memoria.
fn escribir_campos(datos: &[u8], n: usize, vtk: &mut impl Write, vtu: &mut impl Write) -> io::Result<()> {
    let puntos = 3 * n;
    let tris = || datos[84..].chunks_exact(50).map(vertices);
    writeln!(vtk, "# vtk DataFile Version 4.2\nAltura y area\nASCII\nDATASET POLYDATA\nPOINTS {puntos} double")?;
    writeln!(vtu, r#"<VTKFile type="UnstructuredGrid" version="1.0" byte_order="LittleEndian">
<UnstructuredGrid><Piece NumberOfPoints="{puntos}" NumberOfCells="{n}">
<Points><DataArray type="Float64" NumberOfComponents="3" format="ascii">"#)?;
    for p in tris().flatten() {
        if !p.iter().all(|x| x.is_finite()) {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "STL: punto no finito"));
        }
        writeln!(vtk, "{} {} {}", p[0], p[1], p[2])?;
        writeln!(vtu, "{} {} {}", p[0], p[1], p[2])?;
    }
    writeln!(vtk, "POLYGONS {n} {}", 4 * n)?;
    writeln!(vtu, r#"</DataArray></Points><Cells><DataArray type="Int64" Name="connectivity" format="ascii">"#)?;
    for i in 0..n {
        let j = 3 * i;
        writeln!(vtk, "3 {} {} {}", j, j + 1, j + 2)?;
        writeln!(vtu, "{} {} {}", j, j + 1, j + 2)?;
    }
    writeln!(vtu, r#"</DataArray><DataArray type="Int64" Name="offsets" format="ascii">"#)?;
    for i in 1..=n {
        writeln!(vtu, "{}", 3 * i)?;
    }
    writeln!(vtu, r#"</DataArray><DataArray type="UInt8" Name="types" format="ascii">"#)?;
    for _ in 0..n {
        writeln!(vtu, "5")?;
    }
    writeln!(vtk, "POINT_DATA {puntos}\nSCALARS altura double\nLOOKUP_TABLE default")?;
    writeln!(vtu, r#"</DataArray></Cells><PointData><DataArray type="Float64" Name="altura" format="ascii">"#)?;
    for p in tris().flatten() {
        writeln!(vtk, "{}", p[2])?;
        writeln!(vtu, "{}", p[2])?;
    }
    writeln!(vtk, "CELL_DATA {n}\nSCALARS area double\nLOOKUP_TABLE default")?;
    writeln!(vtu, r#"</DataArray></PointData><CellData><DataArray type="Float64" Name="area" format="ascii">"#)?;
    for p in tris() {
        let a = area(p);
        writeln!(vtk, "{a}")?;
        writeln!(vtu, "{a}")?;
    }
    writeln!(vtu, "</DataArray></CellData></Piece></UnstructuredGrid></VTKFile>")?;
    Ok(())
}

pub fn campo_altura(args: &[String]) -> Result<(), String> {
    if args.len() != 5 {
        return Err("uso: motor campo_altura pieza.stl campo.vtk campo.vtu".into());
    }
    let (datos, n) = super::leer_malla(&args[2])?;
    let mut vtk = BufWriter::new(File::create(&args[3]).map_err(error_io)?);
    let mut vtu = BufWriter::new(File::create(&args[4]).map_err(error_io)?);
    escribir_campos(&datos, n as usize, &mut vtk, &mut vtu).map_err(error_io)?;
    vtk.flush().map_err(error_io)?;
    vtu.flush().map_err(error_io)?;
    println!("PROGRESO 100");
    Ok(())
}

fn capas(radio: f64, altura: f64, capa: f64) -> Result<usize, String> {
    if ![radio, altura, capa].iter().all(|x| x.is_finite() && *x > 0.0)
        || radio > 1000.0 || altura > 1000.0 || capa < 0.05 {
        return Err("Medidas fuera de rango".into());
    }
    let cociente = altura / capa;
    let cantidad = if (cociente - cociente.round()).abs() <= 1e-9 {
        cociente.round()
    } else {
        cociente.ceil()
    }.max(1.0);
    if cantidad > TOPE_CAPAS as f64 {
        return Err("Demasiadas capas".into());
    }
    Ok(cantidad as usize)
}

fn trayectoria(destino: &mut impl Write, radio: f64, altura: f64, capa: f64) -> Result<(), String> {
    let cantidad = capas(radio, altura, capa)?;
    let e = EXTRUSION * 2.0 * radio * (PI / SEGMENTOS as f64).sin();
    writeln!(destino, "G21\nG90\nM83").map_err(error_io)?;
    for i in 1..=cantidad {
        let z = (capa * i as f64).min(altura);
        writeln!(destino, "G0 X{radio:.9} Y0 Z{z:.9}").map_err(error_io)?;
        for j in 1..=SEGMENTOS {
            let angulo = 2.0 * PI * j as f64 / SEGMENTOS as f64;
            let x = radio * angulo.cos();
            let y = radio * angulo.sin();
            writeln!(destino, "G1 X{x:.9} Y{y:.9} E{e:.15}").map_err(error_io)?;
        }
    }
    Ok(())
}

pub fn espiral(args: &[String]) -> Result<(), String> {
    if args.len() != 6 {
        return Err("uso: motor espiral trayectoria.gcode radio altura capa".into());
    }
    let medir = |i: usize| args[i].parse::<f64>().map_err(|_| "Medida no numérica".to_string());
    let (radio, altura, capa) = (medir(3)?, medir(4)?, medir(5)?);
    capas(radio, altura, capa)?;
    let mut destino = BufWriter::new(File::create(&args[2]).map_err(error_io)?);
    trayectoria(&mut destino, radio, altura, capa)?;
    destino.flush().map_err(error_io)?;
    println!("PROGRESO 100");
    Ok(())
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn vaso() {
        let mut salida = Vec::new();
        trayectoria(&mut salida, 20.0, 10.0, 0.2).unwrap();
        let texto = String::from_utf8(salida).unwrap();
        assert_eq!(texto.lines().count(), 3 + 50 * 73);
        assert_eq!(texto.lines().filter(|l| l.starts_with("G1 ")).count(), 3600);
        assert!(texto.contains("G0 X20.000000000 Y0 Z10.000000000"));
        assert!(capas(f64::NAN, 10.0, 0.2).is_err());
        assert_eq!(capas(20.0, 0.5, 0.2).unwrap(), 3);
    }

    #[test]
    fn triangulo() {
        let mut datos = vec![0u8; 134];
        for (i, v) in [0.0f32, 0.0, 0.0, 10.0, 0.0, 0.0, 0.0, 10.0, 0.0].iter().enumerate() {
            datos[96 + 4 * i..100 + 4 * i].copy_from_slice(&v.to_le_bytes());
        }
        assert_eq!(area(vertices(&datos[84..])), 50.0);
        let (mut vtk, mut vtu) = (Vec::new(), Vec::new());
        escribir_campos(&datos, 1, &mut vtk, &mut vtu).unwrap();
        assert!(String::from_utf8(vtk).unwrap().ends_with("LOOKUP_TABLE default\n50\n"));
        assert!(String::from_utf8(vtu).unwrap().contains("Name=\"area\" format=\"ascii\">\n50\n"));
    }
}
