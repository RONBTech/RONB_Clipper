"""Which language a video is in, and which speech model writes its words.

English and Nepali are built in. Both are written by one accurate model, NepTrans, downloaded the first time it is
needed. Live streams need speed more than anything, so they use the small fast model in transcribe.py instead (English
only). For Hindi or any other language people add a model of their own: one from Hugging Face, or a folder on their
computer. What they added is kept in speech.json in the data folder. With an ElevenLabs key saved, one more choice
appears: any language, written online by ElevenLabs (eleven.py)."""

import hashlib
import json
import os
import re
import secrets
import shutil
import threading
from collections.abc import Callable
from pathlib import Path

import httpx

from . import config, eleven, logs, transcribe, whisper

NEPTRANS_REPO = "DontHash/neptrans-v4-ct2"
NEPTRANS_COMMIT = "7af30bbdf306e2b21096aec078d536f87c0f7eba"  # its release v4.0.0: always this exact one
NEPTRANS_SHA256 = "638febf26cc2a7cc6330eb2b56cd84f820928cdda091049e41086f2a80d0fc43"
NEPTRANS_GB = 1.6
ELEVEN = "eleven"  # the choice that sends the sound to ElevenLabs (only offered when a key is saved)
HUB = "https://huggingface.co"
WANTED = {"model.bin", "config.json", "vocabulary.json", "vocabulary.txt"}  # the only files ever fetched from a model's page
MAX_GB = 8  # a model bigger than this is a mistake, not a speech model
# The languages a model of one's own can be added for: Whisper's codes for them.
LANGUAGES = {
    "hi": "Hindi",
    "ur": "Urdu",
    "bn": "Bengali",
    "mr": "Marathi",
    "gu": "Gujarati",
    "pa": "Punjabi",
    "ta": "Tamil",
    "te": "Telugu",
    "ml": "Malayalam",
    "kn": "Kannada",
    "si": "Sinhala",
    "as": "Assamese",
    "sa": "Sanskrit",
    "sd": "Sindhi",
    "bo": "Tibetan",
    "my": "Burmese",
    "ne": "Nepali",
    "en": "English",
    "ar": "Arabic",
    "fa": "Persian",
    "tr": "Turkish",
    "ru": "Russian",
    "uk": "Ukrainian",
    "pl": "Polish",
    "de": "German",
    "nl": "Dutch",
    "fr": "French",
    "es": "Spanish",
    "pt": "Portuguese",
    "it": "Italian",
    "el": "Greek",
    "ro": "Romanian",
    "sv": "Swedish",
    "he": "Hebrew",
    "id": "Indonesian",
    "ms": "Malay",
    "tl": "Tagalog",
    "vi": "Vietnamese",
    "th": "Thai",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "sw": "Swahili",
}
# Models known to work, offered as one press. They hear about a hundred languages.
SUGGESTED = [
    {"repo": "Systran/faster-whisper-small", "label": "Small", "gb": 0.5, "about": "Quick, makes more mistakes"},
    {"repo": "Systran/faster-whisper-medium", "label": "Medium", "gb": 1.5, "about": "Slower, more accurate"},
    {"repo": "deepdml/faster-whisper-large-v3-turbo-ct2", "label": "Large turbo", "gb": 1.6, "about": "The best balance"},
]
_REPO = re.compile(r"[A-Za-z0-9][\w.\-]{0,95}/[A-Za-z0-9][\w.\-]{0,95}")
_lock = threading.RLock()
_downloading: dict = {}  # model id -> {"percent", "error", "doing", "stop"}
_one_download = threading.Lock()  # one at a time: two halve each other's speed


class Problem(ValueError):
    """Something the person can put right. The message tells them how."""


class Stopped(RuntimeError):
    """The download was cancelled."""


# ---------------------------------------------------------------- what was saved
def _file() -> Path:
    return config.DATA_DIR / "speech.json"


def _read() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data["models"] = [m for m in data.get("models") or [] if isinstance(m, dict) and m.get("id") and m.get("lang") in LANGUAGES]
    return data


