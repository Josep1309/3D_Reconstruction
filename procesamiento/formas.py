"""Comparar la nube de una pose con una forma ideal (pestaña «Forma ideal»).

Se ajusta a los puntos una forma geométrica (plano, esfera, cilindro o caja) y se mide la
**desviación de cada punto** respecto de la superficie ideal. Con medidas nominales (diámetro,
lados) la forma se ajusta con esas medidas fijas: la desviación incluye entonces el error de
tamaño; sin ellas, la forma es la que mejor encaja y solo queda el error de forma.

Signo de la desviación: **positiva = el punto sobresale** de la superficie ideal (hacia fuera de la
esfera, del cilindro o de la caja; en el plano, hacia la cámara).

Ajuste robusto: se descartan los puntos con |desviación − mediana| > K·σ (σ por MAD, estimado una
sola vez) y se vuelve a ajustar. Los descartados se cuentan como atípicos y no entran en las estadísticas
principales (sí en las de «todos»).

Todo en mm, en el sistema de la cámara (X derecha, Y abajo, Z hacia la escena).
"""

from __future__ import annotations

import cv2
import numpy as np

FORMAS = ("plano", "esfera", "cilindro", "caja")
K_ATIPICOS = 4.0          # |d − mediana| > K·σ (σ = 1.4826·MAD de la pieza) = atípico; 0 = ninguno
MAX_AJUSTE = 60_000       # puntos (al azar) con los que se ajusta; la desviación se mide en todos
_RNG = np.random.default_rng(0)


# ------------------------------------------------------------------------------ utilidades
def normales_mapa(X: np.ndarray, Y: np.ndarray, Z: np.ndarray, m: np.ndarray, paso: int = 2) -> np.ndarray:
    """Normal unitaria de cada píxel de un mapa organizado (diferencias centrales a ±paso px),
    orientada hacia la cámara (n·p < 0). NaN donde no hay vecinos válidos."""
    P = np.dstack([X, Y, Z]).astype(np.float64)
    P[~m] = np.nan
    du = np.full_like(P, np.nan)
    dv = np.full_like(P, np.nan)
    du[:, paso:-paso] = P[:, 2 * paso:] - P[:, :-2 * paso]
    dv[paso:-paso, :] = P[2 * paso:, :] - P[:-2 * paso, :]
    n = np.cross(du, dv)
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    hacia = np.einsum("ijk,ijk->ij", n, P) > 0
    n[hacia] *= -1
    return n


def _sigma(d: np.ndarray) -> float:
    return float(1.4826 * np.median(np.abs(d - np.median(d)))) if len(d) else 0.0


def _muestra(n: int, maximo: int = MAX_AJUSTE) -> np.ndarray:
    return np.arange(n) if n <= maximo else np.sort(_RNG.choice(n, maximo, replace=False))


