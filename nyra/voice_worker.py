#!/usr/bin/env python3
"""Proceso de voz de Nyra: oidos (Whisper) y voz (Piper), todo local.

Corre aparte de la ventana para que, si una libreria de audio falla, Nyra siga
funcionando. Habla con la ventana por lineas JSON:

  entrada (stdin):  {"cmd": "config"|"listen"|"stop"|"cancel"|"say"|"shutup"|"quit", ...}
  salida (stdout):  {"ev": "ready"|"state"|"level"|"heard"|"wake"|"speak_start"|
                           "speak_end"|"download"|"error", ...}

El microfono solo se abre mientras te escucha (boton o atajo) o, si activas la
palabra clave, de forma continua. El audio nunca sale de tu PC.
"""

import array
import collections
import difflib
import json
import math
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.request
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as nyra_config

RATE = 16000
FRAME_BYTES = 960                 # 30 ms de audio mono de 16 bits
FRAME_SECS = 0.03
VOICE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/{lang2}/{lang}/{voice}/{quality}/{name}.onnx"

# Frases que Whisper se inventa cuando solo hay ruido o silencio.
HALLUCINATIONS = ("subtitulos realizados por", "amara.org", "gracias por ver", "suscribete",
                  "subtitulos por", "subtitulado por", "thanks for watching", "mas informacion www")

_out_lock = threading.Lock()


def emit(ev, **data):
    with _out_lock:
        sys.stdout.write(json.dumps(dict(ev=ev, **data), ensure_ascii=False) + "\n")
        sys.stdout.flush()


def norm(text):
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9ñ ]+", " ", text).strip()


def _sound(word, extra=False):
    """Forma aproximada de como suena una palabra en español (para comparar nombres).
    extra=True junta ademas k/c/qu y los diptongos ae/ai/ei (Kaesar ~ César ~ Kaiser)."""
    w = norm(word).replace(" ", "")
    rules = [("y", "i"), ("h", ""), ("ee", "i"), ("z", "s"), ("v", "b"), ("ll", "i")]
    if extra:
        rules += [("k", "c"), ("qu", "c"), ("ae", "e"), ("ai", "e"), ("ei", "e")]
    for a, b in rules:
        w = w.replace(a, b)
    return w


def _similar(word, wake):
    return max(difflib.SequenceMatcher(None, _sound(word, x), _sound(wake, x) or "nira").ratio()
               for x in (False, True))


def match_wake(text, wake):
    """Si la frase empieza llamando al personaje devuelve el resto (puede ser ""); si no, None."""
    words = text.split()
    for i, word in enumerate(words[:4]):
        if not _sound(word):
            continue
        if _similar(word, wake) >= 0.8:
            return " ".join(words[i + 1:]).strip(" ,.:;!¡?¿")
    return None


def rms_of(frame):
    samples = array.array("h")
    samples.frombytes(frame[:len(frame) - len(frame) % 2])
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


# ---------------------------------------------------------------- microfono
IS_WINDOWS = os.name == "nt"


