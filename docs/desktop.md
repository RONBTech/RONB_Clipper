# The desktop app (Windows, Mac and Linux)

The desktop app is RONB Clips in a window of its own. Nothing is rewritten: a small program written with Tauri starts the
same server on your computer, which only answers this window, and shows it.

## Installing it

Download the file for your computer from the [Releases page](https://github.com/RONBTech/RONB_Clipper/releases):

- **Windows:** `RONB-Clips-…-Windows-x64.exe`, the installer.
- **Linux (64-bit), as a normal install:** `…-Linux-x86_64.deb`, for Ubuntu, Pop!_OS, Debian and Mint. Install it with
  `sudo apt install ./RONB-Clips-…-Linux-x86_64.deb` (or open it with your software installer). RONB Clips then appears
  in the app menu with its logo, and `sudo apt remove ronb-clips` removes it. Your videos and clips stay in
  `~/.config/RONB Clips`. It uses your computer's own web view and video parts, which apt fetches for you. It does not
  update itself: the update panel offers the download, and installing the newer `.deb` the same way replaces the old one.
- **Linux (64-bit), as one file:** `…-Linux-x86_64.AppImage`. Make it executable (`chmod +x`), then double-click or run it. If it
  does not start and the terminal mentions FUSE, install `libfuse2`.
  The first time it starts, it adds a menu entry and the logo to `~/.local/share` so the window, the taskbar and the app menu show the logo. Delete `ronb-clips.desktop` in `~/.local/share/applications` to remove it.

- **Mac:** the `.dmg` on the Releases page. Open it and drag RONB Clips into Applications. See the Mac notes below.

**Coming from a preview version (0.x)?** The app is now built differently. On Windows, uninstall the old RONB Clips
first (Settings, Apps), so you do not end up with two. Your videos, clips and settings stay and the new one finds them.

The apps are **not signed**: signing costs money every year, and this project is free and open source. Your computer
shows a warning the first time. It is safe to continue if you downloaded the file from this project's Releases page.

**Windows:** "Windows protected your PC" appears. Click **More info**, then **Run anyway**.

**Mac:** "RONB Clips" Not Opened appears, saying Apple could not verify it is free of malware. This is
normal for a free app that is not signed with a paid Apple account. Do this once:

1. Click **Done**.
2. Open **System Settings, Privacy & Security** and scroll down to the Security section.
3. Next to **"RONB Clips" was blocked**, click **Open Anyway**.
4. Enter your Mac password, then click **Open** on the next window.

After that it opens like any other app. On macOS 15 and newer, right-click and **Open** no longer works: use the steps
above. If you prefer the Terminal, one command does the same: `xattr -dr com.apple.quarantine "/Applications/RONB Clips.app"`,
then open the app. If the Mac says the app is "damaged", the same command fixes it.

Your videos, clips and settings are kept in the app's own folder (`%APPDATA%\RONB Clips` on Windows,
`~/Library/Application Support/RONB Clips` on Mac). Nothing else needs installing: ffmpeg and the video downloader are inside the app, and so is the speech model for live streams. Your first video downloads the more accurate one, once (about 1.6 GB).

For live streams the app comes with a smaller, faster speech model than RONB Clips run from source: about 2.8 times as fast and a quarter
of the download, with slightly more wrong words (4.6% against 2.9% in our test). It is NVIDIA and Suno's Parakeet TDT-CTC 110M,
used under the CC BY 4.0 licence. Like the larger one, it understands English only. To use the larger one instead, start the
app with `RONBCLIPS_ASR_MODEL=sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8` set on your computer; it is downloaded once.

Clips are made on your graphics card when it can: NVIDIA, Intel and AMD on Windows, any Mac, and on Linux when your own
ffmpeg supports it (`sudo apt install ffmpeg`; the one inside the Linux app uses the processor only).

With an NVIDIA card, transcripts can use it too, which is several times faster. The app never takes the card by itself: it is used only after you press **Download and install** (below), because on most laptops that card also draws the screen, which can stutter or freeze while a long video is being written down. It needs NVIDIA's own libraries. If
your computer has the card and not the libraries, the app offers **Download and install** on the last page of the welcome
screen and under **Settings, Speech** (about 1.3 GB, once; Windows and Linux). It carries on in the background, even if
you close the app and open it again, and the next video uses the card. The libraries come from NVIDIA's packages on
PyPI, under NVIDIA's licence, and are kept in the `gpu` folder inside the app's data folder. Delete that folder to remove
them. Live streams use the processor in the app either way.

## How it works

