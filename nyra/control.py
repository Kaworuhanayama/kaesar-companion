"""Manos y ojos de Nyra: captura de pantalla, raton virtual, teclado, ventanas y comandos.

Lo usa el servidor de herramientas (nyra_mcp.py) cuando el nivel de control es
«total». Funciona en compositores Wayland basados en wlroots y en Hyprland:
  - pantalla: grim
  - raton:    protocolo wlr-virtual-pointer (via pywayland)
  - teclado:  wtype
  - ventanas: hyprctl (Hyprland) o swaymsg (Sway)
"""

import io
import json
import os
import re
import shutil
import signal
import subprocess
import time

BTN = {"left": 0x110, "right": 0x111, "middle": 0x112}

KEY_ALIASES = {
    "enter": "Return", "return": "Return", "intro": "Return", "esc": "Escape", "escape": "Escape",
    "tab": "Tab", "space": "space", "espacio": "space", "backspace": "BackSpace", "borrar": "BackSpace",
    "delete": "Delete", "del": "Delete", "supr": "Delete", "up": "Up", "down": "Down", "left": "Left",
    "right": "Right", "arriba": "Up", "abajo": "Down", "izquierda": "Left", "derecha": "Right",
    "home": "Home", "inicio": "Home", "end": "End", "fin": "End", "pageup": "Prior", "pgup": "Prior",
    "pagedown": "Next", "pgdn": "Next", "insert": "Insert", "print": "Print", "menu": "Menu",
}
MOD_ALIASES = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift", "mayus": "shift", "alt": "alt",
               "altgr": "altgr", "super": "logo", "win": "logo", "meta": "logo", "logo": "logo", "cmd": "logo"}

# Comandos que siempre piden permiso, aunque hayas aprobado ese programa con «Siempre».
DANGEROUS = re.compile(
    r"(\bsudo\b|\bsu\b|\bdoas\b|\brm\s+-[a-zA-Z]*[rf]|\bmkfs|\bdd\s+.*of=|\bshred\b|\bwipefs\b|"
    r">\s*/dev/|\bshutdown\b|\breboot\b|\bpoweroff\b|\bsystemctl\s+(poweroff|reboot|halt)|"
    r"\bchmod\s+-R|\bchown\s+-R|\bpacman\s+-R|\bapt(-get)?\s+(remove|purge)|\bdnf\s+remove|"
    r"\|\s*(ba|z|fi)?sh\b|:\(\)\s*\{|\bgit\s+push\b|\bcurl\b.*\|\s*\w*sh|\bkillall\b|\bpkill\b)", re.I)


class ControlError(Exception):
    pass


def _clean_env():
    env = dict(os.environ)
    env.pop("LD_PRELOAD", None)
    return env


def _run(cmd, timeout=10, input_text=None):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              input=input_text, env=_clean_env())
    except FileNotFoundError:
        raise ControlError(f"Falta el programa «{cmd[0]}». Instálalo o vuelve a ejecutar install.sh.")
    except subprocess.TimeoutExpired:
        raise ControlError(f"«{cmd[0]}» tardó demasiado.")


