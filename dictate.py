#!/usr/bin/env python3
"""Hold Alt, talk, release: the transcript is copied to the clipboard and pasted
into the focused window. Local speech-to-text with Parakeet TDT 0.6b v3 (ONNX, CPU).

Alt used as a normal modifier (Alt+Tab, Alt+click, ...) cancels the recording.

If nothing takes the text (Ctrl+V landed somewhere that isn't a text input), the
pill says "Copied to clipboard" instead. We detect this by owning the clipboard
ourselves: a real paste makes the target app request the text from us.

Feedback: a click-through pill near the bottom of the screen (red + mic level while
listening, amber while transcribing) and a soft chirp on start/stop.
DICTATE_SOUND=0 turns the chirps off; DICTATE_OVERLAY=0 turns the pill off.
"""
import math
import os
import sys
import threading
import time

import cairo
import numpy as np
import sounddevice as sd
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402
from pynput import keyboard, mouse  # noqa: E402
from Xlib import X, display as xdisplay  # noqa: E402

MODEL = "nemo-parakeet-tdt-0.6b-v3"
QUANTIZATION = "int8"
RATE = 16000
MIN_SECONDS = 0.4          # shorter holds are treated as a stray Alt tap
SILENCE_PEAK = 0.02        # quieter than this is treated as silence (models invent words)
MASK_AFTER = 0.3           # after this long, tap Ctrl so apps don't see a bare Alt tap
DRY_RUN = os.environ.get("DICTATE_DRY") == "1"   # log instead of paste
CUE_AFTER = 0.15           # show/beep only once Alt has been held alone this long
SOUND = os.environ.get("DICTATE_SOUND", "1") != "0"
OVERLAY = os.environ.get("DICTATE_OVERLAY", "1") != "0"
PASTE_CONFIRM = 0.6        # a paste must request the clipboard within this long
COPIED_SHOWN = 2.2         # seconds the "Copied to clipboard" pill stays up
TEXT_TARGETS = ("UTF8_STRING", "text/plain;charset=utf-8", "text/plain",
                "STRING", "TEXT", "COMPOUND_TEXT")
SOUND_RATE = 48000
SOUND_VOLUME = 0.12

HOTKEYS = {keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r}
CTRL_KEYS = {keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r}
TERMINALS = ("ghostty", "terminal", "kitty", "alacritty", "konsole", "tilix",
             "wezterm", "foot", "terminator", "xterm", "tmux")


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---- audio cue -------------------------------------------------------------
def _chirp(freqs, note=0.07, gap=0.025):
    out = []
    for f in freqs:
        t = np.arange(int(SOUND_RATE * note)) / SOUND_RATE
        env = np.minimum(1, t / 0.006) * np.exp(-t * 28)       # quick attack, soft decay
        out += [np.sin(2 * np.pi * f * t) * env, np.zeros(int(SOUND_RATE * gap))]
    return (np.concatenate(out) * SOUND_VOLUME).astype(np.float32)


START_SOUND = _chirp([660, 990])
STOP_SOUND = _chirp([990, 660])


def play(sound):
    if not SOUND:
        return
    try:
        sd.play(sound, SOUND_RATE)
    except Exception as e:
        log("sound error:", e)


