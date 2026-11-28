#!/usr/bin/env python3
"""Esculpe y renderiza el busto de marmol de Kaesar (herramienta de desarrollo).

No hace falta para usar la app: genera las imagenes de nyra/assets/kaesar/,
que ya vienen incluidas. Solo necesitas ejecutarlo si cambias la escultura:

    python tools/render_bust.py            (requiere numpy y pycairo)
    python tools/render_bust.py --estilo socrates --out carpeta [poses…]

Ademas de Kaesar sabe esculpir otros bustos (ver ESTILOS): con barba, casco,
peluca egipcia, moño, tunica o coraza. Asi se hicieron los skins del workshop.

El busto es una escultura matematica (funciones de distancia con signo) que
se ilumina por trazado de rayos. Cada pose sale en escala de grises con
transparencia; el tramado de puntos se hace despues, en la propia app.
"""

import math
import os
import sys

import numpy as np

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nyra", "assets", "kaesar")
W, H = 288, 384
X0, X1 = -0.67, 0.67                    # ventana de la camara (ortografica)
Y1 = 0.64
Y0 = Y1 - (X1 - X0) * H / W

# Cada estilo cambia piezas de la escultura. «kaesar» es el original.
ESTILOS = {
    "kaesar": {},
    "socrates": {"hair": "fringe", "beard": True, "nose": "snub", "brow": 0.062, "drape": "himation"},
    "cleopatra": {"hair": "wig", "female": True, "diadem": True, "drape": "chiton", "cracks": False},
    "leonidas": {"hair": "none", "beard": "chin", "helmet": True, "drape": "cuirass", "y1": 0.78},
    "hipatia": {"hair": "bun", "female": True, "drape": "chiton", "cracks": False},
}
BASE = {"hair": "curls", "beard": False, "female": False, "helmet": False, "diadem": False,
        "drape": "none", "cracks": True, "nose": "greek", "brow": 0.052, "y1": 0.64}
S = dict(BASE)


def set_style(name):
    global Y1, Y0
    S.clear()
    S.update(BASE)
    S.update(ESTILOS[name])
    Y1 = S["y1"]
    Y0 = Y1 - (X1 - X0) * H / W


# ---------------------------------------------------------------- utilidades SDF
def length(v):
    return np.sqrt(np.sum(v * v, axis=-1))


def sphere(p, c, r):
    return length(p - np.asarray(c)) - r


def ellipsoid(p, c, r):
    q = (p - np.asarray(c)) / np.asarray(r)
    k0 = length(q)
    k1 = length(q / np.asarray(r))
    return k0 * (k0 - 1.0) / np.maximum(k1, 1e-6)


def capsule(p, a, b, r):
    a, b = np.asarray(a, float), np.asarray(b, float)
    pa, ba = p - a, b - a
    h = np.clip(np.sum(pa * ba, axis=-1) / np.dot(ba, ba), 0.0, 1.0)
    return length(pa - ba * h[..., None]) - r


def round_box(p, c, b, r):
    q = np.abs(p - np.asarray(c)) - np.asarray(b)
    return length(np.maximum(q, 0.0)) + np.minimum(np.max(q, axis=-1), 0.0) - r


def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b + (a - b) * h - k * h * (1.0 - h)


def smax(a, b, k):
    return -smin(-a, -b, k)


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


# ---------------------------------------------------------------- ruido (para rizos, vetas y grietas)
_rng = np.random.default_rng(7)
_PERM = _rng.permutation(256)
_PERM = np.concatenate([_PERM, _PERM])
_GRAD = _rng.normal(size=(256, 3))
_GRAD /= np.linalg.norm(_GRAD, axis=1, keepdims=True)