def _write(data: dict):
    tmp = _file().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(_file())


def _neptrans() -> dict:
    return {"id": "ne", "lang": "ne", "name": "NepTrans v4", "repo": NEPTRANS_REPO, "commit": NEPTRANS_COMMIT, "gb": NEPTRANS_GB}


def _find(mid: str) -> dict | None:
    if mid == "ne":
        return _neptrans()
    return next((m for m in _read()["models"] if m["id"] == mid), None)


def folder(model: dict) -> Path:
    """Where this model's files are: the person's own folder, or the one it was downloaded into."""
    if model.get("path"):
        return Path(model["path"])
    return config.DATA_DIR / "speech-models" / model["repo"].replace("/", "--")


def downloaded(model: dict) -> bool:
    try:
        whisper.check_folder(folder(model))
        return True
    except whisper.NotAModel:
        return False


# ---------------------------------------------------------------- the choices on the page
def choices() -> list:
    """What can be picked as a video's language: [{id, label, lang, ready}]."""
    neptrans = downloaded(_neptrans())
    out = [
        {"id": "en", "label": "English", "lang": "en", "ready": neptrans or bool(transcribe.REMOTE)},
        {"id": "ne", "label": "Nepali", "lang": "ne", "ready": neptrans},
        {"id": "auto", "label": "English or Nepali (work it out)", "lang": "", "ready": neptrans},
    ]
    out += [
        {"id": m["id"], "label": f"{LANGUAGES[m['lang']]} · {m['name']}", "lang": m["lang"], "ready": downloaded(m)}
        for m in _read()["models"]
    ]
    if eleven.ready():
        out.append({"id": ELEVEN, "label": "Any language · ElevenLabs (online)", "lang": "", "ready": True})
    return out


def known(choice) -> bool:
    if choice == ELEVEN:
        return eleven.ready()
    return choice in ("en", "ne", "auto") or bool(_find(str(choice)))


def default() -> str:
    saved = str(_read().get("default") or "")
    return saved if known(saved) else "en"


def set_default(choice: str):
    if not known(choice):
        raise Problem("Choose one of the languages in the list.")
    with _lock:
        _write({**_read(), "default": choice})


def pick(choice) -> str:
    """The choice to use for a video: the one asked for, if it is still there, or else the usual one."""
    return choice if choice and known(choice) else default()


def lang_of(choice: str) -> str:
    if choice == ELEVEN:
        return ""  # not known until it has been heard: see heard()
    return "en" if choice in ("en", "auto") else (_find(choice) or {}).get("lang", "en")


def heard(write, choice: str) -> str:
    """The language that was spoken, once `write` (from writer) has run: what ElevenLabs heard, or the choice's own."""
    return getattr(write, "detected", "") or lang_of(choice)


def matches(choice: str, lang: str) -> bool:
    """Can a transcript that is already written in `lang` stand in for this choice?"""
    if choice == ELEVEN:
        return False  # asked for ElevenLabs on purpose: it writes the words, not YouTube's own transcript
    return choice in ("en", "auto") or (lang or "").lower().split("-")[0] == lang_of(choice)


# ---------------------------------------------------------------- using one
def get_ready(choice: str, say: Callable[[str], object] = lambda text: None):
    """Make sure the model for this choice is on this computer, downloading it if it is not."""
    if choice == ELEVEN:
        if not eleven.ready():
            raise RuntimeError("Add your ElevenLabs key under Settings, Speech first, or choose another language.")
        return  # nothing to download
    if choice == "en" and transcribe.REMOTE:
        return  # a second machine does it
    if choice == "en" and transcribe.model_ready() and config.env("RONBCLIPS_FETCH_MODEL", "1") == "0" and not downloaded(_neptrans()):
        return  # asked not to download models by itself: the fast one has to do
    model = _find("ne" if choice in ("en", "auto") else choice)
    if not model:
        raise RuntimeError("The speech model for this language was removed. Choose another language and add the video again.")
    if downloaded(model):
        return
    if model.get("path"):
        raise RuntimeError(f"The speech model's folder is no longer there: {model['path']}. Add it again under Settings, Speech.")
    size = f", about {model['gb']:g} GB" if model.get("gb") else ""
    text = f"Getting the speech model (one time{size})"
    say(text)
    try:
        download(model, lambda percent: say(f"{text}: {percent}%"))
    except RuntimeError:
        if choice != "en" or not transcribe.model_ready():
            raise
        logs.emit("speech.fast_instead", "warning", msg="The speech model could not be downloaded, so the fast one writes this video.")


