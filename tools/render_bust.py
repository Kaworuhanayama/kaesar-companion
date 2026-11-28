#!/usr/bin/env python3
"""Esculpe y renderiza el busto de marmol de Kaesar (herramienta de desarrollo).

No hace falta para usar la app: genera las imagenes de nyra/assets/kaesar/,
que ya vienen incluidas. Solo necesitas ejecutarlo si cambias la escultura:

    python tools/render_bust.py            (requiere numpy y pycairo)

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


def hair(p):
    """Melena de rizos: esferas fundidas con surcos en espiral."""
    d = np.full(p.shape[:-1], 10.0)
    # solo calculamos rizos cerca del craneo (acelera mucho)
    near = length(p - np.array([0.0, 0.13, -0.06])) < 0.66
    if not np.any(near):
        return d
    q = p[near]
    dd = np.full(q.shape[0], 10.0)
    for c, r in zip(CURL_C, CURL_R):
        v = q - c
        dist = length(v) - r
        ang = np.arctan2(v[..., 1], v[..., 0]) + 11.0 * length(v)       # surco en espiral
        dist = dist + 0.008 * np.sin(ang * 2.0)
        dd = smin(dd, dist, 0.03)
    d[near] = dd + 0.012 * noise(q * 14)
    return d


# ---------------------------------------------------------------- la escultura
def head_sdf(p, pose):
    """Cabeza en coordenadas locales: la cara mira hacia +z."""
    smile, talk, blink = pose["smile"], pose["talk"], pose["blink"]
    d = ellipsoid(p, (0, 0.12, -0.06), (0.355, 0.42, 0.44))                     # craneo
    d = smin(d, ellipsoid(p, (0, -0.08, 0.10), (0.30, 0.36, 0.30)), 0.10)      # masa de la cara
    jaw_drop = 0.035 * talk
    d = smin(d, ellipsoid(p, (0, -0.33 - jaw_drop, 0.12), (0.19, 0.13, 0.19)), 0.09)    # mandibula
    d = smin(d, ellipsoid(p, (0, -0.37 - jaw_drop, 0.22), (0.09, 0.07, 0.09)), 0.06)    # menton
    for s in (-1, 1):
        d = smin(d, ellipsoid(p, (0.17 * s, -0.05, 0.22), (0.10, 0.075, 0.10)), 0.07)   # pomulos
    d = smin(d, capsule(p, (-0.19, 0.115, 0.30), (0.19, 0.115, 0.30), 0.052), 0.07)    # arco de las cejas

    # nariz griega, recta desde la frente
    nose = capsule(p, (0, 0.10, 0.34), (0, -0.115, 0.455), 0.040)
    nose = smin(nose, sphere(p, (0, -0.13, 0.44), 0.050), 0.03)
    for s in (-1, 1):
        nose = smin(nose, sphere(p, (0.046 * s, -0.152, 0.395), 0.036), 0.03)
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

    # pelo
    d = smin(d, hair(p), 0.035)
    return d


def bust_sdf(p, pose):
    # torso: cuello, clavículas, pecho y hombros cortados en angulo
    neck = capsule(p, (0, -0.28, -0.07), (0, -0.64, 0.0), 0.175)
    for s_ in (-1, 1):
        neck = smin(neck, capsule(p, (0.19 * s_, -0.22, -0.07), (0.05 * s_, -0.64, 0.15), 0.046), 0.07)
    chest = ellipsoid(p, (0, -0.89, -0.03), (0.62, 0.30, 0.28))
    for s_ in (-1, 1):
        chest = smin(chest, capsule(p, (0.05 * s_, -0.66, 0.17), (0.40 * s_, -0.69, 0.06), 0.028), 0.08)  # clavicula
        chest = smin(chest, ellipsoid(p, (0.21 * s_, -0.90, 0.14), (0.23, 0.15, 0.12)), 0.08)            # pectoral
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
    os.makedirs(OUT, exist_ok=True)
    names = sys.argv[1:] or list(POSES)
    for name in names:
        gray, alpha = render(POSES[name])
        save_png(os.path.join(OUT, name + ".png"), gray, alpha)
        print("listo:", name, flush=True)


if __name__ == "__main__":
    main()
