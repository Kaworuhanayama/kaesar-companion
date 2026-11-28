"""Acciones que el personaje puede hacer en el PC: abrir apps y enlaces, musica y volumen.

Esta es la UNICA puerta entre la IA y tu sistema en el modo basico, y es
estrecha a proposito. La IA nunca ejecuta comandos: solo escribe etiquetas
como [abrir:spotify] y este modulo decide si son validas.

La implementacion depende del sistema: apps_linux.py o apps_windows.py.
Todas ofrecen: installed, app_names, find, find_scored, open_app, open_link,
media y volume.
"""

import os

if os.name == "nt":
    from apps_windows import (app_names, find, find_scored, installed, media,  # noqa: F401
                              open_app, open_link, volume)
else:
    from apps_linux import (app_names, find, find_scored, installed, media,  # noqa: F401
                            open_app, open_link, volume)