def work_out(audio) -> str:
    """English or Nepali? Judged from the sound."""
    return whisper.which_language(folder(_neptrans()), audio, ("en", "ne"))


def writer(choice: str, optional=False) -> Callable:
    """The function that writes the transcript for this choice: (audio, on_progress) -> words. An optional one gives up
    (whisper.NoRoom) when this computer has too little free memory for it."""
    if choice == ELEVEN:
        return eleven.Writer()
    if choice == "en" and (transcribe.REMOTE or not downloaded(_neptrans())):
        return transcribe.transcribe  # a second machine does English, or the accurate model could not be fetched
    model = _find("ne" if choice == "en" else choice)
    if not model:
        raise RuntimeError("The speech model for this language was removed. Choose another language and add the video again.")
    where, lang = folder(model), "en" if choice == "en" else model["lang"]
    return lambda audio, on_progress=None: whisper.transcribe_with(where, lang, audio, on_progress, optional)


def writer_again(choice: str, lang: str) -> Callable | None:
    """For a video whose words came from YouTube, in `lang`: what can listen to one clip of it and write it better."""
    lang = (lang or "").lower().split("-")[0]
    model = _find(choice)
    if model and model["lang"] == lang:
        return writer(choice, optional=True)
    return writer(lang, optional=True) if lang in ("en", "ne") else None


# ---------------------------------------------------------------- downloading
def _listing(repo: str, commit: str = "") -> tuple[str, list]:
    """The exact version of a model on Hugging Face and the files to fetch: (commit, [(name, size, sha256)])."""
    try:
        with httpx.Client(timeout=20, follow_redirects=True) as web:
            info = web.get(f"{HUB}/api/models/{repo}" + (f"/revision/{commit}" if commit else ""))
            if info.status_code in (401, 403, 404):
                raise Problem(
                    "There is no public model with that name on Hugging Face. Check the spelling: it looks like owner/model-name."
                )
            info.raise_for_status()
            if info.json().get("gated"):
                raise Problem("This model asks you to sign in on Hugging Face first, so RONB Clips can't fetch it. Choose another one.")
            commit = str(info.json()["sha"])
            tree = web.get(f"{HUB}/api/models/{repo}/tree/{commit}")
            tree.raise_for_status()
            files = [
                (f["path"], int(f.get("size") or 0), str((f.get("lfs") or {}).get("oid") or ""))
                for f in tree.json()
                if f.get("type") == "file"
            ]
    except httpx.HTTPError as e:
        raise Problem("Couldn't reach Hugging Face. Check your internet connection and try again.") from e
    except (KeyError, ValueError, TypeError) as e:
        if isinstance(e, Problem):
            raise
        raise Problem("Hugging Face sent an answer RONB Clips couldn't read. Try again later.") from e
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise Problem("Hugging Face sent an answer RONB Clips couldn't read. Try again later.")
    names = {f[0] for f in files}
    if "model.bin" not in names or "config.json" not in names or not names & {"vocabulary.json", "vocabulary.txt"}:
        raise Problem(
            "That model isn't in the faster-whisper (CTranslate2) format. Look for one with “faster-whisper” or “ct2” in its name, "
            "or convert it first: the instructions are below."
        )
    wanted = [f for f in files if f[0] in WANTED]
    if sum(f[1] for f in wanted) > MAX_GB * 1e9:
        raise Problem(f"That model is bigger than {MAX_GB} GB, which is too big for RONB Clips.")
    return commit, wanted


