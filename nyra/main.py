#!/usr/bin/env python3
"""Kaesar (antes Nyra): compañero de escritorio para Linux Wayland.

Vive en una capa transparente (layer-shell) pegada al borde inferior de la
pantalla, asi que los gestores de ventanas en mosaico no la atrapan.

Uso:  nyra              abre a Nyra (si ya esta abierta, muestra Ajustes)
      nyra --listen     empieza (o termina) de escucharte por voz
      nyra --settings   abre la ventana de Ajustes
      nyra --quit       la cierra
      nyra --smoke      arranque de prueba de unos segundos (lo usa la auto-mejora)
"""

import ctypes.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["PATH"] = os.path.expanduser("~/.local/bin") + os.pathsep + os.environ.get("PATH", "")
SMOKE = "--smoke" in sys.argv

# gtk4-layer-shell tiene que cargarse antes que libwayland: nos relanzamos con LD_PRELOAD.
_LAYER_LIB = ctypes.util.find_library("gtk4-layer-shell")
if _LAYER_LIB and not os.environ.get("NYRA_PRELOADED"):
    _env = dict(os.environ, NYRA_PRELOADED="1", NYRA_ORIG_PRELOAD=os.environ.get("LD_PRELOAD", ""))
    _env["LD_PRELOAD"] = (_LAYER_LIB + " " + _env["NYRA_ORIG_PRELOAD"]).strip()
    os.execve(sys.executable, [sys.executable] + sys.argv, _env)
# La libreria ya esta cargada: limpiamos el entorno para que los programas que
# Nyra abra (apps, Claude Code) no hereden el preload.
if os.environ.pop("NYRA_PRELOADED", None):
    _orig = os.environ.pop("NYRA_ORIG_PRELOAD", "")
    if _orig:
        os.environ["LD_PRELOAD"] = _orig
    else:
        os.environ.pop("LD_PRELOAD", None)

import math
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_foreign("cairo")
import cairo
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as LayerShell
except (ValueError, ImportError):
    LayerShell = None

import config as nyra_config
import core
import improve
import ipc
import sprite
import voice as nyra_voice

CSS = b"""
window.nyra-overlay, window.nyra-cursor { background: transparent; }
.nyra-bubble {
  background-color: rgba(12, 10, 22, 0.95);
  border: 2px solid #b5ff00;
  border-radius: 10px;
  padding: 8px 11px;
  margin: 0 6px 6px 6px;
}
.nyra-bubble .who { color: #ff2e87; font-weight: bold; font-family: monospace; font-size: 9pt; }
.nyra-bubble .text { color: #eef2ff; font-size: 10.5pt; }
.nyra-bubble .status { color: #c9f76a; font-family: monospace; font-size: 8.5pt; }
.nyra-bubble .detail { color: #ffe9a8; font-family: monospace; font-size: 9pt;
  background-color: rgba(255, 255, 255, 0.06); border-radius: 6px; padding: 5px 7px; }
.nyra-bubble scrolledwindow, .nyra-bubble viewport { background: transparent; }
.nyra-bubble button { padding: 3px 9px; min-height: 0; }
.nyra-bubble button.yes { background: #b5ff00; color: #10140a; font-weight: bold; }
.nyra-bubble button.no { background: #3a2233; color: #ffd5e4; }
entry.nyra-input {
  background-color: rgba(12, 10, 22, 0.97);
  color: #eef2ff;
  border: 2px solid #ff2e87;
  border-radius: 10px;
  min-height: 30px;
  caret-color: #ff2e87;
  outline: none;
}
entry.nyra-input:backdrop, entry.nyra-input:focus-within { border-color: #ff2e87; color: #eef2ff; }
.nyra-inputrow { margin: 4px 6px 6px 6px; }
button.nyra-mic { border-radius: 10px; min-width: 34px; background: rgba(12, 10, 22, 0.97);
  color: #eef2ff; border: 2px solid #b5ff00; }
button.nyra-mic.on { background: #ff2e87; border-color: #ff2e87; }
popover.nyra-pop > contents { background-color: #12101c; color: #eef2ff;
  border: 1px solid #b5ff00; border-radius: 10px; padding: 6px; }
popover.nyra-pop > arrow { background-color: #12101c; border: 1px solid #b5ff00; }
.nyra-menu button { padding: 5px 12px; color: #eef2ff; }
.nyra-menu button:hover { background-color: #2a2540; }
"""