def noise(p):
    """Ruido de gradiente 3D (tipo Perlin), aprox. en [-1, 1]."""
    pi = np.floor(p).astype(int)
    pf = p - pi
    u = pf * pf * pf * (pf * (pf * 6 - 15) + 10)
    out = 0.0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                ix = (pi[..., 0] + dx) & 255
                iy = (pi[..., 1] + dy) & 255
                iz = (pi[..., 2] + dz) & 255
                g = _GRAD[_PERM[_PERM[_PERM[ix] + iy] + iz]]
                d = pf - np.array([dx, dy, dz])
                w = ((u[..., 0] if dx else 1 - u[..., 0]) * (u[..., 1] if dy else 1 - u[..., 1]) *
                     (u[..., 2] if dz else 1 - u[..., 2]))
                out = out + w * np.sum(g * d, axis=-1)
    return out * 1.6


def fbm(p, octaves=4):
    total, amp, freq = 0.0, 0.5, 1.0
    for _ in range(octaves):
        total = total + amp * noise(p * freq)
        amp *= 0.5
        freq *= 2.03
    return total


# ---------------------------------------------------------------- rizos (posiciones fijas)
def _curl_centers():
    """Rizos repartidos por la parte alta y trasera del craneo."""
    pts = []
    golden = math.pi * (3 - math.sqrt(5))
    n = 190
    for i in range(n):
        y = 1 - 2 * (i + 0.5) / n
        r = math.sqrt(1 - y * y)
        th = golden * i + _rng.normal() * 0.12
        y = y + _rng.normal() * 0.02
        d = np.array([math.cos(th) * r, y, math.sin(th) * r])
        d /= np.linalg.norm(d)
        c = np.array([0.0, 0.13, -0.06]) + d * np.array([0.375, 0.43, 0.455])
        # zona del pelo: por encima de la frente, de las orejas y de la nuca
        front = d[2]
        if c[1] < 0.20 and front > 0.35:
            continue
        if c[1] < 0.12 and abs(d[0]) > 0.55 and front > -0.35:      # deja ver las orejas
            continue
        if c[1] < -0.16:
            continue
        rad = 0.072 + 0.026 * _rng.random()
        pts.append((c + d * 0.02, rad, d))
    return pts


CURLS = _curl_centers()
CURL_C = np.array([c for c, _r, _d in CURLS])
CURL_R = np.array([r for _c, r, _d in CURLS])


def _fringe_centers():
    """Calvo con corona de rizos: solo por los lados y la nuca (Socrates)."""
    rng = np.random.default_rng(11)
    pts, n = [], 220
    golden = math.pi * (3 - math.sqrt(5))
    for i in range(n):
        y = 1 - 2 * (i + 0.5) / n
        r = math.sqrt(1 - y * y)
        th = golden * i + rng.normal() * 0.12
        d = np.array([math.cos(th) * r, y, math.sin(th) * r])
        c = np.array([0.0, 0.13, -0.06]) + d * np.array([0.375, 0.43, 0.455])
        if not (-0.16 < c[1] < 0.17) or d[2] > 0.05:
            continue
        if c[1] < 0.10 and abs(d[0]) > 0.6 and d[2] > -0.45:
            continue
        pts.append((c + d * 0.015, 0.058 + 0.02 * rng.random()))
    return pts


def _beard_centers(chin_only=False):
    """Barba de rizos sobre la mandibula y las mejillas, sin tapar la boca."""
    rng = np.random.default_rng(23)
    pts, n = [], 420
    golden = math.pi * (3 - math.sqrt(5))
    for i in range(n):
        y = 1 - 2 * (i + 0.5) / n
        r = math.sqrt(1 - y * y)
        th = golden * i + rng.normal() * 0.1
        d = np.array([math.cos(th) * r, y, math.sin(th) * r])
        c = np.array([0.0, -0.16, 0.04]) + d * np.array([0.31, 0.32, 0.36])
        if c[1] > -0.05 or c[1] < -0.56 or d[2] < -0.25:
            continue
        if chin_only and (c[1] > -0.36 or d[2] < 0.2):
            continue
        if c[1] > -0.13 and (abs(d[0]) < 0.62 or d[2] > 0.35):          # mejillas despejadas
            continue
        if abs(c[0]) < 0.115 and -0.30 < c[1] < -0.17 and d[2] > 0.5:  # la boca, libre
            continue
        pts.append((c + d * 0.01, 0.050 + 0.022 * rng.random()))
    return pts


