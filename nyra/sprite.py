"""Nyra: personaje vectorial dibujado con cairo (sin imagenes externas).

Diseño propio: melena corta plateada con mechas de neon, orejas mecanicas,
visor sobre un ojo, brazo cibernetico y cola de cable.

El lienzo mide 48x64 unidades; `scale` lo agranda. Los colores principales
se cambian desde Ajustes (set_colors). Si prefieres tus propios dibujos,
SpriteSet carga imagenes PNG de una carpeta.
"""

import math
import os
import random
import time

import cairo

W, H = 48, 64

PALETTE = {
    "ink": (0.06, 0.05, 0.10),
    "skin": (0.96, 0.84, 0.78),
    "skin_s": (0.80, 0.64, 0.62),
    "hair1": (0.91, 0.93, 0.97),    # plateado
    "hair2": (0.71, 1.00, 0.00),    # mechas lima
    "hair_back": (0.52, 0.55, 0.66),
    "neon": (1.00, 0.18, 0.53),     # magenta neon
    "jacket": (0.10, 0.13, 0.17),
    "jacket_l": (0.22, 0.28, 0.35),
    "metal": (0.62, 0.66, 0.74),
    "metal_d": (0.30, 0.33, 0.42),
    "shirt": (0.95, 0.95, 0.98),
    "shorts": (0.17, 0.15, 0.24),
    "sock": (0.93, 0.93, 0.96),
    "boot": (0.09, 0.09, 0.12),
    "white": (1.0, 1.0, 1.0),
    "mouth": (0.36, 0.06, 0.16),
    "tongue": (0.97, 0.45, 0.55),
}
_BASE = dict(PALETTE)


def hex_to_rgb(value):
    value = str(value).lstrip("#")
    if len(value) != 6:
        raise ValueError(value)
    return tuple(int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in rgb[:3])


def set_colors(colors):
    """Aplica los colores elegidos en Ajustes: {"hair1": "#rrggbb", "hair2": ..., "neon": ...}."""
    PALETTE.update(_BASE)
    for key in ("hair1", "hair2", "neon"):
        try:
            PALETTE[key] = hex_to_rgb((colors or {}).get(key))
        except (ValueError, TypeError):
            pass
    PALETTE["hair_back"] = tuple(c * 0.58 for c in PALETTE["hair1"])


def build(arms="down", legs="stand", eyes="open", mouth="closed", note=False, note_flip=False):
    """Describe la pose. El dibujo real se hace en render()."""
    return dict(arms=arms, legs=legs, eyes=eyes, mouth=mouth, note=note, note_flip=note_flip)


# ---------- utilidades ----------
def _c(ctx, name, a=1.0):
    r, g, b = PALETTE[name]
    ctx.set_source_rgba(r, g, b, a)


def _fill_line(ctx, color, lw=0.8):
    _c(ctx, color)
    ctx.fill_preserve()
    _c(ctx, "ink")
    ctx.set_line_width(lw)
    ctx.stroke()


def _ellipse(ctx, x, y, rx, ry):
    ctx.save()
    ctx.translate(x, y)
    ctx.scale(rx, ry)
    ctx.arc(0, 0, 1, 0, 2 * math.pi)
    ctx.restore()


def _limb(ctx, pts, color, width):
    """Extremidad gruesa con contorno: una linea de tinta y encima el color."""
    for col, w in (("ink", width + 1.6), (color, width)):
        ctx.move_to(*pts[0])
        for p in pts[1:]:
            ctx.line_to(*p)
        _c(ctx, col)
        ctx.set_line_width(w)
        ctx.stroke()


def _poly(ctx, pts):
    ctx.move_to(*pts[0])
    for p in pts[1:]:
        ctx.line_to(*p)
    ctx.close_path()


def _lerp(a, b, k):
    return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k


