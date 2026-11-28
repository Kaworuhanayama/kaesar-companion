"""Lanzador de Kaesar en Windows (lo copia Instalar.bat junto al programa).

Abre el personaje sin ventana de consola, guarda sus mensajes en el registro y,
si una auto-mejora recien aplicada no arranca, vuelve sola a la version anterior.
"""

import os
import shutil
import subprocess
import sys
import time

DEST = os.path.dirname(os.path.abspath(__file__))          # %LOCALAPPDATA%\nyra
APP = os.path.join(DEST, "app")
PREVIOUS = os.path.join(DEST, "previous")
PENDING = os.path.join(DEST, "update-pending")
ROLLED_BACK = os.path.join(DEST, "update-rolled-back")
LOG = os.path.join(DEST, "cache", "nyra.log")


def run(args):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    env = dict(os.environ, NYRA_LAUNCHER=os.path.abspath(__file__), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} inicio {' '.join(args)}\n")
        log.flush()
        proc = subprocess.Popen([sys.executable, os.path.join(APP, "win_main.py")] + args, cwd=APP, env=env,
                                stdout=log, stderr=subprocess.STDOUT, creationflags=0x08000000)
        return proc.wait()


def main():
    args = sys.argv[1:]
    code = run(args)
    if code != 0 and os.path.exists(PENDING) and os.path.isfile(os.path.join(PREVIOUS, "main.py")):
        with open(LOG, "a", encoding="utf-8") as log:
            log.write(f"[kaesar] La mejora recién aplicada no arrancó (código {code}). Vuelvo a la versión anterior.\n")
        failed = os.path.join(DEST, "app.failed")
        shutil.rmtree(failed, ignore_errors=True)
        os.replace(APP, failed)
        os.replace(PREVIOUS, APP)
        try:
            os.remove(PENDING)
        except OSError:
            pass
        open(ROLLED_BACK, "w").close()
        code = run(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
