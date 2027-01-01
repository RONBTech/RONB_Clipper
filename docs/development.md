# Developing RONB Clips

How to run RONB Clips from its source code, where things are, and how to test a change. To send one in, read
[Contributing](../CONTRIBUTING.md) as well.

## Run it from the source code

Most people should use [the app](../README.md#download). To work on RONB Clips, or to try the newest changes, you need Python 3.11 or newer and `ffmpeg`.

| System | Install ffmpeg |
|---|---|
| Windows | `winget install Gyan.FFmpeg` |
| Mac | `brew install ffmpeg-full` (Homebrew's plain `ffmpeg` cannot draw captions) |
| Linux | `sudo apt install ffmpeg` |

RONB Clips finds it by itself and tells you in the dashboard if it is missing.

> **Put RONB Clips in a short folder that stays put:** `C:\ronbclips` on Windows, `~/ronbclips` on a Mac or Linux. Not
> inside a temporary folder or an AI assistant's workspace: those get cleaned up, and on Windows a folder that deep stops
> the speech model from loading (Windows can't open files whose full path is over 260 characters). If an AI assistant
> installs it for you, it should ask you where to put it first ([AGENTS.md](../AGENTS.md) tells it to).

On Windows:

```bash
git clone https://github.com/RONBTech/RONB_Clipper.git C:\ronbclips
```

```bash
cd C:\ronbclips
```

On a Mac or Linux:

```bash
git clone https://github.com/RONBTech/RONB_Clipper.git ~/ronbclips
```

```bash
cd ~/ronbclips
```

```bash
pip install -r requirements.txt
```

If you have a C compiler (gcc or clang), this makes exporting moving shapes about three times faster. Without it everything
still works:

```bash
python scripts/build_native.py
```

Start it:

```bash
python -m studio.server
```

The first start downloads the live-stream speech model by itself (about 480 MB, once), and your first video the more accurate
one (about 1.6 GB, once).

Have an NVIDIA graphics card? `python scripts/setup_gpu_speech.py` moves speech to text onto it (Windows or Linux,
downloads about 3 GB once). It checks that the card works first; `--off` goes back. Making the clips uses your graphics
card already, whenever it can.

Open http://127.0.0.1:8765. There is no sign-in: it opens straight into the dashboard. Go to **Settings, AI**, choose
your AI service, paste your key and press **Save and test** (see [Choosing the AI](ai.md)).

## Settings

Everything is set through environment variables, normally in a `.env` file in the main folder.
[`.env.example`](../.env.example) lists every setting with a short explanation. The ones that matter first:

| Setting | What it is for |
|---|---|
| `RONBCLIPS_AI_PROVIDER`, `RONBCLIPS_AI_MODELS`, `RONBCLIPS_AI_KEY` | The AI that picks clips and writes titles (or set it in the dashboard) |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Optional: connecting a YouTube channel |
| `RONBCLIPS_DATA` | Where videos, clips and the database are kept (default `./data`) |

`.env`, the `secrets/` folder and all user data are ignored by git. Keep keys there, never in the code.

## How it is built

| Part | What it is |
|---|---|
| [`studio/`](../studio) | The engine inside the app: FastAPI, the clip pipeline, live recording and connected accounts |
| [`studio/ai.py`](../studio/ai.py) | The only file that talks to an AI service. Add a provider here |
| [`desktop/`](../desktop) | The Windows and Linux app (a small Tauri program plus the packed server). See [docs/desktop.md](desktop.md) |
| [`frontend/`](../frontend) and [`web/`](../web) | The app's screens: React source, and the built app that ships with it |
| [`tests/`](../tests) | Tests that run against a throwaway copy of the app |

Video work is done with `ffmpeg` and `yt-dlp`. Speech in videos is transcribed with CTranslate2 and NepTrans v4, a Whisper model (English and Nepali), and in live streams with `sherpa-onnx` and the faster Parakeet model.
Data stays on your computer: usage in a small SQLite database, with videos and clips in the data folder. [AGENTS.md](../AGENTS.md) is a short map of the code for contributors and AI coding
assistants.

### Models used for following the speaker

Face finding: [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) (MIT, in
`studio/faces/`). Telling voices apart: [pyannote segmentation 3.0](https://huggingface.co/pyannote/segmentation-3.0)
(MIT) and [WeSpeaker ResNet34](https://github.com/wenet-e2e/wespeaker) (CC BY 4.0), as packaged by
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx).

## Tests

```bash
python tests/run.py
```

This starts a copy of the app on a spare port with an empty temporary data folder, runs the tests against it, then
removes it. It needs no keys and never touches real data.

For contributors, `pip install -r requirements-dev.txt` adds the linter, formatter and type checker.
`pre-commit install` runs them before each commit: Ruff fixes and formats Python, and Pyright checks its types.

### Automated checks

`pip install -r requirements-dev.txt`, then `python scripts/security_audit.py`. CI runs the same script with
`--strict` (Bandit for source, pip-audit for dependencies, plus checks that secrets are not committed).

`python tests/run.py` runs the whole suite against a throwaway data folder. Add `RONBCLIPS_COVERAGE=1` to also
produce a coverage report and enforce the 85% floor set in `pyproject.toml`. To drive the real page in Chromium,
install the dev requirements, run `python -m playwright install chromium`, then `python scripts/e2e_browser.py`.

## Running it in depth

### Shutdown

RONB Clips first finishes work that is already queued: queued videos, single-clip renders and live
renders all get a turn, and new work is refused. It waits up to 30 seconds (`RONBCLIPS_DRAIN_SECONDS`); only work
that cannot finish in that time is marked to resume when RONB Clips starts again. `/health/detail` reports that it
is shutting down while this happens. An interrupted restart (a crash, not a signal) still recovers unfinished
jobs and live recordings from the saved state.

### Logs

Every log line is a small JSON object with a UTC time, a level, an event name and a request id. Send an
`X-Request-Id` header if you want to follow one request through the page, its background tasks and its workers;
otherwise RONB Clips makes one up and returns it in `X-Request-Id`. Set `RONBCLIPS_LOG_LEVEL` to `debug`, `info`
(the default), `warning` or `error` to choose how much is written.

### How it behaves under load

- The window asks RONB Clips one small question every few seconds. When nothing has changed, the answer comes
  straight from memory.
- RONB Clips measures its own processor, memory and disk every second. Extra videos and recordings start only
  while there is room, wait briefly when it is nearly full, and continue the moment it frees up.
- With less than 12 GB of memory, or while less than 4 GB is free, heavy work takes turns (`load.turn`): one clip, or one part
  of a transcript, at a time, and clips go first.
- There are no limits on upload size, video length, recordings, creators or storage unless you set them in
  `.env`. Five videos can be sent at once. Request sizes are always capped, so junk can't fill the memory.

### Benchmarks

Run `python scripts/benchmark.py` to time start-up, the database, files, a real HTTP upload, video
probing and clip rendering on this machine. Add `--transcribe` to time speech to text with a generated tone, or
`--transcribe <file.wav>` with your own recording; that loads the speech model.

### Judging clip picking

To judge a change to clip picking by numbers, write down which moments of a few videos you
would really clip (see `evals/clips/example.json`) and run `python scripts/eval_clips.py`. It runs the real AI over
those transcripts and prints how many of its picks were right and how many of your moments it found, at several
minimum scores. `--from-job <job folder>` starts a case from a video you already clipped. Cases you put in
`evals/clips/private/` are not committed.
