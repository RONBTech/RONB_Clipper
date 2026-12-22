# Choosing the AI

RONB Clips needs something to choose the best moments and write titles. There are four ways. Pick one.

| | Costs | Good for |
|---|---|---|
| [Codex or Claude Code](#codex-and-claude-code) | Nothing extra, if you have a plan with them | Asking for clips in your own words |
| [An online service](#an-online-service) (Gemini, OpenAI, Claude, Grok, Groq, OpenRouter) | Pay for what you use | Clips made by themselves, and live streams |
| [An OpenAI-compatible service](#an-openai-compatible-service) | Depends on the service | Your company's server, LM Studio, vLLM and the like |
| [Ollama](#ollama) | Free | Keeping everything on your own computer |

You can use Codex or Claude Code next to any of the others.

## An online service

RONB Clips needs a chat model that can return JSON. The easy way is in the dashboard: **Settings, AI**. Pick the
service, paste your key, press **Find models** to choose from the service's own list, then **Save and test**. The
key is kept in the data folder on your machine and is never shown again.

<p align="center"><img src="assets/screen-settings.png" alt="Settings, AI: choose a service, paste a key, find models, save and test" width="80%"></p>

When running from the source code, the same three things can go in a `.env` file. What is saved in the dashboard wins:

```ini
RONBCLIPS_AI_PROVIDER=gemini
RONBCLIPS_AI_MODELS=gemini-2.5-flash
RONBCLIPS_AI_KEY=your-key-here
```

| Service | `RONBCLIPS_AI_PROVIDER` | Where to get a key |
|---|---|---|
| Google Gemini | `gemini` | https://aistudio.google.com/apikey |
| OpenAI | `openai` | https://platform.openai.com/api-keys |
| Grok (xAI) | `xai` | https://console.x.ai |
| Groq | `groq` | https://console.groq.com/keys |
| OpenRouter (many models, one key) | `openrouter` | https://openrouter.ai/keys |
| Claude | `anthropic` | https://console.anthropic.com |
| A model on your own machine, no key ([how](#ollama)) | `ollama` | https://ollama.com |
| Any OpenAI-compatible address: also set `RONBCLIPS_AI_BASE_URL` ([how](#an-openai-compatible-service)) | `custom` | |

> **Codex or Claude Code** can do the thinking instead, with no key at all: you ask for clips there, and they get made
> here. Turn it on under **Settings, Codex & Claude Code**. See [Codex and Claude Code](#codex-and-claude-code).

- `RONBCLIPS_AI_MODELS` is the model id exactly as the service names it. Model names change often, so check the
  service's current list. Several ids separated by commas are tried in order, which gives you a fallback.
- A fast, inexpensive model is the right choice. A one-hour video is read in about four requests.
- You pay the AI service directly for what you use. The **AI usage** page in the app shows how many requests and
  tokens each video took.
- Speech to text does not use the AI service. It runs on your own machine, so audio never leaves it, unless you add an
  ElevenLabs key and choose it for a video: then that video's sound is sent to ElevenLabs, which you pay directly.

## Several keys

Under **Settings, AI** every key you save is kept: one for Gemini, one for Groq, two for the same service if you like.
**Use this** switches to another at once, and **Edit** or **Remove** change the list. They are stored in `ai.json` in the
data folder, readable only by you, and never sent back to the page (only the last four characters, to tell them apart).

**Show Potential Clips** in the manual editor needs one of these keys. It writes down what is said in your video on this
computer, sends the words (not the video) to the AI, and lists the moments it suggests.

## Codex and Claude Code

You type what you want in Codex or Claude Code. They add the video to RONB Clips, read what is said in it, choose the
moments and write the titles. The clips get made here, and you watch and post them here.

### Connecting

1. Open RONB Clips, **Settings, Codex & Claude Code**, and press **Turn on**.
2. Press **Connect Claude Code** or **Connect Codex**. If that button isn't there, copy what the page shows:
   - **Claude Code:** run the line in a terminal.
   - **Codex:** paste the text at the end of the file `config.toml` in the `.codex` folder of your home folder.
3. Close Claude Code or Codex and open it again. Keep RONB Clips open too.

### Asking

> Use RONB Clips to make 5 clips from https://www.youtube.com/watch?v=...

> Add my video /home/me/Videos/podcast.mp4 to RONB Clips. It's in Nepali. Find the funniest parts.

> Make the second clip 10 seconds shorter and give it a better title.

> Check the captions on the first clip and fix the spelling.

### What they can and cannot do

| They can | They cannot |
|---|---|
| Add a video from a link or a file on your computer | Post anything |
| Read what is said in your videos | Delete anything |
| Make clips, and change their times, look, words and captions | See your keys, accounts or settings |

- It is off until you turn it on. Every request needs a secret key that only the assistants you connect have. **Turn off**
  makes the key useless; turning it on again makes a new one.
- What is said in a video you ask about is sent to OpenAI (Codex) or Anthropic (Claude Code), like anything else you
  show them.

Assistants can also use the manual editor: start an edit, or open a clip in it, and change its timeline with commands (clips,
shapes, keyframes, speed, transitions, text, sound). If you have that edit open you see it happen, and Undo takes it back.

For people who write software: it is an MCP server (streamable HTTP) at `/mcp`, so other MCP programs can use it too.
The same commands work through the API: `GET /api/editor-commands` lists them, `POST /api/editor/{id}/commands` runs them.

## An OpenAI-compatible service

1. Find the service's address, often called its "base URL". It usually ends in `/v1`. For LM Studio on your own computer
   it is `http://127.0.0.1:1234/v1`.
2. In **Settings, AI**, choose **Custom (OpenAI-compatible)**, and paste the address, and the key if it has one.
3. Press **Find models**, choose one, then **Save and test**.

## Ollama

1. Install it from [ollama.com](https://ollama.com/download).
2. Download a model. This one is about 3 GB and also reads Nepali:

   ```bash
   ollama pull gemma3:4b
   ```

3. In **Settings, AI**, choose **Ollama**, press **Find models**, choose it, then **Save and test**.

A computer with 8 GB of memory can run that one. With more memory or a good graphics card, a bigger model chooses better
clips. It is slower than an online service, and a Nepali video also needs its speech model in memory.

## The AI chat in the editor

Open a video or a clip in the editor and press **AI chat**. Choose who does the work (Claude Code, Codex or one of your
saved AI keys) and which model, then say what you want: "stack these three videos, then cut to my facecam", or "a paper
aeroplane flying from bottom left to upper right with a dotted trail". Undo takes back anything it does.

- **What the AI gets:** your request, the timeline, and the names, lengths and sizes of your files. Not the videos.
- **Claude Code and Codex** use the plan you are signed in to, and are started without any tools or file changes. An AI
  key is billed by its provider, and shows on the AI usage page.
- **Drawn things come in two kinds.** It asks which you want, or you choose for good under **Drawn things are**.
  - *Layers*: real shapes on the timeline, in a group. You can select each part, recolour it, move its keyframes, and speed
    up all of it or one part.
  - *One video*: freer looks (smoke, glow, many small parts), but one piece, marked **video** on the timeline. You can
    change its speed, place and size, not what is in it. The AI writes code for it, which is drawn in a sealed box that
    cannot reach the app, your files or the internet. At most 15 seconds.
- **What it builds is kept.** New things go into **Shapes, Made for you**, to use again in any video. The AI sees the names in
  that list and uses what is there instead of drawing it again. **Design an element** in the Shapes panel asks for just one
  thing. **Edit** renames or deletes; videos that use a deleted element keep it.
- **It can't** cut a person out of a background or mask a shape.
