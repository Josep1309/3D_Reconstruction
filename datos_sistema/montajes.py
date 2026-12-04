"""Elegir el montaje (proyector y forma de disparo) y guardar sus datos medidos.

El montaje en uso se guarda en <DATOS>/montaje.json; `configuracion.py` lo lee al importarse (cada
etapa del pipeline corre en un proceso nuevo, y el servidor web se reinicia al cambiarlo). Ver
MONTAJES en configuracion.py.
"""

from __future__ import annotations

import json

from datos_sistema import configuracion as cfg

RUTA = cfg.DATOS / "montaje.json"


def leer() -> dict:
    try:
        datos = json.loads(RUTA.read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def listar() -> list[dict]:
    return [{"id": k, "nombre": v["nombre"], "proyeccion": v["proyeccion"], "disparo": v["disparo"]}
            for k, v in cfg.MONTAJES.items()]


def info() -> dict:
    """El montaje en uso, para la interfaz."""
    return {"id": cfg.MONTAJE, **{k: cfg.MONTAJE_INFO[k] for k in ("nombre", "proyeccion", "disparo")},
            "proyector": [cfg.PROYECTOR_ANCHO, cfg.PROYECTOR_ALTO], "bits_gray": cfg.N_BITS_GRAY,
            "imagenes_por_ciclo": cfg.IMAGENES_POR_CICLO, "latencia_cuadros": cfg.HDMI_LATENCIA_CUADROS,
            "medido": leer().get("medido", {}).get(cfg.MONTAJE), **franjas()}


def franjas() -> dict:
    """Tipo de franja y gamma del montaje en uso, leídos del archivo (pueden cambiar sin reiniciar)."""
    if cfg.MONTAJE_INFO["proyeccion"] != "hdmi":
        return {"franjas": "binarias", "gamma": 1.0}
    datos = leer()
    tipo = datos.get("franjas", {}).get(cfg.MONTAJE, "binarias")
    return {"franjas": tipo if tipo in ("binarias", "sinusoidales") else "binarias",
            "gamma": float(datos.get("gamma", {}).get(cfg.MONTAJE, 1.0))}


def fijar_franjas(tipo: str, gamma: float = 1.0) -> dict:
    """Elige la forma de las franjas del montaje HDMI en uso. Los patrones de cada forma van en su
    carpeta y la captura los genera si faltan. Cada etapa del pipeline lee esto al empezar."""
    from datos_sistema import sesiones

    if cfg.MONTAJE_INFO["proyeccion"] != "hdmi":
        raise ValueError("el LightCrafter solo proyecta franjas binarias (DMD de 1 bit)")
    if tipo not in ("binarias", "sinusoidales"):
        raise ValueError(f"tipo de franja desconocido: {tipo}")
    gamma = float(gamma)
    if not 0.3 <= gamma <= 4.0:
        raise ValueError("la gamma debe estar entre 0.3 y 4")
    datos = leer()
    datos.setdefault("franjas", {})[cfg.MONTAJE] = tipo
    datos.setdefault("gamma", {})[cfg.MONTAJE] = round(gamma, 2)
    sesiones.escribir_json(RUTA, datos)
    return franjas()


def fijar(montaje: str) -> None:
    from datos_sistema import sesiones

    if montaje not in cfg.MONTAJES:
        raise ValueError(f"montaje desconocido: {montaje}")
    sesiones.escribir_json(RUTA, {**leer(), "montaje": montaje})


def guardar_latencia(resultado: dict) -> None:
    """Guarda la latencia medida del proyector del montaje en uso (la usa la captura)."""
    from datos_sistema import sesiones

    datos = leer()
    datos.setdefault("latencia_cuadros", {})[cfg.MONTAJE] = int(resultado["recomendada"])
    datos.setdefault("medido", {})[cfg.MONTAJE] = resultado
    sesiones.escribir_json(RUTA, datos)