def _get(web: httpx.Client, url: str, to: Path, size: int, sha256: str, got: Callable[[int], None]):
    """Download one file, carrying on from where an earlier try was cut off, and check it is whole."""
    part = to.with_name(to.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    if size and have > size:
        part.unlink()
        have = 0
    if not size or have < size:
        with web.stream("GET", url, headers={"Range": f"bytes={have}-"} if have else {}) as r:
            r.raise_for_status()
            if have and r.status_code != 206:  # the whole file again: the server does not do halves
                have = 0
            with part.open("ab" if have else "wb") as out:
                got(have)
                for piece in r.iter_bytes(1024 * 1024):
                    out.write(piece)
                    have += len(piece)
                    if size and have > size:
                        break
                    got(have)
    ok = not size or part.stat().st_size == size
    if ok and sha256:
        h = hashlib.sha256()
        with part.open("rb") as f:
            while piece := f.read(4 * 1024 * 1024):
                h.update(piece)
        ok = secrets.compare_digest(h.hexdigest(), sha256)
        if not ok:
            part.unlink()  # damaged: a half one can be carried on, a wrong one cannot
    if not ok:
        raise OSError("the file did not arrive whole")
    os.replace(part, to)


def download(model: dict, on_percent: Callable[[int], object] = lambda percent: None):
    """Fetch this model's files. Waits if another download is running. Raises with a plain message if it fails."""
    mid = model["id"]
    with _lock:
        state = _downloading.setdefault(mid, {"doing": True, "percent": 0, "error": "", "stop": False})
        state.update(doing=True, error="", stop=False)
    target = folder(model)
    try:
        with _one_download:
            if downloaded(model):
                return
            commit, files = _listing(model["repo"], model.get("commit") or "")
            if mid == "ne" and (dict((f[0], f[2]) for f in files).get("model.bin") != NEPTRANS_SHA256):
                raise Problem("The speech model on Hugging Face isn't the one RONB Clips knows, so it was not downloaded.")
            total = sum(f[1] for f in files) or 1
            target.mkdir(parents=True, exist_ok=True)
            here = sum(f.stat().st_size for f in target.glob("*") if f.is_file())
            if shutil.disk_usage(target).free < total - here + 1e9:
                raise Problem(f"There isn't enough room on this drive. The model needs {total / 1e9:.1f} GB, and some to spare.")
            logs.emit("speech.download_started", msg="Downloading a speech model.", model=model["repo"])
            done = 0

            def got(have: int):
                if state["stop"]:
                    raise Stopped
                percent = min(99, int((done + have) * 100 / total))
                if percent != state["percent"]:
                    state["percent"] = percent
                    on_percent(percent)

            with httpx.Client(timeout=httpx.Timeout(60, connect=20), follow_redirects=True) as web:
                # the big file last, so the folder only counts as a model once everything is in it
                for name, size, sha in sorted(files, key=lambda f: f[0] == "model.bin"):
                    if not (target / name).is_file():
                        _get(web, f"{HUB}/{model['repo']}/resolve/{commit}/{name}", target / name, size, sha, got)
                    done += size
            whisper.check_folder(target)
            state["percent"] = 100
            logs.emit("speech.download_ready", msg="Speech model ready.", model=model["repo"])
    except Stopped:
        state["error"] = ""
        raise RuntimeError("The download of the speech model was stopped.") from None
    except Exception as e:  # noqa: BLE001
        state["error"] = (
            str(e)
            if isinstance(e, (Problem, whisper.NotAModel))
            else "The download was cut off. Press Download to carry on from where it stopped."
        )
        logs.emit("speech.download_failed", "error", msg="A speech model could not be downloaded.", error=str(e)[-300:])
        raise RuntimeError(
            f"RONB Clips couldn't download the {'' if mid == 'ne' else LANGUAGES[model['lang']] + ' '}speech model. {state['error']}"
        ) from e
    finally:
        state["doing"] = False


def start_download(mid: str):
    model = _find(mid)
    if not model:
        raise Problem("That speech model is no longer in the list.")
    if model.get("path") or downloaded(model) or (_downloading.get(mid) or {}).get("doing"):
        return
    _downloading[mid] = {"doing": True, "percent": 0, "error": "", "stop": False}

    def run():
        try:
            download(model)
        except RuntimeError:
            pass  # the page reads why from the state

    threading.Thread(target=run, daemon=True).start()


def stop_download(mid: str):
    if state := _downloading.get(mid):
        state["stop"] = True


# ---------------------------------------------------------------- models of one's own
def add(lang: str, source: str, name: str = "") -> dict:
    """Add a model for a language: "owner/name" (or its page's address) on Hugging Face, or a folder on this computer."""
    source = (source or "").strip().strip('"')
    if lang not in LANGUAGES:
        raise Problem("Choose the language this model is for.")
    if not source:
        raise Problem("Paste the model's name from Hugging Face, or the path of its folder.")
    model: dict = {"id": "m-" + secrets.token_hex(4), "lang": lang}
    link = re.match(r"https?://(?:www\.)?huggingface\.co/([^/\s]+/[^/\s?#]+)", source)
    repo = link.group(1) if link else source
    if not link and Path(source).expanduser().is_absolute():
        where = Path(source).expanduser()
        try:
            whisper.check_folder(where)
        except whisper.NotAModel as e:
            raise Problem(str(e)) from e
        model.update(path=str(where), name=where.name)
    elif _REPO.fullmatch(repo):
        _, files = _listing(repo)
        model.update(repo=repo, name=repo.split("/")[1], gb=round(sum(f[1] for f in files) / 1e9, 1))
    else:
        raise Problem("That doesn't look like a model. Paste its name from Hugging Face, like owner/model-name, or a folder's full path.")
    if name.strip():
        model["name"] = re.sub(r"[\x00-\x1f]", " ", name).strip()[:60]
    with _lock:
        data = _read()
        same = next((m for m in data["models"] if m["lang"] == lang and all(m.get(k) == model.get(k) for k in ("repo", "path"))), None)
        if same:
            return same
        if len(data["models"]) >= 20:
            raise Problem("You have 20 speech models already. Remove one first.")
        data["models"].append(model)
        _write(data)
    if model.get("repo"):
        start_download(model["id"])
    return model


def remove(mid: str):
    """Forget a model, and delete its files if RONB Clips downloaded them. A folder of the person's own is left alone."""
    model = _find(mid)
    if not model:
        raise Problem("That speech model is no longer in the list.")
    stop_download(mid)
    with _lock:
        data = _read()
        data["models"] = [m for m in data["models"] if m["id"] != mid]
        if data.get("default") == mid and mid != "ne":
            data.pop("default", None)
        _write(data)
        shared = model.get("repo") and any(m.get("repo") == model["repo"] for m in data["models"])
    if model.get("path") or shared:
        return
    with whisper._use:  # not while a video is being transcribed with it
        whisper.unload()
        shutil.rmtree(folder(model), ignore_errors=True)
    _downloading.pop(mid, None)


def public() -> dict:
    """Everything the Speech settings page shows."""

    def row(m):
        state = _downloading.get(m["id"]) or {}
        return {
            "id": m["id"],
            "lang": m["lang"],
            "language": LANGUAGES[m["lang"]],
            "name": m["name"],
            "source": m.get("repo") or m.get("path") or "",
            "gb": m.get("gb") or 0,
            "ready": downloaded(m),
            "doing": bool(state.get("doing")),
            "percent": int(state.get("percent") or 0),
            "error": state.get("error") or "",
        }

    return {
        "default": default(),
        "choices": choices(),
        "builtin": row(_neptrans()),
        "models": [row(m) for m in _read()["models"]],
        "languages": [{"id": k, "label": v} for k, v in sorted(LANGUAGES.items(), key=lambda x: x[1]) if k not in ("en", "ne")],
        "suggested": SUGGESTED,
        "card": whisper.device() == "cuda",
        "eleven": eleven.public(),
    }
