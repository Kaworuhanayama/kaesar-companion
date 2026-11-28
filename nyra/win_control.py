"""Manos y ojos del personaje en Windows: captura, su raton, teclado, ventanas y comandos.

Lo usa el servidor de herramientas (nyra_mcp.py) cuando el nivel de control es
«total». Mismas funciones que control.py (Linux), hechas con la API de Windows:
  - pantalla: mss (captura del monitor donde esta el personaje)
  - raton:    SetCursorPos + SendInput. Windows tiene un solo puntero, asi que
              el personaje lo usa un instante, dibuja su propio cursor encima y
              te devuelve el tuyo a donde estaba.
  - teclado:  SendInput (texto Unicode y atajos)
  - ventanas: EnumWindows / SetForegroundWindow / WM_CLOSE
  - comandos: PowerShell, siempre con tu permiso (salvo los que marques «Siempre»)
"""

import ctypes
import io
import os
import re
import subprocess
import time
from ctypes import wintypes

import config as nyra_config
from control import DANGEROUS as _UNIX_DANGEROUS
from control import KEY_ALIASES, MOD_ALIASES, ControlError  # noqa: F401  (mismos nombres que en Linux)

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Coordenadas en pixeles reales de la pantalla, aunque Windows tenga el escalado al 125 % o 150 %.
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))        # PER_MONITOR_AWARE_V2
except (AttributeError, OSError):
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        user32.SetProcessDPIAware()

ULONG_PTR = ctypes.c_size_t
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x1, 0x2, 0x4
MOUSE = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
MOUSEEVENTF_WHEEL = 0x0800


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT


def _send(*inputs):
    arr = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) != len(inputs):
        raise ControlError("Windows bloqueó la acción (pasa con ventanas de administrador o la pantalla de bloqueo).")


def _mouse(flags, data=0):
    return INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, ctypes.c_ulong(data & 0xFFFFFFFF).value, flags, 0, 0))


def _key(vk=0, scan=0, flags=0):
    return INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(vk, scan, flags, 0, 0))