# Colores que dependen del personaje: el marco usa el color principal y los detalles el acento.
THEME_CSS = """
.nyra-bubble {{ border-color: {frame}; background-color: {bg}; }}
.nyra-bubble .who {{ color: {accent}; }}
.nyra-bubble .status {{ color: {frame}; }}
.nyra-bubble button.yes {{ background: {frame}; color: {ink}; }}
entry.nyra-input, entry.nyra-input:backdrop, entry.nyra-input:focus-within {{
  border-color: {accent}; caret-color: {accent}; background-color: {bg}; }}
button.nyra-mic {{ border-color: {frame}; background: {bg}; }}
button.nyra-mic.on {{ background: {accent}; border-color: {accent}; }}
popover.nyra-pop > contents, popover.nyra-pop > arrow {{ border-color: {frame}; }}
"""


def theme_css(cfg):
    t = core.theme_colors(cfg)
    if t is None:
        return ""
    bg = "rgba(%d, %d, %d, %.2f)" % t["bg"]
    return THEME_CSS.format(frame=t["frame"], accent=t["accent"], ink=t["ink"], bg=bg)


RIG_W = 340          # ancho del bloque burbuja + personaje + cuadro de texto
BUBBLE_ROOM = 330    # espacio reservado encima del personaje para la burbuja
ENTRY_ROOM = 52
TICK_MS = 40
CURSOR_SIZE = 30
HEADROOM = 3         # unidades libres sobre la cabeza (antena, nota musical)
IDLE, WALK, DANCE = core.IDLE, core.WALK, core.DANCE


