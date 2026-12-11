# Changelog

Changes are recorded here for each release. Version entries follow Semantic Versioning. The first stable `1.0.0` release has not been published yet; `pyproject.toml` currently identifies the preview package as `0.1.5`.

## Unreleased

### Added

- Nepali speech: choose Nepali when adding a video.
- Hindi and other languages: add a speech model of your own under Settings, Speech (any Whisper model in the faster-whisper format, from Hugging Face or a folder).
- Codex and Claude Code can use RONB Clips through a built-in MCP server: ask for clips there, and they get made here, with no AI key. Off until you turn it on under Settings, Codex & Claude Code. It cannot post or delete.
- Instructions for Ollama, OpenAI-compatible services and speech models, in the settings and in `docs/`.
- A Linux desktop app (AppImage).
- `scripts/setup_gpu_speech.py`: speech to text on an NVIDIA graphics card, for RONB Clips run from source. It checks that the card really works before switching over, and `--off` goes back.

### Changed

- Faster: on a graphics card the transcript of videos over a minute and a half is written about 20% sooner. Clips from landscape videos are made about 10% sooner. The webcam is found several times faster in long videos, and the frozen-screen check (`RONBCLIPS_SKIP_STATIC`) is three to six times faster.
- Videos and uploads, in English too, are now written down by NepTrans v4, which downloads once (about 1.6 GB) with the first video. It is slower than before without a graphics card. Live streams keep the fast English model.
- Desktop app: rebuilt with Tauri instead of Electron. It starts faster and the download is much smaller. On Windows, uninstall the old version first; videos, clips and settings are kept. There is no Windows `.zip` any more.
- Desktop app: a smaller speech model for live streams that is about 2.8 times as fast, with slightly more wrong words (4.6% against 2.9% in our test). RONB Clips run from source keeps the larger one.

### Fixed

- Mac, run from source: the instructions installed an ffmpeg that cannot draw captions. They now say `ffmpeg-full`, which RONB Clips finds by itself.
- Roman Nepali captions are spelled the way people type them (garera, matra, chhaina, phoneko).
- Ollama now reads the whole transcript. Before, it silently left out the end of a long one.
- An OpenAI-compatible service that needs a key can be set up from the settings page.
- Videos were never transcribed, so no clips were found in a video that has no YouTube transcript (all uploads, Twitch and Kick).
- One broken video no longer switches off the graphics card for every clip after it.
- Linux desktop app: ffmpeg no longer trips over the app's own libraries, so the graphics card can be used.

## 0.1.5 - 2026-12-10 (preview)

### Changed

- Desktop app: the speech model now comes inside the installer, so the first start downloads nothing. The installers are about 500 MB larger.

## 0.1.4 - 2026-12-10 (preview)

### Fixed

- Desktop app: the speech model could not be downloaded on a Mac even with working internet, because the packed server could not verify secure websites. The app now brings its own certificate list, and shows the real reason if a download fails.

## 0.1.3 - 2026-12-10 (preview)

### Added

- A free desktop app for Windows and Mac (`desktop/`, see `docs/desktop.md`). It runs RONB Clips in a window of its own, packs ffmpeg inside, downloads the speech model by itself on first start and only answers its own window. The installers are not signed, so the first launch shows a warning that can be clicked through. They are attached to each release.

## 0.1.2 - 2026-12-09 (preview)

### Changed

- The whole frontend is rebuilt in React with the Astryx design system (source in `frontend/`, built into `web/`). Same pages and the same bottom dock, now with Astryx buttons, cards, dialogs, tabs and toasts, and no gradients. The first-run tour is a short welcome dialog. Node.js is needed only to change the screens, not to run RONB Clips.

### Added

- `RONBCLIPS_MIN_SCORE` (default 50): moments the AI scores below it are not made into clips, so a dull video gives fewer clips instead of filler. Set it to 0 for the old behaviour.
- A second ranking pass for long videos: when the AI found more moments than will be used, one more AI call compares them all together, because moments found in different parts of a video were scored without seeing each other. If that call fails, the original scores are used.

