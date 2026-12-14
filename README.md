# local-dictation

Hold **Alt**, talk, let go: your words are typed into whatever you're working in.
Everything runs locally on your CPU, so no audio leaves your machine and you don't
need a GPU or an account.

![Demo: hold Alt, talk, release, and the sentence is pasted into the editor. With no text field focused, it lands on the clipboard instead.](docs/demo.gif)

<sub>The demo is rendered by <code>docs/render.py</code> from the tool's real indicator code over a mock desktop.</sub>

Speech-to-text is [Parakeet TDT 0.6b v3](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx)
(int8 ONNX, via [onnx-asr](https://github.com/istupakov/onnx-asr)). It's fast: a
15-second sentence takes about a second to transcribe on a desktop CPU.

## Getting started

### 1. Install

You need Linux with an **X11** desktop session (it's developed on Linux Mint /
Cinnamon; Wayland isn't supported). Then:

```bash
git clone git@github.com:DougKeller/local-dictation.git
cd local-dictation
./install.sh
```

The installer:

- installs any missing system packages (it asks for your password with `sudo` only
  if something's missing)
- creates a Python environment in `~/.local/share/dictate/venv`
- downloads the speech model (~650 MB, first time only)
- starts dictation as a background service, and sets it to start automatically
  whenever you log in

When it finishes you'll see:

```
Installed. Hold Alt to dictate. Logs: journalctl --user -u dictate -f
```

The model takes a few seconds to load, so Alt does nothing for the first 3 to 7
seconds after you log in or install.

### 2. Your first dictation

Open any app with a text box: a text editor, a browser, a chat app, a terminal.
Click into the text box so the cursor is blinking there.

**Hold Alt and start talking.** About a sixth of a second after you press Alt you'll
hear a short rising chirp and see this near the bottom of your screen:

<img src="docs/pill-listening.png" width="190" alt="Red dot with a mic-level meter">

The red dot means it's recording. The bars are your mic level: they should jump
as you talk. If they stay flat, it isn't hearing you (see troubleshooting below).

**Let go of Alt when you're done.** You'll hear a falling chirp while it works:

<img src="docs/pill-transcribing.png" width="190" alt="Amber dot: Transcribing…">

A moment later your words are typed where your cursor was, and the pill disappears.

### 3. When there's nowhere to paste

If you weren't in a text box (say you'd clicked the desktop, or a webpage with no
input focused), nothing is lost. The pill turns blue for a couple of seconds:

<img src="docs/pill-copied.png" width="190" alt="Blue dot: Copied to clipboard">

Your text is on the clipboard. Click where you want it and press **Ctrl+V**.

### Tips

- **Hold Alt for at least half a second.** Quicker taps are ignored, so a stray Alt
  press never types anything.
- **Your Alt shortcuts still work.** Alt+Tab, Alt+F4, Alt+click and so on cancel
  the recording instantly and act normally. Letting go after dictating won't pop
  open an app's menu bar either.
- **Terminals work too.** Ghostty, GNOME Terminal, Kitty, Alacritty, Konsole and
  others get Ctrl+Shift+V automatically.
- **Speak in whole sentences.** You get punctuation and capitalization for free,
  and the model is more accurate with context.
- **Silence is ignored.** If you hold Alt and say nothing, nothing is typed.

## Troubleshooting

First check that it's running, and watch what it hears:

```bash
systemctl --user status dictate      # should say "active (running)"
journalctl --user -u dictate -f      # live log
```

The live log shows each dictation, how long it took, and the result:

```
15:19:18 14.6s audio (peak 0.24) -> 1.03s: "You helped me install a local text dictation tool..."
15:19:18 pasted
```

| What you see | What to do |
|---|---|
| No pill, no chirp | The service isn't running: `systemctl --user restart dictate`, then check the log. |
| Pill shows, but the bars stay flat | Wrong or muted mic. Pick your input device in Sound settings. The log will say `silence, ignored`. |
| `Microphone error` notification | Another app has the mic locked, or no mic is connected. |
| Text goes to the clipboard when you expected a paste | The app didn't accept the paste: check the cursor is really in a text box. |
| Nothing at all on Wayland | Not supported. Log out and choose an X11 / Xorg session. |

## Settings

Turn features off with environment variables on the `Environment=` line of
`~/.config/systemd/user/dictate.service`, then run
`systemctl --user daemon-reload && systemctl --user restart dictate`:

| Variable | Effect |
|---|---|
| `DICTATE_SOUND=0` | No start/stop chirps |
| `DICTATE_OVERLAY=0` | No on-screen pill ("Copied to clipboard" becomes a desktop notification) |
| `DICTATE_DRY=1` | Write transcripts to the log instead of pasting them |

Re-running `install.sh` rewrites that service file, so set them again afterwards.

Finer tuning (minimum hold time, silence level, chirp volume, timings) is in the
constants at the top of `dictate.py`.

## How it works

- `pynput` watches the keyboard globally. Holding Alt alone starts recording from
  the default mic at 16 kHz, and any other key or mouse click while Alt is down cancels it.
- On release, the audio is transcribed by the ONNX model in-process.
- The tool takes ownership of the X11 clipboard and sends Ctrl+V (or Ctrl+Shift+V
  in terminals). An app that accepts the paste has to request the text from the
  tool, which is how it can tell "pasted" from "nothing took it" in every app,
  including Chromium and Electron apps that don't expose accessibility info.
- The pill is a click-through, never-focused GTK popup drawn with cairo.

## Development

The service runs `dictate.py` straight from this checkout, so after editing it:

```bash
systemctl --user restart dictate
```

If you change the indicator's look, regenerate the README images:

```bash
~/.local/share/dictate/venv/bin/python docs/render.py
```

## Uninstall

```bash
systemctl --user stop dictate
rm ~/.config/systemd/user/dictate.service ~/.config/autostart/dictate.desktop
rm -rf ~/.local/share/dictate
systemctl --user daemon-reload
```

The downloaded model stays in `~/.cache/huggingface/hub/` (about 650 MB): delete
`models--istupakov--parakeet-tdt-0.6b-v3-onnx` there to reclaim the space.
