"""Formas ideales: superficies sintéticas «vistas» por una cámara (mapas X, Y, Z organizados)."""

from __future__ import annotations

import numpy as np
import pytest

from procesamiento import formas

F, ALTO, ANCHO = 2400.0, 480, 640


def _rayos():
    v, u = np.mgrid[0:ALTO, 0:ANCHO].astype(np.float64)
    r = np.dstack([(u - ANCHO / 2) / F, (v - ALTO / 2) / F, np.ones_like(u)])
    return r / np.linalg.norm(r, axis=2, keepdims=True)


def _mapas(t, ruido=0.0, semilla=0):
    """t = distancia a lo largo de cada rayo (inf = no toca)."""
    r = _rayos()
    m = np.isfinite(t)
    P = r * np.where(m, t, 0)[..., None]
    if ruido:
        P += np.random.default_rng(semilla).normal(0, ruido, P.shape)
    return P[..., 0], P[..., 1], P[..., 2], m


def _esfera(c, R):
    r = _rayos()
    b = r @ c
    disc = b ** 2 - (c @ c - R ** 2)
    return np.where(disc > 0, b - np.sqrt(np.maximum(disc, 0)), np.inf)


def _cilindro(p0, a, R):
    r = _rayos()
    a = a / np.linalg.norm(a)
    rp = r - (r @ a)[..., None] * a
    w = -p0 - (-p0 @ a) * a
    A = (rp * rp).sum(2)
    B = 2 * (rp @ w)
    C = w @ w - R ** 2
    disc = B ** 2 - 4 * A * C
    t = np.where(disc > 0, (-B - np.sqrt(np.maximum(disc, 0))) / (2 * A), np.inf)
    with np.errstate(invalid="ignore"):
        alt = (r * np.where(np.isfinite(t), t, 0)[..., None] - p0) @ a  # cilindro finito: ±40 mm
    return np.where(np.abs(alt) < 40, t, np.inf)


def _caja(c, Rm, lados):
    r = _rayos()
    d = r @ Rm.T            # rayo en el sistema de la caja
    o = -(Rm @ c)           # origen (cámara) en el sistema de la caja
    h = np.array(lados) / 2
    with np.errstate(divide="ignore", invalid="ignore"):
        t1, t2 = (-h - o) / d, (h - o) / d
    tmin = np.nanmax(np.minimum(t1, t2), axis=2)
    tmax = np.nanmin(np.maximum(t1, t2), axis=2)
    return np.where((tmax >= tmin) & (tmin > 0), tmin, np.inf)


def test_plano_inclinado():
    n = np.array([0.2, -0.1, -1.0])
    n /= np.linalg.norm(n)
    p0 = np.array([0, 0, 450.0])
    r = _rayos()
    t = (p0 @ n) / (r @ n)
    X, Y, Z, m = _mapas(t, ruido=0.05)
    res = formas.comparar(X, Y, Z, m, "plano", principal=False)
    assert res["estadisticas"]["rms_mm"] == pytest.approx(0.05, rel=0.15)
    assert abs(abs(np.dot(res["parametros"]["normal"], n)) - 1) < 1e-4
    assert abs(res["estadisticas"]["media_mm"]) < 0.01


@pytest.mark.parametrize("nominal", [None, 60.0, 62.0])
def test_esfera(nominal):
    X, Y, Z, m = _mapas(_esfera(np.array([5, -3, 420.0]), 30.0), ruido=0.03)
    res = formas.comparar(X, Y, Z, m, "esfera", nominal={"diametro": nominal}, principal=False)
    est = res["estadisticas"]
    if nominal in (None, 60.0):  # forma perfecta: solo el ruido
        assert res["parametros"]["diametro_mm"] == pytest.approx(60.0, abs=0.05)
        assert est["rms_mm"] < 0.05
    else:
        # diámetro nominal 2 mm mayor: desde una vista el centro se aleja y el casquete encaja casi
        # igual, pero queda error de forma (RMS ~0.3 mm, PV ~1.1 mm), no atípicos
        assert res["parametros"]["diametro_mm"] == 62.0
        assert est["rms_mm"] > 0.2 and est["pv_mm"] > 0.8 and res["atipicos"] < 0.01 * res["usados"]


def test_cilindro():
    a = np.array([1.0, 0.3, 0.1])
    X, Y, Z, m = _mapas(_cilindro(np.array([0, 0, 430.0]), a, 20.0), ruido=0.03)
    res = formas.comparar(X, Y, Z, m, "cilindro", principal=False)
    assert res["parametros"]["diametro_mm"] == pytest.approx(40.0, abs=0.1)
    assert abs(abs(np.dot(res["parametros"]["eje"], a / np.linalg.norm(a))) - 1) < 1e-3
    assert res["estadisticas"]["rms_mm"] < 0.05


def test_caja():
    ang = np.radians([25, 35, 10])
    cx, sx, cy, sy, cz, sz = np.cos(ang[0]), np.sin(ang[0]), np.cos(ang[1]), np.sin(ang[1]), np.cos(ang[2]), np.sin(ang[2])
    Rm = (np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
          @ np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]))
    X, Y, Z, m = _mapas(_caja(np.array([0, 0, 450.0]), Rm, (40, 30, 20)), ruido=0.03)
    res = formas.comparar(X, Y, Z, m, "caja", principal=False)
    par = res["parametros"]
    assert par["caras_visibles"] == 3
    assert all(abs(a - 90) < 0.5 for a in par["angulos_deg"])
    assert res["estadisticas"]["rms_mm"] < 0.1
    assert sorted(par["extension_mm"]) == pytest.approx([20, 30, 40], abs=1.0)


def test_forma_desconocida():
    X, Y, Z, m = _mapas(_esfera(np.array([0, 0, 400.0]), 30.0))
    with pytest.raises(ValueError):
        formas.comparar(X, Y, Z, m, "toro")