- `scripts/eval_clips.py` and an example in `evals/clips/`: measure how many of the AI's clip picks were right, and how many of your own good moments it found, at several minimum scores.

- `RONBCLIPS_VISION=1` (off by default): the AI is also shown a contact sheet of pictures from each of the best moments and judges whether anything is happening on screen, so silent action (a clutch play, a glitch, a scare) is not missed and dead screens lose points. Needs an AI model that can look at pictures, and the video file already downloaded; otherwise moments are judged by their words as before.
- `RONBCLIPS_SMART_CROP=1` (off by default): the "fill the screen" layout cuts around where things are moving instead of always cutting the middle (at most 70% of the way to the movement, and the middle when there is little movement).

### Changed

- The sidebar is now a floating dock at the bottom of the screen, like the Mac dock: icons only, names shown above them on hover, the icon under the pointer swells, a separate square dock for the logo beside it, small badges for videos being made, live creators and new notifications, and a smaller still dock on phones.
- A bolder look for the whole app: a deep indigo sidebar, a soft tinted page with raised white cards, a single flat indigo accent on main buttons (no gradients), a dark home panel with a bigger "add a video" box, clip cards that lift and zoom their cover on hover, a glassy selection bar and blurred dialogs, a darker live-stream panel, and a tidier phone layout (smaller top bar, full-width Make clips button). Nothing about how the app works changed.
- Software-encoded clips use `crf 19 -preset faster` instead of `crf 21 -preset veryfast`: cleaner video, a little slower to render. Graphics-card encoders are unchanged.
- Clip loudness is measured first and then corrected in one steady step (two-pass), instead of ffmpeg guessing while it listens, which made game audio pump. If the measuring fails, the old one-pass filter is used.
- The cover picture is the sharpest, well-lit frame from the first few seconds of the clip, not always the frame at 1.2 seconds.
- Clips now end 0.6 seconds after the last word (was 0.35), still never running into the next sentence, so a laugh or reaction is not cut off.
- Clip start and end times move to the nearest pause in the sound (within 0.15 seconds), so a cut no longer lands in the middle of a syllable.

- The fair queue moved from `studio/jobs.py` to `studio/fairqueue.py`, and `_run_job` was split into smaller steps. No change in behaviour.
- `studio/live.py` (1180 lines) was split by subject: a live `Session` is now built from small classes in `livebase.py`, `livechat.py`, `liverecord.py`, `liverender.py` and `livejudge.py`, each moved without changes. No change in behaviour.

### Fixed

- A video with no audio track now makes a (silent) clip instead of failing to render.

## 0.1.1 - 2026-11-24 (preview)

### Added

- Multi-architecture CPU images for `linux/amd64` and `linux/arm64`, with channel tags for preview, staging and stable releases.
- A Docker Compose smoke test and ARM64 image boot test under QEMU.
- A browser assertion for keyboard tab order.
- Typed request and response schemas for creator workspace endpoints.

### Changed

- Pinned the installed system packages in both Dockerfiles and the CI runner.
- Run PostgreSQL test clients from the same digest-pinned image as the database service.
- Corrected the PostgreSQL service health-check argument so the CI container starts reliably.
- Include the package build backend and its dependencies in the generated Python constraints lock.
- Cache pinned system-package downloads between CI runs.
- Pin the runtime image to the Debian Bookworm variant required by its pinned apt packages.
- Prevent the notification popover from reopening after Escape during its opening animation, and return keyboard focus to its trigger.
- Make the alert and media deep tests independent of the operating system running them.

## 0.1.0 - 2026-11-24 (preview)

This first preview establishes the RONB Clips project and release line. It is not a stable 1.x release.

### Added

- Source and Docker deployment for processing uploaded videos and supported live streams into captioned clips.
- Optional AI clip selection, creator workspaces, connected posting destinations, and local-owner operation without sign-in.
- SQLite and PostgreSQL storage, database migrations, and backup/restore scripts.
- Architecture, API, upgrade, troubleshooting, security, contributor, and compatibility documentation.
