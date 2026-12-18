"""ElevenLabs speech to text (their Scribe model): an online way to write down a video's words, in about 90 languages,
with no model to download. It is a choice the person makes on purpose, in Settings, Speech: the sound of the video is
sent to ElevenLabs, and their account pays for it. Nothing is sent unless a video is added with this choice.

The key is kept in elevenlabs.json in the data folder (private to the owner), or comes from RONBCLIPS_ELEVENLABS_KEY
(or RONBCLIPS_ELEVENLABS_KEY_FILE, a file holding it)."""

import io
import json
import time
import wave

import httpx
import numpy as np

from . import config, logs, secretfile

API = "https://api.elevenlabs.io"
MODEL = "scribe_v2"
RETRIES = 3
# ElevenLabs names languages with three letters; the rest of RONB Clips uses two.
CODES = {
    "eng": "en", "nep": "ne", "hin": "hi", "urd": "ur", "ben": "bn", "mar": "mr", "guj": "gu", "pan": "pa", "tam": "ta",
    "tel": "te", "mal": "ml", "kan": "kn", "sin": "si", "asm": "as", "san": "sa", "snd": "sd", "bod": "bo", "mya": "my",
    "ara": "ar", "fas": "fa", "tur": "tr", "rus": "ru", "ukr": "uk", "pol": "pl", "deu": "de", "nld": "nl", "fra": "fr",
    "spa": "es", "por": "pt", "ita": "it", "ell": "el", "ron": "ro", "swe": "sv", "heb": "he", "ind": "id", "msa": "ms",
    "tgl": "tl", "vie": "vi", "tha": "th", "zho": "zh", "jpn": "ja", "kor": "ko", "swa": "sw",
}  # fmt: skip


class Problem(ValueError):
    """Something the person can put right. The message tells them how."""


def _file():
    return config.DATA_DIR / "elevenlabs.json"


def _saved() -> str:
    try:
        key = json.loads(_file().read_text(encoding="utf-8")).get("key")
    except (OSError, ValueError, AttributeError):
        return ""
    return key.strip() if isinstance(key, str) else ""


def key() -> str:
    """The key to use: the one saved from the page, or else the one given in .env."""
    return _saved() or config.elevenlabs_key()


def ready() -> bool:
    return bool(key())


def public() -> dict:
    k = key()
    return {"ready": bool(k), "hint": k[-4:] if len(k) >= 12 else "", "from_env": bool(k) and not _saved()}


def _http() -> httpx.Client:
    return httpx.Client(base_url=API, timeout=httpx.Timeout(900, connect=20), follow_redirects=False)


def _explain(r: httpx.Response) -> str:
    try:
        d = r.json().get("detail")
        said = (d.get("message") if isinstance(d, dict) else d) or ""
    except (ValueError, AttributeError):
        said = ""
    said = said if isinstance(said, str) else ""
    if r.status_code == 401:
        return "ElevenLabs did not accept the key. Check it under Settings, Speech."
    if r.status_code == 402 or "quota" in said.lower():
        return "Your ElevenLabs account is out of credits. Add some on elevenlabs.io, or choose another language."
    if r.status_code == 429:
        return "ElevenLabs is busy or your plan's limit was reached. Try again in a moment."
    return f"ElevenLabs could not write this video ({r.status_code}). {said[:200]}".strip()


def save_key(new: str):
    """Keep a key. A key ElevenLabs says is wrong is refused; anything else (a key that is limited to some features,
    or no network right now) is kept, and any problem shows up when it is used."""
    new = (new or "").strip()
    if len(new) < 8 or any(c.isspace() for c in new):
        raise Problem("Paste the whole key from your ElevenLabs account (Developers, API keys).")
    try:
        with _http() as web:
            r = web.get("/v1/user", headers={"xi-api-key": new})
        if r.status_code == 401:
            raise Problem("ElevenLabs did not accept that key. Check that you copied all of it.")
    except httpx.HTTPError:
        pass  # offline: kept anyway
    secretfile.write_private(_file(), json.dumps({"key": new}).encode("utf-8"))


def remove_key():
    _file().unlink(missing_ok=True)


def _wav(audio: np.ndarray) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(np.asarray(audio, dtype="<i2").tobytes())
    return out.getvalue()


def _words(result: dict) -> list:
    """[{'w': word, 's': start, 'e': end}, ...] from what ElevenLabs sent back, like the other speech writers."""
    out = []
    for w in result.get("words") or []:
        text = str(w.get("text") or "").strip()
        if w.get("type", "word") != "word" or not text:
            continue
        try:
            s, e = float(w["start"]), float(w["end"])
        except (KeyError, TypeError, ValueError):
            continue
        out.append({"w": text, "s": round(s, 2), "e": round(max(e, s + 0.08), 2)})
    for i, w in enumerate(out[:-1]):  # a word never runs into the next one
        w["e"] = round(min(w["e"], max(out[i + 1]["s"], w["s"] + 0.08)), 2)
    return out


class Writer:
    """Writes a transcript through ElevenLabs: (audio, on_progress) -> words. After it has run, `detected` holds the
    language that was heard, as a two-letter code (empty when ElevenLabs did not say)."""

    def __init__(self):
        self.detected = ""

    def __call__(self, audio, on_progress=None) -> list:
        if not len(audio):
            return []
        k = key()
        if not k:
            raise RuntimeError("Add your ElevenLabs key under Settings, Speech first.")
        body = _wav(audio)
        if on_progress:
            on_progress(0.05)
        last = ""
        for attempt in range(RETRIES + 1):
            try:
                with _http() as web:
                    r = web.post(
                        "/v1/speech-to-text",
                        headers={"xi-api-key": k},
                        data={"model_id": MODEL, "timestamps_granularity": "word", "tag_audio_events": "false", "diarize": "false"},
                        files={"file": ("audio.wav", body, "audio/wav")},
                    )
            except httpx.HTTPError as e:
                last = f"Could not reach ElevenLabs. Check your connection. ({type(e).__name__})"
                if attempt < RETRIES:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise RuntimeError(last) from e
            if r.status_code == 200:
                break
            last = _explain(r)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < RETRIES:
                time.sleep(3 * (attempt + 1))
                continue
            logs.emit("eleven.failed", "warning", msg="ElevenLabs refused a transcript.", status=r.status_code)
            raise RuntimeError(last)
        result = r.json()
        code = str(result.get("language_code") or "").lower()
        self.detected = CODES.get(code, code if len(code) == 2 else "")
        if on_progress:
            on_progress(1.0)
        return _words(result)
