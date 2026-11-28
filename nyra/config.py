"""Configuracion y rutas de Nyra (Linux y Windows).

Los ajustes se guardan solos en ~/.config/nyra/config.json (Linux) o en
%APPDATA%\\nyra\\config.json (Windows). No hace falta editarlos a mano: todo se
cambia desde la ventana de Ajustes.
"""

import copy
import json
import os
import subprocess
import sys

VERSION = "3.5"

IS_WINDOWS = os.name == "nt"
_HOME = os.path.expanduser("~")
if IS_WINDOWS:
    _ROAMING = os.environ.get("APPDATA") or os.path.join(_HOME, "AppData", "Roaming")
    _LOCAL = os.environ.get("LOCALAPPDATA") or os.path.join(_HOME, "AppData", "Local")
    CONFIG_DIR = os.path.join(_ROAMING, "nyra")
    CACHE_DIR = os.path.join(_LOCAL, "nyra", "cache")
    DATA_DIR = os.path.join(_LOCAL, "nyra")
else:
    CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or f"{_HOME}/.config", "nyra")
    CACHE_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME") or f"{_HOME}/.cache", "nyra")
    DATA_DIR = os.path.join(os.environ.get("XDG_DATA_HOME") or f"{_HOME}/.local/share", "nyra")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
LOG_PATH = os.path.join(CACHE_DIR, "nyra.log")
APP_DIR = os.path.dirname(os.path.abspath(__file__))
VOICES_DIR = os.path.join(DATA_DIR, "voices")       # voces de Piper (.onnx)
MODELS_DIR = os.path.join(DATA_DIR, "models")       # modelos de Whisper
VENV_DIR = os.path.join(DATA_DIR, "venv")           # Linux: librerias de voz. Windows: todo el programa
# Canal interno: socket Unix en Linux; en Windows, TCP local (el puerto y una clave van en este archivo).
IPC_PATH = (os.path.join(CACHE_DIR, "ipc.json") if IS_WINDOWS
            else os.path.join(os.environ.get("XDG_RUNTIME_DIR") or CACHE_DIR, "nyra-ipc.sock"))
ENTRY = "win_main.py" if IS_WINDOWS else "main.py"   # programa principal de esta plataforma

DEFAULT_COLORS = {"hair1": "#e8edf7", "hair2": "#b5ff00", "neon": "#ff2e87"}        # Nyra
DEFAULT_STATUE_COLORS = {"light": "#eadccd", "dark": "#1b1416", "accent": "#ff2e87"}  # Kaesar

AVATARS = {
    "kaesar": {"label": "Kaesar · busto de mármol", "name": "Kaesar", "male": True,
               "voice": "es_MX-ald-medium"},
    "nyra": {"label": "Nyra · cyberpunk", "name": "Nyra", "male": False,
             "voice": "es_MX-claude-high"},
}

DEFAULTS = {
    "avatar": "kaesar",           # "kaesar" (busto de marmol) o "nyra" (cyberpunk)
    "name": "Kaesar",
    "user_name": "",
    "personality": "",            # texto libre que se suma a su personalidad
    "brain": "claude",            # "claude" o "ollama"
    "scale": 3,                   # tamano del personaje
    "walk": True,
    "roam": "screen",             # "screen" = levita por toda la pantalla, "floor" = solo por abajo
    "walk_speed": 2.0,
    "floor_offset": 0,            # pixeles por encima del borde inferior
    "over_fullscreen": False,     # mostrarse encima de juegos / pantalla completa
    "effects": True,              # glitch y chispas
    "colors": dict(DEFAULT_COLORS),
    "statue_colors": dict(DEFAULT_STATUE_COLORS),
    "sprites_dir": "",            # carpeta con dibujos propios (PNG)
    "fun_facts_minutes": 20,      # 0 = nunca
    "fun_facts_brain": "ollama",
    # model: para conversar (rapido); control_model: para manejar el PC; "" = el de Claude Code por defecto
    "claude": {"model": "haiku", "control_model": "sonnet", "improve_model": "sonnet"},
    "fast_commands": True,        # ordenes simples al instante, sin pasar por la IA
    "ollama": {"url": "http://localhost:11434", "model": "qwen3:8b", "think": False},
    "permissions": {"apps": True, "links": True, "media": True, "web": True},
    "voice": {
        "listen": True,           # permitir hablarle por voz (boton y atajo)
        "wake": False,            # escuchar siempre la palabra clave
        "wake_word": "",          # vacio = su nombre
        "stt_model": "small",     # tiny, base, small, medium
        "language": "es",
        "speak": True,            # responder en voz alta
        "tts_voice": "es_MX-ald-medium",
        "mic": "",                 # microfono elegido ("" = el predeterminado del sistema)
        "tts_speed": 1.0,
    },
    "control": {
        "level": "basic",         # "basic" = acciones seguras, "full" = control total del PC
        "ask": "dangerous",       # permiso para comandos: "always", "dangerous" (solo los delicados) o "never"
        "always_allow": [],       # programas que ya aprobaste con "Siempre"
    },
    "friends": {                  # Amigos: mensajes cifrados entre los personajes de un grupo
        "enabled": False,
        "group": "",              # codigo del grupo (KSR-XXXX-...)
        "server": "https://ntfy.sh",
        "skins": True,            # aceptar ofertas de skins (siempre se pregunta antes de instalar)
        "id": "",                 # identificador de este PC dentro del grupo (se crea solo)
        "speak": True,            # leer en voz alta los mensajes que llegan
        "emotes": True,           # aceptar bailes y saludos de los amigos
        "announce": True,         # avisar cuando un amigo se conecta
    },
    "updates": {                  # actualizaciones desde GitHub
        "auto": True,             # comprobar en silencio al arrancar y cada 6 horas
        "repo": "Kaworuhanayama/kaesar-companion",
        "skip": "",               # version que dijiste «saltar»
    },
    "setup_done": False,
}

