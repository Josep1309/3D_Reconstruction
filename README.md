# Reconstrucción 3D por proyección de franjas (phase shifting + código Gray)

Sistema cámara–proyector que reconstruye la forma 3D de un objeto. Un proyector proyecta franjas
desplazadas y código Gray, y una cámara **FLIR Blackfly S** sincronizada las captura. Luego se
calcula la fase, se desenvuelve con el código Gray, se obtienen las coordenadas del proyector y se
triangula cada píxel con la calibración estéreo cámara–proyector.

Dos montajes, cada uno con su calibración y sus patrones:

- **HDMI** (de uso normal): proyector **Dell M318WL** (1280×800) como segunda pantalla; el VSYNC
  dispara la cámara a 60 Hz. Franjas binarias o sinusoidales.
- **LightCrafter**: **TI DLP LightCrafter 4500** con la secuencia en su memoria y un **Arduino**
  que dispara proyector y cámara a 20 Hz.

Adaptación a Python de los scripts de MATLAB de `recursos/Matlab_Codes/Codes/`.

**📖 La documentación completa está en [`docs/MANUAL.md`](docs/MANUAL.md)**: teoría, uso, cada etapa,
funciones principales, diagnóstico y correspondencia con el MATLAB.

## Instalación en otro computador

Funciona en **Linux** y **Windows 10/11** (64 bits). Paso a paso y problemas frecuentes: §20 del
manual (Windows en §20.9, cámara en §20.3).

**Linux:**

```bash
git clone https://github.com/Josep1309/3D_Reconstruction.git Tesis && cd Tesis
./instalar.sh --montaje hdmi_dell              # entorno + dependencias + patrones + verificación
./instalar.sh --pyspin <spinnaker_python…whl>  # para capturar (requiere el Spinnaker SDK)
./instalar.sh --udev                           # solo LightCrafter: usarlo sin sudo
.env/bin/python verificar.py                   # dice qué falta y dónde buscar la solución
```

**Windows** (en una consola `cmd`, dentro de la carpeta):

```bat
git clone https://github.com/Josep1309/3D_Reconstruction.git Tesis
cd Tesis
instalar.bat -Montaje hdmi_dell -PySpin C:\ruta\spinnaker_python-…-cp310-cp310-win_amd64.whl
verificar.bat
```

`instalar.bat` ofrece instalar Python 3.10 si falta y crea el acceso directo **«Reconstrucción
3D»** en el escritorio. Los dos instaladores se pueden repetir: omiten lo que ya está hecho.

Los datos (`datos/`) no van en git: cópialos aparte si los necesitas (§20.6). La calibración sí
viaja con el código (`calibraciones/`, una por montaje).

## Uso

**Interfaz web** (control de todo el proceso, vista en vivo, nube de puntos 3D y mediciones):

```bash
.env/bin/python interfaz/servidor.py      # Linux; abre http://127.0.0.1:8000
iniciar_interfaz.bat                      # Windows (o el acceso directo del escritorio)
```

Tiene un *modo demo* con cámara simulada para probarla sin el montaje (§19 del manual).

**Por script:** `.env/bin/python pipeline.py`. Se configura editando la cabecera de `pipeline.py`
(qué etapas correr) y `datos_sistema/configuracion.py` (parámetros físicos y umbrales).

| Quiero… | Etapas en `True` en `pipeline.py` |
|---|---|
| Medir objetos (sistema ya calibrado) | `captura`, `organizar`, `fase_relativa`, `fase_absoluta`, `reconstruccion`, `visualizacion` |
| Recalibrar | Lo mismo con `CAPTURA_CATEGORIA = "patron"` (12–16 poses) y además `calibracion` |
| Procesar capturas copiadas a `datos/capturas/` | `organizar` → `reconstruccion` |
| Ver resultados ya calculados | `visualizacion` |

## Estado actual (montaje HDMI, 3-dic-2026)

- Calibración en uso: 16 poses del patrón, 2 coeficientes de distorsión (k1, k2), RMS estéreo
  **0.59 px**.
- Planitud del plano de referencia en el HDMI: 0.31–0.35 mm con la sesión del 26-nov y 0.64 mm con
  la calibración de 8 poses del 3-dic; falta medirla con la de 16 poses.
- Pendiente físico: medir el tamaño real del tablero (hoy hay ~1 % de incertidumbre de escala).
