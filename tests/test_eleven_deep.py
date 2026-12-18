"""Writing a video's words with ElevenLabs: keeping the key, asking for a transcript, reading the answer, and how it fits
in with the other speech choices. The network is replaced (nothing is sent anywhere) and no model is needed."""

import io
import os
import shutil
import stat
import sys
import tempfile
import wave

os.environ["RONBCLIPS_DATA"] = tempfile.mkdtemp(prefix="pc-eleven-")
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_PUBLIC_URL="http://127.0.0.1:8765",
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_WHISPER_DEVICE="cpu",
)
os.environ.pop("RONBCLIPS_ELEVENLABS_KEY", None)
os.environ.pop("RONBCLIPS_ELEVENLABS_KEY_FILE", None)
sys.path.insert(0, ".")
import httpx  # noqa: E402
import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from studio import config, db, eleven, server, speech  # noqa: E402

db.init()
fails = []


def check(name, got, expected=True):
    ok = expected(got) if callable(expected) else got == expected
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    if not ok:
        fails.append(name)


# ---- a pretend ElevenLabs
seen = []
plan = {"user": 200, "stt": [200], "stt_body": {}}


def handler(request: httpx.Request) -> httpx.Response:
    seen.append(request)
    if request.url.path == "/v1/user":
        if plan["user"] == "offline":
            raise httpx.ConnectError("no network")
        return httpx.Response(plan["user"], json={})
    if request.url.path == "/v1/speech-to-text":
        code = plan["stt"].pop(0) if len(plan["stt"]) > 1 else plan["stt"][0]
        if code == 200:
            return httpx.Response(200, json=plan["stt_body"])
        return httpx.Response(code, json={"detail": {"message": plan.get("why", "")}})
    return httpx.Response(404, json={})


eleven._http = lambda: httpx.Client(base_url=eleven.API, transport=httpx.MockTransport(handler))
eleven.time.sleep = lambda s: None

# ---- the key
check("no key at first", eleven.ready(), False)
check("...and the page says so", eleven.public(), {"ready": False, "hint": "", "from_env": False})


def refused(fn, *a):
    try:
        fn(*a)
        return ""
    except eleven.Problem as e:
        return str(e)


check("a key that is too short is refused", "whole key" in refused(eleven.save_key, "abc"))
check("a key with spaces in it is refused", "whole key" in refused(eleven.save_key, "sk_one two three"))
plan["user"] = 401
check("a key ElevenLabs says is wrong is refused", "did not accept" in refused(eleven.save_key, "sk_wrongwrongwrong"))
check("...and is not kept", eleven.ready(), False)
plan["user"] = "offline"
eleven.save_key("sk_offlinekeyvalue1234")
check("with no network the key is kept anyway", eleven.key(), "sk_offlinekeyvalue1234")
plan["user"] = 403  # a key limited to some features
eleven.save_key("sk_limitedkeyvalue5678")
check("a key limited to some features is kept", eleven.key(), "sk_limitedkeyvalue5678")
mode = stat.S_IMODE(os.stat(eleven._file()).st_mode)
check("the key file is private to the owner", mode & 0o077, 0)
check("the page shows only its last four letters", eleven.public(), {"ready": True, "hint": "5678", "from_env": False})
check("the key is sent as ElevenLabs asks", seen[-1].headers.get("xi-api-key"), "sk_limitedkeyvalue5678")

# ---- asking for a transcript
SR = 16000
audio = (np.sin(np.arange(SR * 2) / 20) * 8000).astype(np.int16)
plan["stt_body"] = {
    "language_code": "hin",
    "text": "namaste duniya",
    "words": [
        {"text": "namaste", "start": 0.12, "end": 0.55, "type": "word"},
        {"text": " ", "start": 0.55, "end": 0.6, "type": "spacing"},
        {"text": "(laughs)", "start": 0.6, "end": 0.9, "type": "audio_event"},
        {"text": "duniya", "start": 0.6, "end": 0.58, "type": "word"},  # an end before its start: still a real word
        {"text": "", "start": 1.0, "end": 1.1, "type": "word"},
    ],
}
seen.clear()
steps = []
w = eleven.Writer()
words = w(audio, steps.append)
check("only spoken words are kept, with their times", [(x["w"], x["s"]) for x in words], [("namaste", 0.12), ("duniya", 0.6)])
check("a word never ends before it starts", all(x["e"] > x["s"] for x in words))
check("a word never runs into the next one", words[0]["e"] <= words[1]["s"])
check("the language that was heard is remembered, as two letters", w.detected, "hi")
check("progress is reported to the end", steps[-1], 1.0)
req = seen[-1]
body = req.read()
check("one request, to the speech to text address", (len(seen), req.url.path), (1, "/v1/speech-to-text"))
check("the Scribe model is asked for, with word times", b"scribe_v2" in body and b"timestamps_granularity" in body)
check("no audio events and no speaker labels are asked for", b"tag_audio_events" in body and b"diarize" in body)
check("the language is left for ElevenLabs to work out", b"language_code" not in body)
start = body.index(b"RIFF")
sent = wave.open(io.BytesIO(body[start : body.index(b"\r\n--", start)]))
check(
    "the sound is sent as 16 kHz mono sound of the right length",
    (sent.getframerate(), sent.getnchannels(), sent.getnframes()),
    (SR, 1, len(audio)),
)
seen.clear()
check("silence in, nothing out, nothing sent", (eleven.Writer()(np.zeros(0, dtype=np.int16)), len(seen)), ([], 0))

