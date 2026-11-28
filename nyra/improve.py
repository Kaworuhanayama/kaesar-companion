"""Auto-mejora segura de Nyra.

Nyra nunca edita el programa que esta corriendo. El proceso es:

  1. Se copia su codigo a una carpeta «candidata».
  2. Claude Code edita SOLO esa copia (no puede salir de esa carpeta ni ejecutar comandos).
  3. La copia pasa tres pruebas automaticas: compila, pasa selftest.py y arranca
     de verdad unos segundos (main.py --smoke).
  4. Tu ves el resumen y decides si se aplica.
  5. Al aplicar se guarda la version anterior. Si la nueva falla al arrancar, el
     lanzador vuelve sola a la anterior; y siempre puedes volver a mano desde Ajustes.
"""

import difflib
import filecmp
import json
import os
import shutil
import subprocess
import threading

import brain as brains
import config as nyra_config

CANDIDATE = os.path.join(nyra_config.DATA_DIR, "candidate")
PREVIOUS = os.path.join(nyra_config.DATA_DIR, "previous")
PENDING = os.path.join(nyra_config.DATA_DIR, "update-pending")
ROLLED_BACK = os.path.join(nyra_config.DATA_DIR, "update-rolled-back")
DIFF_PATH = os.path.join(nyra_config.CACHE_DIR, "ultima-mejora.diff")

RULES = ("""Eres el mantenedor del programa «Nyra» (su personaje por defecto se llama Kaesar), un compañero de
escritorio con versión para Linux Wayland (GTK 4: main.py, settings.py) y para Windows (Qt: win_main.py,
win_settings.py); la lógica común está en core.py. Este equipo usa """ + ("WINDOWS" if nyra_config.IS_WINDOWS else "LINUX") + """.
Estás en una COPIA de su código; si tus cambios pasan las pruebas, el usuario decidirá si se aplican. Reglas:
- Lee primero ARQUITECTURA.md: explica cada archivo y qué no se debe romper.
- Haz el cambio mínimo que cumpla lo pedido. No reescribas archivos enteros sin necesidad.
- Si cambias un comportamiento común, hazlo en core.py para que funcione en los dos sistemas.
- No añadas dependencias nuevas ni toques nada fuera de esta carpeta.
- No debilites la seguridad: no quites confirmaciones, permisos ni límites de lo que la IA puede hacer.
- «python """ + nyra_config.ENTRY + """ --smoke» y «python selftest.py» deben seguir funcionando.
- Textos de la interfaz y comentarios, en español.
"""
         "Al terminar, explica en dos o tres frases, para alguien que no programa, qué cambiaste.")


def _ignore(_dir, names):
    return [n for n in names if n == "__pycache__" or n.endswith(".pyc")]


def _python_files(folder):
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        out += [os.path.join(root, f) for f in files if f.endswith(".py")]
    return sorted(out)


def validate(folder):
    """Las tres pruebas. Devuelve (ok, informe)."""
    for path in _python_files(folder):
        try:
            with open(path, encoding="utf-8") as f:
                compile(f.read(), path, "exec")
        except (SyntaxError, ValueError, OSError) as e:
            return False, f"Error de sintaxis en {os.path.relpath(path, folder)}: {e}"
    env = dict(nyra_config.child_env(), NYRA_SMOKE="1", PYTHONDONTWRITEBYTECODE="1")
    entry = nyra_config.ENTRY
    for label, args, limit in (("selftest.py", ["selftest.py"], 90), ("arranque de prueba", [entry, "--smoke"], 40)):
        if not os.path.exists(os.path.join(folder, args[0])):
            return False, f"Falta {args[0]}."
        try:
            proc = subprocess.run([nyra_config.console_python()] + args, cwd=folder, env=env, **nyra_config.hidden(),
                                  capture_output=True,
                                  text=True, errors="replace", timeout=limit)
        except subprocess.TimeoutExpired:
            return False, f"La prueba «{label}» no terminó a tiempo."
        if proc.returncode != 0:
            tail = (proc.stdout + "\n" + proc.stderr).strip()[-1500:]
            return False, f"Falló la prueba «{label}»:\n{tail}"
    return True, "Compila, pasa las pruebas y arranca."