| Part | What it does |
|---|---|
| `desktop/src-tauri/` | The Tauri program (Rust): picks a free port, starts the server with a secret, opens the window, stops the server when you quit |
| `desktop/server.spec`, `server_entry.py` | PyInstaller recipe that packs the Python server (`studio/`, `web/`, fonts) into one folder |
| `desktop/pack.js` | Makes the installer for this computer, with everything inside |
| `desktop/prepare.js` | Copies `ffmpeg` and `ffprobe` for this computer next to the server |
| `.github/workflows/desktop.yml` | Makes the release, then builds the Windows and Linux apps on GitHub and attaches them to it. The Mac app is made on our own Mac |

The server only answers a window that holds the secret (`RONBCLIPS_DESKTOP_TOKEN`), so other programs and websites on
the same computer cannot use your RONB Clips or its AI key.

## Updating

When you push a new tag (`v1.2.3`), the workflow makes a release and attaches the new installers. Every installed app
looks for a newer release when it opens and every half hour after (one small request to GitHub; nothing about the
person is sent). When there is one, a panel slides in at the left edge: **Install now** or **Later**.

- **Later** slides the panel out of sight and leaves a small tab with the update icon at the edge. The tab brings the
  panel back. The panel shows again the next time the app opens.
- **Install now** downloads the installer for this computer and checks it is the file GitHub published (its size and its
  sha256). The panel then says the update is ready and asks to restart. **Restart now** puts it in place and opens the
  app again by itself. Nothing is replaced until someone presses it.
  - **Linux:** the new AppImage replaces the one that is running (same file name, so shortcuts keep working) and is opened.
    This needs the AppImage's folder to be writable; if it is not, the panel offers a download from the release page instead.
  - **Windows:** the installer runs in passive mode (a small progress window) and opens RONB Clips when it is done.
  - **Mac:** the new app is copied from the downloaded disk image over the old one in Applications (the folder must be
    writable, which it is for an admin account) and opened. If it cannot be, the panel offers the release page instead.
- Videos, clips and settings are kept: they live in the data folder, not in the app.
- Nothing is downloaded until someone presses **Install now**. `RONBCLIPS_SELF_UPDATE=0` turns the look-up off.
- The release must have the installer for the computer (the workflow adds Windows and Linux; add the Mac one by hand, see below). An update that is a test release
  (marked as a prerelease) is never offered.

How it fits together: `studio/selfupdate.py` finds, downloads and checks the update and leaves a note
(`install.json`) in the update folder; the Tauri program (`apply_update` in `desktop/src-tauri/src/main.rs`) sees the
note, swaps the file in and restarts. Only a file named `ronbclips-update-*` inside that folder is ever installed.

## Building it yourself

You need Python 3.11+, Node.js 20+, [Rust](https://rustup.rs), a C compiler (gcc or clang) and, for the Mac app, a Mac (Mac apps cannot be built on
Windows). On Linux also `sudo apt install libwebkit2gtk-4.1-dev librsvg2-dev libxdo-dev patchelf xdg-utils file gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-libav`.

```bash
pip install -r requirements.txt pyinstaller
python -m PyInstaller desktop/server.spec --noconfirm --distpath desktop/build --workpath desktop/build/work
RONBCLIPS_ASR_MODEL=sherpa-onnx-nemo-parakeet_tdt_transducer_110m-en-36000-int8 RONBCLIPS_DATA=desktop/build/data RONBCLIPS_MODELS=desktop/build/models python -m studio.fetch_model   # the speech model
cp desktop/MODEL-LICENSE.txt desktop/build/models/
cd desktop && npm install && npm run dist
```

The installer appears in `desktop/dist/`. To run it without packing (development): `cd desktop && npm install && npm start`.
That starts `python3 -m studio.server` from this folder (set `RONBCLIPS_PYTHON` to use another Python).

On GitHub: pushing a tag like `v1.0.0` (the same version as in `pyproject.toml`) makes the release, builds the Windows and Linux installers and adds them to it. The Mac app is then built on our own Mac
with the steps above and added as `RONB-Clips-v1.0.0-macOS-arm64.dmg` (`gh release upload v1.0.0 <file>`). Run the **Desktop apps**
workflow by hand from the Actions tab to try a build without releasing.

## Known limits

- **Not signed** (see above). A free Windows certificate for open source projects is available from SignPath Foundation if
  the project applies. Mac signing and notarization need Apple's paid account, so Mac users must use **Open Anyway**.
- **Updates** install themselves on Windows, Linux and Mac (see Updating).
- **"Choose folder"** on the Storage page does not open a window in the desktop app yet: type the folder instead.
- **Connecting YouTube** signs in through your normal browser and returns there; go back to the app afterwards and
  the account shows as connected. **Instagram and TikTok** cannot be connected yet: see [posting.md](posting.md).
- ffmpeg is a separate program (GPL) that is packed next to RONB Clips, not part of it.
