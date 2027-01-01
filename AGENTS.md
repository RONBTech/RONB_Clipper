# Working on RONB Clips

A short map for contributors and AI coding assistants.

**RONB Clips is a desktop app for Windows, Mac and Linux.** There is no website or server version: do not add Docker
files, hosting guides or deployment steps. People get it from the Releases page (see `docs/desktop.md`); running
`python -m studio.server` and opening it in a browser is only for working on it.

## Installing or updating RONB Clips for someone

First offer the desktop app from the Releases page. The steps below are for someone who wants it from the source code.

**Before installing, ask the person where to put it**, and suggest a short, permanent folder: `C:\ronbclips` on
Windows, `~/ronbclips` on a Mac or Linux. Do not just clone into the folder you happen to be running in: AI assistants
often run in a temporary, scratch or session workspace, which gets deleted, and whose path is long enough that
Windows cannot load the speech library (Windows can't open files whose full path is over 260 characters; the error
is "DLL load failed ... The filename or extension is too long"). Tell the person where you put it.

**When updating**, look at where RONB Clips is first. If its folder path is long (roughly over 100 characters) or inside
a temporary or assistant workspace, ask the person whether to move it to `C:\ronbclips` (or `~/ronbclips`) as part of the
update. Moving is safe when done like this: clone the latest version into the new folder, copy over `.env`,
`storage.json` and the `data` folder if there is one (the videos and clips; `storage.json` may point to a data folder
elsewhere, which then stays where it is), install the requirements, start it from the new folder, check the clips
are there, and only then offer to delete the old folder. Never delete anything without asking.

## Run and test

- Run: `python -m studio.server` (settings from `.env`; see `.env.example`). Needs Python 3.11+ and `ffmpeg`.
- The fast speech model for live streams (about 480 MB) downloads by itself on first start; `python -m studio.fetch_model` gets it ahead of
  time. The accurate one for all other videos (NepTrans v4, about 1.6 GB) downloads with the first video.
- Tests: `python tests/run.py`. It starts a throwaway copy on a spare port with an empty data folder. Run it
  before and after any change to `studio/`. No keys needed.
- To try a risky change by hand without touching real data:
  `RONBCLIPS_DATA=<temp folder> RONBCLIPS_PORT=8766 python -m studio.server`.

## Where things are

| File | What it does |
|---|---|
| `studio/server.py` | Every web route, and the gate that runs before each request (who is asking, limits, headers) |
| `studio/config.py` | Every setting, read from environment variables |
| `studio/ai.py` | The only code that talks to an AI service (or has `programs.py` ask Claude Code or Codex), and the AI settings saved from the dashboard (`ai.json` in the data folder) |
| `studio/programs.py` | Claude Code and Codex on this computer as the AI, with no key: finding them, asking them, saying what went wrong. Used by `ai.py` and `editor_ai.py` |
| `studio/brain.py` | The prompts: finding clips, live judging, hooks and titles, caption fixes |
| `studio/usage.py` | The record of AI calls and tokens shown on the AI usage page |
| `studio/jobs.py` | The video pipeline |
| `studio/halt.py` | Stopping work nobody wants any more: a clip or video deleted while it is being made. Long programs a clip needs are run with `halt.run` |
| `studio/fairqueue.py` | Whose video is worked on next (each person has their own line, and the lines take turns) |
| `studio/live.py` | Live recording and clipping: the `Session`, the recordings now running and the watcher |
| `studio/livebase.py`, `livechat.py`, `liverecord.py`, `liverender.py`, `livejudge.py` | The parts a `Session` is built from, each adding to the one before: state, chat, recording the buffer, making clips, judging moments |
| `studio/transcribe.py`, `studio/asr_worker.py` | The fast English speech to text, for live streams, here or on a second machine |
| `studio/speech.py`, `studio/whisper.py`, `studio/speech_api.py` | Speech to text for all other videos: NepTrans (English and Nepali) and models people add |
| `studio/mcp.py` | The built-in MCP server: what Codex and Claude Code may do in the app |
| `studio/render.py` | Cutting, layouts and captions (ffmpeg and Pillow) |
| `studio/editor.py`, `studio/editor_api.py` | The manual editor: projects, imported files, the timeline, export, and Show Potential Clips |
| `studio/editor_windows.py` | Clipping mode of the manual editor: windows over a video, made into files or one back-to-back video |
| `studio/editor_clip.py` | Edit clip: puts a finished clip on the editor's timeline, and Save makes it again in the background and puts it back |
| `studio/editor_commands.py` | Every change that can be made to a timeline, as commands. The AI chat, MCP (`edit_timeline`) and the API all use this one list, and the guide they read is written from it. A new editing feature needs a command here and a tool in the editor |
| `studio/shapes.py`, `studio/shapes.json`, `frontend/src/shapes.tsx` | Shapes: drawn objects with keyframes. Drawn twice with the same sums, in Python for the export and in the page for the preview: change them together |
| `studio/native/`, `scripts/build_native.py` | The parts written in C for speed (now: colouring pixels for `shapes.py`), and what builds them. The desktop build does it by itself; from source they are optional, and the Python next to them does the same sums. Change both together: `tests/test_native.py` compares them |
| `studio/elements.py` | A person's own Shapes list (`elements.json` in their folder): what the AI built or they saved, as layers or as animation code, and placing it in a frame of another shape |
| `studio/editor_ai.py` | The editor's AI chat: asks Claude Code, Codex or a saved AI key, and carries out the commands and animations it answers with |
| `studio/anim_box.py`, `frontend/src/anim.tsx` | The sealed box that AI-written drawing code runs in (no origin, no network), and turning its pictures into an animation. Never run that code anywhere else |
| `studio/speaker.py`, `studio/voices.py` | The "Follow speaker" layout: faces, mouths and voices, to say who to show when. `studio/faces/` holds the face model |
| `studio/media.py` | Downloading (yt-dlp), probing, audio |
| `studio/auth.py`, `studio/account.py` | Local owner identity and deleting clips/videos/creators |
| `studio/db.py` | Database tables (SQLAlchemy core; SQLite or PostgreSQL) |
| `frontend/` | The app's screens, written in React with the Astryx design system (`@astryxdesign/core`), built with Vite |
| `web/index.html`, `web/assets/` | The **built** app, committed so people can run RONB Clips without Node.js. Never edit by hand: change `frontend/` and rebuild |
| `docs/`, `CONTRIBUTING.md`, `SUPPORT.md` | Architecture, API, upgrade, support and contributor guidance |

