"""Kaesar: el busto de marmol, dibujado con tramado de puntos.

Las poses vienen ya esculpidas e iluminadas en assets/kaesar/*.png (escala de
grises con transparencia; ver tools/render_bust.py). Aqui se convierten en
puntos de dos tonos con un tramado ordenado (matriz de Bayer), usando los
colores elegidos en Ajustes, y se guardan en cache por tamaño y color.
"""

import os
import random
import time

import cairo

import sprite

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "kaesar")
DEFAULT_COLORS = {"light": "#eadccd", "dark": "#1b1416", "accent": "#ff2e87"}

# Matriz de Bayer 8x8 normalizada a (0, 1)
def _bayer(n):
    if n == 1:
        return [[0]]
    m = _bayer(n // 2)
    h = n // 2
    return [[4 * m[y % h][x % h] + [[0, 2], [3, 1]][y // h][x // h] for x in range(n)] for y in range(n)]


BAYER = [[(v + 0.5) / 64.0 for v in row] for row in _bayer(8)]


def _rgb(value, fallback):
    try:
        return sprite.hex_to_rgb(value)
    except (ValueError, TypeError):
        return sprite.hex_to_rgb(fallback)


class StatueSet:
    def __init__(self, folder=ASSETS):
        self.images = {}
        for name in sprite.POSE_FILES:
            path = os.path.join(folder, name + ".png")
            if os.path.isfile(path):
                try:
                    self.images[name] = cairo.ImageSurface.create_from_png(path)
                except Exception:
                    pass
        self.cache = {}
        self.colors = dict(DEFAULT_COLORS)

    def ok(self):
        return "idle" in self.images

    def set_colors(self, colors):
        new = dict(DEFAULT_COLORS)
        new.update({k: v for k, v in (colors or {}).items() if k in new})
        if new != self.colors:
            self.colors = new
            self.cache.clear()

    def _image(self, name):
        seen = set()
        while name not in self.images and name in sprite._FALLBACK and name not in seen:
            seen.add(name)
            name = sprite._FALLBACK[name]
        return self.images.get(name) or self.images["idle"]

    @staticmethod
    def cell_for(scale):
        """Tamaño del punto en pixeles de pantalla: crece con el personaje."""
        return max(1, scale // 3)

    def dithered(self, name, scale):
        """Superficie tramada (a resolucion de puntos) para una pose y un tamaño."""
        cell = self.cell_for(scale)
        key = (name, scale)
        if key in self.cache:
            return self.cache[key], cell
        src = self._image(name)
        gw = max(8, int(sprite.W * scale / cell))
        gh = max(8, int(sprite.H * scale / cell))
        small = cairo.ImageSurface(cairo.FORMAT_ARGB32, gw, gh)
        ctx = cairo.Context(small)
        ctx.scale(gw / src.get_width(), gh / src.get_height())
        ctx.set_source_surface(src, 0, 0)
        ctx.get_source().set_filter(cairo.FILTER_GOOD)
        ctx.paint()
        small.flush()
        data = small.get_data()
        stride = small.get_stride()

        light = _rgb(self.colors["light"], DEFAULT_COLORS["light"])
        dark = _rgb(self.colors["dark"], DEFAULT_COLORS["dark"])
        lb = bytes([int(light[2] * 255), int(light[1] * 255), int(light[0] * 255), 255])
        db = bytes([int(dark[2] * 255), int(dark[1] * 255), int(dark[0] * 255), 255])
        empty = bytes(4)

        out = bytearray(stride * gh)
        for y in range(gh):
            row = BAYER[y % 8]
            base = y * stride
            for x in range(gw):
                i = base + x * 4
                a = data[i + 3]
                if a < 110:
                    out[i:i + 4] = empty
                    continue
                g = data[i] / a                                  # gris (estaba premultiplicado)
                g = min(1.0, max(0.0, (g - 0.06) / 0.80)) ** 0.72  # mas luz en los medios tonos
                out[i:i + 4] = lb if g > row[x % 8] else db
        surf = cairo.ImageSurface.create_for_data(out, cairo.FORMAT_ARGB32, gw, gh, stride)
        self.cache[key] = surf
        return surf, cell

    def render(self, ctx, pose, scale=3, ox=0, oy=0, facing=1, effects=True, t=None):
        surf, cell = self.dithered(sprite.pose_name(pose), scale)
        if t is None:
            t = time.time()
        rng = random.Random(int(t * 10))
        glitch = effects and rng.random() < 0.06
        box_w = sprite.W * scale

        ctx.save()
        ctx.translate(ox, oy)
        if facing < 0:
            ctx.translate(box_w, 0)
            ctx.scale(-1, 1)
        ctx.scale(cell, cell)
        gw, gh = surf.get_width(), surf.get_height()

        def paint(dx=0.0):
            ctx.set_source_surface(surf, dx, 0)
            ctx.get_source().set_filter(cairo.FILTER_NEAREST)

        if glitch:
            bands = [(int(rng.uniform(0, gh - 6)), int(rng.uniform(2, 6)), rng.choice([-3, -2, 2, 3]))
                     for _ in range(2)]
            ctx.save()
            ctx.rectangle(-10, -10, gw + 20, gh + 20)
            for y, h, _dx in bands:
                ctx.rectangle(-10, y, gw + 20, h)
            ctx.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
            ctx.clip()
            paint()
            ctx.paint()
            ctx.restore()
            accent = _rgb(self.colors["accent"], DEFAULT_COLORS["accent"])
            for y, h, dx in bands:
                ctx.save()
                ctx.rectangle(-10, y, gw + 20, h)
                ctx.clip()
                paint(dx)
                ctx.paint()
                ctx.set_source_rgba(*accent, 0.55)            # el corte se tiñe del color de acento
                ctx.mask_surface(surf, dx, 0)
                ctx.restore()
        else:
            paint()
            ctx.paint()

        if effects:                                           # linea de escaneo que baja despacio
            accent = _rgb(self.colors["accent"], DEFAULT_COLORS["accent"])
            y = int(((t * 0.18) % 1.0) * gh * 1.6)
            if y < gh:
                ctx.save()
                ctx.rectangle(0, y, gw, 1)
                ctx.clip()
                ctx.set_source_rgba(*accent, 0.8)
                ctx.mask_surface(surf, 0, 0)
                ctx.restore()
        ctx.restore()


def draw_badge(ctx, statue, size):
    """Icono cuadrado con la cabeza del busto (para el lanzador de aplicaciones)."""
    surf, cell = statue.dithered("idle", 6)
    k = size / (sprite.W * 6 * 0.62)
    ctx.save()
    ctx.scale(k, k)
    ctx.translate(-sprite.W * 6 * 0.19, -2)
    ctx.scale(cell, cell)
    ctx.set_source_surface(surf, 0, 0)
    ctx.get_source().set_filter(cairo.FILTER_NEAREST)
    ctx.paint()
    ctx.restore()
