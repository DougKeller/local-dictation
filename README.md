# local-dictation

Hold **Alt**, talk, release: your speech is transcribed locally and pasted into the
focused window. No cloud, no GPU: speech-to-text runs on the CPU with
[Parakeet TDT 0.6b v3](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx)
(int8 ONNX, via [onnx-asr](https://github.com/istupakov/onnx-asr)).

## Features

- **Hold-to-talk on Alt.** Using Alt as a modifier (Alt+Tab, Alt+click, ...) cancels
  the recording, and a lone Alt press is masked so apps don't open their menu bar.
- **On-screen indicator.** A small click-through pill near the bottom of the screen:
  red with a live mic-level meter while listening, amber while transcribing.
- **Audio cue.** A soft rising chirp when listening starts, falling when it stops.
- **Paste detection.** The tool owns the clipboard itself, so it can tell whether the
  focused app actually took the paste. If nothing did (no text input focused), the
  pill shows **"Copied to clipboard"** and the text is waiting for you to paste.
- Terminals get Ctrl+Shift+V instead of Ctrl+V.
- Silence and stray short taps are ignored (the model tends to invent words for them).

## Requirements

- Linux with an **X11** session (developed on Linux Mint / Cinnamon). Wayland isn't
  supported: global key capture and synthetic paste rely on X11.
- Python 3.10+, and apt packages that `install.sh` installs if missing:
  `python3-venv python3-gi python3-gi-cairo python3-cairo python3-xlib gir1.2-gtk-3.0 libportaudio2 libnotify-bin`
- A compositor for the translucent indicator (Cinnamon, GNOME, KDE all have one).
- ~650 MB disk for the model, ~1.2 GB RAM while running.

## Install

```bash
git clone git@github.com:DougKeller/local-dictation.git
cd local-dictation
./install.sh
```

This creates a venv in `~/.local/share/dictate/venv`, downloads the model, installs
a systemd user service (`dictate.service`) that runs `dictate.py` from this checkout,
and adds a desktop autostart entry so it starts each time you log in.

Because the service runs the script straight from the repo, after editing
`dictate.py` just restart it:

```bash
systemctl --user restart dictate
```

## Usage and troubleshooting

```bash
journalctl --user -u dictate -f        # live log: transcripts, "pasted" / "left on clipboard"
systemctl --user status dictate
```

Environment variables (set them on the `Environment=` line of
`~/.config/systemd/user/dictate.service`, then `systemctl --user daemon-reload`):

| Variable            | Effect                                   |
|---------------------|------------------------------------------|
| `DICTATE_SOUND=0`   | no start/stop chirps                     |
| `DICTATE_OVERLAY=0` | no on-screen pill (falls back to a desktop notification for "copied") |
| `DICTATE_DRY=1`     | log transcripts instead of pasting       |

Tuning constants (hold thresholds, silence level, volume, timings) are at the top of
`dictate.py`.

## Uninstall

```bash
systemctl --user stop dictate
rm ~/.config/systemd/user/dictate.service ~/.config/autostart/dictate.desktop
rm -rf ~/.local/share/dictate
systemctl --user daemon-reload
```