def _base_ortonormal(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Dos vectores unitarios perpendiculares a `a` y entre sí."""
    t = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(a, t)
    u /= np.linalg.norm(u)
    return u, np.cross(a, u)


def _rot(ax: float, ay: float) -> np.ndarray:
    """Rotación pequeña (dos ángulos) para parametrizar una dirección en Gauss-Newton."""
    cx, sx, cy, sy = np.cos(ax), np.sin(ax), np.cos(ay), np.sin(ay)
    return np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])


def _gauss_newton(residuo, x0: np.ndarray, iteraciones: int = 30, h: float = 1e-6) -> np.ndarray:
    """Mínimos cuadrados no lineales con Jacobiano numérico y amortiguamiento (Levenberg)."""
    x = np.asarray(x0, float).copy()
    r = residuo(x)
    costo = r @ r
    lam = 1e-3
    for _ in range(iteraciones):
        J = np.empty((len(r), len(x)))
        for j in range(len(x)):
            dx = np.zeros_like(x)
            dx[j] = h * max(1.0, abs(x[j]))
            J[:, j] = (residuo(x + dx) - r) / dx[j]
        A, g = J.T @ J, J.T @ r
        while True:
            paso = np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-12), -g)
            xn = x + paso
            rn = residuo(xn)
            cn = rn @ rn
            if cn < costo or lam > 1e8:
                break
            lam *= 10
        if cn >= costo:
            break
        mejora = (costo - cn) / max(costo, 1e-12)
        x, r, costo, lam = xn, rn, cn, max(lam / 10, 1e-9)
        if mejora < 1e-10:
            break
    return x


# ------------------------------------------------------------------------------ formas
def _plano(P: np.ndarray, N: np.ndarray | None, nominal: dict, usar: np.ndarray, umbral: float = 3.0) -> dict:
    Q = P[usar]
    if "normal" not in nominal:  # RANSAC (como la planitud de `plano`) para empezar sin atípicos
        mejor, idx = -1, _muestra(len(Q), 20_000)
        S = Q[idx]
        for _ in range(200):
            a, b, c = S[_RNG.choice(len(S), 3, replace=False)]
            n = np.cross(b - a, c - a)
            if np.linalg.norm(n) < 1e-9:
                continue
            n /= np.linalg.norm(n)
            k = np.count_nonzero(np.abs((S - a) @ n) < umbral)
            if k > mejor:
                mejor, n_mejor, p_mejor = k, n, a
        dentro = np.abs((Q - p_mejor) @ n_mejor) < umbral
        Q = Q[dentro]
    c = Q.mean(axis=0)
    n = np.linalg.svd(Q - c, full_matrices=False)[2][2]
    if n @ c > 0:  # hacia la cámara
        n = -n
    return {"centro": c, "normal": n, "d": (P - c) @ n}


def _esfera(P: np.ndarray, N: np.ndarray | None, nominal: dict, usar: np.ndarray) -> dict:
    Q = P[usar][_muestra(int(usar.sum()))]
    A = np.column_stack([2 * Q, np.ones(len(Q))])
    sol, *_ = np.linalg.lstsq(A, (Q * Q).sum(1), rcond=None)
    c0 = sol[:3]
    r0 = float(np.sqrt(max(sol[3] + c0 @ c0, 1e-6)))
    R_fijo = nominal.get("diametro") and nominal["diametro"] / 2
    if R_fijo:
        c = _gauss_newton(lambda x: np.linalg.norm(Q - x, axis=1) - R_fijo, c0)
        R = R_fijo
    else:
        x = _gauss_newton(lambda x: np.linalg.norm(Q - x[:3], axis=1) - x[3], np.r_[c0, r0])
        c, R = x[:3], float(x[3])
    return {"centro": c, "radio": float(R), "d": np.linalg.norm(P - c, axis=1) - R}


def _eje_por_normales(N: np.ndarray) -> np.ndarray:
    """Eje de un cilindro: la dirección más perpendicular a todas sus normales."""
    v = N[np.all(np.isfinite(N), axis=1)]
    return np.linalg.eigh(v.T @ v)[1][:, 0]


def _cilindro(P: np.ndarray, N: np.ndarray | None, nominal: dict, usar: np.ndarray) -> dict:
    sel = _muestra(int(usar.sum()))
    Q = P[usar][sel]
    a0 = _eje_por_normales(N[usar][sel]) if N is not None else np.linalg.svd(Q - Q.mean(0))[2][0]
    u, v = _base_ortonormal(a0)
    o = Q.mean(axis=0)
    # circunferencia en el plano perpendicular al eje (algebraica) para empezar
    q2 = np.column_stack([(Q - o) @ u, (Q - o) @ v])
    sol, *_ = np.linalg.lstsq(np.column_stack([2 * q2, np.ones(len(q2))]), (q2 * q2).sum(1), rcond=None)
    r0 = float(np.sqrt(max(sol[2] + sol[:2] @ sol[:2], 1e-6)))
    B = np.column_stack([u, v, a0])  # columnas: u, v, eje inicial
    R_fijo = nominal.get("diametro") and nominal["diametro"] / 2

    def geometria(x):
        Rm = B @ _rot(x[0], x[1])
        eje = Rm[:, 2]
        punto = o + x[2] * Rm[:, 0] + x[3] * Rm[:, 1]
        return eje, punto

    def dist_eje(Pq, eje, punto):
        w = Pq - punto
        return np.linalg.norm(w - np.outer(w @ eje, eje), axis=1)

    if R_fijo:
        x = _gauss_newton(lambda x: dist_eje(Q, *geometria(x)) - R_fijo, np.r_[0, 0, sol[0], sol[1]])
        R = R_fijo
    else:
        x = _gauss_newton(lambda x: dist_eje(Q, *geometria(x[:4])) - x[4], np.r_[0, 0, sol[0], sol[1], r0])
        R = float(x[4])
    eje, punto = geometria(x[:4])
    t = (P[usar] - punto) @ eje
    return {"eje": eje, "punto": punto, "radio": float(R), "largo_visible": float(np.ptp(np.percentile(t, [0.5, 99.5]))),
            "d": dist_eje(P, eje, punto) - R}


def _caja(P: np.ndarray, N: np.ndarray | None, nominal: dict, usar: np.ndarray) -> dict:
    """Hasta 3 caras visibles, perpendiculares entre sí. Las direcciones salen de agrupar las
    normales; luego se fuerzan ortogonales (la caja ideal) y cada punto se mide contra la cara más
    cercana. También se informa el ajuste libre: la planitud de cada cara y los ángulos entre caras."""
    if N is None:
        raise ValueError("la caja necesita las normales de la superficie")
    sel = _muestra(int(usar.sum()))
    Q, M = P[usar][sel], N[usar][sel]
    ok = np.all(np.isfinite(M), axis=1)
    Q, M = Q[ok], M[ok]
    _, etiquetas, centros = cv2.kmeans(M.astype(np.float32), 3, None,
                                       (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 1e-4), 5,
                                       cv2.KMEANS_PP_CENTERS)
    etiquetas = etiquetas.ravel()
    # grupos de normales casi paralelas (< 30°) son la misma cara; cada grupo, con su normal media
    grupos: list[list[int]] = []
    for k in np.argsort(-np.bincount(etiquetas, minlength=3)):
        c = centros[k] / np.linalg.norm(centros[k])
        for g in grupos:
            if c @ (centros[g[0]] / np.linalg.norm(centros[g[0]])) > np.cos(np.radians(30)):
                g.append(int(k))
                break
        else:
            grupos.append([int(k)])
    caras_n = []
    for g in grupos:
        idx = np.isin(etiquetas, g)
        if idx.sum() < 50:
            continue
        caras_n.append((M[idx].mean(axis=0), idx))
    if not caras_n:
        raise ValueError("no se encontraron caras planas")
    # normales libres (PCA de cada cara) y la base ortogonal más cercana (Procrustes)
    libres = []
    for n_media, idx in caras_n:
        Qc = Q[idx]
        n = np.linalg.svd(Qc - Qc.mean(0), full_matrices=False)[2][2]
        libres.append(n if n @ n_media > 0 else -n)
    L = np.array(libres)
    if len(L) == 1:
        u, v = _base_ortonormal(L[0])
        L = np.array([L[0], u, v])
        visibles = 1
    else:
        visibles = len(L)
        if len(L) == 2:
            L = np.vstack([L, np.cross(L[0], L[1])])
    U, _, Vt = np.linalg.svd(L)
    E = U @ Vt  # filas: ejes de la caja ideal (ortogonales), en el orden de las caras
    angulos = [float(np.degrees(np.arccos(np.clip(abs(libres[i] @ libres[j]), 0, 1))))
               for i in range(len(libres)) for j in range(i + 1, len(libres))]
    # cada cara: plano ideal (normal ortogonalizada) en la mediana de sus puntos
    planos = []
    for i, (_, idx) in enumerate(caras_n):
        off = float(np.median(Q[idx] @ E[i]))
        planos.append((E[i], off))
    # desviación: contra la cara cuya distancia es menor, entre las caras cuya normal se parece
    D = np.stack([P @ n - off for n, off in planos], axis=1)        # (n, caras)
    if N is not None:
        sim = np.stack([np.nan_to_num(N @ n, nan=1.0) for n, _ in planos], axis=1)
        D_eleg = np.where(sim > 0.5, np.abs(D), np.inf)
        cara = np.argmin(np.where(np.isfinite(D_eleg).any(1, keepdims=True), D_eleg, np.abs(D)), axis=1)
    else:
        cara = np.argmin(np.abs(D), axis=1)
    d = D[np.arange(len(P)), cara]
    # extensión de la caja visible a lo largo de sus 3 ejes, y planitud libre de cada cara
    proy = P[usar] @ E.T
    extension = np.ptp(np.percentile(proy, [0.5, 99.5], axis=0), axis=0)
    planitud = []
    for i, (_, idx) in enumerate(caras_n):
        Qc = Q[idx]
        n = libres[i]
        r = (Qc - Qc.mean(0)) @ n
        planitud.append(float(np.sqrt(np.mean(r ** 2))))
    return {"ejes": E, "caras_visibles": visibles, "angulos_deg": angulos, "planitud_caras_mm": planitud,
            "extension_mm": extension.tolist(), "cara": cara, "d": d}


_AJUSTES = {"plano": _plano, "esfera": _esfera, "cilindro": _cilindro, "caja": _caja}


# ------------------------------------------------------------------------------ comparar
def _estadisticas(d: np.ndarray, tolerancia: float) -> dict:
    if not len(d):
        return {}
    p = np.percentile(d, [0.5, 5, 50, 95, 99.5])
    return {"n": int(len(d)), "rms_mm": float(np.sqrt(np.mean(d ** 2))), "media_mm": float(d.mean()),
            "sigma_mm": float(d.std()), "p05_mm": float(p[1]), "p95_mm": float(p[3]), "mediana_mm": float(p[2]),
            "pv_mm": float(p[4] - p[0]), "max_abs_mm": float(np.abs(d).max()),
            "dentro_tol": float(np.mean(np.abs(d) <= tolerancia)) if tolerancia > 0 else None}


def comparar(X: np.ndarray, Y: np.ndarray, Z: np.ndarray, mascara: np.ndarray, forma: str,
             nominal: dict | None = None, principal: bool = True, k_atipicos: float = K_ATIPICOS,
             tolerancia: float = 0.5, bins: int = 61) -> dict:
    """Ajusta `forma` a los puntos válidos y mide la desviación de cada uno.

    `nominal`: medidas conocidas: {"diametro": mm} (esfera, cilindro) o {"lados": [a, b, c]} (caja,
    solo para comparar con la extensión visible). Devuelve los parámetros, las estadísticas
    (puntos usados y todos), el histograma y `mapa`: desviación por píxel (NaN = sin punto o
    fuera de la pieza; los atípicos se conservan y se marcan en `atipico`)."""
    if forma not in FORMAS:
        raise ValueError(f"forma desconocida: {forma} (usa {', '.join(FORMAS)})")
    nominal = {k: v for k, v in (nominal or {}).items() if v}
    m = mascara.astype(bool) & np.isfinite(Z) & np.isfinite(X) & np.isfinite(Y)
    P = np.column_stack([X[m], Y[m], Z[m]]).astype(np.float64)
    if len(P) < 50:
        raise ValueError("muy pocos puntos válidos para ajustar una forma")
    pieza = np.ones(len(P), bool)
    if principal:
        from procesamiento import medidas

        pieza = medidas.pieza_principal(P)
    N = normales_mapa(X, Y, Z, m)[m] if forma in ("cilindro", "caja") else None

    # Atípicos: |d − mediana| > K·σ, con σ (MAD de toda la pieza) estimado UNA vez, tras un primer
    # recorte. Si se re-estimara en cada pasada, σ se achicaría y cortaría la deformación real (en un
    # plano real, 4 pasadas a 3σ dejaban fuera el 22 % y bajaban el RMS de 0.6 a 0.27 mm). La
    # mediana absorbe el error de tamaño con medidas nominales (desplaza todo, no es atípico).
    usar = pieza.copy()
    r = _AJUSTES[forma](P, N, nominal, usar)
    if k_atipicos > 0:
        d = r["d"]
        usar = pieza & (np.abs(d - np.median(d[pieza])) <= max(k_atipicos * _sigma(d[pieza]), 1e-3))
        r = _AJUSTES[forma](P, N, nominal, usar if usar.sum() >= 30 else pieza)
        d = r["d"]
        umbral = max(k_atipicos * _sigma(d[pieza]), 1e-3)
        for _ in range(3):
            nuevo = pieza & (np.abs(d - np.median(d[usar])) <= umbral)
            if nuevo.sum() < 30 or np.array_equal(nuevo, usar):
                break
            usar = nuevo
            r = _AJUSTES[forma](P, N, nominal, usar)
            d = r["d"]
    d = r.pop("d")
    r.pop("cara", None)

    lim = float(np.percentile(np.abs(d[usar]), 99)) if usar.any() else 1.0
    lim = max(lim, 1e-3)
    hist, bordes = np.histogram(np.clip(d[usar], -lim, lim), bins=bins, range=(-lim, lim))
    mapa = np.full(Z.shape, np.nan, np.float32)
    mapa[m] = np.where(pieza, d, np.nan)
    atipico = np.zeros(Z.shape, bool)
    atipico[m] = pieza & ~usar

    params = {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in r.items()}
    if forma in ("esfera", "cilindro"):
        params["diametro_mm"] = 2 * params.pop("radio")
        if nominal.get("diametro"):
            params["diametro_nominal_mm"] = float(nominal["diametro"])
    if forma == "caja" and nominal.get("lados"):
        params["lados_nominales_mm"] = sorted((float(x) for x in nominal["lados"]), reverse=True)
    return {
        "forma": forma, "parametros": params,
        "puntos": int(m.sum()), "pieza": int(pieza.sum()), "usados": int(usar.sum()),
        "atipicos": int((pieza & ~usar).sum()), "k_atipicos": k_atipicos, "tolerancia_mm": tolerancia,
        "estadisticas": _estadisticas(d[usar], tolerancia),
        "estadisticas_todos": _estadisticas(d[pieza], tolerancia),
        "histograma": {"conteos": hist.tolist(), "desde": -lim, "hasta": lim},
        "escala_mm": lim, "mapa": mapa, "atipico": atipico,
    }
