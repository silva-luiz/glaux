# 🦉 Glaux — live captions in Brazilian Portuguese, 100% offline

*Glaux* is Ancient Greek for "owl": the little owl of Athena, goddess of wisdom.

Glaux listens to whatever your computer is playing (a Teams/Zoom/Meet call, a YouTube video…)
in **English or Spanish**, and shows **Brazilian Portuguese** captions in a small
always-on-top window. A live preview updates while the person is talking, and each finished
sentence appears about 0.5 s after they pause.

> The focus for now is on getting English and Spanish as good as possible. French was tried
> and removed because its quality was not good enough yet.

- **Private**: speech recognition and translation run on your machine. No audio or text is sent anywhere.
- **Free**: no API keys, no subscriptions.
- **Windows and macOS**.

---

## How it works

```
 system audio ──► segmenter ──► speech-to-text ──► translation ──► caption window
 (loopback /      (splits on     (Whisper,          (OPUS-MT,       (Tkinter)
  BlackHole)       pauses)        faster-whisper)    CTranslate2)
```

| Stage | What it does | Technology |
|---|---|---|
| **Capture** | Records the audio going to your speakers/headset | Windows: WASAPI loopback (`pyaudiowpatch`). macOS: the [BlackHole](https://existential.audio/blackhole/) virtual audio device (`sounddevice`) |
| **Segmentation** | Energy-based voice detection, measured against the background noise level (the quietest 10% of the last 3 s), so quiet videos and speech over background music are still heard; a 0.5 s pause closes a sentence. Quiet audio is turned up (up to 30×) before transcription. While someone talks, a preview is produced every 0.7 s | `audio.py` |
| **Speech check** | Each segment goes through the Silero voice detector first; music or noise without speech is skipped, so it never turns into made-up captions | `engine.py` (Silero, bundled with faster-whisper) |
| **Speech → text** | Transcribes the sentence and (in *Auto* mode) detects English/Spanish in the same pass, with Whisper `base`. Guarded against Whisper's repetition loops (single decoding pass, token budget per second of audio, repetitive output discarded) | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (OpenAI Whisper on CTranslate2, int8, CPU) |
| **Translation** | Translates to Portuguese, forcing the Brazilian variant with the `>>pob<<` token | [OPUS-MT](https://huggingface.co/Helsinki-NLP) models (University of Helsinki), converted to CTranslate2 int8 |
| **Joining cut sentences** | When a short pause splits a sentence (the first part ends without a period, or the next part starts in lowercase, or it was cut at the 12 s limit), the two parts are translated again as one and the last caption is replaced by the whole sentence | `merge.py` |
| **Window** | Captions, original text, controls | Tkinter |

These are small, specialised neural networks (~75–240 M parameters), not an LLM. That is why
they run in real time on a regular CPU.

Why Whisper `base` and not a bigger model: in testing, `small` was noticeably more accurate on
paper but could not keep up in real time on a regular CPU (captions arrived late or piled up),
while `base` produced good English and Spanish captions about 0.5 s after each pause.

### Models

| Spoken language | Speech → text | Translation → PT-BR (`models/` folder ← Hugging Face model) |
|---|---|---|
| English | Whisper `base.en` | `opus-mt-en-ptbr` ← `Helsinki-NLP/opus-mt-tc-big-en-pt` |
| Spanish, *Auto* | Whisper `base` (multilingual) | `opus-mt-itc-ptbr` ← `Helsinki-NLP/opus-mt-tc-big-itc-itc` (a Romance-languages model, used for Spanish) |

Whisper models download automatically the first time they are needed (~150 MB each, cached in
`~/.cache/huggingface`).
The translation models are converted once by the setup scripts (below).

---

## Requirements

| | Windows | macOS |
|---|---|---|
| OS | Windows 10 or 11 | macOS 11 Big Sur or newer. **Apple Silicon (M1+) recommended** |
| Python | 3.10+ from [python.org](https://www.python.org/downloads/) | 3.10+ from [python.org](https://www.python.org/downloads/macos/) (includes Tkinter) |
| Extra | — | [BlackHole 2ch](https://existential.audio/blackhole/) (free virtual audio driver) |
| Disk | ~3 GB free during setup, ~1.5 GB after | same |
| CPU / RAM | Any recent 6+ core CPU, 8 GB RAM. No GPU needed | same |

---

## Setup on Windows

1. **Install Python 3.10+** from <https://www.python.org/downloads/>.
   In the installer, tick **"Add python.exe to PATH"**.
2. **Get the project** (clone the repository or copy the folder), e.g. into `Documents\glaux`.
   Keep the path short, because Windows has a 260-character path limit.
3. **Run the setup** in PowerShell, from the project folder:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
   ```
   It creates the Python environment, installs dependencies, converts the translation models
   (one time, ~10–30 min, downloads ~2.5 GB) and adds **Glaux** shortcuts to the Desktop and Start menu.
4. **Open Glaux** from the Desktop or the Start menu. Wait for *"Pronto"* (ready) in the top bar.
   The first launch also downloads the speech model (~150 MB).
5. **Test it**: play an English or Spanish video on YouTube. The green meter moves and captions appear.

> **Using a headset?** Glaux listens to the **default Windows output**. If your call plays on a
> device that is not the default, run `.venv\Scripts\python.exe app.py --list-devices` and then
> start it with `--device <number>` (see [Options](#command-line-options)).

---

## Setup on macOS

macOS cannot record the system's audio directly, so the audio is routed through **BlackHole**,
a free virtual audio cable. You still hear everything normally.

### 1. Install the prerequisites

- **Python 3.10+** from <https://www.python.org/downloads/macos/>. After installing, double-click
  *Install Certificates.command* in `/Applications/Python 3.x/`. If you use Homebrew Python
  instead, also run `brew install python-tk@3.x` (same version).
- **BlackHole 2ch**: `brew install blackhole-2ch`, or the installer from
  <https://existential.audio/blackhole/>. Restart the Mac (or at least log out and back in) afterwards.

### 2. Route the audio (one time)

1. Open **Audio MIDI Setup** (Cmd+Space → "Audio MIDI Setup").
2. Click **＋** at the bottom left → **Create Multi-Output Device**.
3. Tick **your speakers/headphones** *and* **BlackHole 2ch**. Put your speakers/headphones first
   (top of the list) and enable **Drift Correction** for BlackHole.
4. Optional: rename it to "Glaux" (double-click the name).
5. Use it as the output:
   - **For the whole Mac**: System Settings → Sound → Output → the Multi-Output Device, **or**
   - **Only for calls**: in Teams/Zoom/Meet audio settings, set the *speaker* to the Multi-Output Device.

> Multi-Output Devices have no volume slider in macOS. Set the volume on the headphone/speaker
> device itself, or in the call app.

### 3. Run the setup

In Terminal, from the project folder:

```bash
bash scripts/setup_mac.sh
```

It checks Python and BlackHole, creates the environment, converts the translation models
(one time, ~10–30 min, downloads ~2.5 GB) and creates **`~/Applications/Glaux.app`** with the owl icon.

> **Intel Macs:** PyTorch (used only during conversion) may not install on recent Python versions.
> If the conversion fails, copy the `models/` folder from a computer where setup worked
> (any OS: the files are the same).

### 4. Open Glaux

Cmd+Space → **Glaux**, or Launchpad. On first launch:
- macOS asks for **Microphone** access. Allow it: that is how apps read BlackHole.
  If you dismissed it, enable it in System Settings → Privacy & Security → Microphone.
- macOS may say the app is from an *unidentified developer*. Right-click Glaux.app → **Open** → **Open**.
  This happens only once.

Play an English or Spanish video to check that the green meter moves and captions appear.

---

## Using Glaux

| Control | What it does |
|---|---|
| **Idioma ▾** (language) | *Automático* (default) detects English or Spanish by itself, at no extra cost. Picking a fixed language avoids wrong detections on very short phrases, and fixed **Inglês** uses an English-only speech model, which is slightly more accurate |
| **⏸ Pausar** | pauses / resumes listening |
| **☑ Original** | shows/hides the original sentence with its EN/ES tag |
| **A− / A+** | caption font size |
| **Nomes** | the names and terms of your meetings (people, companies, systems, acronyms), one per line, saved in `vocabulario.txt` in the data folder. Whisper is hinted with them, so names like "Murilo" stop turning into English words, and the translation keeps them as they are. Common IT terms (deploy, pipeline, ticket, pull request, merge...) are kept in English without the list (`vocabulary.py`) |
| **Limpar** | clears the window |
| **Salvar** | saves the session transcript (original + translation) to a `.txt` file |

Blue *italic* text is a partial translation while the person is still talking. White text is a
finished sentence.

### Command-line options

Run from the project folder (Windows: `.venv\Scripts\python.exe app.py …`, macOS: `.venv/bin/python app.py …`):

| Option | Purpose |
|---|---|
| `--lang auto\|en\|es` | language spoken in the call (default `auto`) |
| `--list-devices` / `--device N` | list capture devices / use a specific one |
| `--model small` | advanced: force a Whisper size (default `base`). Bigger models are more accurate but too slow for real time on most CPUs |
| `--pause 0.8` | seconds of silence that close a sentence (default 0.5; higher = fuller sentences, more delay) |
| `--threads 8` | CPU threads for Whisper (default: one per physical core) |
| `--font 22 --alpha 0.8` | caption size / window opacity |
| `--hide-original` | show only Portuguese |

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Green meter never moves (Windows) | The call is playing on a non-default device. Use `--list-devices` / `--device N` |
| Green meter never moves (macOS) | The call app / Mac is not outputting to the Multi-Output Device, BlackHole is unticked in it, or Microphone permission was denied |
| "Não foi possível capturar o áudio" on macOS | BlackHole is not installed, or the Mac was not restarted after installing it |
| Captions too slow | Close heavy apps. The status bar shows how long each caption took after the pause (normally ~0.5 s) |
| The blue preview shows nonsense for a moment | Expected: the preview is transcribed while the sentence is still incomplete, and gets corrected by the final (white) sentence |
| Captions stop appearing / anything else odd | Check `glaux.log` in the project folder: it lists every sentence, what was transcribed, what was discarded and why, timings, and any error. The previous session is kept in `glaux.prev.log` |
| Wrong language detected in *Auto* | Very short phrases ("ok", "sí") are hard to identify. Pick the language in the menu |
| A European Portuguese word slips through | Add it to the `_PTBR` dictionary in `translator.py` |
| Translation of idioms is too literal | Known limitation of sentence-by-sentence machine translation |

---

## Development

```
app.py               window and controls (Tkinter)
audio.py             capture backends (WASAPI / BlackHole) + speech segmentation
engine.py            worker thread: Whisper transcription, language detection, translation
translator.py        OPUS-MT translation + European→Brazilian Portuguese fixes
make_icon.py         draws the owl icon (assets/glaux.png / .ico / .icns)
paths.py             where resources (assets, models) and writable data (logs) live, dev vs. installed
scripts/             setup scripts, shortcut / .app creators, build_windows.ps1, fetch_models.py
glaux.spec           PyInstaller build of the app (dist/Glaux/)
installer/glaux.iss  Inno Setup script of the Windows installer
tests/               unit tests (pytest)
test_translator.py   translation check with sample sentences per language
test_pipeline.py     end-to-end test that replays a .wav as if it were a live call
```

```bash
python test_translator.py
python test_pipeline.py some_audio.wav auto      # 16-bit PCM .wav; language: auto|en|es
                                                 # GLAUX_VERBOSE=1 also prints the engine log
```

## Building the Windows installer

Produces `dist\GlauxSetup-<version>.exe` (~700 MB): a per-user installer (no admin rights) with
a Portuguese wizard, Start menu and Desktop shortcuts, and an uninstaller. Everything Glaux needs is
inside, including the speech and translation models, so it works offline from the first launch.
Installed, Glaux keeps its log in `%LOCALAPPDATA%\Glaux`.

1. Run the normal setup once (`scripts\setup_windows.ps1`): the translation models must be converted.
2. Install Inno Setup 6: `winget install JRSoftware.InnoSetup`.
3. Build:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -Version 1.1.0
   ```
   It copies the Whisper models into `models\`, runs the tests, packages the app with PyInstaller
   and compiles the installer. It also writes the installer's SHA-256 to `dist\GlauxSetup-<version>.exe.sha256.txt`.

The installer is not code-signed, so Windows SmartScreen shows "Windows protected your PC" until it is
signed with a code-signing certificate; the customer guide explains how to continue. The installer
shows the terms of use (`installer\termos-de-uso.txt`) before installing. Third-party licenses ship as
`THIRD_PARTY_LICENSES.txt`.

## Publishing a release (Hotmart)

Glaux is sold on Hotmart. The members area takes files up to ~100 MB, so the installer is hosted on
Cloudflare R2 (bucket `glaux-downloads`) and the members area links to it.

1. **Customer guide** (PDF, in Portuguese; source `docs\guia\guia-de-instalacao.html`):
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\build_guide.ps1 -Version 1.1.0
   ```
   Writes `dist\Glaux-Guia-de-Instalacao-<version>.pdf` with the version and SHA-256 filled in
   (printed by Microsoft Edge or Chrome in headless mode). Upload it to the members area as extra material.
2. **One-time setup for uploads**: `winget install Rclone.Rclone`, and an R2 API token with
   *Object Read & Write* on `glaux-downloads` only, saved in your Windows user environment (never in
   the repository):
   ```powershell
   [Environment]::SetEnvironmentVariable("R2_ACCOUNT_ID", "...", "User")
   [Environment]::SetEnvironmentVariable("R2_ACCESS_KEY_ID", "...", "User")
   [Environment]::SetEnvironmentVariable("R2_SECRET_ACCESS_KEY", "...", "User")
   ```
3. **Upload** the installer and the guide; the script checks the public links and prints them:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\upload_release.ps1 -Version 1.1.0
   ```
   Paste the installer link into the Hotmart members area. Files keep their version in the name, so
   each release gets a new link and old ones stay until deleted (`-File <name> -Delete`).

The public address is the bucket's `r2.dev` URL by default. Cloudflare rate-limits `r2.dev`; for a
custom domain (e.g. `download.luizera.com.br`, once the domain's DNS is on this Cloudflare account),
connect it in the bucket settings and pass `-BaseUrl https://download.luizera.com.br`.

## Privacy note

Captioning other people's speech may require telling the meeting participants, depending on
local law (e.g. LGPD in Brazil, GDPR in the EU) and your company's policies. Glaux keeps
everything on your computer, and transcripts are only saved when you click *Salvar*.
