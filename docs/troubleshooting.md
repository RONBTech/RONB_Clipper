# Troubleshooting

Start with the message RONB Clips shows, and its log. The app writes the log to `server.log` in its own folder
(`%APPDATA%\RONB Clips` on Windows, `~/Library/Application Support/RONB Clips` on Mac,
`~/.local/share/com.ronbclips.desktop` on Linux). Running from the source code, the log is printed in the terminal.

## It will not start from the source code

- Confirm Python 3.11+ is active and install dependencies with `python -m pip install -r requirements.txt`.
- Confirm `ffmpeg` and `ffprobe` are installed and available on `PATH`. If they are elsewhere, set `RONBCLIPS_FFMPEG_DIR` to their folder.
- Check that the configured port is free (`RONBCLIPS_PORT`, default `8765`).
- If storage was moved, reconnect that drive or edit/remove `storage.json` only after confirming where your existing data lives. Do not delete the data folder to fix a startup error.

## Speech model errors on Windows

Keep the checkout path short, such as `C:\ronbclips`. Windows and some native speech libraries cannot load files through very long paths. Install the model ahead of time with `python -m studio.fetch_model`; first startup normally downloads it automatically. A CUDA ASR setup must use a model and runtime compatible with its installed NVIDIA drivers.

## On Windows it keeps spinning, or shows "Unhandled exception in script"

Versions up to 1.1.3 can get stuck while loading on Windows. Closing the window then shows an error that ends in `KeyboardInterrupt`.
Install the newest version from the Releases page over the old one; your videos and settings stay. If RONB Clips says that its
window could not be opened, install or repair "Microsoft Edge WebView2 Runtime" from Microsoft's website.

## A video does not download or process

- Confirm the link is from an allowed site and that the source video is available to your machine.
- Check the server log for the request id shown in the dashboard. A private, removed or region-blocked source may not be downloadable.
- Check free disk space. The source, temporary render and finished clips need room in the configured data folder.
- If transcription is slow, make fewer videos at once.

## Writing the transcript is slow, or fails

Videos that are not live use a big, accurate speech model. On a processor a 10 minute video takes about 7 minutes in
English and 20 in Nepali, and it needs about 3 GB of free memory. An NVIDIA card with 4 GB or more makes it about five times as fast: in the desktop app, press
**Download and install** under Settings, Speech (shown when the libraries are missing); from source, run
`python scripts/setup_gpu_speech.py`. If the card runs out of memory, RONB Clips carries on with the processor
by itself. `RONBCLIPS_WHISPER_DEVICE=cpu` in `.env` keeps it off the card. See [languages.md](languages.md).

## RONB Clips closes by itself, or the computer gets very slow

That is usually full memory: the computer closes the program that uses the most. With less than 12 GB of memory, or while
memory is nearly full, RONB Clips makes one clip at a time and gives the speech model's memory back in between. Close other
big programs while clips are being made. `RONBCLIPS_LOW_MEMORY=1` in `.env` makes it always work this way, `0` never.
"Captions use YouTube's words" in the notifications means there was no room for the speech model for that video.

## Codex or Claude Code cannot use RONB Clips

- RONB Clips has to be open. Then look in **Settings, Codex & Claude Code**: it says whether an assistant has used it.
- "The key is wrong or old": it was turned off and on again. Connect again.
- "Cannot connect": the address changed, usually because two copies of RONB Clips were open. Close both, open one, connect again.

## Connecting an account returns an error

Check the app's client id and secret, that the right API is turned on, and that the address registered with the
platform is exactly the one shown in **Settings, Connected apps**. Instagram and TikTok cannot be connected from the
desktop app. See [Connecting accounts](posting.md).

## Where to ask for help

Search existing issues, then open a bug report with the operating system, install method, Python version, steps to reproduce, and the relevant request id or redacted log lines. Never attach keys, OAuth secrets, personal data or private video files. For a suspected security issue, follow [SECURITY.md](../SECURITY.md).
