<img src="docs/assets/hero.svg" alt="RONB Clips. Long videos in, captioned shorts out. A vertical window finds the face in a wide film, and the finished short appears beside it." width="100%">

<br>

<p align="center">
<a href="https://github.com/RONBTech/RONB_Clipper/releases/latest"><img src="docs/assets/get-windows.svg" alt="Download for Windows" height="46"></a>
&nbsp;
<a href="https://github.com/RONBTech/RONB_Clipper/releases/latest"><img src="docs/assets/get-linux.svg" alt="Download for Linux" height="46"></a>
&nbsp;
<a href="#download"><img src="docs/assets/get-mac.svg" alt="Download for Mac" height="46"></a>
</p>

<p align="center">Free and open source. No account, no watermark. Runs on your own computer.</p>

<br>

RONB Clips is a desktop app that turns long videos into shorts. Give it a YouTube, Twitch or Kick link, or a file of your own. It finds the moments worth watching, cuts them to vertical and captions every word. It can also clip a live stream while the stream is still running.

The work happens on your computer, with an AI you choose, and your videos stay there until you post them.

<br>

## Start with a link

Paste it and press **Make clips**. RONB Clips writes down what is said, asks your AI which moments would hold a stranger's attention, and makes each one into a captioned short.

<img src="docs/assets/screen-home.png" alt="The Home screen: paste a link and press Make clips" width="100%">

## Choose the moments yourself

Slide windows over a long video in **Clipping mode**. Make each one its own file, or join them into a single video.

<img src="docs/assets/screen-clipping.png" alt="Clipping mode with four windows over one film" width="100%">

## Finish it in a real editor

Trim, split, change speed, and add text, shapes, transitions and keyframes. Or tell the **AI chat** what you want done, and undo anything you don't like.

<img src="docs/assets/screen-editor.png" alt="The editor: a vertical video with a title over it, and seven clips on the timeline" width="100%">

<sub>Film in the pictures: <i>Tears of Steel</i>, (CC) Blender Foundation | <a href="https://mango.blender.org">mango.blender.org</a>, <a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a>. Cut, cropped and titled.</sub>

<br>

## And the rest

<table>
<tr><td width="30%"><b>Follows the speaker</b></td><td>In podcasts and interviews it finds the faces, tells the voices apart and frames whoever is talking. It can pick wrong when people talk over each other, so watch a clip before you post it.</td></tr>
<tr><td><b>Clips live streams</b></td><td>Records as the stream runs and clips the highlights, going by loudness, chat activity and what is said.</td></tr>
<tr><td><b>Speaks your language</b></td><td>English and Nepali are built in. Hindi and Urdu captions keep the spoken words, in Roman letters. <a href="docs/languages.md">About 90 more</a> work through ElevenLabs. Live streams are English only.</td></tr>
<tr><td><b>Keeps creators apart</b></td><td>Each creator you clip has their own channels, clip settings, posting rules and activity log.</td></tr>
<tr><td><b>Posts to YouTube</b></td><td>Queue finished clips or post them automatically, with spacing and daily limits. <a href="docs/posting.md">Connect a channel</a></td></tr>
</table>

<br>

## Download

| Your computer | Get this file | |
|---|---|---|
| **Windows** | The one ending in `Windows-x64.exe` | [Latest release](https://github.com/RONBTech/RONB_Clipper/releases/latest) |
| **Ubuntu, Pop!_OS, Debian, Mint** | The one ending in `Linux-x86_64.deb` | [Latest release](https://github.com/RONBTech/RONB_Clipper/releases/latest) |
| **Any other Linux** | The one ending in `Linux-x86_64.AppImage` | [Latest release](https://github.com/RONBTech/RONB_Clipper/releases/latest) |
| **Mac** | The one ending in `macOS-arm64.dmg` | [Latest release](https://github.com/RONBTech/RONB_Clipper/releases/latest) |

The Mac app is made separately, so it can arrive a little after the others.

**Your computer will warn you the first time.** The app is free and isn't signed with a paid certificate. On Windows, click **More info**, then **Run anyway**. On a Mac, follow [these four steps](docs/desktop.md#installing-it).

**Then choose your AI.** Open **Settings, AI**. If you have Claude Code or Codex, press **Use this**: no key needed. Or add a key from another service and press **Save and test**. Your first video also downloads the speech model, once (about 1.6 GB).

<br>

## Bring your own AI

<table>
<tr><td width="30%"><b>Online, with your key</b></td><td>Gemini, OpenAI, Claude, Grok, Groq, OpenRouter, or <a href="docs/ai.md#an-openai-compatible-service">any OpenAI-compatible service</a></td></tr>
<tr><td><b>On your own computer</b></td><td>Any model in <a href="docs/ai.md#ollama">Ollama</a>, free and with no key</td></tr>
<tr><td><b>Through an assistant</b></td><td><a href="docs/ai.md#codex-and-claude-code">Codex or Claude Code</a>, if you already have a plan</td></tr>
<tr><td><b>None at all</b></td><td>Clips are picked by loudness instead</td></tr>
</table>

You pay the service directly, and a small, inexpensive model is the right choice: a one-hour video takes about four requests. [Set up your AI](docs/ai.md)

<br>

## Private by design

- **Your videos stay on your computer.** So does the sound: speech is turned into text there too, unless you choose ElevenLabs for a video.
- **Your AI service never gets the whole video.** It gets the words, and sometimes a few still pictures to find a facecam or judge a clip.
- **The app only answers on your own computer.** There are no accounts, so anyone who can use that computer can open it.
- **Your keys are never shown in full again** once they are saved.

Found a security problem? Please [report it privately](SECURITY.md).

<br>

## Build on it

RONB Clips is Python and FastAPI with a React interface, packed as a desktop app with Tauri. You need Python 3.11 or newer and FFmpeg.

```bash
git clone https://github.com/RONBTech/RONB_Clipper.git ~/ronbclips
cd ~/ronbclips
pip install -r requirements.txt
python -m studio.server
```

Then open http://127.0.0.1:8765. The [development guide](docs/development.md) covers Windows, graphics cards, settings and tests, and [Contributing](CONTRIBUTING.md) explains how to send in a change.

<br>

## Documentation

| Using it | Working on it |
|---|---|
| [The desktop app](docs/desktop.md) | [Development guide](docs/development.md) |
| [Choosing the AI](docs/ai.md) | [Architecture](docs/architecture.md) |
| [Languages and speech](docs/languages.md) | [API reference](docs/api.md) |
| [Connecting accounts](docs/posting.md) | [Upgrading and migrations](docs/upgrading.md) |
| [Your data and backups](docs/data-and-backups.md) | [Supported versions](SUPPORT.md) |
| [Troubleshooting](docs/troubleshooting.md) | [Changelog](CHANGELOG.md) |

<br>

## Use it fairly

Clip videos you made, or have permission to use. You are responsible for the rights to what you download, clip and post, and for following the terms of the sites involved.

## Licence and thanks

RONB Clips is released under the [MIT licence](LICENSE). It began from [PeakCut](https://github.com/haziqahmedqasmi/peakcut) (MIT), and we thank its contributors for the starting point.

The caption fonts Anton, Archivo Black and Poppins are under the SIL Open Font License, with the texts in `studio/fonts/`. The [speech and face models](docs/development.md#models-used-for-following-the-speaker) have their own licences.

<br>

<p align="center">
<a href="https://github.com/RONBTech"><img src="docs/assets/logo.png" alt="RONB Tech" width="64"></a><br>
Made by <a href="https://github.com/RONBTech">RONB Tech</a>
</p>
