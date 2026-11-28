"""Utilidades de Windows para la interfaz: atajo global, inicio con Windows y pantalla completa.

Fuera de Windows todas las funciones existen pero no hacen nada (asi la interfaz
se puede probar en Linux).
"""

import os
import subprocess
import sys
import threading

import config as nyra_config

IS_WINDOWS = os.name == "nt"
if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetDesktopWindow.restype = wintypes.HWND
    user32.GetShellWindow.restype = wintypes.HWND
    user32.MonitorFromWindow.restype = wintypes.HANDLE

# Atajos que se pueden elegir en Ajustes → Voz (etiqueta, valor).
HOTKEYS = [("Alt + Z", "alt+z"), ("Ctrl + Alt + K", "ctrl+alt+k"), ("Ctrl + Shift + Espacio", "ctrl+shift+space"),
           ("Alt + Q", "alt+q"), ("F9", "f9"), ("Ninguno", "")]
MODS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000
VKS = {"space": 0x20, **{f"f{i}": 0x6F + i for i in range(1, 13)}}
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012


def parse_hotkey(text):
    """«ctrl+alt+k» -> (modificadores, tecla virtual) o None."""
    parts = [p.strip().lower() for p in (text or "").split("+") if p.strip()]
    if not parts:
        return None
    mods = 0
    for p in parts[:-1]:
        if p not in MODS:
            return None
        mods |= MODS[p]
    key = parts[-1]
    if key in VKS:
        vk = VKS[key]
    elif len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    else:
        return None
    return mods, vk


class GlobalHotkey:
    """Atajo de teclado que funciona aunque el personaje no tenga el foco (RegisterHotKey).
    `callback` se llama desde otro hilo: hay que llevarlo al de la interfaz."""

    def __init__(self, callback):
        self.callback = callback
        self.thread = None
        self.thread_id = None
        self.error = ""

    def set(self, text):
        self.stop()
        parsed = parse_hotkey(text)
        if not IS_WINDOWS or parsed is None:
            return parsed is not None or not text
        ready = threading.Event()
        self.error = ""

        def loop():
            self.thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
            if not user32.RegisterHotKey(None, 1, parsed[0] | MOD_NOREPEAT, parsed[1]):
                self.error = "Ese atajo ya lo usa otro programa. Elige otro en Ajustes → Voz."
                ready.set()
                return
            ready.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    try:
                        self.callback()
                    except Exception as e:
                        print(f"[kaesar] fallo del atajo: {e}", flush=True)
            user32.UnregisterHotKey(None, 1)
        self.thread = threading.Thread(target=loop, daemon=True)
        self.thread.start()
        ready.wait(2)
        return not self.error

    def stop(self):
        if IS_WINDOWS and self.thread and self.thread.is_alive() and self.thread_id:
            user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
            self.thread.join(1)
        self.thread = self.thread_id = None


# ---------------------------------------------------------------- ventanas
def foreground():
    return user32.GetForegroundWindow() if IS_WINDOWS else None


def set_foreground(hwnd):
    if IS_WINDOWS and hwnd:
        try:
            user32.SetForegroundWindow(hwnd)
        except OSError:
            pass


def foreground_is_fullscreen():
    """¿La ventana activa ocupa toda la pantalla (un juego o un video a pantalla completa)?"""
    if not IS_WINDOWS:
        return False
    hwnd = user32.GetForegroundWindow()
    if not hwnd or hwnd in (user32.GetDesktopWindow(), user32.GetShellWindow()):
        return False
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    if cls.value in ("WorkerW", "Progman", "Shell_TrayWnd"):
        return False
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    mon = user32.MonitorFromWindow(hwnd, 2)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(mon, ctypes.byref(info)):
        return False
    m = info.rcMonitor
    return rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom


# ---------------------------------------------------------------- inicio con Windows
def _startup_link():
    appdata = os.environ.get("APPDATA") or os.path.expanduser(r"~\AppData\Roaming")
    return os.path.join(appdata, r"Microsoft\Windows\Start Menu\Programs\Startup", "Kaesar.lnk")


def autostart_enabled():
    return IS_WINDOWS and os.path.exists(_startup_link())


def launcher_command():
    """(programa, argumentos) para abrir el personaje a traves de su lanzador."""
    launcher = os.environ.get("NYRA_LAUNCHER") or os.path.join(nyra_config.DATA_DIR, "kaesar.pyw")
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pythonw):
        pythonw = sys.executable
    return pythonw, launcher


def set_autostart(enabled):
    """Crea o quita el acceso directo en la carpeta Inicio de Windows. Devuelve (ok, mensaje)."""
    if not IS_WINDOWS:
        return False, "Solo en Windows."
    link = _startup_link()
    if not enabled:
        try:
            os.remove(link)
        except FileNotFoundError:
            pass
        except OSError as e:
            return False, str(e)
        return True, "Ya no arranca con Windows."
    target, launcher = launcher_command()
    icon = os.path.join(nyra_config.APP_DIR, "assets", "kaesar.ico")

    def q(text):
        return "'" + text.replace("'", "''") + "'"
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut(" + q(link) + ");"
              f"$s.TargetPath={q(target)};$s.Arguments={q(chr(34) + launcher + chr(34))};"
              f"$s.WorkingDirectory={q(nyra_config.DATA_DIR)};$s.IconLocation={q(icon)};"
              "$s.Description='Kaesar';$s.Save()")
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                          capture_output=True, text=True, timeout=30, **nyra_config.hidden())
    if proc.returncode != 0:
        return False, (proc.stderr or "No pude crear el acceso directo.").strip()[:200]
    return True, "Arrancará al iniciar Windows."


def open_path(path):
    if IS_WINDOWS:
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_console(command, title="Kaesar"):
    """Abre una ventana de PowerShell visible con un comando (instalar o iniciar sesion en Claude)."""
    if not IS_WINDOWS:
        return False
    subprocess.Popen(["cmd.exe", "/c", "start", title, "powershell.exe", "-NoExit", "-NoProfile",
                      "-ExecutionPolicy", "Bypass", "-Command", command], **nyra_config.hidden())
    return True