def changed_files(folder):
    """Archivos distintos entre la copia candidata y el programa actual."""
    changed = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            if name.endswith(".pyc"):
                continue
            new = os.path.join(root, name)
            rel = os.path.relpath(new, folder)
            old = os.path.join(nyra_config.APP_DIR, rel)
            if not os.path.exists(old) or not filecmp.cmp(old, new, shallow=False):
                changed.append(rel)
    return sorted(changed)


def write_diff(folder, files):
    lines = []
    for rel in files:
        def read(path):
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    return f.readlines()
            except OSError:
                return []
        lines += difflib.unified_diff(read(os.path.join(nyra_config.APP_DIR, rel)),
                                      read(os.path.join(folder, rel)), "antes/" + rel, "después/" + rel)
    os.makedirs(nyra_config.CACHE_DIR, exist_ok=True)
    with open(DIFF_PATH, "w", encoding="utf-8") as f:
        f.writelines(lines)
    return DIFF_PATH


class Improver:
    def __init__(self, cfg):
        self.cfg = cfg
        self.proc = None
        self.running = False
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        proc = self.proc
        if proc and proc.poll() is None:
            proc.terminate()

    def _claude(self, prompt, on_status, resume=None):
        """Una pasada de Claude Code sobre la copia. Devuelve (texto, id_de_sesion, error)."""
        exe = brains.find_claude()
        if not exe:
            return "", None, "Para mejorarme necesito Claude Code (Ajustes → Cerebro)."
        cmd = [exe, "-p", "--output-format", "stream-json", "--verbose", "--strict-mcp-config",
               "--permission-mode", "acceptEdits", "--tools", "Read,Edit,Write",
               "--append-system-prompt", RULES]
        model = (self.cfg.get("claude", {}).get("improve_model") or "").strip()
        if model:
            cmd += ["--model", model]
        if resume:
            cmd += ["--resume", resume]
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                         errors="replace", cwd=CANDIDATE, env=nyra_config.child_env(),
                                         **nyra_config.hidden())
        except OSError as e:
            return "", None, f"No pude iniciar Claude Code: {e}"
        try:
            self.proc.stdin.write(prompt)
            self.proc.stdin.close()
        except OSError:
            pass
        final, err, sid = None, None, None
        for line in self.proc.stdout:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            sid = ev.get("session_id") or sid
            if ev.get("type") == "assistant":
                for block in ev.get("message", {}).get("content", []) or []:
                    if block.get("type") == "tool_use":
                        target = os.path.basename(str((block.get("input") or {}).get("file_path", "")))
                        verb = {"Read": "leyendo", "Edit": "editando", "Write": "escribiendo"}.get(block.get("name"), "trabajando en")
                        on_status(f"mejorándome: {verb} {target}…")
            elif ev.get("type") == "result":
                if ev.get("is_error"):
                    err = str(ev.get("result") or "Claude Code devolvió un error.")
                else:
                    final = ev.get("result") or ""
        code = self.proc.wait()
        stderr = (self.proc.stderr.read() or "").strip()
        self.proc = None
        if code in (-15, 143) or (self.cancelled and final is None):
            return "", sid, "cancelled"
        if final is None and err is None:
            err = stderr[-300:] or "Claude Code no respondió."
        return final or "", sid, err

    def run(self, description, on_status, on_done):
        """Prepara una mejora. on_done(ok, mensaje, archivos_cambiados) llega desde otro hilo."""
        if self.running:
            on_done(False, "Ya estoy preparando una mejora.", [])
            return
        self.running = True
        self.cancelled = False
        threading.Thread(target=self._run, args=(description, on_status, on_done), daemon=True).start()

    def _run(self, description, on_status, on_done):
        try:
            on_status("mejorándome: preparando una copia de mi código…")
            shutil.rmtree(CANDIDATE, ignore_errors=True)
            shutil.copytree(nyra_config.APP_DIR, CANDIDATE, ignore=_ignore)
            prompt = ("Cambio que pide el usuario para Nyra:\n" + description.strip() +
                      "\n\nEmpieza leyendo ARQUITECTURA.md.")
            summary, sid, err = self._claude(prompt, on_status)
            if err:
                on_done(False, "Cancelado." if err == "cancelled" else err, [])
                return
            files = changed_files(CANDIDATE)
            if not files:
                on_done(False, "No hizo falta cambiar nada. " + summary[:300], [])
                return
            on_status("mejorándome: probando que la nueva versión funciona…")
            ok, report = validate(CANDIDATE)
            if not ok and sid:                 # una oportunidad de corregirse con el error delante
                on_status("mejorándome: una prueba falló, lo estoy corrigiendo…")
                fix, sid, err = self._claude("Las pruebas automáticas fallaron con este resultado. "
                                             "Corrígelo sin deshacer lo pedido:\n\n" + report, on_status, resume=sid)
                if not err:
                    summary = fix or summary
                    files = changed_files(CANDIDATE)
                    on_status("mejorándome: probando otra vez…")
                    ok, report = validate(CANDIDATE)
            if not ok:
                shutil.rmtree(CANDIDATE, ignore_errors=True)
                on_done(False, "La mejora no pasó las pruebas, así que no cambié nada. " + report[:300], [])
                return
            write_diff(CANDIDATE, files)
            on_done(True, summary.strip() or "Cambio preparado.", files)
        except Exception as e:
            on_done(False, f"No pude preparar la mejora: {e}", [])
        finally:
            self.running = False