_SETS = {}


def curl_set(name):
    if name not in _SETS:
        pts = {"curls": [(c, r) for c, r, _d in CURLS], "fringe": _fringe_centers(),
               "beard": _beard_centers(), "chin": _beard_centers(True)}[name]
        _SETS[name] = (np.array([c for c, _r in pts]), np.array([r for _c, r in pts]))
    return _SETS[name]


def hair(p, which="curls", jaw_drop=0.0):
    """Melena de rizos: esferas fundidas con surcos en espiral."""
    centers, radii = (CURL_C, CURL_R) if which == "curls" else curl_set(which)
    d = np.full(p.shape[:-1], 10.0)
    # solo calculamos rizos cerca del craneo (acelera mucho)
    beard = which in ("beard", "chin")
    mid = np.array([0.0, 0.13, -0.06]) if not beard else np.array([0.0, -0.22, 0.06])
    near = length(p - mid) < (0.66 if not beard else 0.52)
    if not np.any(near):
        return d
    q = p[near]
    dd = np.full(q.shape[0], 10.0)
    if beard and jaw_drop:
        centers = centers.copy()
        centers[:, 1] -= jaw_drop * np.clip((-0.20 - centers[:, 1]) / 0.08, 0, 1)   # baja con la mandibula
    for c, r in zip(centers, radii):
        v = q - c
        dist = length(v) - r
        ang = np.arctan2(v[..., 1], v[..., 0]) + 11.0 * length(v)       # surco en espiral
        dist = dist + 0.008 * np.sin(ang * 2.0)
        dd = smin(dd, dist, 0.03)
    d[near] = dd + 0.012 * noise(q * 14)
    return d


def wig(p):
    """Peluca egipcia: melena lisa hasta los hombros con flequillo recto y mechones."""
    d = smin(ellipsoid(p, (0, 0.11, -0.07), (0.405, 0.475, 0.49)),
             round_box(p, (0, -0.20, -0.10), (0.36, 0.30, 0.33), 0.07), 0.10)
    d = smax(d, -round_box(p, (0, -0.32, 0.42), (0.285, 0.52, 0.40), 0.02), 0.015)   # hueco de la cara
    d = smax(d, -(p[..., 1] + 0.52), 0.01)                                            # corte recto abajo
    ang = np.arctan2(p[..., 0], p[..., 2] + 0.07)
    return d + 0.006 * np.sin(ang * 64) + 0.003 * np.sin(p[..., 1] * 60)


def diadem(p):
    shell = np.abs(ellipsoid(p, (0, 0.11, -0.07), (0.418, 0.488, 0.503))) - 0.010
    band = smax(shell, np.abs(p[..., 1] - 0.235) - 0.026, 0.005)
    gem = smin(sphere(p, (0, 0.255, 0.425), 0.045), ellipsoid(p, (0, 0.30, 0.41), (0.03, 0.05, 0.02)), 0.02)
    return smin(band, gem, 0.01)


def bun_hair(p):
    """Pelo recogido hacia atras en un moño, dejando ver la frente y las orejas."""
    d = ellipsoid(p, (0, 0.13, -0.07), (0.378, 0.445, 0.462))
    d = smax(d, -ellipsoid(p, (0, -0.30, 0.46), (0.31, 0.56, 0.42)), 0.03)                # frente y sienes
    d = smax(d, (-0.12 + 0.22 * p[..., 2]) - p[..., 1], 0.03)                             # nuca
    d = d + 0.005 * np.sin(p[..., 0] * 78 + 4 * p[..., 1])
    v = p - np.array([0.0, 0.24, -0.58])
    bun = length(v) - 0.15
    bun = bun + 0.008 * np.sin(np.arctan2(v[..., 1], v[..., 0]) * 3 + 26.0 * length(v))
    return smin(d, bun, 0.05)