class Nyra(Gtk.Application, core.Companion):
    """La interfaz de Linux (GTK 4 + layer-shell). El comportamiento esta en core.Companion."""

    def __init__(self):
        flags = Gio.ApplicationFlags.HANDLES_COMMAND_LINE
        if SMOKE:
            flags |= Gio.ApplicationFlags.NON_UNIQUE
        super().__init__(application_id="io.github.nyra.Smoke" if SMOKE else "io.github.nyra.Companion",
                         flags=flags)
        self.init_state(smoke=SMOKE)
        self.voice = nyra_voice.Voice(self.on_voice_event)
        self.win = None
        self.exit_code = 0
        self.ipc_server = None
        self.cursor_win = None
        self.cursor_pos = None
        self.cursor_pressed = False
        self.cursor_anim = 0
        self.cursor_hide_timer = 0
        self._was_visible = (False, False)

    # ------------------------------------------------------------ arranque
    def do_command_line(self, command_line):
        args = command_line.get_arguments()[1:]
        if "--quit" in args:
            self.quit()
            return 0
        first = self.win is None
        if first and not self.start():
            return 0
        if SMOKE:
            return 0
        if "--listen" in args:
            self.listen_toggle()
        elif "--settings" in args or not first or not self.cfg.get("setup_done"):
            self.open_settings()
        return 0

    def start(self):
        display = Gdk.Display.get_default()
        on_wayland = display is not None and "wayland" in type(display).__name__.lower()
        if LayerShell is None or not on_wayland or not LayerShell.is_supported():
            if SMOKE:
                print("[smoke] sin Wayland/layer-shell: no se puede hacer el arranque de prueba")
                self.exit_code = 4
                return False
            self.show_unsupported()
            return False
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.theme_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(display, self.theme_provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings is not None:
            gtk_settings.set_property("gtk-application-prefer-dark-theme", True)

        win = Gtk.Window(application=self, decorated=False, title="Nyra")
        win.add_css_class("nyra-overlay")
        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "nyra-smoke" if SMOKE else "nyra")
        # Ocupa toda la pantalla (respetando las barras) para poder levitar a cualquier altura;
        # solo el personaje, su burbuja y el chat reciben clics (ver _update_input_region).
        for edge in (LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM, LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
            LayerShell.set_anchor(win, edge, True)
        # ON_DEMAND: recibe teclado solo cuando haces clic en ella (para poder escribirle).
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE if SMOKE
                                     else LayerShell.KeyboardMode.ON_DEMAND)
        self.win = win

        # Escenario: burbuja, personaje y chat con posicion propia (layout_stage) para que la burbuja
        # pueda ir encima o debajo del personaje segun el espacio libre.
        stage = Gtk.Fixed()
        self.stage = stage
        self._placed_at = {}
        bubble = self._build_bubble()
        bubble.set_size_request(RIG_W, -1)

        self.canvas = Gtk.DrawingArea()
        self.canvas.set_draw_func(self.on_draw)

        self.inputrow = Gtk.Box(spacing=5, visible=False)
        self.inputrow.add_css_class("nyra-inputrow")
        self.mic_btn = Gtk.Button(tooltip_text="Hablarle por voz")
        mic_icon = Gtk.DrawingArea(content_width=16, content_height=18)
        mic_icon.set_draw_func(self._draw_mic)
        self.mic_btn.set_child(mic_icon)
        self.mic_btn.add_css_class("nyra-mic")
        self.mic_btn.connect("clicked", lambda *_: self.listen_toggle())
        self.entry = Gtk.Entry(hexpand=True)
        self.entry.add_css_class("nyra-input")
        self.entry.connect("activate", self.on_entry)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_entry_key)
        self.entry.add_controller(keys)
        self.inputrow.append(self.mic_btn)
        self.inputrow.append(self.entry)
        self.inputrow.set_size_request(RIG_W, -1)
        for w in (self.canvas, bubble, self.inputrow):
            stage.put(w, 0, -2000)
        win.set_child(stage)

        self._setup_input()
        self._build_menu()
        self.apply_config(first=True)
        win.present()
        GLib.timeout_add(TICK_MS, self.on_tick)

        if SMOKE:
            self.say("Arranque de prueba.", 2)
            self.dance(1)
            GLib.timeout_add(2600, self._smoke_done)
            return True

        try:
            self.ipc_server = ipc.Server(self.on_ipc, GLib.idle_add)
            self.ipc_server.start()
        except OSError as e:
            print(f"[nyra] No pude abrir el canal interno: {e}")
        if self.cfg["voice"].get("listen") or self.cfg["voice"].get("speak"):
            self.voice.start(self.cfg)

        self.say(self.greeting(), 8)
        self.wave_until = time.time() + 2.5
        GLib.timeout_add_seconds(25, lambda: improve.mark_healthy() or False)
        GLib.timeout_add(1500, self.prewarm)
        GLib.timeout_add(2500, lambda: self.apply_social() or False)
        self.schedule_update_checks()
        return True

    def _smoke_done(self):
        self.quit()
        return False

    def do_shutdown(self):
        if not SMOKE:
            self.stop_social()
        try:
            self.voice.stop()
            for b in self.brains.values():
                b.shutdown()
            if self.ipc_server:
                self.ipc_server.close()
        finally:
            Gtk.Application.do_shutdown(self)

    def show_unsupported(self):
        session = os.environ.get("XDG_SESSION_TYPE", "desconocida")
        if _LAYER_LIB is None or LayerShell is None:
            msg = ("Falta la librería gtk4-layer-shell.\n\nVuelve a ejecutar install.sh, o instálala "
                   "con el gestor de paquetes de tu distro (en Arch: sudo pacman -S gtk4-layer-shell).")
        else:
            msg = ("Nyra necesita una sesión Wayland con soporte de «layer-shell»: Hyprland, Sway, "
                   "niri, river, KDE Plasma (Wayland), COSMIC…\n\nGNOME y las sesiones X11 no lo "
                   f"soportan.\n\nTu sesión actual es: {session}.")
        win = Gtk.Window(application=self, title="Nyra", default_width=440)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                      margin_top=22, margin_bottom=22, margin_start=22, margin_end=22)
        box.append(Gtk.Label(label=msg, wrap=True, xalign=0, max_width_chars=52))
        btn = Gtk.Button(label="Cerrar", halign=Gtk.Align.END)
        btn.connect("clicked", lambda *_: self.quit())
        box.append(btn)
        win.set_child(box)
        win.present()

    # ------------------------------------------------------------ interfaz
    def _build_bubble(self):
        """Burbuja: una sola etiqueta que se reemplaza (nunca se apila), una linea de
        estado y, cuando hace falta tu permiso, un detalle con botones."""
        self.bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
        self.bubble.add_css_class("nyra-bubble")
        self.who = Gtk.Label(xalign=0)
        self.who.add_css_class("who")
        self.text = Gtk.Label(xalign=0, yalign=0, wrap=True)
        self.text.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.text.set_max_width_chars(36)
        self.text.add_css_class("text")
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         propagate_natural_height=True, max_content_height=170)
        self.scroll.set_child(self.text)
        self.status = Gtk.Label(xalign=0, visible=False, ellipsize=Pango.EllipsizeMode.END,
                                max_width_chars=40)
        self.status.add_css_class("status")
        self.detail = Gtk.Label(xalign=0, wrap=True, visible=False, selectable=False)
        self.detail.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.detail.set_max_width_chars(36)
        self.detail.add_css_class("detail")
        self.buttons = Gtk.Box(spacing=6, visible=False, halign=Gtk.Align.END)
        for w in (self.who, self.scroll, self.status, self.detail, self.buttons):
            self.bubble.append(w)
        return self.bubble

    @staticmethod
    def _draw_mic(_area, ctx, w, h):
        ctx.set_source_rgb(0.93, 0.95, 1.0)
        ctx.set_line_width(1.6)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.new_sub_path()
        ctx.arc(8, 5, 3, math.pi, 0)
        ctx.arc(8, 9, 3, 0, math.pi)
        ctx.close_path()
        ctx.fill()
        ctx.arc(8, 9, 5.5, 0.15, math.pi - 0.15)
        ctx.stroke()
        ctx.move_to(8, 14.5)
        ctx.line_to(8, 17)
        ctx.move_to(5, 17)
        ctx.line_to(11, 17)
        ctx.stroke()

    def _setup_input(self):
        # Un solo gesto en la ventana (que no se mueve) sirve para clic y para arrastrar.
        drag = Gtk.GestureDrag(button=1)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self.on_drag_begin)
        drag.connect("drag-update", self.on_drag_update)
        drag.connect("drag-end", self.on_drag_end)
        self.win.add_controller(drag)

        rclick = Gtk.GestureClick(button=3)
        rclick.connect("pressed", lambda *_: self.popup_menu())
        self.canvas.add_controller(rclick)

        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self.on_pointer)
        motion.connect("motion", self.on_pointer)
        motion.connect("leave", self.on_leave)
        self.canvas.add_controller(motion)

    def _build_menu(self):
        self.menu = Gtk.Popover(has_arrow=True, position=Gtk.PositionType.TOP)
        self.menu.add_css_class("nyra-pop")
        self.menu.set_parent(self.canvas)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        col.add_css_class("nyra-menu")

        def item(label, fn):
            b = Gtk.Button(label=label, has_frame=False)
            b.get_child().set_xalign(0)
            b.connect("clicked", lambda *_: (self.menu.popdown(), fn()))
            col.append(b)
            return b

        item("Escribirle", self.open_chat)
        item("Hablarle por voz", self.listen_toggle)
        self.stop_btn = item("Detener", self.cancel)
        item("Bailar", self.dance)
        item("Dato curioso", lambda: self.fun_fact(manual=True))
        self.brain_btn = item("", self.toggle_brain)
        item("Nueva conversación", self.reset_chat)
        item("Ajustes…", self.open_settings)
        item("Salir", self.quit_app)
        self.menu.set_child(col)

    def popup_menu(self):
        self.stop_btn.set_visible(self.busy or self.speaking or self.improving or self.listening)
        self.menu.popup()

    def apply_config(self, first=False):
        """Aplica la configuracion actual en caliente (la llama la ventana de Ajustes)."""
        cfg = self.cfg
        if not first and self._social_key is not None:
            self.apply_social()
        if self.win is None:
            return
        self.apply_avatar()
        css = theme_css(cfg)
        if css != getattr(self, "_theme_css", None) and getattr(self, "theme_provider", None):
            self._theme_css = css
            self.theme_provider.load_from_data(css.encode())

        sw, sh = sprite.W * self.scale, sprite.H * self.scale
        self.canvas.set_content_width(sw)
        self.canvas.set_content_height(sh + HEADROOM * self.scale)
        self.win.set_default_size(RIG_W, BUBBLE_ROOM + sh + HEADROOM * self.scale + ENTRY_ROOM)

        layer = LayerShell.Layer.OVERLAY if cfg.get("over_fullscreen") else LayerShell.Layer.TOP
        LayerShell.set_layer(self.win, layer)
        self._placed_at.clear()

        self.who.set_text(nyra_config.who(cfg).upper())
        self.entry.set_placeholder_text(f"Escríbele a {nyra_config.who(cfg)}…  (Esc cierra)")
        self.brain_btn.set_label(f"Cerebro: {self.brains[cfg['brain']].label}")
        self.app_names = None
        if not first and not SMOKE:
            if cfg["voice"].get("listen") or cfg["voice"].get("speak"):
                self.voice.configure(cfg)
            elif self.voice.running():
                self.voice.send("config", **nyra_voice.voice_settings(cfg))
        self.canvas.queue_draw()

    def open_settings(self, page=None):
        import settings
        if self.settings_win is None:
            self.settings_win = settings.SettingsWindow(self)
            self.settings_win.connect("close-request", self._settings_closed)
        if page:
            self.settings_win.stack.set_visible_child_name(page)
        self.settings_win.present()

    def _settings_closed(self, *_):
        self.settings_win = None
        if not self.cfg.get("setup_done"):
            self.cfg["setup_done"] = True
            nyra_config.save(self.cfg)
        return False

    # ------------------------------------------------------------ dibujo
    def _set_hidden(self, hidden):
        """Se vuelve invisible un instante para no salir en la captura de pantalla."""
        if hidden == self.hidden:
            return
        self.hidden = hidden
        if hidden:
            self._was_visible = (self.bubble.get_visible(), self.inputrow.get_visible())
            self.bubble.set_visible(False)
            self.inputrow.set_visible(False)
        else:
            self.bubble.set_visible(self._was_visible[0])
            self.inputrow.set_visible(self._was_visible[1])
        self.canvas.queue_draw()
        if self.cursor_win:
            self.cursor_area.queue_draw()

    def on_draw(self, area, ctx, w, h):
        self.paint(ctx, HEADROOM)

    # ------------------------------------------------------------ bucle
    def max_x(self):
        width = self.win.get_width()
        return max(0, (width if width > RIG_W else 1920) - RIG_W)

    def max_y(self):
        """Lo mas alto que puede levitar (el chat tiene que caber debajo)."""
        height = self.win.get_height()
        if height < 200:
            return 0
        top = height - int(self.cfg.get("floor_offset", 0)) - self.canvas.get_content_height() - ENTRY_ROOM
        return max(0, top)

    def on_tick(self):
        if not self.placed and self.win.get_width() > RIG_W:
            self.placed = True
            self.x = self.target_x = self.max_x() * 0.8
            self.apply_position()
        self.behave()
        self.layout_stage()
        if self.tick % 5 == 0:
            self._update_input_region()
        self.canvas.queue_draw()
        return True

    def apply_position(self):
        self.x = max(0.0, min(float(self.max_x()), self.x))
        self.y = max(0.0, min(float(self.max_y()), self.y))
        self.layout_stage()

    def _put(self, widget, x, y):
        pos = (int(x), int(y))
        if self._placed_at.get(widget) != pos:
            self._placed_at[widget] = pos
            self.stage.move(widget, *pos)

    def layout_stage(self):
        """Coloca personaje, chat y burbuja. La burbuja va encima si cabe; si no, debajo."""
        height = self.win.get_height()
        if height < 50:
            return
        base = height - int(self.cfg.get("floor_offset", 0)) - int(self.y)
        cw, ch = self.canvas.get_content_width(), self.canvas.get_content_height()
        left = int(self.x)
        entry_h = self.inputrow.measure(Gtk.Orientation.VERTICAL, RIG_W)[1] if self.inputrow.get_visible() else 0
        char_y = base - entry_h - ch
        self._put(self.canvas, left + (RIG_W - cw) // 2, char_y)
        if self.inputrow.get_visible():
            self._put(self.inputrow, left, base - entry_h)
        if self.bubble.get_visible():
            bh = self.bubble.measure(Gtk.Orientation.VERTICAL, RIG_W)[1]
            top = char_y + HEADROOM * self.scale // 2 - bh
            if top < 0:                                  # no cabe encima: debajo del personaje
                top = base + 2
                if top + bh > height:
                    top = max(0, height - bh)
            self._put(self.bubble, left, top)

    def _update_input_region(self):
        """Solo el personaje, la burbuja y el cuadro de texto reciben clics;
        el resto de la capa deja pasar el raton a las ventanas de abajo."""
        surface = self.win.get_surface()
        if surface is None:
            return
        region = cairo.Region()
        if not self.hidden:
            for w in (self.bubble, self.canvas, self.inputrow):
                if not w.get_visible():
                    continue
                ok, r = w.compute_bounds(self.win)
                if ok and r.get_width() > 0:
                    region.union(cairo.RectangleInt(
                        int(r.get_x()), int(r.get_y()),
                        int(math.ceil(r.get_width())), int(math.ceil(r.get_height()))))
        surface.set_input_region(region)

    # ------------------------------------------------------------ eventos
    def _over_canvas(self, x, y):
        ok, r = self.canvas.compute_bounds(self.win)
        return (ok and r.get_x() <= x <= r.get_x() + r.get_width()
                and r.get_y() <= y <= r.get_y() + r.get_height())

    def on_pointer(self, ctrl, x, y):
        self.hovered = True
        if self.state == IDLE and not self.drag_moved:
            self.facing = 1 if x > self.canvas.get_width() / 2 else -1

    def on_leave(self, *_):
        self.hovered = False
        self.next_decision = max(self.next_decision, time.time() + 2)

    def on_drag_begin(self, gesture, x, y):
        self.drag_ok = self._over_canvas(x, y)
        self.drag_moved = False
        self.drag_start_x = self.x
        self.drag_start_y = self.y
        if not self.drag_ok:
            gesture.set_state(Gtk.EventSequenceState.DENIED)

    def on_drag_update(self, gesture, off_x, off_y):
        if not self.drag_ok:
            return
        if abs(off_x) > 6 or abs(off_y) > 6:
            self.drag_moved = True
        if self.drag_moved:
            self.state = IDLE
            self.x = self.drag_start_x + off_x
            self.y = self.drag_start_y - off_y           # en pantalla, hacia abajo es positivo
            self.apply_position()

    def on_drag_end(self, gesture, off_x, off_y):
        if not self.drag_ok:
            return
        self.drag_ok = False
        if self.drag_moved:
            self.next_decision = time.time() + 8
            self.drag_moved = False
        else:
            self.click()

    def on_entry(self, entry):
        text = entry.get_text()
        entry.set_text("")
        self.handle_entry(text)

    def on_entry_key(self, ctrl, keyval, code, state):
        if keyval == Gdk.KEY_Escape:
            if self.busy or self.speaking or self.listening or self.improving:
                self.cancel()
            else:
                self.close_chat()
            return True
        return False

    # ------------------------------------------------------------ chat
    def open_chat(self):
        self.inputrow.set_visible(True)
        self.entry.grab_focus()
        self.state = IDLE
        GLib.idle_add(lambda: self._update_input_region() or False)

    def close_chat(self):
        self.inputrow.set_visible(False)
        # Soltar el teclado para que vuelva a la ventana en la que estabas.
        LayerShell.set_keyboard_mode(self.win, LayerShell.KeyboardMode.NONE)
        GLib.timeout_add(200, lambda: LayerShell.set_keyboard_mode(
            self.win, LayerShell.KeyboardMode.ON_DEMAND) or False)
        self.next_decision = time.time() + 5
        GLib.idle_add(lambda: self._update_input_region() or False)

    # ------------------------------------------------------------ ganchos para core.Companion
    def later(self, ms, fn):
        return GLib.timeout_add(int(ms), lambda: fn() and False)

    def cancel_later(self, source_id):
        try:
            GLib.source_remove(source_id)
        except Exception:
            pass

    def in_ui(self, fn, *args):
        GLib.idle_add(lambda: fn(*args) and False)

    def ui_text(self, text):
        self.text.set_text(text)

    def ui_status(self, text):
        if text is None:
            self.status.set_visible(False)
        else:
            self.status.set_text(text)
            self.status.set_visible(True)

    def ui_bubble(self, visible):
        self.bubble.set_visible(visible)
        GLib.idle_add(lambda: self._update_input_region() or False)

    def ui_bubble_visible(self):
        return self.bubble.get_visible()

    def ui_scroll(self, end):
        adj = self.scroll.get_vadjustment()
        adj.set_value(adj.get_upper() if end else 0)

    def ui_confirm(self, detail, options):
        child = self.buttons.get_first_child()
        while child:
            self.buttons.remove(child)
            child = self.buttons.get_first_child()
        if options is None:
            self.detail.set_visible(False)
            self.buttons.set_visible(False)
            return
        self.detail.set_text(detail or "")
        self.detail.set_visible(bool(detail))
        for label, value, css in options:
            btn = Gtk.Button(label=label)
            if css:
                btn.add_css_class(css)
            btn.connect("clicked", lambda _b, v=value: self._answer_confirm(v))
            self.buttons.append(btn)
        self.buttons.set_sensitive(False)      # evita aprobar sin querer con un doble clic
        GLib.timeout_add(700, lambda: self.buttons.set_sensitive(True) or False)
        self.buttons.set_visible(True)
        GLib.idle_add(lambda: self._update_input_region() or False)

    def ui_mic(self, on):
        if self.mic_btn.has_css_class("on") != on:
            (self.mic_btn.add_css_class if on else self.mic_btn.remove_css_class)("on")

    def ui_keyboard(self, grab):
        if self.win is not None:
            LayerShell.set_keyboard_mode(self.win, LayerShell.KeyboardMode.ON_DEMAND if grab
                                         else LayerShell.KeyboardMode.NONE)

    def chat_visible(self):
        return self.inputrow.get_visible()

    def chat_focused(self):
        return self.win.is_active()

    def focus_entry(self):
        self.entry.grab_focus()

    def menu_visible(self):
        return self.menu.get_visible()

    def open_path(self, path):
        try:
            Gio.AppInfo.launch_default_for_uri("file://" + path, None)
        except GLib.Error:
            pass

    def quit_app(self):
        self.quit()

    def screen_info(self):
        mon, layout_w, layout_h = self._monitor()
        g = mon.get_geometry()
        return {"x": g.x, "y": g.y, "w": g.width, "h": g.height, "layout_w": layout_w,
                "layout_h": layout_h, "connector": mon.get_connector()}

    # ------------------------------------------------------------ canal con las herramientas
    def _monitor(self):
        display = Gdk.Display.get_default()
        surface = self.win.get_surface()
        mon = display.get_monitor_at_surface(surface) if surface is not None else None
        monitors = display.get_monitors()
        if mon is None and monitors.get_n_items():
            mon = monitors.get_item(0)
        layout_w = layout_h = 0
        for i in range(monitors.get_n_items()):
            g = monitors.get_item(i).get_geometry()
            layout_w, layout_h = max(layout_w, g.x + g.width), max(layout_h, g.y + g.height)
        return mon, layout_w, layout_h

    # ------------------------------------------------------------ su propio raton
    def _ensure_cursor(self):
        if self.cursor_win is not None:
            return
        win = Gtk.Window(application=self, decorated=False, title="Cursor de Nyra")
        win.add_css_class("nyra-cursor")
        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "nyra-cursor")
        LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
        LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
        LayerShell.set_exclusive_zone(win, -1)          # coordenadas de pantalla, ignora barras
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)
        area = Gtk.DrawingArea(content_width=CURSOR_SIZE, content_height=CURSOR_SIZE)
        area.set_draw_func(lambda _a, ctx, _w, _h: self.hidden or sprite.draw_cursor(
            ctx, CURSOR_SIZE - 4, self.cursor_pressed))
        win.set_child(area)
        win.set_default_size(CURSOR_SIZE, CURSOR_SIZE)
        win.present()
        surface = win.get_surface()
        if surface is not None:
            surface.set_input_region(cairo.Region())     # nunca intercepta clics
        self.cursor_win, self.cursor_area = win, area

    def _place_cursor(self, x, y):
        self.cursor_pos = (x, y)
        LayerShell.set_margin(self.cursor_win, LayerShell.Edge.LEFT, int(x))
        LayerShell.set_margin(self.cursor_win, LayerShell.Edge.TOP, int(y))

    def _move_cursor(self, layout_x, layout_y, pressed, done):
        """Desliza el cursor de Nyra hasta un punto de la pantalla y avisa al llegar."""
        mon, _w, _h = self._monitor()
        g = mon.get_geometry()
        tx, ty = layout_x - g.x, layout_y - g.y
        self._ensure_cursor()
        self.cursor_win.set_visible(True)
        self.cursor_pressed = pressed
        self._step_aside(tx, ty, g.height)
        if self.cursor_hide_timer:
            GLib.source_remove(self.cursor_hide_timer)
        self.cursor_hide_timer = GLib.timeout_add_seconds(6, self._hide_cursor)
        if self.cursor_anim:
            GLib.source_remove(self.cursor_anim)
            self.cursor_anim = 0
        if self.cursor_pos is None:                      # sale de la mano del personaje
            ok, r = self.canvas.compute_bounds(self.win)
            top = g.height - self.win.get_height()
            self.cursor_pos = ((r.get_x() + r.get_width() / 2, top + r.get_y() + r.get_height() * 0.55) if ok
                               else (self.x + RIG_W / 2, g.height - sprite.H * self.scale * 0.45))
        sx, sy = self.cursor_pos
        dist = math.hypot(tx - sx, ty - sy)
        steps = max(1, min(14, int(dist / 40)))
        state = {"i": 0}

        def step():
            state["i"] += 1
            k = state["i"] / steps
            k = 1 - (1 - k) ** 2                         # frena al llegar
            self._place_cursor(sx + (tx - sx) * k, sy + (ty - sy) * k)
            if state["i"] >= steps:
                self.cursor_anim = 0
                self.cursor_area.queue_draw()
                done()
                return False
            return True
        self.cursor_anim = GLib.timeout_add(16, step)

    def _step_aside(self, x, y, mon_h):
        """Si va a hacer clic justo donde esta ella, se aparta para no taparlo."""
        top = mon_h - self.win.get_height()
        ok, r = self.canvas.compute_bounds(self.win)
        if not ok:
            return
        if (r.get_x() - 20 <= x <= r.get_x() + r.get_width() + 20
                and top + r.get_y() - 20 <= y <= top + r.get_y() + r.get_height() + 20):
            max_x = self.max_x()
            self.x = x + 60 if x + 60 + RIG_W / 2 < max_x else max(0.0, x - RIG_W - 60)
            self.apply_position()

    def _hide_cursor(self):
        if self.cursor_hide_timer:
            GLib.source_remove(self.cursor_hide_timer)
            self.cursor_hide_timer = 0
        if self.cursor_win is not None:
            self.cursor_win.set_visible(False)
        self.cursor_pos = None
        return False

def main():
    app = Nyra()
    if SMOKE:
        def hook(kind, value, tb):          # cualquier excepcion en la interfaz invalida la prueba
            sys.__excepthook__(kind, value, tb)
            app.exit_code = 3
        sys.excepthook = hook
    code = app.run([a for a in sys.argv if a != "--smoke"] if SMOKE else sys.argv)
    sys.exit(app.exit_code or code)


if __name__ == "__main__":
    main()
