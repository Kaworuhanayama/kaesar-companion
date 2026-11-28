#!/usr/bin/env python3
"""Servidor de herramientas de Nyra para Claude Code (protocolo MCP por stdio).

Claude Code lo arranca cuando el nivel de control es «total». Le da a la IA
ojos y manos en tu PC: captura de pantalla, raton, teclado, ventanas, abrir
apps y comandos de terminal. Los comandos pasan por un permiso que tu ves en
la burbuja de Nyra (salvo los programas que marques con «Siempre»).
"""

import base64
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config as nyra_config
import ipc

if nyra_config.IS_WINDOWS:
    import win_control as control
else:
    import control

SERVER = {"name": "nyra", "version": nyra_config.VERSION}


def _schema(props=None, required=()):
    return {"type": "object", "properties": props or {}, "required": list(required)}


XY = {"x": {"type": "integer", "description": "X en píxeles de la última captura"},
      "y": {"type": "integer", "description": "Y en píxeles de la última captura"}}

TOOLS = [
    {"name": "screenshot",
     "description": "Captura la pantalla del usuario y la devuelve como imagen. Úsala para ver qué hay "
                    "antes de actuar y para comprobar el resultado después.",
     "inputSchema": _schema()},
    {"name": "click",
     "description": "Hace clic con el ratón propio de Nyra en un punto de la última captura.",
     "inputSchema": _schema({**XY, "button": {"type": "string", "enum": ["left", "right", "middle"]},
                             "double": {"type": "boolean", "description": "true para doble clic"}}, ("x", "y"))},
    {"name": "drag",
     "description": "Arrastra con el botón izquierdo desde un punto hasta otro.",
     "inputSchema": _schema({"x": XY["x"], "y": XY["y"], "to_x": {"type": "integer"},
                             "to_y": {"type": "integer"}}, ("x", "y", "to_x", "to_y"))},
    {"name": "scroll",
     "description": "Gira la rueda del ratón sobre un punto. amount > 0 baja, amount < 0 sube.",
     "inputSchema": _schema({**XY, "amount": {"type": "integer", "description": "pasos de rueda, p. ej. 3 o -3"}},
                            ("x", "y", "amount"))},
    {"name": "type_text",
     "description": "Escribe texto con el teclado en la ventana que tiene el foco.",
     "inputSchema": _schema({"text": {"type": "string"}}, ("text",))},
    {"name": "press_key",
     "description": "Pulsa una tecla o atajo, p. ej. «Return», «Escape», «ctrl+c», «ctrl+shift+t», "
                    "«alt+F4», «super+1»" + (" («super» es la tecla de Windows)." if nyra_config.IS_WINDOWS else "."),
     "inputSchema": _schema({"keys": {"type": "string"}}, ("keys",))},
    {"name": "list_windows",
     "description": "Lista las ventanas abiertas con su título, aplicación, espacio de trabajo y cuál tiene el foco.",
     "inputSchema": _schema()},
    {"name": "focus_window",
     "description": "Trae al frente una ventana buscando por título o nombre de aplicación.",
     "inputSchema": _schema({"query": {"type": "string"}}, ("query",))},
    {"name": "close_window",
     "description": "Cierra una ventana buscando por título o nombre de aplicación.",
     "inputSchema": _schema({"query": {"type": "string"}}, ("query",))},
    {"name": "open_app",
     "description": "Abre una aplicación instalada por su nombre (p. ej. «firefox», «terminal», «archivos»).",
     "inputSchema": _schema({"name": {"type": "string"}}, ("name",))},
    {"name": "open_url",
     "description": "Abre un enlace http(s) en el navegador por defecto.",
     "inputSchema": _schema({"url": {"type": "string"}}, ("url",))},
    {"name": "run_command",
     "description": ("Ejecuta un comando de PowerShell en la carpeta personal del usuario (Windows) y devuelve "
                     "su salida. El usuario puede tener que aprobarlo. No hay permisos de administrador. "
                     if nyra_config.IS_WINDOWS else
                     "Ejecuta un comando de terminal (bash) en la carpeta personal del usuario y devuelve su "
                     "salida. El usuario puede tener que aprobarlo. No hay contraseña de sudo. ")
                    + "Para abrir programas con ventana usa open_app, no esto.",
     "inputSchema": _schema({"command": {"type": "string"},
                             "why": {"type": "string", "description": "para qué sirve, en una frase corta"},
                             "timeout": {"type": "integer", "description": "segundos, 60 por defecto"}},
                            ("command",))},
    {"name": "wait",
     "description": "Espera unos segundos (p. ej. a que cargue una ventana).",
     "inputSchema": _schema({"seconds": {"type": "number"}}, ("seconds",))},
]