# ---------- partes ----------
def _tail(ctx, t):
    """Cola de cable con enchufe en la punta."""
    sway = math.sin(t * 2.0) * 2.2
    p0, p3 = (27, 40), (42.5 + sway * 0.4, 33 - sway)
    c1, c2 = (36, 47), (44 + sway, 42)
    for col, w in (("ink", 3.0), ("metal_d", 1.7)):
        ctx.move_to(*p0)
        ctx.curve_to(*c1, *c2, *p3)
        _c(ctx, col)
        ctx.set_line_width(w)
        ctx.stroke()
    for k in (0.3, 0.55, 0.8):          # anillos del cable
        u = 1 - k
        x = u**3 * p0[0] + 3 * u * u * k * c1[0] + 3 * u * k * k * c2[0] + k**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * k * c1[1] + 3 * u * k * k * c2[1] + k**3 * p3[1]
        _ellipse(ctx, x, y, 0.75, 0.75)
        _c(ctx, "neon")
        ctx.fill()
    ang = math.atan2(p3[1] - c2[1], p3[0] - c2[0])
    ctx.save()
    ctx.translate(*p3)
    ctx.rotate(ang)
    ctx.rectangle(-0.5, -1.7, 3.0, 3.4)
    _fill_line(ctx, "metal", 0.6)
    for dy in (-0.9, 0.5):               # patillas del enchufe
        ctx.rectangle(2.5, dy, 1.8, 0.5)
        _c(ctx, "hair2")
        ctx.fill()
    ctx.restore()


def _back_hair(ctx):
    _poly(ctx, [(13.5, 9), (34.5, 9), (36.5, 21), (33.5, 24.5), (31.5, 22), (29, 25.5),
                (19, 25.5), (16.5, 22), (14.5, 24.5), (11.5, 21)])
    _fill_line(ctx, "hair_back", 0.9)


def _ears(ctx, t):
    """Orejas mecanicas; se mueven un poco de vez en cuando."""
    twitch = max(0.0, math.sin(t * 1.3)) ** 12 * 1.2
    for side in (-1, 1):
        bx = 24 + side * 7.2
        tip = (bx + side * (2.6 + twitch), 0.6)
        _poly(ctx, [(bx - 3.2 * side, 7.6), tip, (bx + 3.4 * side, 9.4)])
        _fill_line(ctx, "metal_d", 0.8)
        _poly(ctx, [(bx - 1.4 * side, 7.4), _lerp((bx, 8), tip, 0.72), (bx + 1.9 * side, 8.6)])
        _c(ctx, "neon")
        ctx.fill()


LEGS = {
    "stand": [((20.5, 41), (20, 49), (20, 56)), ((27.5, 41), (28, 49), (28, 56))],
    "walk1": [((20.5, 41), (19, 48), (19.5, 54.5)), ((27.5, 41), (28.5, 49), (29, 56))],
    "walk2": [((20.5, 41), (19.5, 49), (19, 56)), ((27.5, 41), (29, 48), (28.5, 54.5))],
    "apart": [((20.5, 41), (17, 49), (15, 56)), ((27.5, 41), (31, 49), (33, 56))],
    "kick": [((20.5, 41), (20, 49), (20, 56)), ((27.5, 41), (32.5, 45), (37.5, 47.5))],
}


def _legs(ctx, legs):
    for i, (hip, knee, ankle) in enumerate(LEGS.get(legs, LEGS["stand"])):
        _limb(ctx, (hip, knee, ankle), "skin", 3.4)
        if i == 0:                        # media alta a rayas en una pierna
            _limb(ctx, (_lerp(hip, knee, 0.55), knee, ankle), "sock", 3.4)
            for k in (0.15, 0.5, 0.85):
                a, b = _lerp(knee, ankle, k - 0.07), _lerp(knee, ankle, k + 0.07)
                ctx.move_to(*a)
                ctx.line_to(*b)
                _c(ctx, "neon")
                ctx.set_line_width(3.4)
                ctx.set_line_cap(cairo.LINE_CAP_BUTT)
                ctx.stroke()
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        else:                             # tirita en la rodilla de la otra
            ctx.save()
            ctx.translate(*knee)
            ctx.rotate(-0.5)
            ctx.rectangle(-1.7, -0.7, 3.4, 1.4)
            _c(ctx, "hair2")
            ctx.fill()
            ctx.restore()
        ax, ay = ankle                    # bota con suela luminosa
        _poly(ctx, [(ax - 2.9, ay - 2.5), (ax + 2.6, ay - 2.5), (ax + 4.2, ay + 3.4), (ax - 3.2, ay + 3.4)])
        _fill_line(ctx, "boot", 0.8)
        ctx.rectangle(ax - 3.2, ay + 3.4, 7.4, 1.5)
        _fill_line(ctx, "hair2" if i else "neon", 0.6)
        ctx.rectangle(ax - 2.0, ay - 0.9, 3.4, 0.5)
        _c(ctx, "metal")
        ctx.fill()


