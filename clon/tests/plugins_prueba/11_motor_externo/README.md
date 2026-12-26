# 11 · Extrusión torcida con motor externo (SDK 1.15)

Dos piezas que se instalan por separado (o **un solo paquete**: `python empaquetar.py rust motor_torsion.omplugin
--con-tarjeta` suma la tarjeta y las asas al manifiesto del `.omplugin`, SDK 1.28, y no hace falta el `.whl`):

| Pieza | Qué es | Dónde |
|---|---|---|
| La tarjeta | plugin Python (`.whl`): campos, asas y botón | `tarjeta/` |
| El motor | paquete nativo (`.omplugin`) llamado `motor_torsion` | `rust/` o `python/` (elegí uno) |

El motor en Rust y el de Python leen el mismo pedido y devuelven la misma malla. La tarjeta no se entera.
Protocolo: [docs/plugins/README.md](../../../../docs/plugins/README.md) › «Motor externo».

## Probarlo con Rust

Desde `rust/`:

```
cargo build --release --offline
```

Desde esta carpeta:

```
python empaquetar.py rust motor_torsion.omplugin
```

En OmniCAD: **Archivo › Administrar plugins** › instalar `motor_torsion.omplugin` y autorizarlo. Después instalá la tarjeta
(empaquetá la carpeta `tarjeta/` como en los demás ejemplos). Dibujá un rectángulo, terminá el boceto y usá
**SÓLIDO › CREAR › Extrusión torcida**.

## Probarlo con Python

Hace falta un CPython embebible (Windows) o relocatable (Linux), una clave P-256 y `cryptography`
(lo mismo que [python_externo](../python_externo/README.md)):

```
python empaquetar.py python motor_torsion.omplugin --runtime CPYTHON --licencia CPYTHON/LICENSE.txt --version 3.13.14 --clave clave.pem --publicador "Tu nombre"
```

Los dos paquetes se llaman igual: desinstalá uno antes de instalar el otro.