# ---------------------------------------------------------------- pantalla
def screenshot(region=None, max_width=1280):
    """Captura un monitor. region = (x, y, ancho, alto) en pixeles reales, o None para el principal.
    Devuelve (png_bytes, ancho, alto) ya reducida para la IA."""
    try:
        import mss
        from PIL import Image
    except ImportError:
        raise ControlError("Faltan librerías para ver la pantalla. Vuelve a ejecutar Instalar.bat.")
    with mss.mss() as grabber:
        if region:
            x, y, w, h = [int(v) for v in region]
            mon = {"left": x, "top": y, "width": w, "height": h}
        else:
            mon = grabber.monitors[1]
        shot = grabber.grab(mon)
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    w, h = img.size
    k = min(1.0, max_width / float(w))
    if k < 1.0:
        img = img.resize((max(1, int(w * k)), max(1, int(h * k))), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue(), img.size[0], img.size[1]


def screen_rects():
    """Monitores en pixeles reales: lista de (x, y, ancho, alto); el primero es el principal."""
    rects = []
    MONITORENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                         ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(_h, _dc, rect, _lp):
        r = rect.contents
        rects.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return True
    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    rects.sort(key=lambda r: (r[0] != 0 or r[1] != 0, r[0], r[1]))
    return rects


# ---------------------------------------------------------------- raton
class Pointer:
    """El «raton» del personaje. layout_w/h se aceptan por compatibilidad con Linux."""

    def __init__(self, layout_w=0, layout_h=0):
        self.pos = None

    def move(self, x, y):
        self.pos = (int(round(x)), int(round(y)))
        if not user32.SetCursorPos(*self.pos):
            raise ControlError("Windows no me dejó mover el ratón.")

    def button(self, name, pressed):
        down, up = MOUSE.get(name, MOUSE["left"])
        _send(_mouse(down if pressed else up))

    def click(self, name="left", double=False):
        for i in range(2 if double else 1):
            self.button(name, True)
            time.sleep(0.02)
            self.button(name, False)
            if double and i == 0:
                time.sleep(0.06)

    def scroll(self, steps):
        # steps > 0 baja (como en Linux); en Windows la rueda hacia abajo es negativa.
        for _ in range(abs(int(steps))):
            _send(_mouse(MOUSEEVENTF_WHEEL, -120 if steps > 0 else 120))
            time.sleep(0.02)

    def close(self):
        pass


def real_cursor_pos():
    """Posicion de TU cursor, para devolverlo a su sitio despues de cada clic."""
    pt = wintypes.POINT()
    if user32.GetCursorPos(ctypes.byref(pt)):
        return pt.x, pt.y
    return None


# ---------------------------------------------------------------- teclado
VK_NAMES = {
    "Return": 0x0D, "Escape": 0x1B, "Tab": 0x09, "space": 0x20, "BackSpace": 0x08, "Delete": 0x2E,
    "Up": 0x26, "Down": 0x28, "Left": 0x25, "Right": 0x27, "Home": 0x24, "End": 0x23,
    "Prior": 0x21, "Next": 0x22, "Insert": 0x2D, "Print": 0x2C, "Menu": 0x5D,
}
EXTENDED = {0x2E, 0x26, 0x28, 0x25, 0x27, 0x24, 0x23, 0x21, 0x22, 0x2D, 0x5D, 0x5B, 0x5C}
MOD_VK = {"ctrl": [0x11], "shift": [0x10], "alt": [0x12], "altgr": [0x11, 0x12], "logo": [0x5B]}


def _vk_for(key):
    """Codigo de tecla virtual para un nombre («Return», «F4», «t», «1»). Devuelve (vk, mayusculas)."""
    if key in VK_NAMES:
        return VK_NAMES[key], False
    m = re.fullmatch(r"[fF]([1-9]|1[0-9]|2[0-4])", key)
    if m:
        return 0x6F + int(m.group(1)), False
    if len(key) == 1:
        ch = key
        if ch.isalpha() and ch.isascii():
            return ord(ch.upper()), False
        if ch.isdigit():
            return ord(ch), False
        res = user32.VkKeyScanW(ord(ch))
        if res == -1 or res == 0xFFFF:
            raise ControlError(f"No sé pulsar la tecla «{key}» con este teclado.")
        return res & 0xFF, bool(res & 0x100)
    raise ControlError(f"No conozco la tecla «{key}».")


def _down_up(vk, up=False):
    flags = (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0) | (KEYEVENTF_KEYUP if up else 0)
    return _key(vk=vk, flags=flags)


def type_text(text):
    if not text:
        return
    time.sleep(0.1)
    for ch in text:
        if ch == "\n":
            _send(_down_up(0x0D), _down_up(0x0D, True))
        elif ch == "\t":
            _send(_down_up(0x09), _down_up(0x09, True))
        elif ch == "\r":
            continue
        else:
            data = ch.encode("utf-16-le")
            units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
            events = []
            for u in units:
                events.append(_key(scan=u, flags=KEYEVENTF_UNICODE))
                events.append(_key(scan=u, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
            _send(*events)
        time.sleep(0.006)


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
        mods += MOD_VK[mod]
    if key.lower() in MOD_ALIASES:
        if mods or MOD_ALIASES[key.lower()] != "logo":
            raise ControlError("Indica una tecla además del modificador.")
        vk, shift = MOD_VK["logo"][0], False                           # «super» solo: abre el menú Inicio
    else:
        vk, shift = _vk_for(KEY_ALIASES.get(key.lower(), key))
    if shift and 0x10 not in mods:
        mods.append(0x10)
    downs = [_down_up(m) for m in mods] + [_down_up(vk)]
    ups = [_down_up(vk, True)] + [_down_up(m, True) for m in reversed(mods)]
    _send(*downs)
    time.sleep(0.03)
    _send(*ups)


# ---------------------------------------------------------------- ventanas
GWL_EXSTYLE, WS_EX_TOOLWINDOW = -20, 0x00000080
GW_OWNER = 4
SW_RESTORE = 9
WM_CLOSE = 0x0010
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
OWN_TITLES = ("nyra", "kaesar")          # las ventanas del propio personaje no se listan

user32.GetWindowLongW.restype = ctypes.c_long
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindow.restype = wintypes.HWND
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)


def _cloaked(hwnd):
    try:
        value = ctypes.c_int(0)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(value),
                                                   ctypes.sizeof(value))
        return value.value != 0
    except (AttributeError, OSError):
        return False


def _process_name(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return "?", pid.value
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.splitext(os.path.basename(buf.value))[0], pid.value
        return "?", pid.value
    finally:
        kernel32.CloseHandle(handle)


def list_windows():
    out = []
    focused = user32.GetForegroundWindow() or 0
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
            return True
        if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW or _cloaked(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        app, pid = _process_name(hwnd)
        if title in ("Program Manager", "Windows Input Experience") or (
                app.lower().startswith("python") and title.lower().startswith(OWN_TITLES)):
            return True
        out.append({"id": int(hwnd), "title": title, "app": app, "workspace": "",
                    "focused": int(hwnd) == int(focused or 0), "pid": pid})
        return True
    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def _find_window(query):
    q = query.strip().lower()
    wins = list_windows()
    for w in wins:
        if q == str(w["id"]).lower():
            return w
    exact = [w for w in wins if q == w["app"].lower()]
    matches = exact or [w for w in wins if q in w["title"].lower() or q in w["app"].lower()]
    if not matches:
        raise ControlError(f"No hay ninguna ventana que coincida con «{query}».")
    return matches[0]


def focus_window(query):
    w = _find_window(query)
    hwnd = wintypes.HWND(w["id"])
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    # Windows solo deja traer ventanas al frente tras una tecla: un Alt suelto lo desbloquea.
    _send(_down_up(0x12), _down_up(0x12, True))
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    return w


def close_window(query):
    w = _find_window(query)
    user32.PostMessageW(wintypes.HWND(w["id"]), WM_CLOSE, 0, 0)
    return w


# ---------------------------------------------------------------- comandos
# Comandos de Windows que siempre piden permiso, aunque hayas aprobado ese programa con «Siempre».
DANGEROUS = re.compile(
    r"(Remove-Item\b.*-(Recurse|Force)|\brm\b.*-(r|Recurse|Force)|\b(rd|rmdir)\b.*/s|\bdel\b.*/[sqf]|"
    r"\berase\b|\bformat(-volume)?\b|\bdiskpart\b|\bclear-disk\b|\binitialize-disk\b|\bcipher\b.*/w|"
    r"\b(Stop|Restart)-Computer\b|\bshutdown\b|\blogoff\b|\breg\s+(delete|add|import)\b|"
    r"Remove-ItemProperty|Set-ItemProperty.*HKLM|\bbcdedit\b|\btakeown\b|\bicacls\b|\bvssadmin\b|"
    r"Set-ExecutionPolicy|\bnet\s+(user|localgroup)\b|-Verb\s+RunAs|\brunas\b|"
    r"(Invoke-Expression|\biex\b)|Invoke-WebRequest.*\|\s*\w|\b(irm|iwr|curl|wget)\b.*\|\s*(iex|Invoke-Expression)|"
    r"Stop-Process|\btaskkill\b|\bwmic\b|\bschtasks\b|Disable-|Uninstall-|\bwinget\s+uninstall\b|"
    r"\bgit\s+push\b|\bmklink\b|Move-Item.*\\Windows\\|>\s*[A-Za-z]:\\Windows)", re.I)


def is_dangerous(command):
    return bool(DANGEROUS.search(command) or _UNIX_DANGEROUS.search(command))


def program_of(command):
    """Primer programa de un comando simple, o None si encadena varios."""
    if re.search(r"[;&|`$(){}<>\n]", command):
        return None
    parts = command.strip().split()
    if not parts:
        return None
    name = os.path.basename(parts[0].strip('"\'')).lower()
    return name[:-4] if name.endswith(".exe") else name


def run_command(command, timeout=60):
    """Ejecuta un comando de PowerShell en tu carpeta personal y devuelve (codigo, salida)."""
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; "
              + command)
    proc = subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                             "-Command", script],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            cwd=os.path.expanduser("~"), env=nyra_config.child_env(), **nyra_config.hidden())
    try:
        raw, _ = proc.communicate(timeout=timeout)
        code = proc.returncode
        out = raw.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                       **nyra_config.hidden())
        raw, _ = proc.communicate()
        out = (raw or b"").decode("utf-8", "replace") + f"\n[Detenido: superó {timeout} segundos]"
        code = 124
    if len(out) > 6000:
        out = out[:3000] + "\n[…salida recortada…]\n" + out[-2500:]
    return code, out