def _torso(ctx):
    # pantalon corto con el bajo deshilachado
    _poly(ctx, [(17.5, 37), (30.5, 37), (31.5, 44), (29.5, 43), (27.8, 44.6), (25.5, 43.2),
                (24, 41.5), (22.5, 43.2), (20.2, 44.6), (18.5, 43), (16.5, 44)])
    _fill_line(ctx, "shorts", 0.8)
    # camiseta con un rayo
    _poly(ctx, [(18.5, 27.5), (29.5, 27.5), (30, 38), (18, 38)])
    _fill_line(ctx, "shirt", 0.7)
    _poly(ctx, [(24.6, 29.6), (22.2, 33.2), (23.8, 33.2), (22.9, 36.2), (26.2, 32.2), (24.5, 32.2), (25.6, 29.6)])
    _c(ctx, "neon")
    ctx.fill()
    # cinturon y cadena
    ctx.rectangle(17.8, 37.2, 12.4, 1.8)
    _fill_line(ctx, "boot", 0.5)
    ctx.rectangle(23, 37.4, 2, 1.4)
    _c(ctx, "metal")
    ctx.fill()
    ctx.move_to(19, 39.5)
    ctx.curve_to(19.5, 43, 22.5, 43, 23, 39.5)
    _c(ctx, "metal")
    ctx.set_line_width(0.5)
    ctx.set_dash([0.9, 0.6])
    ctx.stroke()
    ctx.set_dash([])
    # chaqueta corta abierta
    _poly(ctx, [(14.5, 27), (20.5, 26), (21.5, 35.5), (15, 36.5)])
    _fill_line(ctx, "jacket", 0.9)
    _poly(ctx, [(33.5, 27), (27.5, 26), (26.5, 35.5), (33, 36.5)])
    _fill_line(ctx, "jacket", 0.9)
    for x0, x1 in ((15, 21.4), (26.6, 33)):       # ribete inferior
        ctx.move_to(x0, 35.4)
        ctx.line_to(x1, 34.6 if x0 < 20 else 35.4)
        _c(ctx, "hair2")
        ctx.set_line_width(0.9)
        ctx.stroke()
    # cuello alto tipo braga
    _poly(ctx, [(18.5, 24.5), (29.5, 24.5), (30.5, 28.5), (17.5, 28.5)])
    _fill_line(ctx, "jacket_l", 0.8)
    ctx.move_to(19, 26.6)
    ctx.line_to(29, 26.6)
    _c(ctx, "neon")
    ctx.set_line_width(0.6)
    ctx.stroke()


def _arm_points(arms, side, t):
    sx = 16 if side < 0 else 32
    m = (lambda x: x) if side < 0 else (lambda x: 48 - x)
    pose = arms
    if arms == "wave":
        pose = "down" if side < 0 else "wave_up"
    if pose == "up":
        return (sx, 28.5), (m(11.5), 22), (m(12.5), 14.5)
    if pose == "wave_up":
        k = math.sin(t * 12) * 2
        return (sx, 28.5), (m(12), 21.5), (m(11) + k, 14)
    if pose == "out":
        return (sx, 28.5), (m(8.5), 30), (m(3.5), 27.5)
    return (sx, 28.5), (m(13.2), 35), (m(13.8), 41.5)


