//! motor.exe: motor de ejemplo para la SDK 2.0 de OmniCAD.
//!
//! Uso: `motor.exe <entrada.stl> <salida.stl> <escala>` (STL binario).
//! - Carga `calculo.dll` desde su propia carpeta, por ruta completa (nunca por el orden de búsqueda).
//! - Lee su recurso `resources/aviso.txt` (en la carpeta de la versión instalada, junto a `engines/`).
//! - Lee `config.json` de la carpeta de trabajo (su carpeta actual): con `"centrar": true` escala alrededor del
//!   centro de la pieza; si no, alrededor del origen.
//! - Avisa el progreso con líneas `PROGRESO n` (0 a 100).
use std::ffi::c_void;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

type FnEscalar = unsafe extern "system" fn(*mut f32, u32, f32, f32, f32, f32);
type FnVersion = unsafe extern "system" fn() -> u32;

#[link(name = "kernel32")]
extern "system" {
    fn LoadLibraryW(nombre: *const u16) -> *mut c_void;
    fn GetProcAddress(modulo: *mut c_void, nombre: *const u8) -> *mut c_void;
}

const TOPE_TRIANGULOS: u32 = 20_000_000;

fn main() -> ExitCode {
    match correr() {
        Ok(()) => ExitCode::SUCCESS,
        Err(mensaje) => {
            println!("ERROR {mensaje}");
            ExitCode::FAILURE
        }
    }
}

fn carpeta_exe() -> Result<PathBuf, String> {
    let exe = std::env::current_exe().map_err(|e| format!("no se sabe dónde está el motor: {e}"))?;
    Ok(exe.parent().ok_or("motor sin carpeta")?.to_path_buf())
}

fn cargar_calculo(carpeta: &Path) -> Result<FnEscalar, String> {
    let ruta: Vec<u16> = carpeta.join("calculo.dll").as_os_str().encode_wide_nul();
    unsafe {
        let modulo = LoadLibraryW(ruta.as_ptr());
        if modulo.is_null() {
            return Err("no se pudo cargar calculo.dll".into());
        }
        let version = GetProcAddress(modulo, b"version_calculo\0".as_ptr());
        let escalar = GetProcAddress(modulo, b"escalar\0".as_ptr());
        if version.is_null() || escalar.is_null() {
            return Err("calculo.dll no tiene las funciones esperadas".into());
        }
        let version: FnVersion = std::mem::transmute(version);
        if version() != 1 {
            return Err("calculo.dll es de otra versión".into());
        }
        Ok(std::mem::transmute::<*mut c_void, FnEscalar>(escalar))
    }
}

trait AnchoNulo {
    fn encode_wide_nul(&self) -> Vec<u16>;
}

impl AnchoNulo for std::ffi::OsStr {
    fn encode_wide_nul(&self) -> Vec<u16> {
        use std::os::windows::ffi::OsStrExt;
        self.encode_wide().chain(Some(0)).collect()
    }
}

fn centrar() -> bool {
    // Lector mínimo, sin crates: busca `"centrar": true` en config.json.
    let texto = std::fs::read_to_string("config.json").unwrap_or_default();
    let compacto: String = texto.chars().filter(|c| !c.is_whitespace()).collect();
    compacto.contains("\"centrar\":true")
}

fn correr() -> Result<(), String> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() != 4 {
        return Err("uso: motor.exe <entrada.stl> <salida.stl> <escala>".into());
    }
    let factor: f32 = args[3].parse().map_err(|_| "la escala no es un número")?;
    if !factor.is_finite() || factor <= 0.0 {
        return Err("la escala tiene que ser mayor que 0".into());
    }
    let carpeta = carpeta_exe()?;
    let aviso = std::fs::read_to_string(carpeta.join("..").join("resources").join("aviso.txt"))
        .map_err(|e| format!("falta el recurso aviso.txt: {e}"))?;
    println!("{}", aviso.lines().next().unwrap_or(""));
    let escalar = cargar_calculo(&carpeta)?;
    println!("PROGRESO 10");

    let mut datos = std::fs::read(&args[1]).map_err(|e| format!("no se pudo leer la entrada: {e}"))?;
    if datos.len() < 84 {
        return Err("la entrada no es un STL binario".into());
    }
    let cantidad = u32::from_le_bytes([datos[80], datos[81], datos[82], datos[83]]);
    if cantidad > TOPE_TRIANGULOS || datos.len() as u64 != 84 + 50 * cantidad as u64 {
        return Err("la entrada no es un STL binario válido".into());
    }
    // Los 9 floats de vértices de cada triángulo (la normal no cambia al escalar con factor positivo).
    let mut vertices: Vec<f32> = Vec::with_capacity(cantidad as usize * 9);
    for t in 0..cantidad as usize {
        let base = 84 + 50 * t + 12;
        for k in 0..9 {
            let i = base + 4 * k;
            vertices.push(f32::from_le_bytes([datos[i], datos[i + 1], datos[i + 2], datos[i + 3]]));
        }
    }
    println!("PROGRESO 40");
    let (mut cx, mut cy, mut cz) = (0.0f32, 0.0f32, 0.0f32);
    if centrar() && !vertices.is_empty() {
        let (mut min, mut max) = ([f32::MAX; 3], [f32::MIN; 3]);
        for p in vertices.chunks_exact(3) {
            for e in 0..3 {
                min[e] = min[e].min(p[e]);
                max[e] = max[e].max(p[e]);
            }
        }
        (cx, cy, cz) = ((min[0] + max[0]) / 2.0, (min[1] + max[1]) / 2.0, (min[2] + max[2]) / 2.0);
    }
    unsafe { escalar(vertices.as_mut_ptr(), vertices.len() as u32, factor, cx, cy, cz) };
    println!("PROGRESO 80");
    for t in 0..cantidad as usize {
        let base = 84 + 50 * t + 12;
        for k in 0..9 {
            let i = base + 4 * k;
            datos[i..i + 4].copy_from_slice(&vertices[t * 9 + k].to_le_bytes());
        }
    }
    std::fs::write(&args[2], &datos).map_err(|e| format!("no se pudo escribir la salida: {e}"))?;
    println!("PROGRESO 100");
    println!("{cantidad} triángulos escalados x{factor}");
    Ok(())
}