class Session:
    def __init__(self):
        self.info = None          # geometria de la pantalla (la da la ventana de Nyra)
        self.factor = 1.0         # pixeles reales por pixel de la captura
        self.pointer = None

    def screen(self):
        if self.info is None:
            self.info = ipc.call("info", timeout=5)
            if "w" not in self.info:
                raise control.ControlError("La ventana de Nyra no responde.")
            self.factor = max(1.0, self.info["w"] / 1280.0)
        return self.info

    def to_layout(self, x, y):
        info = self.screen()
        return info["x"] + float(x) * self.factor, info["y"] + float(y) * self.factor

    def ptr(self):
        if self.pointer is None:
            info = self.screen()
            self.pointer = control.Pointer(info["layout_w"], info["layout_h"])
        return self.pointer

    def with_pointer(self, x, y, action, press=False):
        """Lleva el cursor visible de Nyra al punto, actua con el raton virtual y
        devuelve tu cursor a donde estaba (cuando el compositor lo permite)."""
        lx, ly = self.to_layout(x, y)
        ipc.call("cursor", timeout=5, x=lx, y=ly, press=press)
        saved = control.real_cursor_pos()
        ptr = self.ptr()
        ptr.move(lx, ly)
        time.sleep(0.05)
        action(ptr)
        time.sleep(0.05)
        if saved:
            ptr.move(*saved)
        ipc.call("cursor", timeout=5, x=lx, y=ly, press=False)


S = Session()


def text(msg):
    return [{"type": "text", "text": str(msg)}]


def status(msg):
    """Muestra en la burbuja de Nyra lo que esta haciendo (si falla, no importa)."""
    try:
        ipc.call("status", timeout=5, text=msg)
    except (OSError, ValueError):
        pass


def tool_screenshot(a):
    info = S.screen()
    ipc.call("hide", timeout=5)
    try:
        time.sleep(0.12)
        if nyra_config.IS_WINDOWS:
            png, w, h = control.screenshot((info["x"], info["y"], info["w"], info["h"]))
        else:
            png, w, h = control.screenshot(info.get("connector"))
    finally:
        ipc.call("show", timeout=5)
    S.factor = info["w"] / float(w)
    return [{"type": "image", "data": base64.b64encode(png).decode("ascii"), "mimeType": "image/png"},
            {"type": "text", "text": f"Captura de {w}x{h} píxeles. Las coordenadas de click, drag y scroll "
                                     "se dan en píxeles de esta imagen."}]


def tool_click(a):
    S.with_pointer(a["x"], a["y"], lambda p: p.click(a.get("button", "left"), bool(a.get("double"))), press=True)
    return text("Clic hecho.")


def tool_drag(a):
    def act(p):
        p.button("left", True)
        time.sleep(0.1)
        lx, ly = S.to_layout(a["to_x"], a["to_y"])
        sx, sy = S.to_layout(a["x"], a["y"])
        for i in range(1, 9):
            p.move(sx + (lx - sx) * i / 8.0, sy + (ly - sy) * i / 8.0)
            time.sleep(0.03)
        p.button("left", False)
    S.with_pointer(a["x"], a["y"], act, press=True)
    return text("Arrastre hecho.")


def tool_scroll(a):
    S.with_pointer(a["x"], a["y"], lambda p: p.scroll(int(a["amount"])))
    return text("Hecho.")


def tool_type_text(a):
    control.type_text(a["text"])
    return text("Texto escrito.")