def helmet(p):
    """Casco corintio: cubre craneo y mejillas; T abierta para ojos y boca, y cresta."""
    d = smin(ellipsoid(p, (0, 0.11, -0.05), (0.405, 0.48, 0.515)),
             ellipsoid(p, (0, -0.20, 0.06), (0.36, 0.31, 0.43)), 0.10)
    for s_ in (-1, 1):
        d = smax(d, -ellipsoid(p, (0.122 * s_, 0.025, 0.42), (0.098, 0.050, 0.30)), 0.012)   # ojos
    gap = np.abs(p[..., 0]) - (0.055 + 0.30 * np.clip(-0.13 - p[..., 1], 0, 1))
    gap = smax(gap, p[..., 1] + 0.13, 0.01)
    gap = smax(gap, 0.10 - p[..., 2], 0.01)
    d = smax(d, -gap, 0.012)                                                                # boca
    d = smax(d, (-0.40 + 0.28 * np.minimum(p[..., 2], 0)) - p[..., 1], 0.01)                # borde inferior
    d = smin(d, capsule(p, (0, 0.10, 0.455), (0, -0.155, 0.515), 0.028), 0.02)              # nasal
    rim = np.abs(ellipsoid(p, (0, 0.11, -0.05), (0.41, 0.485, 0.52))) - 0.006
    d = smin(d, smax(rim, np.abs(p[..., 1] - 0.17) - 0.012, 0.004), 0.004)                  # filete
    crest = smax(ellipsoid(p, (0, 0.17, -0.07), (0.045, 0.56, 0.60)), 0.18 - p[..., 1], 0.02)
    ang = np.arctan2(p[..., 1] - 0.17, p[..., 2] + 0.07)
    crest = crest + 0.004 * np.sin(ang * 90)
    return smin(d, crest, 0.03)