def _arms(ctx, arms, t):
    for side in (-1, 1):
        s, e, h = _arm_points(arms, side, t)
        if side < 0:                      # brazo con manga
            _limb(ctx, (s, e, h), "jacket", 4.0)
            a, b = _lerp(e, h, 0.66), _lerp(e, h, 0.78)
            ctx.move_to(*a)
            ctx.line_to(*b)
            _c(ctx, "hair2")
            ctx.set_line_width(4.0)
            ctx.set_line_cap(cairo.LINE_CAP_BUTT)
            ctx.stroke()
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
            _ellipse(ctx, h[0], h[1], 1.7, 1.7)
            _fill_line(ctx, "skin", 0.7)
        else:                             # brazo cibernetico
            _limb(ctx, (s, e), "metal_d", 3.4)
            _limb(ctx, (e, h), "metal", 3.0)
            for p, r in ((s, 2.3), (e, 1.9)):
                _ellipse(ctx, p[0], p[1], r, r)
                _fill_line(ctx, "metal_d", 0.6)
                _ellipse(ctx, p[0], p[1], r * 0.45, r * 0.45)
                _c(ctx, "neon")
                ctx.fill()
            for k in (0.35, 0.6):
                a = _lerp(e, h, k)
                _ellipse(ctx, a[0], a[1], 0.5, 0.5)
                _c(ctx, "ink")
                ctx.fill()
            _ellipse(ctx, h[0], h[1], 1.8, 1.8)
            _fill_line(ctx, "metal_d", 0.7)
            dx, dy = h[0] - e[0], h[1] - e[1]
            ln = math.hypot(dx, dy) or 1
            ux, uy = dx / ln, dy / ln
            for spread in (-0.7, 0, 0.7):  # dedos-garra
                ca, sa = math.cos(spread), math.sin(spread)
                fx, fy = ux * ca - uy * sa, ux * sa + uy * ca
                ctx.move_to(h[0] + fx * 1.2, h[1] + fy * 1.2)
                ctx.line_to(h[0] + fx * 3.0, h[1] + fy * 3.0)
                _c(ctx, "ink")
                ctx.set_line_width(1.3)
                ctx.stroke()
                ctx.move_to(h[0] + fx * 1.2, h[1] + fy * 1.2)
                ctx.line_to(h[0] + fx * 2.9, h[1] + fy * 2.9)
                _c(ctx, "metal")
                ctx.set_line_width(0.7)
                ctx.stroke()


def _eye(ctx, ex, ey, eyes, iris):
    if eyes == "blink":
        ctx.move_to(ex - 1.9, ey + 0.4)
        ctx.line_to(ex + 1.9, ey + 0.4)
        _c(ctx, "ink")
        ctx.set_line_width(0.8)
        ctx.stroke()
    elif eyes == "happy":
        ctx.move_to(ex - 1.9, ey + 0.9)
        ctx.curve_to(ex - 1, ey - 1.1, ex + 1, ey - 1.1, ex + 1.9, ey + 0.9)
        _c(ctx, "ink")
        ctx.set_line_width(0.9)
        ctx.stroke()
    else:
        _ellipse(ctx, ex, ey, 2.0, 1.7)
        _c(ctx, "white")
        ctx.fill()
        _ellipse(ctx, ex + 0.15, ey + 0.1, 1.25, 1.4)
        _c(ctx, iris)
        ctx.fill()
        ctx.rectangle(ex - 0.1, ey - 0.9, 0.5, 1.9)       # pupila rasgada
        _c(ctx, "ink")
        ctx.fill()
        _ellipse(ctx, ex - 0.45, ey - 0.5, 0.35, 0.35)
        _c(ctx, "white")
        ctx.fill()
        ctx.move_to(ex - 2.2, ey - 1.2)
        ctx.curve_to(ex - 1, ey - 2.2, ex + 1, ey - 2.2, ex + 2.3, ey - 1.1)
        _c(ctx, "ink")
        ctx.set_line_width(0.75)
        ctx.stroke()


