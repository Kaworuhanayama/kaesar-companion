"""Puente entre la ventana de Nyra y su proceso de voz (voice_worker.py).

El proceso de voz corre con el Python del entorno de voz (donde viven Whisper
y Piper). Si se cae, se reinicia solo un par de veces; si no hay entorno de
voz instalado, el personaje funciona igual pero sin voz.

`schedule(fn, *args)` lleva cada evento al hilo de la interfaz: GLib.idle_add
en Linux (por defecto) o la funcion equivalente de Qt en Windows.
"""

import importlib.util
import json
import os
import subprocess
import sys
import threading
import time

import config as nyra_config

WORKER = os.path.join(nyra_config.APP_DIR, "voice_worker.py")
PACKAGES = ["faster-whisper", "piper-tts"] + (["sounddevice"] if nyra_config.IS_WINDOWS else [])


def _glib_idle(fn, *args):
    from gi.repository import GLib
    GLib.idle_add(fn, *args)

# Voces en español que se pueden elegir en Ajustes (se descargan solas la primera vez).
VOICES = [
    ("Ald · México (masculina, la de Kaesar)", "es_MX-ald-medium"),
    ("Claude · México (femenina, la de Nyra)", "es_MX-claude-high"),
    ("Daniela · Argentina", "es_AR-daniela-high"),
    ("Sharvard · España", "es_ES-sharvard-medium"),
    ("Davefx · España (masculina)", "es_ES-davefx-medium"),
]


def installed():
    if nyra_config.IS_WINDOWS:        # un solo entorno: basta con que esten las librerias
        return all(importlib.util.find_spec(m) is not None for m in ("faster_whisper", "piper", "sounddevice"))
    return nyra_config.venv_python() is not None


def voice_choices():
    """Voces de la lista mas cualquier .onnx que hayas puesto en la carpeta de voces."""
    choices = list(VOICES)
    known = {v for _l, v in choices}
    try:
        for name in sorted(os.listdir(nyra_config.VOICES_DIR)):
            if name.endswith(".onnx") and name[:-5] not in known:
                choices.append((name[:-5] + " (tuya)", name[:-5]))
    except OSError:
        pass
    return choices


def list_mics():
    """Microfonos disponibles: [(nombre para mostrar, identificador)]. El primero es «el de siempre»."""
    mics = [("Predeterminado del sistema", "")]
    try:
        if nyra_config.IS_WINDOWS:
            import sounddevice as sd
            default_api = sd.default.hostapi if hasattr(sd.default, "hostapi") else 0
            seen = set()
            for d in sd.query_devices():
                if d.get("max_input_channels", 0) > 0 and d.get("hostapi") == default_api and d["name"] not in seen:
                    seen.add(d["name"])
                    mics.append((d["name"], d["name"]))
        else:
            out = subprocess.run(["pactl", "list", "sources"], capture_output=True, text=True, timeout=4,
                                 env=dict(os.environ, LC_ALL="C")).stdout
            name = None
            for line in out.splitlines():
                line = line.strip()
                if line.startswith("Name:"):
                    name = line.split(":", 1)[1].strip()
                elif line.startswith("Description:") and name and not name.endswith(".monitor"):
                    mics.append((line.split(":", 1)[1].strip(), name))
                    name = None
    except Exception:
        pass
    return mics


def voice_settings(cfg):
    v = dict(cfg.get("voice", {}))
    v["name"] = nyra_config.who(cfg)
    return v


class Voice:
    def __init__(self, on_event, schedule=None):
        self.on_event = on_event          # se llama en el hilo de la interfaz con cada evento
        self.schedule = schedule or _glib_idle
        self.proc = None
        self.restarts = 0
        self.ready = {}
        self.cfg_cache = None
        self.closing = False

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, cfg):
        self.cfg_cache = voice_settings(cfg)
        python = nyra_config.venv_python()
        if python is None or self.running():
            return self.running()
        try:
            self.proc = subprocess.Popen([python, WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         text=True, encoding="utf-8", errors="replace",
                                         env=nyra_config.child_env(), **nyra_config.hidden())
        except OSError as e:
            print(f"[nyra] No pude iniciar el proceso de voz: {e}")
            self.proc = None
            return False
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        self.send("config", **self.cfg_cache)
        return True

    def _read(self, proc):
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            self.schedule(self._deliver, ev)
        if not self.closing and self.proc is proc:
            self.schedule(self._died)

    def _deliver(self, ev):
        if ev.get("ev") == "ready":
            self.ready = ev
            self.restarts = 0
        self.on_event(ev)
        return False

    def _died(self):
        self.proc = None
        if self.restarts < 3:
            self.restarts += 1
            cfg = {"voice": self.cfg_cache, "name": self.cfg_cache.get("name")}
            threading.Timer(1.5, lambda: self.schedule(lambda: self.start(cfg) and False)).start()
        else:
            self.on_event({"ev": "error", "msg": "La voz se detuvo varias veces seguidas y la apagué. "
                                                 "Lo demás sigue funcionando; mira el registro en Ajustes → Sistema."})
        return False

    def send(self, cmd, **data):
        if not self.running():
            return False
        try:
            self.proc.stdin.write(json.dumps(dict(cmd=cmd, **data), ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def configure(self, cfg):
        self.cfg_cache = voice_settings(cfg)
        if not self.running():
            self.restarts = 0
            return self.start(cfg)
        return self.send("config", **self.cfg_cache)

    def stop(self):
        self.closing = True
        self.send("quit")
        proc, self.proc = self.proc, None
        if proc:
            try:
                proc.wait(1.5)
            except subprocess.TimeoutExpired:
                proc.terminate()


def install_components(on_line, on_done, schedule=None):
    """Crea el entorno de voz e instala Whisper y Piper (desde Ajustes → Voz). No bloquea la ventana."""
    schedule = schedule or _glib_idle

    def work():
        try:
            os.makedirs(nyra_config.DATA_DIR, exist_ok=True)
            steps = []
            if nyra_config.IS_WINDOWS:
                steps.append([nyra_config.console_python(), "-m", "pip", "install", "--upgrade",
                              "--progress-bar", "off"] + PACKAGES)
            else:
                if nyra_config.venv_python() is None:
                    steps.append([sys.executable, "-m", "venv", "--system-site-packages", nyra_config.VENV_DIR])
                pip = os.path.join(nyra_config.VENV_DIR, "bin", "pip")
                steps.append([pip, "install", "--upgrade", "--progress-bar", "off"] + PACKAGES)
            for cmd in steps:
                schedule(on_line, "Ejecutando: " + " ".join(os.path.basename(c) for c in cmd[:4]) + "…")
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                        errors="replace", env=nyra_config.child_env(), **nyra_config.hidden())
                last = ""
                for line in proc.stdout:
                    line = line.strip()
                    if line:
                        last = line
                        schedule(on_line, line[:110])
                if proc.wait() != 0:
                    hint = ""
                    if "venv" in cmd and ("ensurepip" in last or "No module named" in last):
                        hint = " (en Debian/Ubuntu instala antes el paquete python3-venv)"
                    schedule(on_done, False, f"Falló la instalación{hint}: {last[:160]}")
                    return
            time.sleep(0.2)
            importlib.invalidate_caches()
            schedule(on_done, True, "Componentes de voz instalados.")
        except Exception as e:
            schedule(on_done, False, f"No pude instalar la voz: {e}")
    threading.Thread(target=work, daemon=True).start()