def tool_press_key(a):
    control.press_key(a["keys"])
    return text("Tecla pulsada.")


def tool_list_windows(a):
    wins = control.list_windows()
    if not wins:
        return text("No hay ventanas abiertas.")
    return text("\n".join(f"{'* ' if w['focused'] else '  '}[{w['app']}] {w['title']}"
                          + (f"  (espacio {w['workspace']})" if w.get("workspace") not in ("", None) else "")
                          for w in wins))


def tool_focus_window(a):
    w = control.focus_window(a["query"])
    return text(f"Ventana al frente: [{w['app']}] {w['title']}")


def tool_close_window(a):
    w = control.close_window(a["query"])
    return text(f"Ventana cerrada: [{w['app']}] {w['title']}")


def tool_open_app(a):
    import apps
    ok, msg = apps.open_app(a["name"])
    if not ok:
        raise control.ControlError(msg)
    time.sleep(0.4)
    return text(f"Abrí {msg}. Ya debería estar en pantalla; no hace falta comprobarlo con una captura.")


def tool_open_url(a):
    import apps
    ok, msg = apps.open_link(a["url"])
    if not ok:
        raise control.ControlError(msg)
    return text("Enlace abierto.")


def tool_run_command(a):
    command = (a.get("command") or "").strip()
    if not command:
        raise control.ControlError("Comando vacío.")
    cfg = nyra_config.load()["control"]
    dangerous = control.is_dangerous(command)
    program = control.program_of(command)
    if nyra_config.needs_permission(cfg, dangerous, program):
        answer = ipc.call("confirm", timeout=130, kind="command", command=command, why=a.get("why", ""),
                          dangerous=dangerous, program=None if dangerous else program)
        if not answer.get("ok"):
            return text("El usuario NO permitió ese comando. No lo intentes de otra forma; "
                        "explícale qué querías hacer.")
    status("ejecutando: " + command[:60])
    code, out = control.run_command(command, int(a.get("timeout") or 60))
    return text(f"[código de salida {code}]\n{out.strip() or '(sin salida)'}")


def tool_wait(a):
    time.sleep(max(0.0, min(15.0, float(a.get("seconds", 1)))))
    return text("Listo.")


HANDLERS = {t["name"]: globals()["tool_" + t["name"]] for t in TOOLS}
STATUS = {"screenshot": "mirando la pantalla…", "click": "usando el ratón…", "drag": "arrastrando…",
          "scroll": "desplazando…", "type_text": "escribiendo…", "press_key": "pulsando teclas…",
          "list_windows": "revisando ventanas…", "focus_window": "cambiando de ventana…",
          "close_window": "cerrando ventana…", "open_app": "abriendo aplicación…", "open_url": "abriendo enlace…"}


def call_tool(name, args):
    handler = HANDLERS.get(name)
    if handler is None:
        return {"content": text(f"No existe la herramienta {name}."), "isError": True}
    try:
        if name in STATUS:
            status(STATUS[name])
        return {"content": handler(args or {})}
    except (control.ControlError, KeyError, ValueError, OSError) as e:
        msg = f"Falta el argumento {e}." if isinstance(e, KeyError) else str(e)
        return {"content": text("Error: " + msg), "isError": True}


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if method == "initialize":
        version = (msg.get("params") or {}).get("protocolVersion") or "2024-11-05"
        result = {"protocolVersion": version, "capabilities": {"tools": {}}, "serverInfo": SERVER}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = msg.get("params") or {}
        result = call_tool(params.get("name"), params.get("arguments"))
    elif mid is None:
        return None                      # notificacion: no se responde
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Método desconocido: {method}"}}
    return None if mid is None else {"jsonrpc": "2.0", "id": mid, "result": result}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            reply = handle(json.loads(line))
        except Exception as e:               # un fallo nunca debe tumbar el servidor
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": str(e)}}
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    if S.pointer:
        S.pointer.close()
    try:
        ipc.call("cursor_hide", timeout=2)
    except Exception:
        pass


if __name__ == "__main__":
    main()