# ---- on-screen indicator ---------------------------------------------------
class Overlay:
    """Small translucent pill; every method must run on the GTK thread."""
    W, H, MARGIN = 190, 40, 70
    BARS = 14

    def __init__(self, level_fn):
        self.level_fn = level_fn
        self.state = None            # None | "listening" | "transcribing"
        self.levels = [0.0] * self.BARS
        self.phase = 0.0
        self.tick = None

        w = self.win = Gtk.Window(type=Gtk.WindowType.POPUP)
        w.set_app_paintable(True)
        w.set_decorated(False)
        w.set_keep_above(True)
        w.set_accept_focus(False)
        w.set_focus_on_map(False)
        w.set_skip_taskbar_hint(True)
        w.set_skip_pager_hint(True)
        w.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        w.set_default_size(self.W, self.H)
        visual = w.get_screen().get_rgba_visual()
        if visual:
            w.set_visual(visual)
        w.connect("draw", self.draw)
        w.connect("realize", lambda *_: w.input_shape_combine_region(cairo.Region()))  # click-through

    def show(self, state):
        self.state = state
        if state == "listening":
            self.levels = [0.0] * self.BARS
        mon = self._monitor()
        if mon:
            g = mon.get_workarea()
            self.win.move(g.x + (g.width - self.W) // 2, g.y + g.height - self.H - self.MARGIN)
        self.win.show_all()
        if not self.tick:
            self.tick = GLib.timeout_add(33, self._animate)
        self.win.queue_draw()
        return False

    def hide(self, only_state=None):
        if only_state and self.state != only_state:
            return False
        self.state = None
        self.win.hide()
        if self.tick:
            GLib.source_remove(self.tick)
            self.tick = None
        return False

    def _monitor(self):
        disp = Gdk.Display.get_default()
        try:
            _, x, y = disp.get_default_seat().get_pointer().get_position()[0:3]
            return disp.get_monitor_at_point(x, y)
        except Exception:
            return disp.get_primary_monitor() or disp.get_monitor(0)

    def _animate(self):
        self.phase += 0.033
        if self.state == "listening":
            lvl = min(1.0, math.sqrt(self.level_fn()) * 4)   # perceptual-ish scale
            self.levels = self.levels[1:] + [lvl]
        self.win.queue_draw()
        return True

    def draw(self, widget, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        w, h, r = self.W, self.H, self.H / 2
        cr.new_sub_path()
        cr.arc(w - r, r, r, -math.pi / 2, math.pi / 2)
        cr.arc(r, r, r, math.pi / 2, 3 * math.pi / 2)
        cr.close_path()
        cr.set_source_rgba(0.08, 0.08, 0.10, 0.88)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.12)
        cr.set_line_width(1)
        cr.stroke()

        pulse = 0.5 + 0.5 * math.sin(self.phase * 6)
        if self.state == "listening":
            color = (0.95, 0.27, 0.27)
            label = None
        elif self.state == "copied":
            color = (0.35, 0.65, 1.0)
            label = "Copied to clipboard"
            pulse = 0.0
        else:
            color = (0.98, 0.70, 0.20)
            label = "Transcribing…"

        # status dot with a soft halo
        cx, cy = r, r
        cr.set_source_rgba(*color, 0.25 + 0.2 * pulse)
        cr.arc(cx, cy, 9 + 2 * pulse, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgb(*color)
        cr.arc(cx, cy, 6, 0, 2 * math.pi)
        cr.fill()

        x0 = cx + 18
        if label is None:
            # rolling mic-level meter
            bw, gap = 5, 3
            for i, lvl in enumerate(self.levels):
                bh = 3 + lvl * (h - 16)
                cr.set_source_rgba(1, 1, 1, 0.35 + 0.6 * lvl)
                cr.rectangle(x0 + i * (bw + gap), (h - bh) / 2, bw, bh)
                cr.fill()
        else:
            cr.set_source_rgba(1, 1, 1, 0.9)
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(13)
            ext = cr.text_extents(label)
            cr.move_to(x0, h / 2 - ext.y_bearing - ext.height / 2)
            cr.show_text(label)
        return True


class ClipboardOwner:
    """Owns CLIPBOARD and serves the text itself, so we can see when an app pastes.
    Methods run on the GTK thread; `requests` is read from other threads."""

    def __init__(self):
        self.text = ""
        self.requests = []           # time.monotonic() of each paste request
        self.widget = Gtk.Invisible()
        self.widget.show()
        for name in TEXT_TARGETS:   # (Gtk.selection_add_targets segfaults in PyGObject)
            Gtk.selection_add_target(self.widget, Gdk.SELECTION_CLIPBOARD,
                                     Gdk.atom_intern(name, False), 0)
        self.widget.connect("selection-get", self._get)
        self.widget.connect("selection-clear-event", self._lost)

    def set(self, text, done):
        self.text = text
        if not Gtk.selection_owner_set(self.widget, Gdk.SELECTION_CLIPBOARD, Gdk.CURRENT_TIME):
            log("could not take clipboard ownership")
        done.set()
        return False

    def _get(self, widget, data, info, t):
        self.requests.append(time.monotonic())
        data.set_text(self.text, -1)

    def _lost(self, *_):             # someone else copied something
        self.text = ""
        return False

    def requested_since(self, t):
        return any(r >= t for r in self.requests)


class Dictate:
    def __init__(self):
        import onnx_asr
        t = time.time()
        self.model = onnx_asr.load_model(MODEL, quantization=QUANTIZATION)
        self.model.recognize(np.zeros(RATE, dtype=np.float32), sample_rate=RATE)  # warm up
        log(f"model {MODEL} ({QUANTIZATION}) ready in {time.time() - t:.1f}s")

        self.kb = keyboard.Controller()
        self.xdpy = xdisplay.Display()
        self.clipboard = ClipboardOwner()
        self.lock = threading.Lock()
        self.stream = None
        self.chunks = []
        self.started = 0.0
        self.session = 0
        self.masking = False
        self.level = 0.0
        self.cued = False
        self.overlay = Overlay(lambda: self.level) if OVERLAY else None

    # ---- feedback --------------------------------------------------------
    def ui(self, method, *args):
        if self.overlay:
            GLib.idle_add(getattr(self.overlay, method), *args)

    def cue(self, session):
        # Alt still held alone after CUE_AFTER: it's dictation, not Alt+Tab.
        with self.lock:
            if not self.stream or self.session != session:
                return
            self.cued = True
        self.ui("show", "listening")
        play(START_SOUND)

    def on_audio(self, data, *_):
        self.chunks.append(data.copy())
        self.level = float(np.sqrt(np.mean(data ** 2)))

    # ---- recording -------------------------------------------------------
    def start(self):
        with self.lock:
            if self.stream:
                return
            self.chunks = []
            self.level = 0.0
            self.cued = False
            self.session += 1
            session = self.session
            try:
                self.stream = sd.InputStream(
                    samplerate=RATE, channels=1, dtype="float32",
                    callback=self.on_audio)
                self.stream.start()
            except Exception as e:  # mic missing / busy
                self.stream = None
                log("mic error:", e)
                notify(f"Microphone error: {e}")
                return
            self.started = time.time()
        threading.Timer(CUE_AFTER, self.cue, args=(session,)).start()
        threading.Timer(MASK_AFTER, self.mask, args=(session,)).start()

    def stop(self):
        """Close the stream; returns (audio, seconds) or (None, 0)."""
        with self.lock:
            if not self.stream:
                return None, 0
            self.stream.stop()
            self.stream.close()
            self.stream = None
            secs = time.time() - self.started
            audio = np.concatenate(self.chunks)[:, 0] if self.chunks else None
            return audio, secs

    def mask(self, session):
        # Still holding Alt alone: tap Ctrl so the release isn't read as a lone
        # Alt tap (which focuses the menu bar in VS Code, Discord, etc).
        with self.lock:
            if not self.stream or self.session != session:
                return
            self.masking = True
        self.kb.tap(keyboard.Key.ctrl_l)
        time.sleep(0.05)
        self.masking = False

    # ---- input events ----------------------------------------------------
    def on_press(self, key):
        if key in HOTKEYS:
            self.start()
        elif self.masking and key in CTRL_KEYS:
            return
        elif self.stream:
            self.stop()
            self.ui("hide")
            log("cancelled (Alt used as a modifier)")

    def on_release(self, key):
        if key in HOTKEYS and self.stream:
            cued = self.cued
            audio, secs = self.stop()
            if cued:
                play(STOP_SOUND)
            if audio is None or secs < MIN_SECONDS:
                self.ui("hide")
                return
            self.ui("show", "transcribing")
            threading.Thread(target=self.transcribe, args=(audio, secs), daemon=True).start()

    def on_click(self, x, y, button, pressed):
        if pressed and self.stream:
            self.stop()
            self.ui("hide")
            log("cancelled (Alt+click)")

    # ---- output ----------------------------------------------------------
    def transcribe(self, audio, secs):
        try:
            self._transcribe(audio, secs)
        finally:
            self.ui("hide", "transcribing")   # don't hide a newer "listening" pill

    def _transcribe(self, audio, secs):
        peak = float(np.abs(audio).max()) if audio.size else 0.0
        if peak < SILENCE_PEAK:
            log(f"{secs:.1f}s audio (peak {peak:.3f}): silence, ignored")
            return
        t = time.time()
        try:
            text = self.model.recognize(audio, sample_rate=RATE).strip()
        except Exception as e:
            log("transcription error:", e)
            notify(f"Transcription error: {e}")
            return
        log(f"{secs:.1f}s audio (peak {peak:.2f}) -> {time.time() - t:.2f}s: {text!r}")
        if not text:
            return
        if DRY_RUN:
            return
        done = threading.Event()
        GLib.idle_add(self.clipboard.set, text, done)
        done.wait(2)
        time.sleep(0.15)            # let clipboard managers fetch their copy first
        sent = time.monotonic()
        if self.paste():
            while time.monotonic() - sent < PASTE_CONFIRM:
                if self.clipboard.requested_since(sent):
                    log("pasted")
                    return
                time.sleep(0.02)
            log("nothing took the paste; left on clipboard")
        self.show_copied()

    def show_copied(self):
        if self.overlay:
            self.ui("show", "copied")
            GLib.timeout_add(int(COPIED_SHOWN * 1000), self.overlay.hide, "copied")
        else:
            notify("Copied to clipboard")

    def active_class(self):
        try:
            root = self.xdpy.screen().root
            prop = root.get_full_property(self.xdpy.intern_atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType)
            wid = prop.value[0] if prop else 0
            if not wid:
                return None
            cls = self.xdpy.create_resource_object("window", wid).get_wm_class()
            return " ".join(cls).lower() if cls else ""
        except Exception:
            return ""

    def paste(self):
        cls = self.active_class()
        if cls is None:
            log("no focused window; left on clipboard")
            return False
        keys = [keyboard.Key.ctrl_l, "v"]
        if any(t in cls for t in TERMINALS):
            keys.insert(1, keyboard.Key.shift_l)
        for k in keys:
            self.kb.press(k)
        for k in reversed(keys):
            self.kb.release(k)
        return True


def notify(msg):
    os.spawnlp(os.P_NOWAIT, "notify-send", "notify-send", "-a", "Dictate", "Dictate", msg)


def main():
    d = Dictate()
    keyboard.Listener(on_press=d.on_press, on_release=d.on_release).start()
    mouse.Listener(on_click=d.on_click).start()
    log("listening: hold Alt to dictate" + (" [dry run]" if DRY_RUN else ""))
    Gtk.main()


if __name__ == "__main__":
    sys.exit(main())