def linux_default_source():
    """Microfono por defecto de PipeWire/PulseAudio. Si el «por defecto» es el monitor de los
    altavoces (pasa con algunos ecualizadores), elige el primer microfono de verdad."""
    if not shutil.which("pactl"):
        return None
    try:
        default = subprocess.run(["pactl", "get-default-source"], capture_output=True, text=True,
                                 timeout=3).stdout.strip()
        if default and not default.endswith(".monitor"):
            return default
        out = subprocess.run(["pactl", "list", "short", "sources"], capture_output=True, text=True,
                             timeout=3).stdout
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) > 1 and not parts[1].endswith(".monitor"):
                return parts[1]
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def recorder_command(device=""):
    """Orden para grabar el microfono (`device` = nombre elegido en Ajustes, vacio = el de siempre)."""
    if IS_WINDOWS and not os.environ.get("NYRA_RECORD_CMD"):
        return ["sounddevice", device or ""] if _has_sounddevice() else None
    custom = os.environ.get("NYRA_RECORD_CMD")
    if custom:
        return shlex.split(custom)
    source = device or linux_default_source()
    if shutil.which("parec"):
        cmd = ["parec", "--format=s16le", f"--rate={RATE}", "--channels=1", "--raw", "--latency-msec=30"]
        return cmd + ([f"--device={source}"] if source else [])
    if shutil.which("pw-record"):
        cmd = ["pw-record", "--rate", str(RATE), "--channels", "1", "--format", "s16"]
        return cmd + (["--target", source] if source else []) + ["-"]
    if shutil.which("arecord"):
        return ["arecord", "-q", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"]
    return None


def _has_sounddevice():
    try:
        import sounddevice  # noqa: F401
        return True
    except Exception:
        return False


class _SoundDeviceInput:
    """Microfono en Windows con sounddevice. Imita lo que usa Recorder de un proceso (poll, terminate)."""

    def __init__(self, on_frame, device=""):
        import sounddevice as sd
        self.on_frame, self.done = on_frame, False
        index = None
        if device:
            for i, d in enumerate(sd.query_devices()):
                if d.get("max_input_channels", 0) > 0 and d.get("name") == device:
                    index = i
                    break
        self.stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", device=index,
                                        blocksize=FRAME_BYTES // 2, callback=self._cb)
        self.stream.start()

    def _cb(self, data, _frames, _time, _status):
        if not self.done:
            self.on_frame(bytes(data))

    def poll(self):
        return 0 if self.done else None

    def terminate(self):
        if not self.done:
            self.done = True
            try:
                self.stream.stop()
                self.stream.close()
            finally:
                self.on_frame(None)                 # fin de la grabacion


class _WinsoundPlayer:
    """Reproduce un .wav en Windows (winsound, sin librerias extra). Imita un proceso."""

    def __init__(self, path):
        import wave as _wave
        import winsound
        self.winsound = winsound
        with _wave.open(path, "rb") as w:
            self.length = w.getnframes() / float(w.getframerate() or 1)
        self.end = time.time() + self.length + 0.15
        self.stopped = False
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def poll(self):
        return 0 if self.stopped or time.time() >= self.end else None

    def wait(self):
        while self.poll() is None:
            time.sleep(0.03)
        return 0

    def terminate(self):
        self.stopped = True
        self.winsound.PlaySound(None, self.winsound.SND_PURGE)


def player_command(path):
    if IS_WINDOWS and not os.environ.get("NYRA_PLAY_CMD"):
        return ["winsound", path]
    custom = os.environ.get("NYRA_PLAY_CMD")
    if custom:
        return shlex.split(custom) + [path]
    for tool, args in (("paplay", []), ("pw-play", []), ("aplay", ["-q"])):
        if shutil.which(tool):
            return [tool] + args + [path]
    return None


class Recorder:
    """Lee el microfono en un hilo y entrega tramas de 30 ms."""

    def __init__(self, on_frame):
        self.on_frame = on_frame
        self.proc = None
        self.device = ""
        self.lock = threading.Lock()

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        with self.lock:
            if self.running():
                return True
            cmd = recorder_command(self.device)
            if not cmd:
                emit("error", msg="No encontré cómo grabar el micrófono (sounddevice)." if IS_WINDOWS else
                     "No encontré cómo grabar el micrófono (parec, pw-record o arecord).")
                return False
            if cmd[0] == "sounddevice":
                try:
                    self.proc = _SoundDeviceInput(self.on_frame, cmd[1] if len(cmd) > 1 else "")
                except Exception as e:
                    emit("error", msg=f"No pude abrir el micrófono: {e}. Revisa en Configuración de Windows → "
                                      "Privacidad → Micrófono que las aplicaciones de escritorio puedan usarlo.")
                    self.proc = None
                    return False
                return True
            try:
                self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            except OSError as e:
                emit("error", msg=f"No pude abrir el micrófono: {e}")
                return False
            threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()
            return True

    def _pump(self, proc):
        while True:
            frame = proc.stdout.read(FRAME_BYTES)
            if len(frame) < FRAME_BYTES:
                break
            self.on_frame(frame)
        self.on_frame(None)                      # fin de la grabacion

    def stop(self):
        with self.lock:
            proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            proc.terminate()


# ---------------------------------------------------------------- oidos
class Transcriber:
    def __init__(self):
        self.model = None
        self.name = None
        self.lock = threading.Lock()

    @staticmethod
    def available():
        try:
            import faster_whisper  # noqa: F401
            return True
        except Exception:
            return False

    def load(self, name, quiet=False):
        with self.lock:                     # si ya se esta cargando en segundo plano, espera a ese
            if self.model is not None and self.name == name:
                return
            self._load(name, quiet)

    def _load(self, name, quiet):
        from faster_whisper import WhisperModel
        if not quiet:
            emit("state", state="loading", detail=f"Preparando el modelo de voz «{name}» (la primera vez se descarga)…")
        os.makedirs(nyra_config.MODELS_DIR, exist_ok=True)
        self.model = WhisperModel(name, device="cpu", compute_type="int8",
                                  download_root=nyra_config.MODELS_DIR,
                                  cpu_threads=max(2, min(8, (os.cpu_count() or 4) // 2)))
        self.name = name

    def run(self, pcm, model, language, prompt, vad=False):
        import numpy as np
        self.load(model)
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if 0.003 < peak < 0.5:                     # microfono bajito: subir el volumen antes de entender
            audio = audio * min(10.0, 0.6 / peak)
        segments, _info = self.model.transcribe(
            audio, language=language or None, beam_size=1, initial_prompt=prompt or None,
            condition_on_previous_text=False, vad_filter=vad, without_timestamps=True)
        parts = [s.text.strip() for s in segments if getattr(s, "no_speech_prob", 0.0) < 0.75]
        text = " ".join(p for p in parts if p).strip()
        flat = norm(text)
        if any(h in flat for h in HALLUCINATIONS):
            return ""
        return text


# ---------------------------------------------------------------- voz
class Speaker:
    def __init__(self):
        self.voice = None
        self.voice_name = None
        self.player = None
        self.stop_flag = False

    @staticmethod
    def available():
        try:
            import piper  # noqa: F401
            return True
        except Exception:
            return bool(shutil.which("espeak-ng"))

    @staticmethod
    def voice_path(name):
        return os.path.join(nyra_config.VOICES_DIR, name + ".onnx")

    def ensure_voice(self, name):
        """Descarga la voz si falta. Devuelve la ruta del modelo o None."""
        path = self.voice_path(name)
        if os.path.exists(path) and os.path.exists(path + ".json"):
            return path
        m = re.match(r"^([a-z]{2})_([A-Z]{2})-([a-z0-9_]+)-(x_low|low|medium|high)$", name)
        if not m:
            emit("error", msg=f"No encuentro la voz «{name}» en {nyra_config.VOICES_DIR}.")
            return None
        url = VOICE_URL.format(lang2=m.group(1), lang=f"{m.group(1)}_{m.group(2)}", voice=m.group(3),
                               quality=m.group(4), name=name)
        os.makedirs(nyra_config.VOICES_DIR, exist_ok=True)
        try:
            for suffix in (".json", ""):
                emit("download", what=name, pct=0 if suffix == "" else -1)
                tmp = path + suffix + ".part"
                with urllib.request.urlopen(url + suffix, timeout=30) as r, open(tmp, "wb") as f:
                    total, got, last = int(r.headers.get("Content-Length") or 0), 0, -1
                    while True:
                        chunk = r.read(262144)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        pct = int(got * 100 / total) if total else 0
                        if suffix == "" and pct != last and pct % 5 == 0:
                            emit("download", what=name, pct=pct)
                            last = pct
                os.replace(tmp, path + suffix)
        except Exception as e:
            emit("error", msg=f"No pude descargar la voz «{name}»: {e}")
            return None
        emit("download", what=name, pct=100)
        return path

    def _synth(self, text, name, speed, out_path):
        scale = 1.0 / max(0.5, min(2.0, float(speed or 1.0)))
        try:
            from piper import PiperVoice
        except Exception:
            PiperVoice = None
        if PiperVoice is not None:
            path = self.ensure_voice(name)
            if path:
                if self.voice is None or self.voice_name != name:
                    self.voice = PiperVoice.load(path)
                    self.voice_name = name
                with wave.open(out_path, "wb") as w:
                    if hasattr(self.voice, "synthesize_wav"):          # piper-tts 1.3 o posterior
                        from piper import SynthesisConfig
                        self.voice.synthesize_wav(text, w, syn_config=SynthesisConfig(length_scale=scale))
                    else:                                              # versiones anteriores
                        self.voice.synthesize(text, w, length_scale=scale)
                return True
        if shutil.which("espeak-ng"):                                  # voz robotica de respaldo
            return subprocess.run(["espeak-ng", "-v", "es", "-s", str(int(165 * float(speed or 1))),
                                   "-w", out_path, text]).returncode == 0
        return False

    def shutup(self):
        player = self.player
        if player and player.poll() is None:
            player.terminate()


# ---------------------------------------------------------------- control
class Worker:
    def __init__(self):
        self.cfg = dict(nyra_config.DEFAULTS["voice"], name=nyra_config.DEFAULTS["name"])
        self.recorder = Recorder(self.on_frame)
        self.transcriber = Transcriber()
        self.speaker = Speaker()
        self.jobs = queue.Queue()
        self.say_queue = queue.Queue()
        self.play_queue = queue.Queue()
        self.say_gen = 0
        self.synth_busy = False
        self.lock = threading.RLock()
        self.configured = False
        self.mode = "idle"            # idle | ptt (te escucha ahora) | wake (espera la palabra clave)
        self.speaking = False
        self.muted_until = 0.0
        self.noise = None                 # ruido de fondo medido (se calibra solo)
        self.levels = collections.deque(maxlen=100)  # niveles de los ultimos ~3 s
        self._reset_capture()
        threading.Thread(target=self._job_loop, daemon=True).start()
        threading.Thread(target=self._say_loop, daemon=True).start()
        threading.Thread(target=self._play_loop, daemon=True).start()

    def _reset_capture(self):
        self.started = False
        self.heard_anything = False
        self.buf = bytearray()
        self.pre = collections.deque(maxlen=14)
        self.speech_run = 0
        self.silence = 0
        self.capture_at = time.time()
        self.frames = 0

    # --- estado
    def set_mode(self, mode):
        with self.lock:
            self.mode = mode
            self._reset_capture()
        if mode == "idle":
            self.recorder.stop()
        elif not self.recorder.start():
            with self.lock:
                self.mode = "idle"
            mode = "idle"
        emit("state", state={"ptt": "listening", "wake": "waiting", "idle": "idle"}[mode])

    def rest(self):
        """Vuelve al estado de reposo: esperando la palabra clave o con el micro apagado."""
        self.set_mode("wake" if self.cfg.get("wake") and self.cfg.get("listen") else "idle")

    # --- audio entrante
    def on_frame(self, frame):
        if frame is None:
            return
        with self.lock:
            mode = self.mode
            if mode not in ("ptt", "wake"):
                return
            if self.speaking or time.time() < self.muted_until:
                self._reset_capture()               # no escucharse a si misma
                return
            self.frames += 1
            level = rms_of(frame)
            speech = level > self._threshold(level)
            self.levels.append(level)
            if mode == "ptt" and self.frames % 3 == 0:
                emit("level", rms=round(min(1.0, level / 3000.0), 3))
            if mode == "ptt":
                # Le pediste que escuche: se guarda TODO desde el principio. El detector solo sirve
                # para saber cuando terminaste; si no detecta nada, Whisper decide igualmente.
                self.buf += frame
                if speech:
                    self.speech_run += 1
                    if self.speech_run >= 3:
                        self.started = True
                else:
                    self.speech_run = 0
                self.silence = 0 if speech else self.silence + 1
                waited = time.time() - self.capture_at
                if self.started and self.silence >= 1.1 / FRAME_SECS:
                    self._finish(mode)
                elif not self.started and waited > 7:
                    self._finish(mode, unsure=True)
                elif len(self.buf) > RATE * 2 * 30:
                    self._finish(mode, unsure=not self.started)
                return
            if not self.started:                     # palabra clave: espera a que empiece a hablar
                self.pre.append(frame)
                if speech:
                    self.speech_run += 1
                else:
                    self.speech_run = 0
                if self.speech_run >= 3:
                    self.started = True
                    self.buf = bytearray(b"".join(self.pre))
                    self.silence = 0
                return
            self.buf += frame
            self.silence = 0 if speech else self.silence + 1
            if self.silence >= 0.9 / FRAME_SECS or len(self.buf) > RATE * 2 * 30:
                self._finish(mode)

    def _threshold(self, level):
        """Nivel a partir del cual cuenta como voz: un poco por encima del ruido de esta habitacion.
        El ruido es el percentil 20 de los ultimos ~3 s: las pausas entre palabras lo marcan, asi
        tu propia voz no lo sube, y si aparece un ruido constante (un ventilador) se adapta enseguida."""
        if self.noise is None:
            self.noise = level
        if len(self.levels) >= 10:
            ordered = sorted(self.levels)
            self.noise = ordered[len(ordered) // 5]
        return max(110.0, self.noise * 2.4 + 50.0)

    def _finish(self, mode, empty=False, unsure=False):
        audio = b"" if empty else bytes(self.buf)
        self._reset_capture()
        if mode == "ptt":
            self.mode = "busy"                      # no captura hasta que termine de transcribir
        self.jobs.put((mode, audio, unsure))

    def stop_now(self):
        """El usuario pulso de nuevo: transcribir lo que haya."""
        with self.lock:
            if self.mode == "ptt":
                self._finish("ptt", unsure=not self.started)

    # --- transcripcion
    def _job_loop(self):
        while True:
            mode, audio, unsure = self.jobs.get()
            text = ""
            if len(audio) >= RATE * 2 * 0.3:
                if mode == "ptt":
                    emit("state", state="transcribing")
                try:
                    name = self.cfg.get("wake_word") or self.cfg.get("name") or "Kaesar"
                    text = self.transcriber.run(audio, self.cfg.get("stt_model", "small"),
                                                self.cfg.get("language", "es"),
                                                f"{name}, abre el navegador y busca música.", vad=unsure)
                except Exception as e:
                    emit("error", msg=f"No pude transcribir: {e}")
                    self.rest()
                    continue
            if mode == "ptt":
                emit("heard", text=text, wake=False)
                self.rest()
            elif text:
                rest = match_wake(text, self.cfg.get("wake_word") or self.cfg.get("name") or "Kaesar")
                if rest is None:
                    continue                                 # no la llamaban a ella
                if len(rest.split()) >= 2:
                    emit("heard", text=rest, wake=True)
                else:
                    emit("wake")
                    self.set_mode("ptt")                     # dijo solo su nombre: ahora escucha la orden

    # --- voz: una hebra sintetiza y otra reproduce, asi no hay silencios entre frases
    def _say_loop(self):
        while True:
            gen, text = self.say_queue.get()
            self.synth_busy = True
            try:
                for sentence in [p.strip() for p in re.split(r"(?<=[.!?…])\s+|\n+", text) if p.strip()]:
                    if gen != self.say_gen:
                        break
                    fd, wav = tempfile.mkstemp(prefix="nyra-voz-", suffix=".wav")
                    os.close(fd)
                    try:
                        ok = self.speaker._synth(sentence, self.cfg.get("tts_voice", "es_MX-claude-high"),
                                                 self.cfg.get("tts_speed", 1.0), wav)
                    except Exception as e:
                        ok = False
                        emit("error", msg=f"No pude generar la voz: {e}")
                    if not ok:
                        os.unlink(wav)
                        break
                    self.play_queue.put((gen, wav))
            finally:
                self.synth_busy = False
                self.play_queue.put((gen, None))       # «revisa si ya termine»

    def _play_loop(self):
        while True:
            gen, wav = self.play_queue.get()
            if wav is None:
                if self.speaking and self.say_queue.empty() and self.play_queue.empty() and not self.synth_busy:
                    self.speaking = False
                    self.muted_until = time.time() + 0.4
                    emit("speak_end")
                continue
            try:
                if gen != self.say_gen:
                    continue
                cmd = player_command(wav)
                if not cmd:
                    emit("error", msg="No encontré cómo reproducir audio (paplay, pw-play o aplay).")
                    continue
                if not self.speaking:
                    self.speaking = True
                    emit("speak_start")
                try:
                    if cmd[0] == "winsound":
                        self.speaker.player = _WinsoundPlayer(wav)
                    else:
                        self.speaker.player = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    self.speaker.player.wait()
                except OSError as e:
                    emit("error", msg=f"No pude reproducir el audio: {e}")
                finally:
                    self.speaker.player = None
            finally:
                try:
                    os.unlink(wav)
                except OSError:
                    pass

    def _preload(self):
        """Carga Whisper en segundo plano para que la primera vez que le hables no tarde."""
        if self.cfg.get("listen") and self.transcriber.available():
            try:
                self.transcriber.load(self.cfg.get("stt_model", "small"), quiet=True)
            except Exception as e:
                emit("error", msg=f"No pude cargar el reconocimiento de voz: {e}")

    # --- ordenes
    def handle(self, msg):
        cmd = msg.get("cmd")
        if cmd == "config":
            first = not self.configured
            self.configured = True
            self.cfg.update({k: v for k, v in msg.items() if k != "cmd"})
            mic = self.cfg.get("mic") or ""
            if mic != self.recorder.device:          # cambiaste de microfono en Ajustes
                self.recorder.device = mic
                self.recorder.stop()
            if self.mode in ("idle", "wake"):
                self.rest()
            if first:
                threading.Thread(target=self._preload, daemon=True).start()
        elif cmd == "listen":
            if not self.transcriber.available():
                emit("error", msg="Falta instalar el reconocimiento de voz. Ábrelo desde Ajustes → Voz.")
                return
            self.speaker.shutup()
            self.set_mode("ptt")
        elif cmd == "stop":
            self.stop_now()
        elif cmd == "cancel":
            self.rest()
        elif cmd == "say":
            if msg.get("text"):
                self.say_queue.put((self.say_gen, msg["text"]))
        elif cmd == "shutup":
            self.say_gen += 1                   # todo lo pendiente queda descartado
            self.speaker.shutup()
            if self.speaking:
                self.play_queue.put((self.say_gen, None))
        elif cmd == "fetch_voice":
            threading.Thread(target=self.speaker.ensure_voice, args=(msg.get("voice", ""),), daemon=True).start()


def main():
    worker = Worker()
    emit("ready", stt=Transcriber.available(), tts=Speaker.available(),
         mic=recorder_command() is not None, player=player_command("x") is not None)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if msg.get("cmd") == "quit":
            break
        try:
            worker.handle(msg)
        except Exception as e:
            emit("error", msg=str(e))
    worker.speaker.shutup()
    worker.recorder.stop()


if __name__ == "__main__":
    main()
