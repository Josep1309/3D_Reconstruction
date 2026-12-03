"""Procesos de captura, configuración vigente y control de calidad de la calibración."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from procesamiento import calibracion_estereo as ce
from datos_sistema import configuracion as cfg
from datos_sistema import sesiones

T0 = datetime(2026, 11, 24, 10, 0, 0)


def _crear(cat: str, minutos: float, pose: int | None, manifiesto: list) -> str:
    nombre = (T0 + timedelta(minutes=minutos)).strftime("%Y%m%d_%H%M%S")
    (cfg.DIR_CAPTURAS / cat / nombre).mkdir(parents=True, exist_ok=True)
    if pose is not None:
        manifiesto.append({"categoria": cat, "pose": pose, "fuente": f"capturas/{cat}/{nombre}", "firma": nombre,
                           "segmento": 0})
    return f"{cat}/{nombre}"


@pytest.fixture()
def datos():
    """Dos montajes: patrón+plano (10:00) y, 2 h después, patrón+objeto (12:00) + objeto suelto."""
    import shutil

    for d in (cfg.DIR_CAPTURAS, cfg.DIR_ORDENADAS):
        shutil.rmtree(d, ignore_errors=True)
    sesiones.REGISTRO.unlink(missing_ok=True)
    sesiones.ELEGIDA.unlink(missing_ok=True)
    man: list = []
    _crear("patron", 0, 0, man)
    _crear("patron", 1, 1, man)
    _crear("patron", 6, 2, man)    # pausa de 5 min, pero sigue el patrón: mismo proceso
    _crear("plano", 7, 0, man)
    _crear("patron", 120, 3, man)
    _crear("objeto", 121, 0, man)
    _crear("objeto", 300, 1, man)  # medido mucho después, sin recalibrar
    _crear("plano", 122, None, man)  # captura que no se organizó
    cfg.DIR_ORDENADAS.mkdir(parents=True, exist_ok=True)
    (cfg.DIR_ORDENADAS / "manifiesto.json").write_text(json.dumps({"version": 1, "poses": man}))
    sesiones._cache.clear()
    yield
    sesiones.ELEGIDA.unlink(missing_ok=True)


def test_procesos_y_configuraciones(datos):
    lista = sesiones.procesos()
    assert [p["patron"] for p in lista] == [True, True, False]
    assert len(lista[0]["items"]) == 4  # la pausa de 5 min en el patrón no parte el proceso
    assert sesiones.configuraciones(lista) == [(0, 1), (1, 3)]


def test_vigente_es_la_ultima_y_se_puede_elegir(datos):
    conf = sesiones.configuracion_vigente()
    assert conf["auto"] and conf["poses"]["patron"] == {"pose_03"}
    assert conf["poses"]["objeto"] == {"pose_00", "pose_01"}
    primera = sesiones.procesos()[0]["id"]
    sesiones.fijar_configuracion(primera)
    conf = sesiones.configuracion_vigente()
    assert not conf["auto"] and conf["poses"]["patron"] == {"pose_00", "pose_01", "pose_02"}
    assert conf["poses"]["objeto"] == set()
    sesiones.fijar_configuracion(None)
    assert sesiones.configuracion_vigente()["auto"]


def test_registrar_proceso_con_patron_vuelve_a_la_ultima(datos):
    sesiones.fijar_configuracion(sesiones.procesos()[0]["id"])
    nueva = _crear("patron", 400, None, [])
    sesiones.registrar_proceso([cfg.DIR_CAPTURAS / nueva], [("patron", 1)])
    assert not sesiones.ELEGIDA.exists()
    assert sesiones.leer_registro()[-1]["carpetas"] == [nueva]


def _resumen(**cambios) -> dict:
    base = {"rms_stereo_indep_px": 0.6, "rms_cam_px": 0.55, "rms_proj_px": 0.5, "poses": [f"pose_{i:02d}" for i in range(7)],
            "cobertura_up_px": [200, 760], "cobertura_vp_px": [170, 1070]}
    return {**base, **cambios}


def test_control_calidad_aprueba_una_buena():
    assert ce.control_calidad(_resumen()) == []


@pytest.mark.parametrize("cambios, texto", [
    ({"rms_stereo_indep_px": 12.8}, "RMS estéreo"),          # poses de dos montajes (caso real)
    ({"poses": ["pose_00", "pose_01", "pose_02"]}, "poses"),
    ({"cobertura_up_px": [400, 600]}, "ancho"),
])
def test_control_calidad_rechaza(cambios, texto):
    motivos = ce.control_calidad(_resumen(**cambios))
    assert motivos and any(texto in m for m in motivos)


def test_pipeline_no_reconstruye_con_calibracion_rechazada(monkeypatch):
    import pipeline

    monkeypatch.setattr(ce, "ejecutar_calibracion_estereo", lambda *a, **k: {"en_uso": False})
    monkeypatch.setitem(pipeline.ETAPAS, "reconstruccion", True)
    with pytest.raises(RuntimeError, match="control de calidad"):
        pipeline.etapa_calibracion()
    monkeypatch.setattr(ce, "ejecutar_calibracion_estereo", lambda *a, **k: {"en_uso": True})
    pipeline.etapa_calibracion()  # aprobada: sigue sin error


def test_ajustes_de_la_interfaz(monkeypatch):
    import ejecutor

    for clave in ("PATRON_DISTANCIA_MM", "GAMMA_TH", "SALTO_MAX_MM", "MED_FILT"):
        monkeypatch.setattr(cfg, clave, getattr(cfg, clave))  # se restauran al terminar
    cambios = ejecutor.aplicar_ajustes({"PATRON_DX_MM": 15.0588, "PATRON_DY_MM": 14.909, "GAMMA_TH": None,
                                        "SALTO_MAX_MM": 7, "MED_FILT": 3.0})
    assert cfg.PATRON_DISTANCIA_MM == (15.0588, 14.909)
    assert cfg.GAMMA_TH == 0.0 and cfg.SALTO_MAX_MM == 7.0 and cfg.MED_FILT == 3 and isinstance(cfg.MED_FILT, int)
    assert any("GAMMA_TH=desactivado" in c for c in cambios)


def test_ajustes_guardados_y_firmas(tmp_path):
    from datos_sistema import ajustes

    ruta = tmp_path / "ajustes.json"
    ajustes.guardar({"efectivos": {"SUAVIZADO_FASE_PX": None, "GAMMA_TH": 0.2, "MED_FILT": 3}}, ruta)
    efectivos = ajustes.leer(ruta)["efectivos"]
    v = ajustes.valores(efectivos)
    assert v["SUAVIZADO_FASE_PX"] == 0.0 and v["GAMMA_TH"] == 0.2 and v["MED_FILT"] == 3
    rel, absoluta = ajustes.firmas_esperadas(efectivos)
    por_defecto = ajustes.firmas_esperadas({})
    assert rel != por_defecto[0] and absoluta != por_defecto[1]
    assert "γX≥0.2" in ajustes.describir_firma(absoluta)


def test_seleccion_manual_de_poses(datos):
    # Patrón de la primera sesión + objeto medido mucho después: no forman una configuración por procesos
    sesiones.fijar_seleccion({"patron": ["pose_00", "pose_02"], "objeto": ["pose_01"]})
    conf = sesiones.configuracion_vigente()
    assert conf["manual"] and conf["poses"]["patron"] == {"pose_00", "pose_02"}
    assert conf["poses"]["objeto"] == {"pose_01"} and conf["poses"]["plano"] == set()
    assert sesiones.poses_vigentes("patron") == {"pose_00", "pose_02"}
    assert "selección manual" in sesiones.resumen_texto()
    sesiones.fijar_configuracion(None)
    assert not sesiones.configuracion_vigente().get("manual")
    with pytest.raises(ValueError):
        sesiones.fijar_seleccion({"patron": []})


def _fijar_en(minutos: float) -> None:
    """Simula que la configuración se eligió en T0 + minutos."""
    datos = json.loads(sesiones.ELEGIDA.read_text())
    datos["fijada"] = (T0 + timedelta(minutes=minutos)).isoformat()
    sesiones.ELEGIDA.write_text(json.dumps(datos))
    sesiones._cache.clear()


def test_capturas_nuevas_se_suman_a_la_seleccion(datos):
    """Con una selección manual, un objeto capturado después aparece solo (sin recalibrar)."""
    sesiones.fijar_seleccion({"patron": ["pose_00", "pose_01"], "plano": ["pose_00"]})
    _fijar_en(200)  # se eligió entre el objeto de las 12:01 y el de las 15:00
    v = sesiones.configuracion_vigente()
    assert v["poses"]["objeto"] == {"pose_01"}           # el posterior, sí; el anterior, no
    assert v["poses"]["patron"] == {"pose_00", "pose_01"}  # la calibración no cambia
    assert v["nuevas"] == 1


def test_capturas_nuevas_se_suman_al_proceso_elegido(datos):
    primera = sesiones.procesos()[0]["id"]
    sesiones.fijar_configuracion(primera)
    _fijar_en(200)
    v = sesiones.configuracion_vigente()
    assert "pose_01" in v["poses"]["objeto"] and "pose_00" not in v["poses"]["objeto"]
    assert v["poses"]["patron"] == {"pose_00", "pose_01", "pose_02"}


def test_exportar_parametros_de_calibracion(tmp_path):
    """Formato SL_TSC: solo cámara y proyector; tamaños [alto, ancho]; k3 solo si no es 0."""
    import numpy as np

    z = {"Ac": np.eye(3) * 2, "Ap": np.eye(3) * 3, "dist_cam": np.array([0.1, 0.2, 0.3, 0.4, 0.0]),
         "dist_proj": np.array([1.0, 2.0, 3.0, 4.0, 5.0]), "R": np.eye(3), "T": np.array([[3.0], [4.0], [0.0]]),
         "cam_size_wh": [1280, 960], "proj_size_wh": [1280, 800]}
    historial = tmp_path / "historial" / "20260101_120000"
    historial.mkdir(parents=True)
    for carpeta in (tmp_path, historial):
        np.savez(carpeta / "Estereo_TSC_0_2.npz", **z)
    for ident in (None, "20260101_120000"):
        d = ce.exportar_parametros(ident, tmp_path, "independiente")
        json.dumps(d, allow_nan=False)
        assert set(d) == {"camera", "projector"}
        assert set(d["camera"]) == {"K", "radial_distortion", "tangential_distortion", "image_size"}
        assert d["camera"]["image_size"] == [960, 1280] and d["projector"]["image_size"] == [800, 1280]
        assert d["camera"]["radial_distortion"] == [0.1, 0.2] and d["camera"]["tangential_distortion"] == [0.3, 0.4]
        assert d["projector"]["radial_distortion"] == [1.0, 2.0, 5.0]
        assert d["camera"]["K"][0][0] == 2 and d["projector"]["R"][1][1] == 1 and d["projector"]["t"] == [3.0, 4.0, 0.0]
    with pytest.raises(FileNotFoundError):  # sin la variante conjunta
        ce.exportar_parametros(None, tmp_path, "conjunta")
    for malo in ("../x", ".oculto", "a/b"):
        with pytest.raises(ValueError):
            ce.exportar_parametros(malo, tmp_path)
    with pytest.raises(FileNotFoundError):
        ce.exportar_parametros("no_existe", tmp_path)


def _calibracion_falsa(carpeta, cam=(cfg.CAM_ANCHO, cfg.CAM_ALTO), proj=(cfg.PROYECTOR_ANCHO, cfg.PROYECTOR_ALTO),
                       fecha="2026-01-01T12:00:00", desfase=0.0):
    import numpy as np

    carpeta.mkdir(parents=True, exist_ok=True)
    np.savez(carpeta / "Estereo_TSC_0_2.npz", Ac=np.eye(3) * (2 + desfase), Ap=np.eye(3) * 3, dist_cam=np.zeros(5),
             dist_proj=np.zeros(5), R=np.eye(3), T=np.array([[3.0], [4.0], [0.0]]), cam_size_wh=list(cam),
             proj_size_wh=list(proj), fringe_pitch=cfg.PERIODO, rms_stereo=0.5, rms_cam=0.4, rms_proj=0.4)
    (carpeta / "Estereo_TSC_0_2.json").write_text(json.dumps(
        {"fecha": fecha, "poses": ["pose_00"], "rms_stereo_indep_px": 0.5}), encoding="utf-8")


def test_paquete_de_calibracion_entre_equipos(tmp_path):
    """Exportar en un equipo e importar en otro: llega al historial, se puede poner en uso, no se
    duplica, y se rechaza si es de otro montaje."""
    import io
    import zipfile

    origen, destino = tmp_path / "origen", tmp_path / "destino"
    _calibracion_falsa(origen / "historial" / "20260101_120000")
    ce.activar_calibracion("20260101_120000", origen)
    contenido, nombre = ce.exportar_paquete(None, origen)  # la en uso: con el nombre de su copia del historial
    assert nombre == f"calibracion_{cfg.MONTAJE}_20260101_120000.zip"
    with zipfile.ZipFile(io.BytesIO(contenido)) as zf:
        assert set(zf.namelist()) == {ce.PAQUETE_INFO, "Estereo_TSC_0_2.npz", "Estereo_TSC_0_2.json"}
        assert json.loads(zf.read(ce.PAQUETE_INFO))["montaje"] == cfg.MONTAJE

    # equipo nuevo, sin calibraciones: queda en el historial y, al activarla, en uso
    c = ce.importar_paquete(contenido, destino, archivo=nombre)
    assert c["id"] == "20260101_120000_importada" and not c["ya_existia"] and not c["activa"]
    assert c["importada"]["archivo"] == nombre and c["poses"] == ["pose_00"]
    assert not (destino / "Estereo_TSC_0_2.npz").exists()
    c = ce.importar_paquete(contenido, destino, activar=True)  # la segunda vez no se duplica
    assert c["ya_existia"] and c["activa"] and len(ce.listar_calibraciones(destino)) == 1
    assert (destino / "Estereo_TSC_0_2.npz").read_bytes() == (origen / "Estereo_TSC_0_2.npz").read_bytes()
    # sus poses no están en este equipo: la configuración vigente no se toca
    assert "importada" in ce.usar_configuracion_de(c)

    # un .zip hecho a mano con la carpeta de calibración (sin paquete_calibracion.json) también sirve
    _calibracion_falsa(tmp_path / "a_mano" / "calib", desfase=1, fecha="2026-02-02T08:00:00")
    zip_mano = io.BytesIO()
    with zipfile.ZipFile(zip_mano, "w") as zf:
        for f in (tmp_path / "a_mano" / "calib").iterdir():
            zf.write(f, f"calib/{f.name}")
    c = ce.importar_paquete(zip_mano.getvalue(), destino)
    assert c["id"] == "20260202_080000_importada" and len(ce.listar_calibraciones(destino)) == 2

    # rechazos: otro montaje, otra resolución, algo que no es una calibración
    otro = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(contenido)) as zf, zipfile.ZipFile(otro, "w") as zo:
        for n in zf.namelist():
            datos = zf.read(n)
            if n == ce.PAQUETE_INFO:
                datos = json.dumps({**json.loads(datos), "montaje": "otro", "montaje_nombre": "Otro"}).encode()
            zo.writestr(n, datos)
    with pytest.raises(ValueError, match="montaje"):
        ce.importar_paquete(otro.getvalue(), destino)
    _calibracion_falsa(tmp_path / "chica", proj=(640, 480))
    chica = io.BytesIO()
    with zipfile.ZipFile(chica, "w") as zf:
        zf.write(tmp_path / "chica" / "Estereo_TSC_0_2.npz", "Estereo_TSC_0_2.npz")
    with pytest.raises(ValueError, match="640×480"):
        ce.importar_paquete(chica.getvalue(), destino)
    for malo in (b"no es un zip", _zip_con({"leeme.txt": b"hola"}), _zip_con({"Estereo_TSC_0_2.npz": b"roto"})):
        with pytest.raises(ValueError):
            ce.importar_paquete(malo, destino)
    assert len(ce.listar_calibraciones(destino)) == 2
    assert not list((destino / "historial").glob("*.tmp"))


def _zip_con(archivos: dict) -> bytes:
    import io
    import zipfile

    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as zf:
        for nombre, datos in archivos.items():
            zf.writestr(nombre, datos)
    return salida.getvalue()


def test_flags_de_distorsion():
    import cv2

    assert ce.flags_distorsion(2) == cv2.CALIB_FIX_K3 | cv2.CALIB_ZERO_TANGENT_DIST
    assert ce.flags_distorsion(4) == cv2.CALIB_FIX_K3
    assert ce.flags_distorsion(5) == 0
    assert ce.flags_distorsion() == ce.flags_distorsion(cfg.CALIB_COEF_DISTORSION)
    with pytest.raises(ValueError):
        ce.flags_distorsion(3)
