"""Canal local entre la ventana del personaje y sus procesos auxiliares.

Linux: socket Unix privado (solo tu usuario). Windows: TCP en 127.0.0.1 con un
puerto al azar y una clave secreta, guardados en un archivo de tu perfil; sin
la clave no se acepta ninguna peticion. Por el canal, el servidor de
herramientas pide cosas a la interfaz: mover su cursor, esconderse para una
captura o mostrarte un permiso. Cada mensaje es una linea JSON.
"""

import json
import os
import secrets
import socket
import threading

import config as nyra_config


def _connect(timeout):
    if nyra_config.IS_WINDOWS:
        with open(nyra_config.IPC_PATH, encoding="utf-8") as f:
            info = json.load(f)
        s = socket.create_connection(("127.0.0.1", int(info["port"])), timeout=timeout)
        return s, info["token"]
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(nyra_config.IPC_PATH)
    return s, None


def call(method, timeout=130, **params):
    """Cliente: envia una peticion a la ventana del personaje y devuelve su respuesta (dict)."""
    s, token = _connect(timeout)
    with s:
        s.settimeout(timeout)
        msg = {"method": method, "params": params}
        if token:
            msg["token"] = token
        s.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    return json.loads(data.decode("utf-8")) if data.strip() else {}


class Server(threading.Thread):
    """Servidor: `dispatch(method, params, reply)` se ejecuta en el hilo de la interfaz
    (via `schedule`, p. ej. GLib.idle_add) y responde llamando a reply(dict)."""

    def __init__(self, dispatch, schedule):
        super().__init__(daemon=True)
        self.dispatch, self.schedule = dispatch, schedule
        self.token = None
        os.makedirs(os.path.dirname(nyra_config.IPC_PATH), exist_ok=True)
        if nyra_config.IS_WINDOWS:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.bind(("127.0.0.1", 0))
            self.token = secrets.token_hex(16)
            tmp = nyra_config.IPC_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"port": self.sock.getsockname()[1], "token": self.token, "pid": os.getpid()}, f)
            os.replace(tmp, nyra_config.IPC_PATH)
        else:
            try:
                os.unlink(nyra_config.IPC_PATH)
            except OSError:
                pass
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.bind(nyra_config.IPC_PATH)
            os.chmod(nyra_config.IPC_PATH, 0o600)
        self.sock.listen(8)

    def run(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        with conn:
            try:
                conn.settimeout(10)
                data = b""
                while not data.endswith(b"\n"):
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    data += chunk
                    if len(data) > 1_000_000:
                        return
                conn.settimeout(None)
                req = json.loads(data.decode("utf-8"))
                if self.token is not None and not secrets.compare_digest(str(req.get("token", "")), self.token):
                    conn.sendall(b'{"error": "clave incorrecta"}\n')
                    return
                done, box = threading.Event(), {}

                def reply(result):
                    box["r"] = result if isinstance(result, dict) else {}
                    done.set()

                def run():
                    try:
                        self.dispatch(req.get("method", ""), req.get("params") or {}, reply)
                    except Exception as e:      # nunca dejar colgado al cliente
                        reply({"error": str(e)})
                    return False
                self.schedule(run)
                done.wait(125)
                conn.sendall((json.dumps(box.get("r", {"error": "timeout"})) + "\n").encode("utf-8"))
            except (OSError, ValueError):
                pass

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass
        try:
            os.unlink(nyra_config.IPC_PATH)
        except OSError:
            pass