def _head(ctx, eyes, mouth, t, flicker):
    ctx.rectangle(22.2, 22.5, 3.6, 3)
    _fill_line(ctx, "skin_s", 0.6)
    # cara
    ctx.new_path()
    ctx.move_to(16.2, 12.5)
    ctx.curve_to(16.2, 4.5, 31.8, 4.5, 31.8, 12.5)
    ctx.curve_to(31.8, 18.5, 28.2, 23.6, 24, 24)
    ctx.curve_to(19.8, 23.6, 16.2, 18.5, 16.2, 12.5)
    ctx.close_path()
    _fill_line(ctx, "skin", 0.9)

    _eye(ctx, 20.3, 16.2, eyes, "hair2")
    # visor sobre el otro ojo
    glow = 0.7 + 0.3 * math.sin(t * 4)
    ctx.move_to(31.8, 14.2)
    ctx.line_to(30, 14.6)
    _c(ctx, "ink")
    ctx.set_line_width(1.0)
    ctx.stroke()
    _poly(ctx, [(24.6, 13.6), (30.6, 13.2), (31, 18.2), (25.2, 18.8)])
    _c(ctx, "jacket")
    ctx.fill_preserve()
    _c(ctx, "metal")
    ctx.set_line_width(0.7)
    ctx.stroke()
    lens = "hair2" if flicker else "neon"
    if eyes == "blink":
        ctx.rectangle(25.8, 15.8, 4.2, 0.5)
        _c(ctx, lens, glow)
        ctx.fill()
    elif eyes == "happy":
        ctx.move_to(26, 16.9)
        ctx.curve_to(27, 14.6, 29, 14.6, 30, 16.6)
        _c(ctx, lens, glow)
        ctx.set_line_width(0.9)
        ctx.stroke()
    else:
        _ellipse(ctx, 27.9, 16, 1.5, 1.5)
        _c(ctx, lens, glow)
        ctx.fill()
        _ellipse(ctx, 27.9, 16, 0.55, 0.55)
        _c(ctx, "jacket")
        ctx.fill()
        scan = 14.4 + ((t * 2.5) % 1.0) * 3.4
        ctx.rectangle(25.4, scan, 5.2, 0.35)
        _c(ctx, lens, 0.55)
        ctx.fill()
    # ceja y tirita en la mejilla
    ctx.move_to(18.2, 12.6)
    ctx.line_to(22.4, 13.4)
    _c(ctx, "ink")
    ctx.set_line_width(0.9)
    ctx.stroke()
    ctx.save()
    ctx.translate(19.2, 20)
    ctx.rotate(0.45)
    ctx.rectangle(-1.6, -0.65, 3.2, 1.3)
    _fill_line(ctx, "shirt", 0.4)
    ctx.restore()

    mx, my = 24, 21
    if mouth == "open":
        _ellipse(ctx, mx, my + 0.2, 1.3, 1.1)
        _fill_line(ctx, "mouth", 0.5)
        _ellipse(ctx, mx, my + 0.8, 0.8, 0.4)
        _c(ctx, "tongue")
        ctx.fill()
    elif mouth == "smile":
        ctx.move_to(mx - 2.3, my - 0.6)
        ctx.curve_to(mx - 1, my + 1.7, mx + 1, my + 1.7, mx + 2.3, my - 0.6)
        ctx.close_path()
        _fill_line(ctx, "mouth", 0.5)
        _poly(ctx, [(mx - 1.5, my - 0.4), (mx - 0.6, my - 0.4), (mx - 1.05, my + 0.6)])   # colmillo
        _c(ctx, "white")
        ctx.fill()
    else:
        ctx.move_to(mx - 1.5, my - 0.1)
        ctx.curve_to(mx - 0.5, my + 0.5, mx + 0.6, my + 0.4, mx + 1.6, my - 0.4)
        _c(ctx, "ink")
        ctx.set_line_width(0.7)
        ctx.stroke()


