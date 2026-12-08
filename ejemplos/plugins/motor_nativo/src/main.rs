//! motor: motor de ejemplo para la SDK 2.0 de OmniCAD (Windows: `motor.exe`; Linux: `motor`).
//!
//! Uso: `motor <entrada.stl> <salida.stl> <escala>` o `motor unir_mallas a.stl b.stl union.stl solo_a.stl`.
//! - Carga su biblioteca (`calculo.dll` en Windows, `libcalculo.so` en Linux) desde su propia carpeta, por ruta
//!   completa (nunca por el orden de búsqueda).
//! - Lee su recurso `resources/aviso.txt` (en la carpeta de la versión instalada, junto a `engines/`).
//! - Lee `config.json` de la carpeta de trabajo (su carpeta actual): con `"centrar": true` escala alrededor del
//!   centro de la pieza; si no, alrededor del origen.
//! - Avisa el progreso con líneas `PROGRESO n` (0 a 100).
mod ciencia;
mod datos;

use std::path::{Path, PathBuf};
use std::process::ExitCode;

type FnEscalar = unsafe extern "system" fn(*mut f32, u32, f32, f32, f32, f32);
type FnVersion = unsafe extern "system" fn() -> u32;

#[cfg(windows)]
const BIBLIOTECA: &str = "calculo.dll";
#[cfg(unix)]
const BIBLIOTECA: &str = "libcalculo.so";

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
    // Si el núcleo no permite montar proc aislado, el lanzador da argv[0] absoluto.
    let exe = std::env::current_exe().or_else(|error| {
        std::env::args_os().next().map(PathBuf::from).filter(|p| p.is_absolute()).ok_or(error)
    }).map_err(|e| format!("no se sabe dónde está el motor: {e}"))?;
    Ok(exe.parent().ok_or("motor sin carpeta")?.to_path_buf())
}

fn cargar_calculo(carpeta: &Path) -> Result<FnEscalar, String> {
    unsafe {
        let modulo = sistema::abrir(&carpeta.join(BIBLIOTECA));
        if modulo.is_null() {
            return Err(format!("no se pudo cargar {BIBLIOTECA}"));
        }
        let version = sistema::simbolo(modulo, b"version_calculo\0");
        let escalar = sistema::simbolo(modulo, b"escalar\0");
        if version.is_null() || escalar.is_null() {
            return Err(format!("{BIBLIOTECA} no tiene las funciones esperadas"));
        }
        let version: FnVersion = std::mem::transmute(version);
        if version() != 1 {
            return Err(format!("{BIBLIOTECA} es de otra versión"));
        }
        Ok(std::mem::transmute::<*mut std::ffi::c_void, FnEscalar>(escalar))
    }
}

#[cfg(windows)]
mod sistema {
    use std::ffi::c_void;
    use std::path::Path;

    #[link(name = "kernel32")]
    extern "system" {
        fn LoadLibraryW(nombre: *const u16) -> *mut c_void;
        fn GetProcAddress(modulo: *mut c_void, nombre: *const u8) -> *mut c_void;
    }

    pub unsafe fn abrir(ruta: &Path) -> *mut c_void {
        use std::os::windows::ffi::OsStrExt;
        let ancho: Vec<u16> = ruta.as_os_str().encode_wide().chain(Some(0)).collect();
        LoadLibraryW(ancho.as_ptr())
    }

    pub unsafe fn simbolo(modulo: *mut c_void, nombre: &[u8]) -> *mut c_void {
        GetProcAddress(modulo, nombre.as_ptr())
    }
}

#[cfg(unix)]
mod sistema {
    use std::ffi::{c_char, c_int, c_void, CString};
    use std::path::Path;

    const RTLD_NOW: c_int = 2;

    #[link(name = "dl")]
    extern "C" {
        fn dlopen(ruta: *const c_char, modo: c_int) -> *mut c_void;
        fn dlsym(modulo: *mut c_void, nombre: *const c_char) -> *mut c_void;
    }

    pub unsafe fn abrir(ruta: &Path) -> *mut c_void {
        use std::os::unix::ffi::OsStrExt;
        match CString::new(ruta.as_os_str().as_bytes()) {
            Ok(texto) => dlopen(texto.as_ptr(), RTLD_NOW),
            Err(_) => std::ptr::null_mut(),
        }
    }

    pub unsafe fn simbolo(modulo: *mut c_void, nombre: &[u8]) -> *mut c_void {
        dlsym(modulo, nombre.as_ptr().cast())
    }
}

fn centrar() -> bool {
    // Lector mínimo, sin crates: busca `"centrar": true` en config.json.
    let texto = std::fs::read_to_string("config.json").unwrap_or_default();
    let compacto: String = texto.chars().filter(|c| !c.is_whitespace()).collect();
    compacto.contains("\"centrar\":true")
}