# ---------------------------------------------------------------- pantalla
def screenshot(connector=None, max_width=1280):
    """Captura la pantalla. Devuelve (png_bytes, ancho, alto) ya reducida para la IA."""
    import cairo
    cmd = ["grim"] + (["-o", connector] if connector else []) + ["-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=10, env=_clean_env())
        if proc.returncode != 0 and connector:
            proc = subprocess.run(["grim", "-"], capture_output=True, timeout=10, env=_clean_env())
    except FileNotFoundError:
        raise ControlError("Falta «grim» para ver la pantalla. Instálalo o vuelve a ejecutar install.sh.")
    except subprocess.TimeoutExpired:
        raise ControlError("La captura de pantalla tardó demasiado.")
    if proc.returncode != 0 or not proc.stdout:
        raise ControlError("No pude capturar la pantalla: " + proc.stderr.decode("utf-8", "replace")[:200])
    src = cairo.ImageSurface.create_from_png(io.BytesIO(proc.stdout))
    w, h = src.get_width(), src.get_height()
    k = min(1.0, max_width / float(w))
    out_w, out_h = max(1, int(w * k)), max(1, int(h * k))
    dst = cairo.ImageSurface(cairo.FORMAT_RGB24, out_w, out_h)
    ctx = cairo.Context(dst)
    ctx.scale(k, k)
    ctx.set_source_surface(src, 0, 0)
    ctx.get_source().set_filter(cairo.FILTER_GOOD)
    ctx.paint()
    buf = io.BytesIO()
    dst.write_to_png(buf)
    return buf.getvalue(), out_w, out_h


# ---------------------------------------------------------------- raton
class Pointer:
    """Raton virtual. No necesita permisos especiales ni demonios."""

    def __init__(self, layout_w, layout_h):
        try:
            from pywayland.client import Display
            from pywayland.protocol.wayland import WlSeat
            from wlproto.wlr_virtual_pointer_unstable_v1 import ZwlrVirtualPointerManagerV1
        except ImportError:
            raise ControlError("Falta pywayland para mover el ratón (paquete python-pywayland).")
        self.w, self.h = int(layout_w), int(layout_h)
        self.display = Display()
        try:
            self.display.connect()
        except Exception as e:
            raise ControlError(f"No pude conectar con Wayland: {e}")
        found = {}

        def on_global(registry, name, iface, version):
            if iface == "zwlr_virtual_pointer_manager_v1":
                found["mgr"] = registry.bind(name, ZwlrVirtualPointerManagerV1, 1)
            elif iface == "wl_seat" and "seat" not in found:
                found["seat"] = registry.bind(name, WlSeat, 1)
        registry = self.display.get_registry()
        registry.dispatcher["global"] = on_global
        self.display.roundtrip()
        self.display.roundtrip()
        if "mgr" not in found:
            raise ControlError("Tu compositor no permite un ratón virtual (wlr-virtual-pointer).")
        self.ptr = found["mgr"].create_virtual_pointer(found.get("seat"))
        self.display.roundtrip()
        time.sleep(0.15)

    @staticmethod
    def _ms():
        return int(time.monotonic() * 1000) & 0x7FFFFFFF

    def _flush(self):
        self.ptr.frame()
        self.display.roundtrip()

    def move(self, x, y):
        x, y = max(0, min(self.w - 1, int(x))), max(0, min(self.h - 1, int(y)))
        self.ptr.motion_absolute(self._ms(), x, y, self.w, self.h)
        self._flush()

    def button(self, name, pressed):
        self.ptr.button(self._ms(), BTN.get(name, BTN["left"]), 1 if pressed else 0)
        self._flush()

    def click(self, name="left", double=False):
        for _ in range(2 if double else 1):
            self.button(name, True)
            time.sleep(0.06)
            self.button(name, False)
            time.sleep(0.09)

    def scroll(self, steps):
        """steps > 0 baja, steps < 0 sube."""
        direction = 1 if steps > 0 else -1
        for _ in range(abs(int(steps))):
            self.ptr.axis_source(0)                               # rueda
            self.ptr.axis_discrete(self._ms(), 0, 15.0 * direction, direction)
            self._flush()
            time.sleep(0.03)

    def close(self):
        try:
            self.display.disconnect()
        except Exception:
            pass


def real_cursor_pos():
    """Posicion de TU cursor (para devolverlo a su sitio). Solo Hyprland lo permite."""
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
        try:
            out = _run(["hyprctl", "cursorpos"], 3).stdout
            x, y = [int(float(v)) for v in out.strip().split(",")[:2]]
            return x, y
        except (ControlError, ValueError):
            pass
    return None


# ---------------------------------------------------------------- teclado
def type_text(text):
    if not text:
        return
    # -s: pequena pausa inicial; sin ella algunos compositores pierden la primera letra.
    proc = _run(["wtype", "-s", "160", "-d", "8", "--", text], timeout=30 + len(text) // 20)
    if proc.returncode != 0:
        raise ControlError("No pude escribir: " + proc.stderr.strip()[:200])


def press_key(combo):
    """Pulsa una tecla o atajo: «Return», «ctrl+c», «super+1», «alt+F4», «ctrl+shift+t»."""
    parts = [p.strip() for p in re.split(r"\s*\+\s*", combo.strip()) if p.strip()]
    if not parts:
        raise ControlError("Atajo vacío.")
    mods, key = [], parts[-1]
    for p in parts[:-1]:
        mod = MOD_ALIASES.get(p.lower())
        if not mod:
            raise ControlError(f"No conozco el modificador «{p}».")
        mods.append(mod)
    if key.lower() in MOD_ALIASES and not mods:
        raise ControlError("Indica una tecla además del modificador.")
    key = KEY_ALIASES.get(key.lower(), key if len(key) > 1 else key.lower() if mods else key)
    cmd = ["wtype", "-s", "120"]
    for m in mods:
        cmd += ["-M", m]
    cmd += ["-k", key]
    for m in reversed(mods):
        cmd += ["-m", m]
    proc = _run(cmd, 5)
    if proc.returncode != 0:
        raise ControlError(f"No pude pulsar «{combo}»: " + proc.stderr.strip()[:200])


# ---------------------------------------------------------------- ventanas
def _hypr():
    return bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")) and shutil.which("hyprctl")


def _sway():
    return bool(os.environ.get("SWAYSOCK")) and shutil.which("swaymsg")


def list_windows():
    """Lista de ventanas abiertas: [{id, title, app, workspace, focused}]."""
    if _hypr():
        data = json.loads(_run(["hyprctl", "clients", "-j"]).stdout or "[]")
        return [{"id": c.get("address"), "title": c.get("title", ""), "app": c.get("class", ""),
                 "workspace": (c.get("workspace") or {}).get("name", ""),
                 "focused": c.get("focusHistoryID") == 0} for c in data if c.get("mapped", True)]
    if _sway():
        tree = json.loads(_run(["swaymsg", "-t", "get_tree"]).stdout or "{}")
        out = []

        def walk(node, ws=""):
            if node.get("type") == "workspace":
                ws = node.get("name", "")
            if node.get("type") in ("con", "floating_con") and node.get("name") and not node.get("nodes"):
                out.append({"id": str(node.get("id")), "title": node.get("name", ""),
                            "app": node.get("app_id") or (node.get("window_properties") or {}).get("class", ""),
                            "workspace": ws, "focused": bool(node.get("focused"))})
            for child in node.get("nodes", []) + node.get("floating_nodes", []):
                walk(child, ws)
        walk(tree)
        return out
    raise ControlError("Solo sé manejar ventanas en Hyprland y Sway.")


def _find_window(query):
    q = query.strip().lower()
    wins = list_windows()
    for w in wins:
        if q == str(w["id"]).lower():
            return w
    matches = [w for w in wins if q in w["title"].lower() or q in w["app"].lower()]
    if not matches:
        raise ControlError(f"No hay ninguna ventana que coincida con «{query}».")
    return matches[0]


def focus_window(query):
    w = _find_window(query)
    if _hypr():
        _run(["hyprctl", "dispatch", "focuswindow", f"address:{w['id']}"])
    else:
        _run(["swaymsg", f"[con_id={w['id']}]", "focus"])
    return w


def close_window(query):
    w = _find_window(query)
    if _hypr():
        _run(["hyprctl", "dispatch", "closewindow", f"address:{w['id']}"])
    else:
        _run(["swaymsg", f"[con_id={w['id']}]", "kill"])
    return w


# ---------------------------------------------------------------- comandos
def is_dangerous(command):
    return bool(DANGEROUS.search(command))


def program_of(command):
    """Primer programa de un comando simple, o None si encadena varios."""
    if re.search(r"[;&|`$(){}<>\n]", command):
        return None
    parts = command.strip().split()
    return os.path.basename(parts[0]) if parts else None


def run_command(command, timeout=60):
    """Ejecuta un comando de terminal y devuelve (codigo, salida)."""
    proc = subprocess.Popen(["bash", "-c", command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, text=True, errors="replace",
                            cwd=os.path.expanduser("~"), env=_clean_env(), start_new_session=True)
    try:
        out, _ = proc.communicate(timeout=timeout)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGTERM)
        out, _ = proc.communicate()
        out = (out or "") + f"\n[Detenido: superó {timeout} segundos]"
        code = 124
    out = out or ""
    if len(out) > 6000:
        out = out[:3000] + "\n[…salida recortada…]\n" + out[-2500:]
    return code, out