if IS_WINDOWS:
    # En Windows el cerebro es solo Claude: los datos curiosos tambien salen de el (con Haiku, gastan poco).
    DEFAULTS["fun_facts_brain"] = "claude"
    DEFAULTS["fun_facts_minutes"] = 30
    DEFAULTS["hotkey"] = "alt+z"                  # atajo global para hablarle por voz


def _merge(base, extra):
    out = copy.deepcopy(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        claude = raw.get("claude") or {}
        if "control_model" not in claude and claude.get("model") in ("opus", "sonnet"):
            claude["control_model"] = claude["model"]   # quien eligio Opus lo conserva para manejar el PC
        control = raw.get("control")
        if isinstance(control, dict) and "ask" not in control:       # 3.4: un solo ajuste de permisos
            control.pop("confirm_commands", None)
            control["ask"] = "dangerous"
        if "avatar" not in raw:                          # 3.2: el busto Kaesar pasa a ser el personaje
            raw["avatar"] = "kaesar"
            if (raw.get("name") or "Nyra") == "Nyra":
                raw["name"] = "Kaesar"
            voice = raw.get("voice") or {}
            if voice.get("tts_voice", "es_MX-claude-high") == "es_MX-claude-high":
                voice["tts_voice"] = "es_MX-ald-medium"
                raw["voice"] = voice
        return _merge(DEFAULTS, raw)
    except FileNotFoundError:
        return copy.deepcopy(DEFAULTS)
    except (OSError, ValueError) as e:
        print(f"[nyra] No pude leer {CONFIG_PATH}: {e}. Uso valores por defecto.")
        return copy.deepcopy(DEFAULTS)


# Permiso para comandos con control total (lo que pregunta antes de ejecutar).
ASK_LEVELS = [("Solo los peligrosos (borrar, apagar, registro, administrador…)", "dangerous"),
              ("Siempre", "always"), ("Nunca", "never")]


def needs_permission(control_cfg, dangerous, program):
    """¿Hay que preguntarte antes de ejecutar este comando?"""
    ask = control_cfg.get("ask", "dangerous")
    if ask == "never":
        return False
    if dangerous:
        return True
    if ask == "dangerous":
        return False
    return not (program and program in control_cfg.get("always_allow", []))


def avatar(cfg):
    """Datos del personaje elegido: los de serie (AVATARS) o un skin del workshop («skin:<id>»)."""
    key = cfg.get("avatar") or "kaesar"
    if key.startswith("skin:"):
        import skins
        info = skins.avatar_info(key[5:])
        if info:
            return info
    return AVATARS.get(key, AVATARS["kaesar"])


def who(cfg):
    """Nombre del personaje (si lo dejaste vacio, el del avatar)."""
    return (cfg.get("name") or "").strip() or avatar(cfg)["name"]


def is_male(cfg):
    return avatar(cfg)["male"]


def save(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_PATH)


def reset():
    cfg = copy.deepcopy(DEFAULTS)
    cfg["setup_done"] = True
    return cfg


def venv_python():
    """Python del entorno con las librerias de voz, o None si no esta instalado."""
    if IS_WINDOWS:
        return console_python()
    path = os.path.join(VENV_DIR, "bin", "python")
    return path if os.access(path, os.X_OK) else None


def console_python():
    """El python.exe de este entorno (no pythonw.exe): hace falta para procesos con entrada y salida."""
    exe = sys.executable or "python"
    if IS_WINDOWS and os.path.basename(exe).lower() == "pythonw.exe":
        candidate = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.exists(candidate):
            return candidate
    return exe


def hidden():
    """Argumentos para subprocess: en Windows, sin abrir ventanas de consola."""
    if IS_WINDOWS:
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


def child_env():
    """Entorno para procesos hijos (sin el LD_PRELOAD de gtk4-layer-shell, con UTF-8 en Windows)."""
    env = dict(os.environ)
    env.pop("LD_PRELOAD", None)
    if IS_WINDOWS:
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
    return env