# ---------------------------------------------------------------- la escultura
def head_sdf(p, pose):
    """Cabeza en coordenadas locales: la cara mira hacia +z."""
    smile, talk, blink = pose["smile"], pose["talk"], pose["blink"]
    d = ellipsoid(p, (0, 0.12, -0.06), (0.355, 0.42, 0.44))                     # craneo
    d = smin(d, ellipsoid(p, (0, -0.08, 0.10), (0.30, 0.36, 0.30)), 0.10)      # masa de la cara
    jaw_drop = 0.035 * talk
    fem = S["female"]
    jaw_r = (0.165, 0.12, 0.17) if fem else (0.19, 0.13, 0.19)
    chin_r = (0.075, 0.062, 0.08) if fem else (0.09, 0.07, 0.09)
    d = smin(d, ellipsoid(p, (0, -0.33 - jaw_drop, 0.12), jaw_r), 0.09)                 # mandibula
    d = smin(d, ellipsoid(p, (0, -0.37 - jaw_drop, 0.22), chin_r), 0.06)                # menton
    for s in (-1, 1):
        d = smin(d, ellipsoid(p, (0.17 * s, -0.03 if fem else -0.05, 0.22), (0.10, 0.075, 0.10)), 0.07)   # pomulos
    brow = 0.040 if fem else S["brow"]
    d = smin(d, capsule(p, (-0.19, 0.115, 0.30), (0.19, 0.115, 0.30), brow), 0.07)     # arco de las cejas

    if S["nose"] == "snub":                     # nariz chata y ancha (Socrates)
        nose = capsule(p, (0, 0.05, 0.36), (0, -0.10, 0.45), 0.048)
        nose = smin(nose, sphere(p, (0, -0.125, 0.445), 0.066), 0.04)
        for s in (-1, 1):
            nose = smin(nose, sphere(p, (0.066 * s, -0.15, 0.40), 0.046), 0.03)
    else:                                       # nariz griega, recta desde la frente
        k = 0.84 if fem else 1.0
        nose = capsule(p, (0, 0.10, 0.34), (0, -0.115, 0.455 - 0.01 * fem), 0.040 * k)
        nose = smin(nose, sphere(p, (0, -0.13, 0.44 - 0.01 * fem), 0.050 * k), 0.03)
        for s in (-1, 1):
            nose = smin(nose, sphere(p, (0.046 * s * k, -0.152, 0.395), 0.036 * k), 0.03)
    d = smin(d, nose, 0.035)

    # cuencas y ojos lisos de estatua
    for s in (-1, 1):
        d = smax(d, -ellipsoid(p, (0.118 * s, 0.025, 0.345), (0.085, 0.046, 0.05)), 0.025)
        eye = sphere(p, (0.118 * s, 0.018, 0.255), 0.074)
        lid = ellipsoid(p, (0.118 * s, 0.03, 0.275), (0.085, 0.055, 0.065))
        lid_open = smax(lid, -(p[..., 1] - 0.045), 0.01)             # parpado superior
        lid_closed = smax(lid, -(p[..., 1] - 0.005), 0.01)            # parpado bajado
        eye = smin(eye, lid_closed if blink else lid_open, 0.01)
        d = smin(d, eye, 0.012)

    # labios (la sonrisa curva sus comisuras hacia arriba)
    q = p.copy()
    q[..., 1] = q[..., 1] - smile * 9.0 * q[..., 0] ** 2
    if fem:
        upper = ellipsoid(q, (0, -0.212, 0.364), (0.078, 0.027, 0.044))
        lower = ellipsoid(q, (0, -0.252 - jaw_drop, 0.352), (0.068, 0.032, 0.046))
    else:
        upper = ellipsoid(q, (0, -0.212, 0.362), (0.082, 0.022, 0.040))
        lower = ellipsoid(q, (0, -0.250 - jaw_drop, 0.350), (0.070, 0.026, 0.040))
    d = smin(d, smin(upper, lower, 0.02), 0.025)
    gap = 0.004 + 0.022 * talk
    mouth = ellipsoid(q, (0, -0.231 - jaw_drop * 0.5, 0.385), (0.078, gap, 0.07))
    d = smax(d, -mouth, 0.006)
    if talk:
        d = smax(d, -ellipsoid(q, (0, -0.231 - jaw_drop * 0.5, 0.34), (0.052, 0.02 + jaw_drop * 0.5, 0.06)), 0.01)

    # orejas
    for s in (-1, 1):
        e = (p - np.array([0.335 * s, -0.03, -0.03])) @ rot_y(-0.35 * s).T
        ear = ellipsoid(e, (0, 0, 0), (0.035, 0.115, 0.075))
        ear = smax(ear, -ellipsoid(e, (0.03 * s, 0.005, 0.005), (0.03, 0.08, 0.05)), 0.01)
        d = smin(d, ear, 0.03)

    # pelo, barba y tocados
    style = S["hair"]
    if style in ("curls", "fringe"):
        d = smin(d, hair(p, style), 0.035)
    elif style == "wig":
        d = smin(d, wig(p), 0.02)
    elif style == "bun":
        d = smin(d, bun_hair(p), 0.025)
    if S["beard"]:
        d = smin(d, hair(p, "chin" if S["beard"] == "chin" else "beard", jaw_drop), 0.03)
        for s in ((-1, 1) if S["beard"] is True else ()):     # bigote
            d = smin(d, capsule(q, (0.012 * s, -0.182, 0.41), (0.105 * s, -0.235, 0.335), 0.024)
                     + 0.004 * np.sin(q[..., 0] * 90), 0.02)
    if S["diadem"]:
        d = smin(d, diadem(p), 0.008)
    if S["helmet"]:
        d = np.minimum(d, helmet(p))
    return d