def _front_hair(ctx, t):
    # flequillo a mordiscos
    _poly(ctx, [(14.6, 16.5), (14.2, 9), (17.5, 4.6), (24, 3), (30.5, 4.6), (33.8, 9), (33.4, 16.5),
                (31.6, 12.6), (30.2, 14.4), (28.4, 10.8), (26.4, 13.4), (24.4, 10.2), (22.2, 13.8),
                (20.2, 10.6), (18.4, 14.6), (16.6, 12.4)])
    _fill_line(ctx, "hair1", 0.9)
    # mechones laterales
    _poly(ctx, [(14.6, 13), (16.4, 13.5), (16.2, 22.5), (14.2, 25.5), (13.2, 20)])
    _fill_line(ctx, "hair1", 0.8)
    _poly(ctx, [(33.4, 13), (31.6, 13.5), (31.8, 21.5), (33.6, 24.5), (34.8, 19.5)])
    _fill_line(ctx, "hair1", 0.8)
    # mechas de color
    _poly(ctx, [(26.4, 4.2), (29, 4.9), (28.4, 10.8), (26.9, 12.4)])
    _c(ctx, "hair2")
    ctx.fill()
    _poly(ctx, [(14.4, 17.5), (16.2, 17), (16.2, 22.5), (14.2, 25.5)])
    _c(ctx, "hair2")
    ctx.fill()
    # antena con luz
    bob = math.sin(t * 3.1) * 1.3
    ctx.move_to(22.6, 3.6)
    ctx.curve_to(21.5, 0.5, 19 + bob, -0.6, 17.6 + bob, 0.9)
    for col, w in (("ink", 1.7), ("hair1", 0.9)):
        _c(ctx, col)
        ctx.set_line_width(w)
        ctx.stroke_preserve()
    ctx.new_path()
    _ellipse(ctx, 17.6 + bob, 0.9, 1.0, 1.0)
    _c(ctx, "hair2", 0.6 + 0.4 * math.sin(t * 6))
    ctx.fill_preserve()
    _c(ctx, "ink")
    ctx.set_line_width(0.4)
    ctx.stroke()


def _note(ctx, x, y):
    """Corchea que aparece al bailar."""
    _ellipse(ctx, x, y + 6.2, 1.9, 1.4)
    _fill_line(ctx, "hair2", 0.6)
    ctx.move_to(x + 1.7, y + 6)
    ctx.line_to(x + 1.7, y)
    ctx.line_to(x + 4.4, y + 1.6)
    for col, w in (("ink", 1.8), ("hair2", 0.9)):
        _c(ctx, col)
        ctx.set_line_width(w)
        ctx.stroke_preserve()
    ctx.new_path()


def _sparks(ctx, t):
    for i in range(5):
        ph = (t * (0.25 + i * 0.07) + i * 0.37) % 1.0
        x = 5 + (i * 9.7) % 38 + math.sin(t * 1.7 + i) * 2
        y = 58 - ph * 48
        a = math.sin(ph * math.pi) * 0.85
        _c(ctx, "neon" if i % 2 else "hair2", a)
        ctx.rectangle(x - 0.5, y - 0.5, 1.0, 1.0)
        ctx.fill()


def _draw(ctx, p, t, flicker):
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    _tail(ctx, t)
    _back_hair(ctx)
    _ears(ctx, t)
    _legs(ctx, p["legs"])
    _torso(ctx)
    _head(ctx, p["eyes"], p["mouth"], t, flicker)
    _front_hair(ctx, t)
    _arms(ctx, p["arms"], t)
    if p.get("note"):
        _note(ctx, 3.5 if p.get("note_flip") else 39.5, 3)


# ---------- render con glitch ----------
def render(ctx, pose, scale=3, ox=0, oy=0, facing=1, shadow=True, t=None, effects=True):
    """Dibuja a Nyra en un contexto cairo, con aberracion cromatica y cortes de glitch."""
    if t is None:
        t = time.time()
    rng = random.Random(int(t * 10))
    glitch = effects and rng.random() < 0.08   # ~8% del tiempo hay un glitch fuerte
    flicker = glitch and rng.random() < 0.5

    ctx.save()
    ctx.translate(ox, oy)
    ctx.scale(scale, scale)

    if shadow:
        _ellipse(ctx, 24, 61.6, 12, 1.6)
        ctx.set_source_rgba(0, 0, 0, 0.35)
        ctx.fill()

    if effects:
        _sparks(ctx, t)

    ctx.push_group()
    if facing < 0:
        ctx.translate(W, 0)
        ctx.scale(-1, 1)
    _draw(ctx, pose, t, flicker)
    pat = ctx.pop_group()

    off = 1.6 if glitch else 0.4
    for (r, g, b), dx in (((0.0, 1.0, 1.0), -off), ((1.0, 0.0, 0.8), off)) if effects else ():
        ctx.save()
        ctx.translate(dx, 0)
        ctx.set_source_rgba(r, g, b, 0.4)
        ctx.mask(pat)
        ctx.restore()

    if glitch:
        slices = [(rng.uniform(4, 56), rng.uniform(1.2, 3.5), rng.uniform(-4, 4)) for _ in range(2)]
        ctx.save()
        ctx.rectangle(-10, -10, W + 20, H + 20)
        for y, h, _ in slices:
            ctx.rectangle(-10, y, W + 20, h)
        ctx.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        ctx.clip()
        ctx.set_source(pat)
        ctx.paint()
        ctx.restore()
        for y, h, dx in slices:
            ctx.save()
            ctx.rectangle(-10, y, W + 20, h)
            ctx.clip()
            ctx.translate(dx, 0)
            ctx.set_source(pat)
            ctx.paint()
            ctx.restore()
    else:
        ctx.set_source(pat)
        ctx.paint()

    ctx.restore()


