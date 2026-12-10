# The desktop app (Windows, Mac and Linux)

The desktop app is RONB Clips in a window of its own. Nothing is rewritten: a small Electron program starts the same
server on your computer, on a random port that only this window can use, and shows it.

## Installing it

Download the file for your computer from the [Releases page](https://github.com/RONBTech/RONB_Clipper/releases):

- **Windows:** `RONB-Clips-…-Windows-x64.exe`, the installer. (The `.zip` is the same app without an installer.)
- **Mac, Apple chip (M1 or newer):** `…-macOS-arm64.dmg`.
- **Mac, Intel:** `…-macOS-x86_64.dmg`.
- **Linux (64-bit):** `…-Linux-x86_64.AppImage`. Make it executable (`chmod +x`), then double-click or run it. If it
  does not start and the terminal mentions the "SUID sandbox", run it with `--no-sandbox`; if it mentions FUSE,
  install `libfuse2`.

The apps are **not signed**: signing costs money every year, and this project is free and open source. Your computer
shows a warning the first time. It is safe to continue if you downloaded the file from this project's Releases page.

**Windows:** "Windows protected your PC" appears. Click **More info**, then **Run anyway**.

**Mac:** "RONB Clips can't be opened" appears. Open **System Settings, Privacy & Security**, scroll down, and click
**Open Anyway** next to RONB Clips. (On older macOS: right-click the app, choose **Open**, then **Open** again.) If the
Mac says the app is "damaged", open Terminal and run `xattr -cr "/Applications/RONB Clips.app"`.

Your videos, clips and settings are kept in the app's own folder (`%APPDATA%\RONB Clips` on Windows,
`~/Library/Application Support/RONB Clips` on Mac). Nothing else needs installing: ffmpeg and the video downloader are inside the app, and so is the speech model, so the first start downloads nothing. That makes the installer large (about 700 MB). The model is NVIDIA Parakeet TDT 0.6b v2, used under the CC BY 4.0 licence.

## How it works

| Part | What it does |
|---|---|
| `desktop/main.js` | The Electron program: picks a free port, starts the server with a secret, opens the window, stops the server when you quit |
| `desktop/server.spec`, `server_entry.py` | PyInstaller recipe that packs the Python server (`studio/`, `web/`, fonts) into one folder |
| `desktop/prepare.js` | Copies `ffmpeg` and `ffprobe` for this computer next to the server |
| `.github/workflows/desktop.yml` | Builds the Windows and Mac installers on GitHub for free and attaches them to the release |

The server only answers a window that holds the secret (`RONBCLIPS_DESKTOP_TOKEN`), so other programs and websites on
the same computer cannot use your RONB Clips or its AI key.

## Building it yourself

You need Python 3.11+, Node.js 20+ and, for the Mac app, a Mac (Mac apps cannot be built on Windows).

```bash
pip install -r requirements.txt pyinstaller
python -m PyInstaller desktop/server.spec --noconfirm --distpath desktop/build --workpath desktop/build/work
RONBCLIPS_DATA=desktop/build/data RONBCLIPS_MODELS=desktop/build/models python -m studio.fetch_model   # the speech model
cp desktop/MODEL-LICENSE.txt desktop/build/models/
cd desktop && npm install && npm run dist
```

The installer appears in `desktop/dist/`. To run it without packing (development): `cd desktop && npm install && npm start`.
That starts `python3 -m studio.server` from this folder (set `RONBCLIPS_PYTHON` to use another Python).

On GitHub: pushing a tag like `v0.1.3` builds all installers and adds them to the release. Run the **Desktop apps**
workflow by hand from the Actions tab to try a build without releasing.

## Known limits

- **Not signed** (see above). A free Windows certificate for open source projects is available from SignPath Foundation if
  the project applies. Mac signing and notarization need Apple's paid account, so Mac users must use **Open Anyway**.
- **Updates** are new installers: there is no automatic update yet.
- **"Choose folder"** on the Storage page does not open a window in the desktop app yet: type the folder instead.
- **Connecting YouTube, Instagram or TikTok** signs in through your normal browser and returns there; go back to the app
  afterwards and the account shows as connected.
- ffmpeg is a separate program (GPL) that is packed next to RONB Clips, not part of it.