def drape(p, chest):
    """Ropa sobre el pecho: tunica con pliegues, manto cruzado o coraza."""
    kind = S["drape"]
    x, y = p[..., 0], p[..., 1]
    if kind == "chiton":                        # tunica con escote redondo y broches en los hombros
        neckline = -0.70 - 0.10 * np.clip(1 - (x / 0.30) ** 2, 0, 1)
        cloth = chest - 0.014 + 0.007 * np.sin(x * 40 + 1.5 * noise(p * 5))
        out = np.where(y < neckline, cloth, chest)
        for s_ in (-1, 1):
            out = smin(out, sphere(p, (0.27 * s_, -0.70, 0.10), 0.034), 0.01)
        return out
    if kind == "himation":                      # manto cruzado sobre un hombro
        band = (y - 0.85 * x) < -0.60
        cloth = chest - 0.024 + 0.011 * np.sin((x - 0.8 * y) * 34 + 2 * noise(p * 4))
        return np.where(band, cloth, chest)
    if kind == "cuirass":                       # coraza musculada con borde
        neckline = -0.68 - 0.06 * np.clip(1 - (x / 0.32) ** 2, 0, 1)
        armor = chest - 0.016
        armor = np.where(np.abs(y - neckline) < 0.022, armor - 0.008, armor)
        return np.where(y < neckline, armor, chest)
    return chest


def bust_sdf(p, pose):
    # torso: cuello, clavículas, pecho y hombros cortados en angulo
    neck = capsule(p, (0, -0.28, -0.07), (0, -0.64, 0.0), 0.152 if S["female"] else 0.175)
    for s_ in (-1, 1):
        neck = smin(neck, capsule(p, (0.19 * s_, -0.22, -0.07), (0.05 * s_, -0.64, 0.15), 0.046), 0.07)
    fem = S["female"]
    chest = ellipsoid(p, (0, -0.89, -0.03), (0.57, 0.30, 0.28) if fem else (0.62, 0.30, 0.28))
    for s_ in (-1, 1):
        chest = smin(chest, capsule(p, (0.05 * s_, -0.66, 0.17), (0.40 * s_, -0.69, 0.06), 0.028), 0.08)  # clavicula
        if fem:
            chest = smin(chest, ellipsoid(p, (0.17 * s_, -0.93, 0.15), (0.17, 0.13, 0.12)), 0.10)
        else:
            chest = smin(chest, ellipsoid(p, (0.21 * s_, -0.90, 0.14), (0.23, 0.15, 0.12)), 0.08)        # pectoral
    chest = drape(p, chest)
    torso = smin(neck, chest, 0.12)
    cut = p[..., 1] + 1.07 - 0.025 * noise(p * 7)                                                          # base rota
    torso = smax(torso, -cut, 0.01)
    side = np.abs(p[..., 0]) - 0.52 + 0.35 * (p[..., 1] + 0.76) - 0.02 * noise(p * 9)                       # hombros en diagonal
    torso = smax(torso, side, 0.02)

    # cabeza con su propia orientacion (asentir, inclinar, girar)
    hp = p - np.array([0.0, -0.20, 0.0])
    hp = hp @ pose["head_rot"]
    hp = hp + np.array([0.0, -0.20, 0.0])
    head = head_sdf(hp, pose)
    return smin(torso, head, 0.06), hp


def scene(p, pose):
    q = p @ pose["view"]
    d, _hp = bust_sdf(q, pose)
    return d


def _jagged(points, seed, steps=7, jitter=0.018):
    """Convierte unos puntos de control en una linea quebrada, como una grieta real."""
    rng = np.random.default_rng(seed)
    out = []
    for a, b in zip(points[:-1], points[1:]):
        a, b = np.array(a, float), np.array(b, float)
        for i in range(steps):
            out.append(a + (b - a) * i / steps + rng.normal(size=3) * jitter)
    out.append(np.array(points[-1], float))
    return out


