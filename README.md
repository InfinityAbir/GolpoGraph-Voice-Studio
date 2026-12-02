# GolpoGraph Voice Studio — Free Bengali Text-to-Speech Studio for Story Videos

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.9+" />
  <img src="https://img.shields.io/badge/Dependencies-None_(stdlib)-2DD4BF?style=for-the-badge" alt="No dependencies" />
  <img src="https://img.shields.io/badge/Model-Maya2_Native-F59E0B?style=for-the-badge" alt="Maya2 Native" />
  <img src="https://img.shields.io/badge/GPU-Free_Kaggle_T4-20BEFF?style=for-the-badge&logo=kaggle&logoColor=white" alt="Kaggle T4" />
  <img src="https://img.shields.io/badge/License-MIT-green?style=for-the-badge" alt="MIT" />
</p>

<p align="center"><b>A free, local-first voice studio for 2D animation and story-telling videos — Bengali-first, 12 languages, voice cloning, zero monthly quota.</b></p>

<p align="center">Bengali voice-over • Auto emotion tags • Scenes &amp; stories • MP3 / WAV / SRT export • Voice cloning • Self-updating • Phone-friendly UI</p>

<p align="center">
  <img src="docs/screenshots/studio.jpg" alt="GolpoGraph Voice Studio — script editor, live player and voice controls" width="860" />
</p>

---

## Table of Contents