def apply_candidate():
    """Guarda la version actual como «anterior» y activa la candidata. Devuelve (ok, mensaje)."""
    if not os.path.isdir(CANDIDATE):
        return False, "No hay ninguna mejora preparada."
    app = nyra_config.APP_DIR
    try:
        shutil.rmtree(PREVIOUS, ignore_errors=True)
        shutil.copytree(app, PREVIOUS, ignore=_ignore)
        for rel in changed_files(CANDIDATE):
            dst = os.path.join(app, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(os.path.join(CANDIDATE, rel), dst)
        open(PENDING, "w").close()            # el lanzador revierte si la nueva version no arranca
        shutil.rmtree(CANDIDATE, ignore_errors=True)
    except OSError as e:
        return False, f"No pude aplicar la mejora: {e}"
    return True, "Mejora aplicada."


def discard_candidate():
    shutil.rmtree(CANDIDATE, ignore_errors=True)


def has_previous():
    return os.path.isfile(os.path.join(PREVIOUS, "main.py"))


def rollback():
    """Vuelve a la version guardada antes de la ultima mejora. Devuelve (ok, mensaje)."""
    if not has_previous():
        return False, "No hay ninguna versión anterior guardada."
    app = nyra_config.APP_DIR
    try:
        for root, dirs, files in os.walk(PREVIOUS):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                src = os.path.join(root, name)
                dst = os.path.join(app, os.path.relpath(src, PREVIOUS))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
        for path in _python_files(app):       # quitar archivos que la mejora habia añadido
            if not os.path.exists(os.path.join(PREVIOUS, os.path.relpath(path, app))):
                os.remove(path)
        shutil.rmtree(PREVIOUS, ignore_errors=True)
        if os.path.exists(PENDING):
            os.remove(PENDING)
    except OSError as e:
        return False, f"No pude volver a la versión anterior: {e}"
    return True, "He vuelto a la versión anterior."


def mark_healthy():
    """La version nueva lleva un rato funcionando: ya no hace falta la reversion automatica."""
    try:
        os.remove(PENDING)
    except OSError:
        pass


def consume_rollback_notice():
    """True si el lanzador tuvo que volver a la version anterior en este arranque."""
    if os.path.exists(ROLLED_BACK):
        try:
            os.remove(ROLLED_BACK)
        except OSError:
            pass
        return True
    return False