# grietas: frente → sien → mejilla, con una rama; y otra en el pecho
HEAD_CRACKS = [
    _jagged([(-0.02, 0.38, 0.33), (-0.09, 0.24, 0.36), (-0.15, 0.12, 0.33), (-0.19, -0.03, 0.30), (-0.22, -0.18, 0.25)], 1, jitter=0.011),
    _jagged([(-0.15, 0.12, 0.33), (-0.24, 0.16, 0.27), (-0.30, 0.10, 0.16)], 2, steps=5, jitter=0.011),
]
BODY_CRACKS = [
    _jagged([(0.10, -0.66, 0.20), (0.24, -0.80, 0.22), (0.30, -0.95, 0.22), (0.42, -1.05, 0.12)], 3, jitter=0.012),
]


def _crack_dist(p, cracks):
    """Distancia (vista de frente, en x-y) a la grieta mas cercana, solo en caras que miran al frente."""
    best = np.full(p.shape[:-1], 10.0)
    p2 = p[..., :2]
    for line in cracks:
        for a, b in zip(line[:-1], line[1:]):
            a, b = a[:2], b[:2]
            pa, ba = p2 - a, b - a
            h = np.clip(np.sum(pa * ba, axis=-1) / np.dot(ba, ba), 0, 1)
            best = np.minimum(best, length(pa - ba * h[..., None]))
    return best


def material(p, pose):
    """Albedo del marmol: vetas suaves y grietas finas (se mueven con la cabeza)."""
    q = p @ pose["view"]
    _d, hp = bust_sdf(q, pose)
    on_head = (q[..., 1] > -0.40)
    loc = np.where(on_head[..., None], hp, q)
    veins = np.abs(np.sin(loc[..., 0] * 7 + loc[..., 1] * 3 + 3.0 * fbm(loc * 2.2, 3)))
    albedo = 0.86 + 0.10 * np.clip(veins, 0, 1) - 0.12 * (veins < 0.05)
    head_crack = np.where(loc[..., 2] > 0.12, _crack_dist(loc, HEAD_CRACKS), 10.0)
    body_crack = np.where(q[..., 2] > 0.0, _crack_dist(q, BODY_CRACKS), 10.0)
    crack = np.where(on_head, head_crack, body_crack)
    if not S["cracks"]:
        return albedo
    albedo = np.where(crack < 0.0036, 0.10, np.where(crack < 0.008, albedo * 0.75, albedo))
    return albedo


# ---------------------------------------------------------------- render
def normal(p, pose, e=0.0025):
    ex, ey, ez = np.array([e, 0, 0]), np.array([0, e, 0]), np.array([0, 0, e])
    n = np.stack([scene(p + ex, pose) - scene(p - ex, pose),
                  scene(p + ey, pose) - scene(p - ey, pose),
                  scene(p + ez, pose) - scene(p - ez, pose)], axis=-1)
    return n / np.maximum(length(n)[..., None], 1e-6)