- [About the Project](#about-the-project)
- [Why I Built GolpoGraph Voice Studio](#why-i-built-golpograph-voice-studio)
- [Who Will Use It](#who-will-use-it)
- [Why They Will Use It](#why-they-will-use-it)
- [Key Features](#key-features)
- [Tech Stack](#tech-stack)
- [Architecture Overview](#architecture-overview)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [Security Model](#security-model)
- [Project Structure](#project-structure)
- [Testing](#testing)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)
- [Acknowledgements](#acknowledgements)
- [Author & Contact](#author--contact)

---

## About the Project

**GolpoGraph Voice Studio** is the narration tool behind the [GolpoGraph](https://www.facebook.com/GolpoGraph26) story videos. It turns a script into a natural voice-over using the open-source **Maya2 Native** text-to-speech model, with **no subscription and no character quota**.

The heavy model runs on a **free Kaggle GPU** (T4) and is reached through a token-protected Cloudflare tunnel. The studio itself is a tiny web app you run on your own PC — **pure Python standard library, nothing to `pip install`**.

> Write or paste a script → pick a voice → press Generate → hear it live while it renders → download a clean 24 kHz WAV for your video editor.

Package: `golpograph` • Python 3.9+ • Model: [`maya-research/maya2-native`](https://huggingface.co/maya-research/maya2-native)

---

## Why I Built GolpoGraph Voice Studio

I make 2D animated story videos, and every video needs a voice-over. Paid voice tools are good, but their free plans run out quickly — a few videos in, the monthly quota is gone and the work stops. I wanted something that:

1. **Costs nothing and never runs out mid-project.** Open model + free GPU hours instead of a metered subscription.
2. **Speaks Bengali properly.** Bengali sentence breaks (`।`), mixed Bengali + English scripts and number/date reading matter more than flashy English demos.
3. **Fits a video workflow.** Long scripts are chunked automatically, joined without clicks, saved as WAV files and kept in a take list, so I can re-render a scene and compare.
4. **Is safe to leave running.** A public GPU endpoint without a password is an invitation, so the server is token-protected and the studio only listens on this PC unless I say otherwise.
5. **Is simple enough to hand to a teammate.** One notebook, one command, one URL.

It is also my practice ground for small, dependency-free, well-tested Python services with a hand-crafted front end. The engineering review that led to this version is in [`docs/REVIEW.md`](docs/REVIEW.md).

---

## Who Will Use It

- **Bengali YouTubers and animators** who need a steady supply of narration without paying per character.
- **Story-telling and education channels** that mix Bengali and English in one script.
- **Hindi, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Odia, Punjabi and Assamese creators** — Maya2 supports 12 languages.
- **Students and hobbyists** who want to learn how a TTS stack (model → tunnel → client → UI) fits together.
- **Teams** where one person hosts the GPU notebook and others connect with a URL and token.

---

## Why They Will Use It

- **Free by design.** MIT-licensed studio, Apache-2.0 model, free Kaggle GPU, free Cloudflare quick tunnel.
- **Hear it as it renders.** Audio streams live into the browser while later chunks are still being generated; pause, seek and change speed any time.
- **Built for long scripts.** Paragraph and sentence-aware chunking, adjustable pauses, automatic clean-up of model artefacts at chunk joins.
- **Your takes don't vanish.** Every render is saved to `outputs/` with its voice, text preview and timings, and shows up again after a reload.
- **Clone a voice in a minute.** 3–10 seconds of clean audio + its transcript → a reusable custom voice.
- **Works on a phone.** `--lan` serves the same studio to a phone on your Wi-Fi, with a mobile-first layout.
- **Honest about its limits.** Experimental emotion tags are marked, connection loss is announced, and errors say what to do next.

---

## Key Features

### 1. Script Editor & Auto Emotions
- Bengali, English or mixed text; live character and chunk estimate
- Upload (one file, or several at once = one scene per file), drag-and-drop, or paste `.txt`, `.md`, `.srt`, `.vtt`, `.csv`
- **Auto emotion tags:** upload or paste a plain script and the studio adds `[sad]`, `[excited]`, `[whispers]`, `[laughs]`, `[sighs]` where the sentence calls for it (Bengali and English cues, quote-aware, never crowds the text). Hand-tagged scripts are left alone. One click **Undo**, or switch it off.
- Emotion tag chips (those five are documented by Maya2; the rest are marked experimental)
- **Autosaved draft** — a refresh or crash never loses your script
- `Ctrl`/`⌘` + `Enter` to generate

### 2. Stories, Scenes & Video Folder
- A **story** is a list of scenes, each with its own text, voice and take; **Generate all** renders every new or changed scene in one go
- **Video folder link:** point a story at your video folder (the one with `voice.txt`, `voice2.txt` …). **Load scripts** turns each file into a scene; **Save voices** writes `voice.mp3`, `voice2.mp3` … back beside them (mono, 44.1 kHz, 128 kbps) and never replaces an existing file without asking.
- Whole-story export joins the scenes with adjustable silence and builds matching subtitles

### 3. Pronunciation List
- Teach the voice names and English words inside Bengali text (`AI → এআই`). Applied to the spoken text only; your saved script is never changed.

### 4. Export
- **WAV** (lossless master), **MP3** (mono 44.1 kHz 128 kbps, needs free `ffmpeg`), **SRT** and **VTT** subtitles from the real chunk timings, for one scene or the whole story

### 5. Self-Updating
- On start the studio checks this repo for a newer version, installs it and restarts itself; while running it re-checks every few hours and shows an **Update now** banner. Git clones use `git pull --ff-only`; a downloaded zip is replaced safely. Your `outputs/` are never touched. Turn it off with `--no-update` or `GOLPOGRAPH_NO_UPDATE=1`.

### 6. Voices & Languages
- **20 built-in voices** (10 female, 10 male), each with a one-click preview
- **12 languages:** Assamese, Bengali, English, Gujarati, Hindi, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil, Telugu — plus script auto-detect
- **Zero-shot voice cloning** with in-browser resampling to 24 kHz mono, reference-clip checks and three accuracy modes

### 7. Delivery Controls
- Presets: *YouTube Narrator*, *Voice Clone*, *Expressive*, *Calm / Documentary*, *Custom*
- Temperature, top-p, repetition penalty, paragraph pause, chunk size, fixed seed, text normalisation toggle

### 8. Live Player & Takes
- Streaming playback with pause/resume, seek, 5 playback speeds and mute
- Two-step delete; play any earlier take
- Sidecar JSON per take (voice, language, text preview, duration, render time)

### 9. Connection Care
- First-run guide on the empty screen until a server is connected
- Status pill, 45-second heartbeat and plain-language errors ("tunnel expired — re-run the last cell")
- Light/dark theme, reduced-motion support, keyboard-friendly controls

### 10. Developer Goodies
- Command-line client `golpograph-tts` (health, voices, clone, synthesise)
- **`--demo` mode**: a built-in fake engine so you can try the whole UI with no GPU
- 72 automated tests that run without a GPU; CI on Linux and Windows

---

## Tech Stack

**Studio (your PC):**
- Python 3.9+ standard library only (`http.server`, `urllib`, `wave`, `threading`)
- Vanilla HTML / CSS / JavaScript — Web Audio API for live PCM playback, native `<dialog>`, popover API, CSS `color-mix()` theming

**Voice engine (free GPU):**
- [Maya2 Native](https://github.com/MayaResearch/maya2-native) (`maya3` package) — Qwen3-based TTS, Mimi codec, ECAPA speaker encoder
- Kaggle Notebook, GPU T4, PyTorch `cu128`
- Cloudflare Tunnel (`cloudflared`) quick tunnel

**Quality:**
- `unittest` (no pytest needed), GitHub Actions on Ubuntu + Windows, Python 3.9 / 3.12 / 3.13

---

## Architecture Overview

```
 Browser (studio UI)  ──►  golpograph.server  (127.0.0.1:7860, your PC)
                               │  chunk script · clean audio · save WAV · stream live PCM
                               ▼
                     Cloudflare quick tunnel  (https://….trycloudflare.com)
                               │
                               ▼
                  golpograph.auth_proxy  (Bearer token required, only /health and /v1/*)
                               │
                               ▼
                    maya3.server  (127.0.0.1:8080, Kaggle T4 GPU)
```

- `golpograph/server.py` — HTTP API for the UI, background generation jobs, live PCM streaming, take storage, Host/Origin protection
- `golpograph/client.py` — talks to the Maya2 server (also the CLI): retries, chunked synthesis, friendly errors
- `golpograph/audio.py` — PCM helpers: trailing-burst removal, mid-pause pop suppression, fades, WAV writing
- `golpograph/text.py` — paragraph / sentence / word chunking (Bengali `।` aware), pronunciation list
- `golpograph/moods.py` — auto emotion tags · `subtitles.py` — SRT/VTT · `export.py` — MP3 via `ffmpeg`
- `golpograph/projects.py` — stories and scenes · `storyfolder.py` — video-folder link (`voice.txt` ⇄ `voice.mp3`)
- `golpograph/updater.py` — self-update from GitHub (git pull or safe zip download)
- `golpograph/auth_proxy.py` — token-checking streaming reverse proxy used by the notebook
- `golpograph/mock_engine.py` — fake Maya2 server for `--demo` and the test-suite
- `golpograph/static/` — `index.html`, `app.css`, `app.js`, `logo.svg`
- `notebooks/golpograph_kaggle_server.ipynb` — generated by `scripts/build_notebook.py`

---

## Getting Started

### Prerequisites

- **Python 3.9 or newer** on your PC (nothing else to install)
- A free **[Kaggle](https://www.kaggle.com/) account** — Kaggle may ask you to verify your phone number before it enables GPU and Internet in notebooks
- A modern browser (Chrome, Edge, Firefox, Safari)

### Quick Start

**1. Start the free GPU server (about 10 minutes the first time)**

1. On Kaggle, create a notebook and import `notebooks/golpograph_kaggle_server.ipynb` from this repo (*File → Import Notebook*).
2. In *Notebook options* set **Accelerator → GPU T4 x2** (or *GPU T4*) and **Internet → On**. Do not choose P100.
3. Run **Step 1 → Step 6**. Step 6 keeps running; leave it open while you work.
4. Step 6 prints a **Server URL** and an **Access token** — keep them handy.

> Optional: add a Kaggle Secret named `GOLPOGRAPH_TOKEN` so the token stays the same every session and only the URL changes.
>
> **Every day?** Run all the steps once per Kaggle session, then leave Step 6 running and make as many `voice.mp3` files as you like (a session lasts up to ~12 hours). You only run the steps again when the session has stopped. The studio updates itself, but an already-imported notebook fetches the newest helper code each time Step 2 runs.

**2. Start the studio on your PC**

```bash
git clone https://github.com/InfinityAbir/GolpoGraph-Voice-Studio.git
cd GolpoGraph-Voice-Studio
python -m golpograph
```

On Windows you can also double-click `start_studio.bat`. The studio opens at <http://127.0.0.1:7860>.

**3. Connect and generate**

1. Click **Settings / Connect**, paste the Server URL and the Access token, press **Connect & Test**.
2. Write or paste a script (or press **Sample**), choose a voice, press **Generate Audio**.
3. Your WAV files are in the `outputs/` folder.

### Try it without a GPU

```bash
python -m golpograph --demo
```

Starts a fake offline engine that "speaks" in synthetic tones. In *Settings / Connect* press **Use demo engine** to explore the whole UI.

### Use it from your phone

```bash
python -m golpograph --lan
```

Open the printed `http://<your-pc-ip>:7860` address on a phone connected to the same Wi-Fi. Only do this on a network you trust (see [Security Model](#security-model)).

### Command-line client

```bash
export GOLPOGRAPH_URL=https://your-tunnel.trycloudflare.com
export GOLPOGRAPH_API_KEY=your-access-token

python -m golpograph.client --health
python -m golpograph.client --list-voices
python -m golpograph.client --input-file examples/sample_script.txt --voice Anirban --lang bn -o story.wav
python -m golpograph.client --clone-voice my_narrator --ref-audio ref.wav --ref-text "exact words spoken" --lang bn
```

(PowerShell: `$env:GOLPOGRAPH_URL = "https://…"`.)

### Run the model on your own NVIDIA GPU instead

Maya2 Native needs an NVIDIA GPU with 8 GB+ memory (12 GB+ recommended) and its reference engine targets Linux. Follow the upstream [install guide](https://github.com/MayaResearch/maya2-native), start `python -m maya3.server --ckpt maya-research/maya2-native --host 127.0.0.1 --port 8080`, and paste `http://127.0.0.1:8080` into the studio (no token needed on localhost). If you expose it beyond your own machine, put `python -m golpograph.auth_proxy` in front of it.

---

## Configuration

| Option | Where | Purpose |
|---|---|---|
| `--port 7860` | studio | Port to serve on |
| `--lan` | studio | Listen on all interfaces (phone access); default is this PC only |
| `--output-dir PATH` / `GOLPOGRAPH_OUTPUT_DIR` | studio | Where WAV takes are saved (default `./outputs`) |
| `--no-browser` | studio | Don't open the browser automatically |
| `--update` | studio | Check GitHub, install a newer version and exit |
| `--no-update` / `GOLPOGRAPH_NO_UPDATE=1` | studio | Turn off automatic updates |
| `--demo` | studio | Start the offline fake engine |
| `GOLPOGRAPH_URL`, `GOLPOGRAPH_API_KEY` | CLI | Server URL and access token |
| `GOLPOGRAPH_TOKEN` | notebook / proxy | Fixed access token (Kaggle Secret) |
| `MAYA_REF` | notebook Step 2 | Upstream commit to install (pinned; set `"main"` for newest) |
| `MAX_SEATS` | notebook Step 6 | Parallel jobs on the GPU (4 is safe on a 16 GB T4) |

**Languages:** `as bn en gu hi kn ml mr or pa ta te` (or `auto`).
**Built-in voices:** Anirban, Nakul, Vasant, Siddhant, Satvik, Abhay, Ritvik, Sreekar, Shaunak, Akshat (male) · Ahana, Vaidehi, Malini, Charvi, Jahnavi, Nivedita, Ishwari, Vrinda, Kayal, Tanushree (female).

---

## Security Model

- The studio listens on **127.0.0.1 only** unless you pass `--lan`.
- It rejects unexpected `Host` headers and cross-site `Origin`s, serves a strict Content-Security-Policy, and refuses to talk to link-local/metadata addresses or URLs with embedded credentials.
- The public tunnel points at an **auth proxy**, not at the raw model server. Without the Bearer token every request gets `401`; only `/health` and `/v1/*` are forwarded.
- The access token is passed to the proxy through an environment variable, compared in constant time, and never printed to the server log.
- Your endpoint and token are stored in your browser's `localStorage` — fine on a personal PC, not on a shared one.
- **Voice cloning:** only clone voices you have permission to use. Maya2 does not add an audio watermark; disclose synthetic speech where appropriate.

Found a vulnerability? Please open a private security advisory on GitHub rather than a public issue.

---

## Project Structure

```
GolpoGraph-Voice-Studio/
├── golpograph/
│   ├── __main__.py            # python -m golpograph
│   ├── server.py              # studio web server + job runner
│   ├── client.py              # Maya2 client + CLI
│   ├── audio.py               # PCM clean-up, WAV helpers
│   ├── text.py                # script chunking, pronunciation list
│   ├── moods.py               # auto emotion tags
│   ├── subtitles.py           # SRT / VTT
│   ├── export.py              # MP3 export (ffmpeg)
│   ├── projects.py            # stories and scenes
│   ├── storyfolder.py         # video-folder link
│   ├── updater.py             # self-update
│   ├── upstream.json          # pinned Maya2 commit read by the notebook
│   ├── auth_proxy.py          # token-protected reverse proxy
│   ├── mock_engine.py         # fake engine for --demo and tests
│   └── static/                # index.html, app.css, app.js, logo.svg
├── notebooks/
│   └── golpograph_kaggle_server.ipynb
├── scripts/build_notebook.py  # regenerates the notebook
├── tests/                     # 72 GPU-free tests
├── examples/sample_script.txt
├── docs/                      # REVIEW.md, screenshots
├── .github/workflows/ci.yml
├── pyproject.toml
├── start_studio.bat
└── README.md
```

---

## Testing

```bash
python -m unittest discover -s tests -t . -v
```

The suite starts the real studio server, the auth proxy and a fake Maya2 engine on random local ports, so it needs no GPU, no network and no extra packages. It covers chunking, audio clean-up, URL validation, the full generate → stream → save → list → delete flow, cancellation, voice cloning, path traversal, Host/Origin protection and token enforcement.

---

## Roadmap

- [x] Script projects: one story per video with scene-by-scene takes and a combined export
- [x] Subtitle export (`.srt`, `.vtt`) from chunk timings
- [x] Pronunciation dictionary for names and English words inside Bengali text
- [x] MP3 export (when `ffmpeg` is available)
- [x] Auto emotion tags, video-folder link and self-update
- [ ] One-click Kaggle "run" link and a Hugging Face Space variant
- [ ] Packaged release (`pipx install`) and a Windows launcher without a console window

---

## Contributing

1. Fork the repo
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Add tests and run `python -m unittest discover -s tests -t .`
4. Commit and open a Pull Request

Please keep Bengali text UTF-8, keep the studio dependency-free, and include a screenshot for UI changes. If you edit the notebook, change `scripts/build_notebook.py` and regenerate (CI checks they match).

---

## License

The code in this repository is released under the **[MIT License](LICENSE)**.

The Maya2 Native model and engine are separate works by Maya Research under Apache-2.0 and are **not** redistributed here.

---

## Acknowledgements

GolpoGraph Voice Studio stands on open work — please credit it when you share what you make:

- The idea of a free Kaggle-GPU + tunnel setup for Maya2 comes from an open community workflow shared by a YouTuber; this studio is my own implementation and interface, built around my video pipeline.
- **[Maya2 Native](https://github.com/MayaResearch/maya2-native)** by Maya Research — Apache-2.0 (code and weights)
- **Qwen3-1.7B-Base** — Apache-2.0 · **SpeechBrain ECAPA-TDNN** — Apache-2.0
- **Kyutai Mimi** codec — CC-BY-4.0 (attribution required)
- **Kaggle** for free notebook GPUs and **Cloudflare** for quick tunnels — check their current terms of use for your usage

---

## Author & Contact

**Abir Hasan (InfinityAbir)** — building clean, secure, real-world apps, and telling stories as **GolpoGraph**.

- GolpoGraph on Facebook: https://www.facebook.com/GolpoGraph26
- GolpoGraph on YouTube: https://www.youtube.com/@GolpoGraphStories
- GitHub: https://github.com/InfinityAbir
- Portfolio: https://infinityabir.github.io/abir-hasan-portfolio/
- LinkedIn: https://www.linkedin.com/in/infinityabirhasan/
- Email: abirha3896@gmail.com

> If GolpoGraph Voice Studio saves you time, please ⭐ star the repo, subscribe to the channel and share feedback via Issues.
