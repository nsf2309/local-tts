# Qwen3-TTS Studio

> Local voice-cloning dubbing tool: **clone a voice once, reuse it forever, get one MP3 per line.**

Upload a reference clip to clone a timbre, paste a script (one line per sentence), click once —
each line becomes its own MP3 named after the text. No cloud, no account, no quota.

<p>
  <img alt="python" src="https://img.shields.io/badge/Python-3.10--3.12-3776AB?logo=python&logoColor=white">
  <img alt="platform" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-4B5563">
  <img alt="gpu" src="https://img.shields.io/badge/CUDA%20%C2%B7%20Apple%20MPS%20%C2%B7%20CPU-supported-3ecf8e">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-c8a35a">
</p>

[中文说明](README.md)

---

## Why

If you dub videos with TTS, you keep hitting the same wall: **the same reference audio is re-analysed
on every single request**, and the output is one long file you then have to slice, rename and re-check by hand.

This tool collapses that into two steps:

1. **Clone once** — reference audio → speaker embedding + acoustic tokens, serialized to disk.
2. **Paste text, click** — one line in, one MP3 out, named after the line.

## Features

- **Clone once, reuse forever** — `create_voice_clone_prompt()` output is saved as
  `voices/<name>.qwen3tts`; later synthesis never touches the reference audio.
  If the running torch cannot pickle the prompt, it falls back to
  "store reference audio + transcript, recompute once and cache in memory".
- **Batch by line** — multiple lines per request (`batch_size` tunable), several times faster than one-by-one.
- **Content-based filenames** — `NNN_<text>.mp3`, illegal characters stripped, length capped,
  collisions suffixed, plus a `manifest.json` audit trail.
- **Web UI** — a single HTML file, no build step, no npm. Two tabs, per-line status, inline players, zip download.
- **Platform-aware** — CUDA / Apple MPS / CPU detected automatically; dtype and attention backend follow the device.
- **Built-in "imperial" post-processing** — pitch shift + chest resonance + de-mud + compression +
  hall reverb + limiter, as one ffmpeg chain, adjustable from the UI.
- **One-click launch** — creates the venv, installs deps, starts the server, opens the browser;
  never vanishes on error and logs everything to `logs/start.log`.
- **MOCK mode** — runs the whole UI + naming + writing pipeline without loading the model (good for UI work and CI).

## Quick start

Requires **Python 3.10 – 3.12** (no PyTorch wheels for 3.13/3.14 yet).
With [uv](https://github.com/astral-sh/uv) installed, the launcher will fetch a 3.12 for you.

```bat
:: Windows
start.bat            :: CUDA build
start.bat cpu        :: no NVIDIA GPU
start.bat mock       :: no model, UI only
```

```bash
# macOS / Linux
chmod +x start.command
./start.command
```

```bash
# Manual, any platform
python3 -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install torch torchaudio                          # Windows + NVIDIA: --index-url https://download.pytorch.org/whl/cu121
pip install -r requirements.txt
python app.py                                         # http://127.0.0.1:7860
```

First run downloads PyTorch (1.5–2.5 GB) and deps (~1 GB).
First "Create voice" downloads `Qwen/Qwen3-TTS-12Hz-1.7B-Base` (~4 GB via ModelScope).

## How it works

```
reference audio ──create_voice_clone_prompt()──► voice_clone_prompt
                                                     │
                                   torch.save ───────┴──► voices/<name>.qwen3tts
                                                                │
                 new text ──generate_voice_clone()──────────────┴──► audio
```

The prompt holds the speaker embedding and the acoustic tokens of the reference clip.
Saving it means the next generation loads it directly — no re-reading, no re-encoding.

## Configuration

Edit `config.json` (restart to apply). UI sliders are per-job and override the `post` block.

| key | default | notes |
|---|---|---|
| `model_id` | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | Base is required for cloning |
| `model_dir` | `""` | local path wins over download |
| `device` | `auto` | `auto` = CUDA > MPS > CPU |
| `dtype` | `auto` | `auto` = CUDA:bf16 / MPS:fp16 / CPU:fp32 |
| `attn` | `auto` | `auto` = sdpa; `flash_attention_2` only on CUDA |
| `language` | `Chinese` | `English` / `Auto` also valid |
| `batch_size` | `4` | lower it if you OOM |
| `max_chars_per_file` | `40` | filename length cap |
| `mp3_bitrate` | `192k` | |
| `post` | — | `enabled` / `semitone` / `tempo` / `hall` |

## HTTP API

| method | path | purpose |
|---|---|---|
| GET | `/api/status` | model / device / voice count |
| GET | `/api/voices` | list cloned voices |
| POST | `/api/voices` | create voice (multipart: `name`, `ref_text`, `x_vector_only`, `audio`) |
| DELETE | `/api/voices/{name}` | delete voice |
| POST | `/api/synthesize` | submit job → `job_id` |
| GET | `/api/jobs/{id}` | progress + file URLs |
| POST | `/api/jobs/{id}/cancel` | cancel |
| GET | `/api/jobs/{id}/zip` | download all |

## Platform support

| platform | acceleration | status |
|---|---|---|
| Windows + NVIDIA | CUDA 12.1 | ✅ primary |
| macOS Apple Silicon | MPS | ✅ auto-enabled, falls back to float32 + sdpa on error |
| macOS Intel | CPU | ✅ slow |
| Linux + NVIDIA | CUDA | ✅ |
| CPU only | CPU | ✅ (`start.bat cpu`) |

## Docs

- [FAQ](docs/FAQ.md)
- [Imperial voice recipe](docs/ROYAL-VOICE.md) (Chinese)

## Disclaimer

**Voice cloning involves personality rights and copyright. Only clone voices you have the right to use,
and get explicit consent from the person being cloned.**
Do not use this to impersonate, defraud, or defame. Model usage is governed by the
[Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) license.

## License

[MIT](LICENSE)