def render(pose):
    xs = np.linspace(X0, X1, W)
    ys = np.linspace(Y1, Y0, H)
    gx, gy = np.meshgrid(xs, ys)
    origin = np.stack([gx, gy, np.full_like(gx, 2.0)], axis=-1).reshape(-1, 3)
    direction = np.array([0.0, 0.0, -1.0])
    t = np.zeros(origin.shape[0])
    hit = np.zeros(origin.shape[0], bool)
    active = np.ones(origin.shape[0], bool)
    for _ in range(160):
        idx = np.where(active)[0]
        if idx.size == 0:
            break
        p = origin[idx] + direction * t[idx, None]
        d = scene(p, pose)
        t[idx] += d * 0.85
        h = d < 0.0015
        hit[idx[h]] = True
        active[idx[h | (t[idx] > 4.0)]] = False

    shade = np.zeros(origin.shape[0])
    idx = np.where(hit)[0]
    p = origin[idx] + direction * t[idx, None]
    n = normal(p, pose)
    key = np.array([0.55, 0.62, 0.56]); key /= np.linalg.norm(key)
    fill = np.array([-0.7, 0.1, 0.4]); fill /= np.linalg.norm(fill)
    diff = np.clip(np.sum(n * key, axis=-1), 0, 1)
    wrap = np.clip((np.sum(n * fill, axis=-1) + 0.3) / 1.3, 0, 1)
    # oclusion ambiental
    ao = np.ones(idx.size)
    for i in range(1, 6):
        hgt = 0.018 * i
        ao -= (hgt - scene(p + n * hgt, pose)) * (1.6 / i)
    ao = np.clip(ao, 0, 1)
    # sombra suave de la luz principal
    sh = np.ones(idx.size)
    ts = np.full(idx.size, 0.02)
    for _ in range(40):
        dd = scene(p + key * ts[:, None], pose)
        sh = np.minimum(sh, np.clip(10 * dd / ts, 0, 1))
        ts += np.clip(dd, 0.01, 0.12)
    sh = np.clip(sh, 0, 1)
    rim = np.clip(1 - np.abs(n[..., 2]), 0, 1) ** 3 * 0.25
    spec = np.clip(np.sum(n * (key + np.array([0, 0, 1])) / np.linalg.norm(key + np.array([0, 0, 1])), axis=-1), 0, 1) ** 24
    alb = material(p, pose)
    light = alb * (1.05 * diff * (0.25 + 0.75 * sh) + 0.13 * wrap + 0.04) * (0.40 + 0.60 * ao) + rim + 0.18 * spec * sh
    world_y = p[..., 1]
    fade = np.clip((world_y + 1.10) / 0.55, 0.30, 1.0) ** 1.4      # el pecho se funde con la sombra
    shade[idx] = np.clip(light * fade, 0, 1)

    gray = shade.reshape(H, W)
    alpha = hit.reshape(H, W).astype(float)
    return gray, alpha


def pose(yaw_head=0.0, pitch=0.0, roll=0.0, smile=0.0, talk=0.0, blink=False):
    view = rot_y(math.radians(38))        # 3/4 mirando hacia la derecha de la pantalla
    head_rot = rot_y(math.radians(yaw_head)) @ rot_x(math.radians(pitch)) @ rot_z(math.radians(roll))
    return {"view": view, "head_rot": head_rot, "smile": smile, "talk": talk, "blink": blink}


POSES = {
    "idle": pose(),
    "blink": pose(blink=True),
    "happy": pose(smile=0.55, pitch=-3),
    "talk": pose(talk=1.0, pitch=-2),
    "wave": pose(pitch=9, smile=0.4),                 # asiente
    "walk1": pose(roll=4, pitch=-2),
    "walk2": pose(roll=-4, pitch=-2),
    "dance1": pose(roll=9, yaw_head=-10, pitch=-6, smile=0.55),
    "dance2": pose(roll=-9, yaw_head=10, pitch=-6, smile=0.55),
}


def save_png(path, gray, alpha):
    import cairo
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    stride = surf.get_stride()
    buf = np.zeros((H, stride // 4, 4), np.uint8)
    g = (gray * alpha * 255).astype(np.uint8)            # premultiplicado
    a = (alpha * 255).astype(np.uint8)
    buf[:, :W, 0] = g
    buf[:, :W, 1] = g
    buf[:, :W, 2] = g
    buf[:, :W, 3] = a
    surf.get_data()[:] = buf.tobytes()
    surf.mark_dirty()
    surf.write_to_png(path)


def main():
    args, out, style = sys.argv[1:], OUT, "kaesar"
    if "--estilo" in args:
        i = args.index("--estilo")
        style = args[i + 1]
        del args[i:i + 2]
    if "--out" in args:
        i = args.index("--out")
        out = args[i + 1]
        del args[i:i + 2]
    set_style(style)
    os.makedirs(out, exist_ok=True)
    names = args or list(POSES)
    for name in names:
        gray, alpha = render(POSES[name])
        save_png(os.path.join(out, name + ".png"), gray, alpha)
        print("listo:", name, flush=True)


if __name__ == "__main__":
    main()