// El ejemplo concatena triángulos; no calcula una unión booleana.
fn leer_malla(ruta: &str) -> Result<(Vec<u8>, u32), String> {
    let tope = 84 + 50 * 2_000_000u64;
    let largo = std::fs::metadata(ruta).map_err(|e| e.to_string())?.len();
    if !(84..=tope).contains(&largo) {
        return Err("tamaño STL inválido".into());
    }
    let datos = std::fs::read(ruta).map_err(|e| e.to_string())?;
    if datos.len() < 84 {
        return Err("STL truncado".into());
    }
    let cantidad = u32::from_le_bytes(datos[80..84].try_into().map_err(|_| "cabecera STL inválida")?);
    if cantidad == 0 || cantidad > 2_000_000 || datos.len() as u64 != 84 + 50 * cantidad as u64 {
        return Err("STL binario inválido".into());
    }
    Ok((datos, cantidad))
}

fn unir_mallas(args: &[String]) -> Result<(), String> {
    use std::io::Write;

    if args.len() != 6 {
        return Err("uso: motor unir_mallas a.stl b.stl union.stl solo_a.stl".into());
    }
    let (a, na) = leer_malla(&args[2])?;
    let (b, nb) = leer_malla(&args[3])?;
    let cantidad = na + nb;
    if cantidad > 2_000_000 {
        return Err("la unión supera el tope de triángulos".into());
    }
    println!("PROGRESO 40");
    let mut union = std::fs::File::create(&args[4]).map_err(|e| e.to_string())?;
    union.write_all(&a[..80]).map_err(|e| e.to_string())?;
    union.write_all(&cantidad.to_le_bytes()).map_err(|e| e.to_string())?;
    union.write_all(&a[84..]).map_err(|e| e.to_string())?;
    union.write_all(&b[84..]).map_err(|e| e.to_string())?;
    std::fs::write(&args[5], &a).map_err(|e| e.to_string())?;
    println!("PROGRESO 100");
    Ok(())
}

#[cfg(unix)]
fn prueba_aislamiento(args: &[String]) -> Result<(), String> {
    use std::fs::{File, OpenOptions};
    use std::net::TcpListener;
    use std::os::unix::net::UnixListener;

    if args.len() != 3 && args.len() != 4 {
        return Err("uso: motor aislamiento informe.json".into());
    }
    // El cuarto argumento solo se usa en la prueba del anfitrión con un archivo sintético.
    let ajeno = args.get(3).map(String::as_str).unwrap_or("/etc/passwd");
    let archivo = File::open(ajeno).is_err();
    let red4 = TcpListener::bind("127.0.0.1:0").is_err();
    let red6 = TcpListener::bind("[::1]:0").is_err();
    let unix = UnixListener::bind("prueba.sock").is_err();
    let recurso = carpeta_exe()?.join("..").join("resources").join("aviso.txt");
    let lectura = File::open(&recurso).is_ok();
    let escritura = OpenOptions::new().write(true).open(&recurso).is_err();
    let ok = archivo && red4 && red6 && unix && lectura && escritura;
    let informe = format!(
        r#"{{"ok":{ok},"archivo_bloqueado":{archivo},"ipv4_bloqueado":{red4},"ipv6_bloqueado":{red6},"unix_bloqueado":{unix},"paquete_leible":{lectura},"paquete_no_escribible":{escritura}}}"#
    );
    std::fs::write(&args[2], informe).map_err(|e| e.to_string())?;
    Ok(())
}

fn autoprueba(args: &[String]) -> Result<(), String> {
    if args.len() != 3 {
        return Err("uso: motor autoprueba report.json".into());
    }
    let informe = match carpeta_exe().and_then(|carpeta| cargar_calculo(&carpeta)) {
        Ok(escalar) => {
            let mut punto = [1.0f32, 2.0, 3.0];
            unsafe { escalar(punto.as_mut_ptr(), 3, 2.0, 0.0, 0.0, 0.0) };
            if punto == [2.0, 4.0, 6.0] {
                r#"{"ok":true,"checks":[{"name":"biblioteca","ok":true,"message":"Versión 1"},{"name":"calculo","ok":true,"message":"Punto [2,4,6]"}]}"#
            } else {
                r#"{"ok":false,"checks":[{"name":"biblioteca","ok":true,"message":"Versión 1"},{"name":"calculo","ok":false,"message":"Escalado incorrecto"}]}"#
            }
        }
        Err(error) => {
            println!("ERROR {error}");
            r#"{"ok":false,"checks":[{"name":"biblioteca","ok":false,"message":"Biblioteca no disponible"}]}"#
        }
    };
    std::fs::write(&args[2], informe).map_err(|e| e.to_string())?;
    Ok(())
}

#[cfg(not(unix))]
fn prueba_aislamiento(_args: &[String]) -> Result<(), String> {
    Err("No disponible: AppContainer sin verificar".into())
}

fn correr() -> Result<(), String> {
    let args: Vec<String> = std::env::args().collect();
    match args.get(1).map(String::as_str) {
        Some("aislamiento") => return prueba_aislamiento(&args),
        Some("autoprueba") => return autoprueba(&args),
        Some("campo_altura") => return ciencia::campo_altura(&args),
        Some("espiral") => return ciencia::espiral(&args),
        Some("estadisticas") => return datos::estadisticas(&args),
        Some("escalar_parametros") => return datos::escalar_parametros(&args),
        _ => {}
    }
    if args.get(1).map(String::as_str) == Some("unir_mallas") {
        return unir_mallas(&args);
    }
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
