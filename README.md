<div align="center">

<img src="docs/assets/banner.png" alt="RONB Clips: long videos in, captioned shorts out" width="100%">

<br>

[![Latest release](https://img.shields.io/github/v/release/RONBTech/RONB_Clipper?style=for-the-badge&color=E00000&labelColor=0b0b10&logo=github&logoColor=white&label=release)](https://github.com/RONBTech/RONB_Clipper/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-E00000?style=for-the-badge&labelColor=0b0b10)](LICENSE)
[![Stars](https://img.shields.io/github/stars/RONBTech/RONB_Clipper?style=for-the-badge&color=E00000&labelColor=0b0b10&logo=github&logoColor=white)](https://github.com/RONBTech/RONB_Clipper/stargazers)

![Windows](https://img.shields.io/badge/Windows-supported-0b0b10?style=flat-square)
![Linux](https://img.shields.io/badge/Linux-supported-0b0b10?style=flat-square&logo=linux&logoColor=white)
![Mac](https://img.shields.io/badge/Mac-supported-0b0b10?style=flat-square&logo=apple&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11+-0b0b10?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0b0b10?style=flat-square&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-0b0b10?style=flat-square&logo=react&logoColor=white)
![Tauri](https://img.shields.io/badge/Tauri-0b0b10?style=flat-square&logo=tauri&logoColor=white)
![FFmpeg](https://img.shields.io/badge/FFmpeg-0b0b10?style=flat-square&logo=ffmpeg&logoColor=white)

**[Download](#-get-the-app)** &nbsp;·&nbsp; **[What it does](#-what-it-does)** &nbsp;·&nbsp; **[Screenshots](#-see-it)** &nbsp;·&nbsp; **[Choose your AI](#choose-your-ai)** &nbsp;·&nbsp; **[Docs](#-documentation)** &nbsp;·&nbsp; **[Contribute](CONTRIBUTING.md)**

</div>

<br>

Paste a YouTube, Twitch or Kick link (or upload a file) and RONB Clips finds the moments worth clipping, cuts them to
9:16, burns word-by-word captions into every video frame, and can post them to your connected accounts. It can also
record a creator's live stream and clip the highlights while the stream is still running.

It is a free and open source desktop app for **Windows, Linux and Mac**. It runs on your own
computer, with your own AI key. Your videos never go to anyone's server but your own.

<br>

## ⚡ How it works

<p align="center"><img src="docs/assets/how-it-works.png" alt="Paste a link, the AI finds the moments, clips are cut and captioned, then edit and post" width="100%"></p>

<br>

## 🎬 What it does

<table>
<tr>
<td width="33%" valign="top">

### ✂️ Clips from any video
Transcribes the audio, asks an AI which moments would hold a stranger's attention, and renders each one with captions in one of three styles.

</td>
<td width="33%" valign="top">

### 🎞️ A real editor
A timeline for your own videos, pictures and music: trim, split, layer text and logos, then export. **Show Potential Clips** asks your AI for moments worth cutting.

</td>
<td width="33%" valign="top">

### 🪟 Clipping mode
Slide windows over a long video and make each one its own file, or join them back to back into one video.

</td>
</tr>
<tr>
<td valign="top">

### 🗣️ Follows the speaker
For podcasts and interviews, the *Follow speaker* layout finds the faces, tells the voices apart and frames whoever is talking.

</td>
<td valign="top">

### 🌏 Hindi, Urdu and Nepali captions
These languages stay in the words that were spoken and are romanized for readable captions in the bundled video fonts.

</td>
<td valign="top">

### 🔴 Live clipping
Records a stream into a rolling buffer and clips as it happens, using loudness, chat activity and the transcript.

</td>
</tr>
<tr>
<td valign="top">

### 👤 Workspaces per creator
Channels, clip settings, posting rules and an activity log for each creator you clip.

</td>
<td valign="top">

### 📤 Posting
Connect your YouTube channel, then queue or auto-post finished clips with spacing and daily caps. See [Connecting accounts](docs/posting.md).

</td>
<td valign="top">

### 🔑 Your own AI, or none
Gemini, OpenAI, Grok, Groq, OpenRouter, Claude, a local model through Ollama, or anything that speaks the OpenAI chat format. No key also works: clips are then picked by loudness.

</td>
</tr>
</table>

<details>
<summary><b>More details</b></summary>

<br>

| | |
|---|---|
| **You choose the framing** | *Zoom* fills the whole 9:16 screen. *Custom crop* lets you drag the top and bottom of the video box, move the picture inside it and zoom, on a preview. |
| **Follow speaker, honestly** | The first use downloads two small voice models (about 34 MB, once). It can still pick wrong, most often when people talk over each other, so watch a clip before posting it. |
| **Languages** | Other languages can be translated to English. English and Nepali speech models are built in; add your own, or use ElevenLabs for about 90 languages. See [Languages](#languages). |
| **Several AI keys** | Save more than one key and switch between them. |
| **No sign-in** | It opens straight into the local owner's dashboard. Provider sign-in is only used when you connect a YouTube, Instagram or TikTok account for posting. Instagram and TikTok are not available in the app yet: see [Connecting accounts](docs/posting.md). |
| **Edit a finished clip** | *Edit clip* opens a made clip on the editor timeline. Save makes it again in the background and puts it back. |

</details>

<br>

## 📸 See it

<p align="center"><img src="docs/assets/screen-home.png" alt="The Home screen: paste a link and press Make clips" width="100%"></p>

<table>
<tr>
<td width="50%"><img src="docs/assets/screen-editor.png" alt="The editor: a vertical video with a title over it, and seven clips on the timeline"><br><sub><b>The editor.</b> A real timeline, with AI clips, uploads, text and keys in the side panel.</sub></td>
<td width="50%"><img src="docs/assets/screen-clipping.png" alt="Clipping mode with four windows over one film"><br><sub><b>Clipping mode.</b> Slide windows over a video, then make each one a file.</sub></td>
</tr>
</table>

<sub>Film in the pictures: <i>Tears of Steel</i>, (CC) Blender Foundation | <a href="https://mango.blender.org">mango.blender.org</a>, <a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a>. Cut, cropped and titled in RONB Clips.</sub>

<br>

## 📥 Get the app

Download it from the [Releases page](https://github.com/RONBTech/RONB_Clipper/releases/latest). Everything it needs is inside.

| Your computer | File to take | |
|---|---|---|
| **Windows** | `…-Windows-x64.exe` | [![Windows](https://img.shields.io/badge/Download-Windows-E00000?style=for-the-badge&labelColor=0b0b10)](https://github.com/RONBTech/RONB_Clipper/releases/latest) |
| **Linux**, installed like any app (Ubuntu, Pop!_OS, Debian, Mint) | `…-Linux-x86_64.deb` | [![Linux .deb](https://img.shields.io/badge/Download-Linux_.deb-E00000?style=for-the-badge&logo=linux&logoColor=white&labelColor=0b0b10)](https://github.com/RONBTech/RONB_Clipper/releases/latest) |
| **Linux**, one file that runs from any folder | `…-Linux-x86_64.AppImage` | [![Linux AppImage](https://img.shields.io/badge/Download-AppImage-E00000?style=for-the-badge&logo=linux&logoColor=white&labelColor=0b0b10)](https://github.com/RONBTech/RONB_Clipper/releases/latest) |
| **Mac** | `…-macOS-arm64.dmg` | [![Mac](https://img.shields.io/badge/Download-Mac-E00000?style=for-the-badge&logo=apple&logoColor=white&labelColor=0b0b10)](https://github.com/RONBTech/RONB_Clipper/releases/latest) |

The apps are free and not signed, so your computer warns you the first time: see [how to open it](docs/desktop.md#installing-it).

<details>
<summary><b>Mac: the first time you open it</b></summary>

<br>

The Mac says **"RONB Clips" Not Opened** because the app is free and not signed with a paid Apple account. It is safe if you
downloaded it from this page. Do this once:

1. Click **Done**.
2. Open **System Settings, Privacy & Security** and scroll down to the Security section.
3. Next to **"RONB Clips" was blocked**, click **Open Anyway**.
4. Enter your Mac password, then click **Open**.

Or in the Terminal, run `xattr -dr com.apple.quarantine "/Applications/RONB Clips.app"` and open the app. After that it opens like any other app.

</details>
Then open **Settings, AI** and add your key (see [Choose your AI](#choose-your-ai)).

<br>

## Choose your AI

RONB Clips needs a chat model that can return JSON. The easy way is in the dashboard: **Settings, AI**. Pick the
service, paste your key, press **Find models** to choose from the service's own list, then **Save and test**. The
key is kept in the data folder on your machine and is never shown again.

<p align="center"><img src="docs/assets/screen-settings.png" alt="Settings, AI: choose a service, paste a key, find models, save and test" width="80%"></p>

When running from the source code, the same three things can go in a `.env` file. What is saved in the dashboard wins:

```ini
RONBCLIPS_AI_PROVIDER=gemini
RONBCLIPS_AI_MODELS=gemini-2.5-flash
RONBCLIPS_AI_KEY=your-key-here
```

| Service | `RONBCLIPS_AI_PROVIDER` | Where to get a key |
|---|---|---|
| 🟦 Google Gemini | `gemini` | https://aistudio.google.com/apikey |
| 🟩 OpenAI | `openai` | https://platform.openai.com/api-keys |
| ⬛ Grok (xAI) | `xai` | https://console.x.ai |
| 🟧 Groq | `groq` | https://console.groq.com/keys |
| 🟪 OpenRouter (many models, one key) | `openrouter` | https://openrouter.ai/keys |
| 🟫 Claude | `anthropic` | https://console.anthropic.com |
| 🏠 A model on your own machine, no key ([how](docs/ai.md#ollama)) | `ollama` | https://ollama.com |
| 🔌 Any OpenAI-compatible address: also set `RONBCLIPS_AI_BASE_URL` ([how](docs/ai.md#an-openai-compatible-service)) | `custom` | |

> **Codex or Claude Code** can do the thinking instead, with no key at all: you ask for clips there, and they get made
> here. Turn it on under **Settings, Codex & Claude Code**. See [Codex and Claude Code](docs/ai.md#codex-and-claude-code).

- `RONBCLIPS_AI_MODELS` is the model id exactly as the service names it. Model names change often, so check the
  service's current list. Several ids separated by commas are tried in order, which gives you a fallback.
- A fast, inexpensive model is the right choice. A one-hour video is read in about four requests.
- You pay the AI service directly for what you use. The **AI usage** page in the app shows how many requests and
  tokens each video took.
- Speech to text does not use the AI service. It runs on your own machine, so audio never leaves it, unless you add an
  ElevenLabs key and choose it for a video: then that video's sound is sent to ElevenLabs, which you pay directly.

<br>

## Languages

| Language | How |
|---|---|
| **English** and **Nepali** | Built in. Choose the language next to **Add video file** when you add a video, or set the usual one under **Settings, Speech**. |
| **Hindi** and **Urdu** | Captions stay in the spoken words and are romanized so the bundled video fonts can draw them. |
| **Any other language** | Add a speech model of your own, or save an ElevenLabs key and pick **Any language · ElevenLabs** (online, about 90 languages). |
| **Live streams** | English only. |

See [Languages and speech models](docs/languages.md).

<br>

## 🛠️ Running from the source code (for developers)

Most people should use the app above. To work on RONB Clips, or to try the newest changes, you need Python 3.11 or newer and `ffmpeg`.

| System | Install ffmpeg |
|---|---|
| Windows | `winget install Gyan.FFmpeg` |
| Mac | `brew install ffmpeg-full` (Homebrew's plain `ffmpeg` cannot draw captions) |
| Linux | `sudo apt install ffmpeg` |

RONB Clips finds it by itself and tells you in the dashboard if it is missing.

> **Put RONB Clips in a short folder that stays put:** `C:\ronbclips` on Windows, `~/ronbclips` on a Mac or Linux. Not
> inside a temporary folder or an AI assistant's workspace: those get cleaned up, and on Windows a folder that deep stops
> the speech model from loading (Windows can't open files whose full path is over 260 characters). If an AI assistant
> installs it for you, it should ask you where to put it first ([AGENTS.md](AGENTS.md) tells it to).

On Windows:

```bash
git clone <this repository> C:\ronbclips
```

```bash
cd C:\ronbclips
```

On a Mac or Linux:

```bash
git clone <this repository> ~/ronbclips
```

```bash
cd ~/ronbclips
```

```bash
pip install -r requirements.txt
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
your AI service, paste your key and press **Save and test** (see [Choose your AI](#choose-your-ai)).

<br>

## ⚙️ Settings

Everything is set through environment variables, normally in a `.env` file next to this README.
[`.env.example`](.env.example) lists every setting with a short explanation. The ones that matter first:

| Setting | What it is for |
|---|---|
| `RONBCLIPS_AI_PROVIDER`, `RONBCLIPS_AI_MODELS`, `RONBCLIPS_AI_KEY` | The AI that picks clips and writes titles (or set it in the dashboard) |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Optional: connecting a YouTube channel |
| `RONBCLIPS_DATA` | Where videos, clips and the database are kept (default `./data`) |

`.env`, the `secrets/` folder and all user data are ignored by git. Keep keys there, never in the code.

<br>

## 🧱 How it is built

| Part | What it is |
|---|---|
| [`studio/`](studio) | The engine inside the app: FastAPI, the clip pipeline, live recording and connected accounts |
| [`studio/ai.py`](studio/ai.py) | The only file that talks to an AI service. Add a provider here |
| [`desktop/`](desktop) | The Windows and Linux app (a small Tauri program plus the packed server). See [docs/desktop.md](docs/desktop.md) |
| [`frontend/`](frontend) and [`web/`](web) | The app's screens: React source, and the built app that ships with it |
| [`tests/`](tests) | Tests that run against a throwaway copy of the app |

Video work is done with `ffmpeg` and `yt-dlp`. Speech in videos is transcribed with CTranslate2 and NepTrans v4, a Whisper model (English and Nepali), and in live streams with `sherpa-onnx` and the faster Parakeet model.
Data stays on your computer: usage in a small SQLite database, with videos and clips in the data folder. [AGENTS.md](AGENTS.md) is a short map of the code for contributors and AI coding
assistants.

<details>
<summary><b>Models used for following the speaker</b></summary>

<br>

Face finding: [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) (MIT, in
`studio/faces/`). Telling voices apart: [pyannote segmentation 3.0](https://huggingface.co/pyannote/segmentation-3.0)
(MIT) and [WeSpeaker ResNet34](https://github.com/wenet-e2e/wespeaker) (CC BY 4.0), as packaged by
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx).

</details>

<br>

## 📚 Documentation

| | |
|---|---|
| 🏗️ [Architecture and request flow](docs/architecture.md) | 🧩 [Generated API reference](docs/api.md) |
| 🧠 [Choosing the AI: Ollama, OpenAI-compatible services, Codex and Claude Code](docs/ai.md) | 🌏 [Languages and speech models](docs/languages.md) |
| 📤 [Connecting accounts](docs/posting.md) | 🖥️ [The desktop app](docs/desktop.md) |
| 🩺 [Troubleshooting](docs/troubleshooting.md) | ⬆️ [Upgrading and database migrations](docs/upgrading.md) |
| 🤝 [Contributing](CONTRIBUTING.md) and [security reporting](SECURITY.md) | 🛟 [Supported versions and compatibility](SUPPORT.md) |
| 📝 [Changelog](CHANGELOG.md) | 🤖 [AGENTS.md](AGENTS.md), a map of the code for AI assistants |

<br>

## 🗂️ Where your videos and clips are kept

Everything RONB Clips keeps is in one folder: videos, clips, recordings, creators, settings and the speech model. By
default it is the `data` folder inside RONB Clips. **Settings, Storage** shows the folder and how much room its drive
has, opens it in one click, and lets you move it to another drive: choose the new folder, and RONB Clips moves
everything there the next time it starts. If the drive is nearly full, RONB Clips says so and stops taking new videos
until there is room. (`RONBCLIPS_DATA` in `.env` still works and takes priority.)

## 🔄 Updating

| | |
|---|---|
| **The app** | Download the newer installer from the [Releases page](https://github.com/RONBTech/RONB_Clipper/releases) and install it over the old one. Your videos, clips and settings stay. |
| **From the source code** | RONB Clips checks GitHub while it runs and shows a notice when a newer version is out. Run `git pull && pip install -r requirements.txt` in its folder and start it again. Only the two commit ids are sent to GitHub; set `RONBCLIPS_UPDATE_CHECK=0` to turn the check off. See [upgrade notes](docs/upgrading.md). |

## 🧪 Tests

```bash
python tests/run.py
```

This starts a copy of the app on a spare port with an empty temporary data folder, runs the tests against it, then
removes it. It needs no keys and never touches real data.

For contributors, `pip install -r requirements-dev.txt` adds the linter, formatter and type checker.
`pre-commit install` runs them before each commit: Ruff fixes and formats Python, and Pyright checks its types.

## Backups and recovery

The backup is a copy of the whole data folder: the database, settings, connected accounts, creators, jobs and clips.
The speech model and temporary files are left out, because they can be fetched again. The database copy is made
through SQLite, so it is complete even while RONB Clips is running.

```bash
python scripts/backup.py
```

That writes a folder such as `ronbclips-backup-20261122-230000`. To put one back, stop RONB Clips first:

```bash
python scripts/restore.py ronbclips-backup-20261122-230000 data/
```

`restore.py` also accepts a single `.db` file and a destination `.db` file, if you only want the database.

If you use the app, copying its data folder (**Settings, Storage** opens it) while the app is closed is a full backup.

<details>
<summary><b>Shutdown, logs, load and benchmarks</b></summary>

<br>

**Shutdown.** RONB Clips first finishes work that is already queued: queued videos, single-clip renders and live
renders all get a turn, and new work is refused. It waits up to 30 seconds (`RONBCLIPS_DRAIN_SECONDS`); only work
that cannot finish in that time is marked to resume when RONB Clips starts again. `/health/detail` reports that it
is shutting down while this happens. An interrupted restart (a crash, not a signal) still recovers unfinished
jobs and live recordings from the saved state.

**Logs.** Every log line is a small JSON object with a UTC time, a level, an event name and a request id. Send an
`X-Request-Id` header if you want to follow one request through the page, its background tasks and its workers;
otherwise RONB Clips makes one up and returns it in `X-Request-Id`. Set `RONBCLIPS_LOG_LEVEL` to `debug`, `info`
(the default), `warning` or `error` to choose how much is written.

**How it behaves under load.**

- The window asks RONB Clips one small question every few seconds. When nothing has changed, the answer comes
  straight from memory.
- RONB Clips measures its own processor, memory and disk every second. Extra videos and recordings start only
  while there is room, wait briefly when it is nearly full, and continue the moment it frees up.
- There are no limits on upload size, video length, recordings, creators or storage unless you set them in
  `.env`. Five videos can be sent at once. Request sizes are always capped, so junk can't fill the memory.

**Benchmarks.** Run `python scripts/benchmark.py` to time start-up, the database, files, a real HTTP upload, video
probing and clip rendering on this machine. Add `--transcribe` to time speech to text with a generated tone, or
`--transcribe <file.wav>` with your own recording; that loads the speech model.

**Judging clip picking.** To judge a change to clip picking by numbers, write down which moments of a few videos you
would really clip (see `evals/clips/example.json`) and run `python scripts/eval_clips.py`. It runs the real AI over
those transcripts and prints how many of its picks were right and how many of your moments it found, at several
minimum scores. `--from-job <job folder>` starts a case from a video you already clipped. Cases you put in
`evals/clips/private/` are not committed.

</details>

<br>

## 🔒 Security

- RONB Clips listens on this computer only (`127.0.0.1`), refuses changes sent by websites, and only answers to its
  own window or address.
- There are no accounts, passwords or sessions: whoever can open the page is the owner. Keep access to that computer
  private. Every route uses that one local owner, never an identity supplied by the request.
- AI keys are kept in the data folder (or `.env`, or files named by the `*_FILE` settings) and are never sent back
  to the screen.
- Only known video sites are fetched, and text from videos is treated as data when it is shown to the AI.
- Found a problem? Please report it privately through the repository's security advisories instead of opening a
  public issue.

<details>
<summary><b>Automated checks</b></summary>

<br>

`pip install -r requirements-dev.txt`, then `python scripts/security_audit.py`. CI runs the same script with
`--strict` (Bandit for source, pip-audit for dependencies, plus checks that secrets are not committed).

`python tests/run.py` runs the whole suite against a throwaway data folder. Add `RONBCLIPS_COVERAGE=1` to also
produce a coverage report and enforce the 85% floor set in `pyproject.toml`. To drive the real page in Chromium,
install the dev requirements, run `python -m playwright install chromium`, then `python scripts/e2e_browser.py`.

</details>

<br>

## ⚖️ Using it responsibly

Clip videos you made, or have permission to use. You are responsible for the rights to what you download, clip and
post, and for following the terms of the sites you fetch from and post to.

## 📄 Licence

[MIT](LICENSE). Caption fonts in `studio/fonts/` (Anton, Archivo Black, Poppins) are under the SIL Open Font
License; the licence texts are in the same folder.

RONB Clips began from [PeakCut](https://github.com/haziqahmedqasmi/peakcut) (MIT) and has since been built out by RONB Tech into a
desktop app of its own with a lot of exciting features. Thank you to the PeakCut contributors for the starting point.

<br>

<div align="center">

<img src="docs/assets/logo.png" alt="RONB Tech" width="72">

**Free and open source, made by [RONB Tech](https://github.com/RONBTech).**

If RONB Clips saves you time, a ⭐ on the repo helps other people find it.

</div>