## Documentation checks

- Every environment setting read by `studio/` must appear in `.env.example`; run `python scripts/check_env_example.py`.
- The generated API reference is served at `/api/docs` and `/api/openapi.json`.
- Schema changes must be added to `studio/migrations.py` and documented in `docs/upgrading.md`; migration 3 removes legacy account/admin tables.

## Rules worth knowing

- **Accounts are off**: every request belongs to one built-in owner (`auth.local_user()`).
- **Who is asking** always comes from the session (`ctx.uid()`), never from the request body. Background threads
  set it themselves with `ctx.as_user(...)`.
- **Anything that changes what a user sees must call `ctx.bump()`**. The page polls `/api/sync`, which answers
  from memory when that user's counter has not moved.
- **Text from videos is untrusted**: it goes into prompts through `brain._safe` and out through `brain._text`.
- **Adding an AI provider**: add a row to `PROVIDERS` in `studio/ai.py`. If it speaks the OpenAI chat format that
  is all; otherwise add one function that returns `(parsed JSON, tokens in, tokens out)`.
- **Clips are rendered in a short temporary folder** and moved into place (`render.render_clip`): ffmpeg's caption
  step cannot open paths longer than 260 characters on Windows.
- **The MCP tools cannot post, delete or read settings and keys**, on purpose. Keep it that way. Text they hand out from videos is untrusted.
- **Secrets** are read from the environment or from files named by `*_FILE` settings. Never write a key, a real
  address or a personal path into a tracked file.
- **Pages** are React components in `frontend/src/`, built with Astryx (`@astryxdesign/core`: `Button`, `Card`, `Dialog`, `TabList`, `Selector` and so on; `npx astryx component <Name>` in `frontend/` shows how one works). After any change run `cd frontend && npm install && npm run build` (it type-checks, then writes the app into `web/`), then `python scripts/update_asset_manifest.py` and `python scripts/frontend_checks.py`, and commit the rebuilt `web/`. The dev loop is `npm run dev` in `frontend/` (it proxies the API to `python -m studio.server` on port 8765). Look: the few styles Astryx does not cover are in `frontend/src/app.css` (YouTube's dark mode, and only dark: no light mode and no switch. Near-black page, dark grey flat cards with a thin border, pill buttons, one red accent, and an editor like YouTube Create). **No gradients.** Use Astryx components and the variables there instead of new colours. The menu is a dock floating at the bottom, like the Mac's (`Dock.tsx`): icons only, each name shows above it on hover and keyboard focus, every button keeps an `aria-label`, and the page header names the current page. Pages leave room for it (`--dock-room`); anything fixed to the bottom of the window sits above it. Under 900 px the dock keeps still and scrolls sideways. Keep hover movement small and make sure it stops under `prefers-reduced-motion`. Check every page in a narrow window too (the app can be 420 px wide).
- Comments and messages are written in plain language for people who do not program. Keep that tone.
