# Architecture and request flow

RONB Clips is a single FastAPI process with a React frontend (built with Vite, using the Astryx design system). The server and background workers share a database and a data folder. A laptop can use SQLite; a hosted deployment uses PostgreSQL and the same data-folder layout for media.

## Main parts

```mermaid
flowchart LR
    Browser[Browser\nHTML + CSS + JavaScript] -->|HTTP /api, /media, /oauth| App[FastAPI server]
    App --> Routes[Route modules\nproviders, creators, jobs, settings]
    Routes --> State[SQLite or PostgreSQL]
    Routes --> Files[Data folder\nsource videos, clips, settings]
    Routes --> Queue[Fair work queue]
    Queue --> Pipeline[Download / upload\ntranscribe / score / render]
    Pipeline --> Tools[ffmpeg + yt-dlp + ASR]
    Pipeline --> State
    Pipeline --> Files
    Pipeline --> AI[Optional AI provider]
    Browser -->|poll /api/sync| App
    App -->|ctx.bump invalidates cached sync state| Sync[Per-owner change counter]
    Sync --> App
    Browser -->|OAuth redirect| App
    App <-->|provider authorization| Platforms[YouTube / Instagram / TikTok]
```

## Request flow

The browser sends API requests to the same origin. The server checks the host, origin and request limits before a route runs. In this local-owner build there is no sign-in: all application data belongs to the built-in owner. OAuth is only for connecting a posting destination.

```mermaid
sequenceDiagram
    actor Person
    participant UI as Browser UI
    participant Guard as Request checks
    participant API as FastAPI route
    participant Queue as Background queue
    participant DB as Database + data folder
    Person->>UI: Paste a link or upload a video
    UI->>Guard: POST /api/jobs or /api/upload
    Guard->>API: Accept same-origin request
    API->>DB: Save job and source metadata
    API->>Queue: Schedule work fairly
    API-->>UI: Return job id
    Queue->>DB: Read progress and save results
    Queue->>DB: ctx.bump() after visible changes
    UI->>Guard: GET /api/sync?v=...
    Guard->>API: Check request
    API->>DB: Return changed jobs and creators
    API-->>UI: Updated state or unchanged response
```

## Code map

- `studio/server.py` assembles the app, applies request checks and starts workers.
- `studio/*_api.py`, `studio/providers.py`, and `studio/settings.py` define HTTP routes and request models.
- `studio/jobs.py`, `studio/transcribe.py`, `studio/brain.py`, and `studio/render.py` run the clipping pipeline.
- `studio/speech.py` and `studio/whisper.py` write down English and Nepali videos (NepTrans v4) and run the speech models people add themselves; live streams use the faster `studio/transcribe.py`.
- `studio/programs.py` runs Claude Code or Codex on this computer as the AI, when that is chosen or no key is saved.
- `studio/mcp.py` is the built-in MCP server that lets Codex and Claude Code use the app.
- `studio/editor_commands.py` holds every change to an editor timeline as a command, shared by MCP, the AI chat and the API.
- `studio/elements.py` keeps each person's own Shapes list: what the AI built or they saved, to use again in any edit.
- `studio/db.py` and `studio/migrations.py` define storage and schema changes.
- `frontend/` is the React source (Astryx components). `npm run build` there writes the built app to `web/index.html` and `web/assets/`, which are committed so Node.js is only needed to change the screens.
- `data/` is runtime state and is not source code.

## API schema

The running app serves the interactive API reference at [`/api/docs`](http://127.0.0.1:8765/api/docs) and its OpenAPI JSON at [`/api/openapi.json`](http://127.0.0.1:8765/api/openapi.json). See [API reference](api.md) for access rules and route groups.