def draw_cursor(ctx, size=26, pressed=False):
    """El raton propio de Nyra: una flecha de neon distinta de tu cursor."""
    k = size / 26.0
    ctx.save()
    ctx.scale(k, k)
    _poly(ctx, [(2, 2), (2, 20), (7, 15.5), (10.5, 23), (14, 21.4), (10.6, 14.2), (17.5, 14)])
    _c(ctx, "hair2" if pressed else "neon")
    ctx.fill_preserve()
    _c(ctx, "ink")
    ctx.set_line_width(1.6)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.stroke()
    if pressed:
        _ellipse(ctx, 2, 2, 6, 6)
        _c(ctx, "hair2", 0.5)
        ctx.set_line_width(1.5)
        ctx.stroke()
    ctx.restore()


# ---------- dibujos propios ----------
POSE_FILES = ("idle", "blink", "happy", "talk", "wave", "walk1", "walk2", "dance1", "dance2")
_FALLBACK = {"blink": "idle", "happy": "idle", "talk": "idle", "wave": "happy",
             "walk1": "idle", "walk2": "walk1", "dance1": "happy", "dance2": "dance1"}


def pose_name(pose):
    """Traduce una pose al nombre de archivo que le corresponde."""
    if pose.get("note"):
        return "dance2" if pose.get("arms") == "out" else "dance1"
    if pose.get("arms") == "wave":
        return "wave"
    if pose.get("mouth") == "open":
        return "talk"
    if pose.get("legs") in ("walk1", "walk2"):
        return pose["legs"]
    if pose.get("eyes") == "blink":
        return "blink"
    if pose.get("eyes") == "happy":
        return "happy"
    return "idle"


class SpriteSet:
    """Carpeta con PNG transparentes: idle.png es obligatorio; el resto es opcional
    (blink, happy, talk, wave, walk1, walk2, dance1, dance2)."""

    def __init__(self, folder):
        self.images = {}
        for name in POSE_FILES:
            path = os.path.join(folder or "", name + ".png")
            if os.path.isfile(path):
                try:
                    self.images[name] = cairo.ImageSurface.create_from_png(path)
                except Exception:
                    pass

    def ok(self):
        return "idle" in self.images

    def _image(self, name):
        seen = set()
        while name not in self.images and name in _FALLBACK and name not in seen:
            seen.add(name)
            name = _FALLBACK[name]
        return self.images.get(name) or self.images["idle"]

    def render(self, ctx, pose, scale=3, ox=0, oy=0, facing=1):
        img = self._image(pose_name(pose))
        box_w, box_h = W * scale, H * scale
        k = min(box_w / img.get_width(), box_h / img.get_height())
        w, h = img.get_width() * k, img.get_height() * k
        ctx.save()
        ctx.translate(ox + (box_w - w) / 2, oy + box_h - h)     # centrado y apoyado en el suelo
        if facing < 0:
            ctx.translate(w, 0)
            ctx.scale(-1, 1)
        ctx.scale(k, k)
        ctx.set_source_surface(img, 0, 0)
        ctx.get_source().set_filter(cairo.FILTER_BILINEAR)
        ctx.paint()
        ctx.restore()