plan["stt_body"] = {"language_code": "eng", "words": []}
w = eleven.Writer()
check("a video with no speech gives no words", w(audio), [])
check("English is heard as en", w.detected, "en")
plan["stt_body"] = {"language_code": "xx-unknown", "words": []}
w = eleven.Writer()
w(audio)
check("a language it does not know is left empty", w.detected, "")

plan["stt_body"] = {"language_code": "eng", "words": [{"text": "hi", "start": 0.0, "end": 0.2, "type": "word"}]}
plan["stt"] = [429, 503, 200]
seen.clear()
check("a busy moment is tried again", [x["w"] for x in eleven.Writer()(audio)], ["hi"])
check("...three times in all", len(seen), 3)


def failing(code, why=""):
    plan["stt"], plan["why"] = [code], why
    try:
        eleven.Writer()(audio)
        return ""
    except RuntimeError as e:
        return str(e)


check("a wrong key says so", "did not accept the key" in failing(401))
check("no credits says so", "out of credits" in failing(402))
check("a quota message says so too", "out of credits" in failing(400, "This request exceeds your quota of 10000"))
check("a limit says to wait", "busy" in failing(429))
check("anything else carries ElevenLabs's own words", "bad file" in failing(422, "bad file"))
plan["why"] = ""
plan["stt"] = [200]
eleven.remove_key()
check("without a key it asks for one", "Settings, Speech" in str(failing(200)))

# ---- as one of the speech choices
ids = lambda: [c["id"] for c in speech.choices()]  # noqa: E731
check("not offered without a key", "eleven" in ids(), False)
check("...and not accepted as a language", speech.known("eleven"), False)
check("...a video asking for it gets the usual language", speech.pick("eleven"), speech.default())
try:
    speech.get_ready("eleven")
    said = ""
except RuntimeError as e:
    said = str(e)
check("getting ready without a key says what to do", "ElevenLabs key" in said)
plan["user"] = 200
eleven.save_key("sk_goodkeyvalue123456")
check("offered once there is a key", "eleven" in ids())
row = next(c for c in speech.choices() if c["id"] == "eleven")
check("...ready, named for what it is", (row["ready"], "ElevenLabs" in row["label"]), (True, True))
check("...and accepted", speech.known("eleven"), True)
check("...and picked when asked for", speech.pick("eleven"), "eleven")
speech.get_ready("eleven")  # nothing to download
check("it needs nothing downloaded", True)
check("YouTube's own transcript never stands in for it", speech.matches("eleven", "en"), False)
check("its language is not known until it has listened", speech.lang_of("eleven"), "")
w = speech.writer("eleven")
check("the writer for it is the ElevenLabs one", isinstance(w, eleven.Writer))
check("before it has listened, nothing was heard", speech.heard(w, "eleven"), "")
w.detected = "ne"
check("after it has listened, what it heard decides", speech.heard(w, "eleven"), "ne")
check("other choices keep their own language", (speech.heard(lambda a, p=None: [], "en"), speech.lang_of("ne")), ("en", "ne"))
check("the Speech page tells about it", speech.public()["eleven"]["ready"], True)

# ---- the routes
c = TestClient(server.app, base_url="http://127.0.0.1:8765", follow_redirects=False)
H = {"Origin": "http://127.0.0.1:8765"}
eleven.remove_key()
r = c.put("/api/speech/elevenlabs", json={"key": "short"}, headers=H)
check("a bad key is a plain 400", (r.status_code, "whole key" in r.text), (400, True))
r = c.put("/api/speech/elevenlabs", json={"key": "sk_routekeyvalue0000"}, headers=H)
check(
    "a good key is saved",
    (r.status_code, r.json()["eleven"]["ready"], "eleven" in [x["id"] for x in r.json()["choices"]]),
    (200, True, True),
)
check("the key itself is never sent back", "sk_routekeyvalue0000" in r.text, False)
r = c.get("/api/speech", headers=H)
check("the page can read it", r.json()["eleven"]["hint"], "0000")
r = c.delete("/api/speech/elevenlabs", headers=H)
check("removing it works", (r.status_code, r.json()["eleven"]["ready"]), (200, False))

# ---- a key from .env
os.environ["RONBCLIPS_ELEVENLABS_KEY"] = "sk_fromenvvalue9999"
config._kept.clear()
check(
    "a key from .env counts, and is marked so", (eleven.ready(), eleven.public()["from_env"], eleven.public()["hint"]), (True, True, "9999")
)
eleven.save_key("sk_savedoverenv12345")
check("a key saved from the page wins over .env", (eleven.key(), eleven.public()["from_env"]), ("sk_savedoverenv12345", False))
eleven.remove_key()
check("removing it falls back to .env", eleven.key(), "sk_fromenvvalue9999")

print("ALL PASSED" if not fails else f"{len(fails)} failed")
db.engine.dispose()
shutil.rmtree(os.environ["RONBCLIPS_DATA"], ignore_errors=True)
sys.exit(1 if fails else 0)
