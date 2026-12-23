"""Speech in Nepali and other languages: the choices, downloading a model, and reading what a model writes. The network
is replaced and no model is needed, so nothing is downloaded."""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["RONBCLIPS_DATA"] = tempfile.mkdtemp(prefix="pc-speech-")
os.environ.update(DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""), RONBCLIPS_ACCOUNTS="0", RONBCLIPS_WHISPER_DEVICE="cpu")
sys.path.insert(0, ".")
import httpx  # noqa: E402
import numpy as np  # noqa: E402

from studio import auth, ctx, db, jobs, speech, whisper  # noqa: E402

db.init()
fails = []


def check(name, got, want=True):
    ok = want(got) if callable(want) else got == want
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    ok or fails.append(name)


def refused(fn, *args):
    try:
        fn(*args)
        return ""
    except (ValueError, RuntimeError) as e:
        return str(e)


# ---- what a model writes
Z = 1000  # the number of the "0.00 seconds" mark in these tests; each step is 0.02 s
check("a whole answer is kept whole", whisper._finished_part([Z, 1, 2, Z + 500], Z, 25.0), ([Z, 1, 2, Z + 500], 10.0))
check(
    "an answer that stops part way is kept up to its last whole sentence",
    whisper._finished_part([Z, 1, Z + 100, Z + 100, 2, Z + 300, Z + 300, 3], Z, 25.0),
    ([Z, 1, Z + 100, Z + 100, 2, Z + 300], 6.0),
)
check("an answer with no time marks covers all the sound", whisper._finished_part([1, 2, 3], Z, 12.5), ([1, 2, 3], 12.5))
check("a mark past the end of the sound is brought back", whisper._finished_part([Z, 1, Z + 1500], Z, 8.0)[1], 8.0)


def w(text, s, e):
    return {"w": text, "s": s, "e": e}


def said(*words):
    return [x["w"] for x in whisper.tidy(list(words))]


check("20 ,000 is one number", said(w("20", 1, 1.3), w(",000", 1.3, 1.6)), ["20,000"])
check("0 .07 is one number", said(w("0", 1, 1.3), w(".07", 1.3, 1.6)), ["0.07"])
check("a full stop joins its word", said(w("हुन्छ", 1, 1.3), w("।", 1.3, 1.4)), ["हुन्छ।"])
check("two numbers stay two", said(w("10", 1, 1.3), w("20", 1.3, 1.6)), ["10", "20"])
check("empty words go", said(w(" ", 1, 1.3), w("a", 1.3, 1.6)), ["a"])

folder = Path(tempfile.mkdtemp(prefix="pc-model-"))
spelled = {b: c for c, b in whisper._bytes_of().items()}
pieces = [" न", "े", "पाल", " GPS", "।", "अब"]
tokens = ["".join(spelled[b] for b in p.encode()) for p in pieces]
half = "".join(spelled[b] for b in "क".encode())  # one letter cut across two tokens
tokens += [spelled[ord(" ")] + half[:1], half[1:]]
specials = ["<|endoftext|>", "<|startoftranscript|>", "<|ne|>", "<|transcribe|>", "<|0.00|>"]
(folder / "vocabulary.json").write_text(json.dumps(tokens + specials), encoding="utf-8")
voc = whisper._Vocabulary(folder)
check("the way back to bytes covers every byte", sorted(whisper._bytes_of().values()), list(range(256)))
check("tokens become words, a letter cut in two included", [x[0] for x in voc.split(list(range(8)), True)], ["नेपाल", "GPS।", "अब", "क"])
check("every token is in one word", [t for _, g in voc.split(list(range(8)), True) for t in g], list(range(8)))

mel = whisper._features(np.sin(np.arange(16000) * 2 * np.pi * 440 / 16000).astype(np.float32), 80)
check("the sound becomes 30 seconds of 80 bands", (mel.shape, mel.dtype.name), ((80, 3000), "float32"))
check("a low note shows low in the picture", int(mel[:, 50].argmax()), lambda b: 5 <= b <= 25)
check("the silence after it is quiet", float(mel[:, 2000].max()) < float(mel[:, 50].max()))

# ---- a long sound is heard in stretches, several at once on a graphics card, and put back in order
sr = whisper.SR
long = (np.random.default_rng(1).normal(0, 3000, 200 * sr)).astype(np.int16)
check("short sound is heard from start to end", len(whisper._stretches(long[: 80 * sr], 4)), 1)
parts = whisper._stretches(long, 2)
check(
    "long sound is parted, with nothing lost",
    ([p.pos for p in parts][0], parts[-1].end, parts[0].end == parts[1].pos),
    (0, len(long), True),
)
at_once, on = [], {"device": "cuda", "full": 4}


def pretend_hear(sounds, lang):
    if len(sounds) > on["full"] or (not on["full"] and on["device"] == "cuda"):
        raise RuntimeError("CUDA failed with error out of memory")
    at_once.append(len(sounds))
    return [([{"w": "x", "s": 0.0, "e": 0.5}], len(s) / sr) for s in sounds]


def pretend_load(where):
    whisper._loaded.update(path=str(where), device=on["device"], batch=2 if on["device"] == "cuda" else 1)


real = whisper._hear, whisper._load
whisper._hear, whisper._load = pretend_hear, pretend_load
got = whisper.transcribe_with(Path("m"), "en", long)
check("two are heard at once", max(at_once), 2)
check("the words come back in order", [x["s"] for x in got] == sorted(x["s"] for x in got) and len(got) >= 6)
at_once.clear()
on["full"] = 1
check("a card without room for two does one at a time", (len(whisper.transcribe_with(Path("m"), "en", long)), max(at_once)), (len(got), 1))
at_once.clear()
on["full"] = 0


def to_processor(where):
    on.update(device="cpu", full=9) if whisper._card_failed else None
    pretend_load(where)


whisper._load = to_processor
check("a card that cannot do even one hands over to the processor", len(whisper.transcribe_with(Path("m"), "en", long)), len(got))
check("which does one at a time", max(at_once), 1)
whisper._hear, whisper._load, whisper._card_failed = *real, False
whisper.unload()

# ---- is this folder a model?
check("a missing folder is explained", refused(whisper.check_folder, folder / "no"), lambda t: "isn't there" in t)
check("a folder with no model is explained", refused(whisper.check_folder, folder), lambda t: "model.bin" in t)
(folder / "model.safetensors").write_text("x")
check("a model in the other format is explained", refused(whisper.check_folder, folder), lambda t: "converted" in t)
(folder / "model.bin").write_text("x")
(folder / "config.json").write_text("{}")
check("a whole model is fine", refused(whisper.check_folder, folder), "")

# ---- Hugging Face, pretended
COMMIT = "a" * 40
BIG = os.urandom(300_000)
files = {"model.bin": BIG, "config.json": b"{}", "vocabulary.json": b"[]", "danger.py": b"print()"}
hub: dict = {"sha": hashlib.sha256(BIG).hexdigest(), "asked": [], "status": 200, "gated": False, "cut": False, "files": files}


def answer(request):
    path = request.url.path
    hub["asked"].append((path, request.headers.get("range", "")))
    if hub["status"] != 200:
        return httpx.Response(hub["status"])
    if "/tree/" in path:
        return httpx.Response(
            200,
            json=[
                {"type": "file", "path": n, "size": len(d), **({"lfs": {"oid": hub["sha"]}} if n == "model.bin" else {})}
                for n, d in hub["files"].items()
            ],
        )
    if path.startswith("/api/models/"):
        return httpx.Response(200, json={"sha": COMMIT, "gated": hub["gated"]})
    data = hub["files"][path.rsplit("/", 1)[1]]
    if at := request.headers.get("range"):
        return httpx.Response(206, content=data[int(at[6:-1]) :])
    return httpx.Response(200, content=data[:100_000] if hub["cut"] and len(data) > 100_000 else data)


real_client = httpx.Client
speech.httpx.Client = lambda **k: real_client(transport=httpx.MockTransport(answer), **k)
speech.start_download = lambda mid: None  # the downloads here are waited for, not left to run

check(
    "English and Nepali are there from the start",
    [(c["id"], c["ready"]) for c in speech.choices()],
    [("en", False), ("ne", False), ("auto", False)],
)
check("English is the usual language", (speech.default(), speech.pick(""), speech.pick("gone")), ("en", "en", "en"))
check("a language that is not set up is refused", "isn't set up" in refused(jobs.clean_options, {"language": "hi"}))
check("Nepali can be asked for", jobs.clean_options({"language": "ne", "pick": "me"}), {"language": "ne", "pick": "me"})
check("the choice of clips is the app's unless asked", jobs.clean_options({"pick": "anything"})["pick"], "")

check("a wrong name is explained", refused(speech.add, "hi", "not a model"), lambda t: "owner/model-name" in t)
check("a made-up language is refused", refused(speech.add, "xx", "a/b"), lambda t: "language" in t)
hub["status"] = 404
check("a model that is not there is explained", refused(speech.add, "hi", "owner/none"), lambda t: "no public model" in t)
hub.update(status=200, gated="auto")
check("a model that needs a sign-in is explained", refused(speech.add, "hi", "owner/gated"), lambda t: "sign in" in t)
hub.update(gated=False, files={"pytorch_model.bin": b"x", "config.json": b"{}"})
check("the wrong kind of model is explained", refused(speech.add, "hi", "owner/other"), lambda t: "faster-whisper" in t)
hub["files"] = files
m = speech.add("hi", "https://huggingface.co/owner/hindi-ct2/tree/main")
check("a model can be added by its page's address", (m["repo"], m["lang"], m["name"]), ("owner/hindi-ct2", "hi", "hindi-ct2"))
check("adding it twice keeps one", speech.add("hi", "owner/hindi-ct2")["id"], m["id"])
check(
    "it is offered as a language, not ready yet",
    speech.choices()[-1],
    {"id": m["id"], "label": "Hindi · hindi-ct2", "lang": "hi", "ready": False},
)
check(
    "its language decides the captions",
    (speech.lang_of(m["id"]), speech.matches(m["id"], "hi-IN"), speech.matches(m["id"], "en")),
    ("hi", True, False),
)

hub["cut"] = True
check("a cut-off download is explained", "carry on" in refused(speech.download, m))
check("the half is kept", (speech.folder(m) / "model.bin.part").stat().st_size, 100_000)
check("half a model is not a model", speech.downloaded(m), False)
hub["cut"] = False
speech.download(m)
check("the next try carries on from there", hub["asked"][-1], (f"/owner/hindi-ct2/resolve/{COMMIT}/model.bin", "bytes=100000-"))
check("the whole model is there", (speech.folder(m) / "model.bin").read_bytes() == BIG and speech.downloaded(m))
check("nothing but the model's own files is fetched", (speech.folder(m) / "danger.py").exists(), False)

bad = speech.add("ta", "owner/tamil-ct2")
hub["sha"] = "0" * 64
check(
    "a damaged download is thrown away",
    (refused(speech.download, bad) != "", (speech.folder(bad) / "model.bin.part").exists()),
    (True, False),
)
check("the Nepali model has to be the known one", "isn't the one" in refused(speech.download, speech._neptrans()))
speech.remove(bad["id"])

own = speech.add("ur", str(folder), "Mine")
check("a folder of one's own works", (speech.folder(own), own["name"], speech.downloaded(own)), (folder, "Mine", True))
speech.set_default(own["id"])
check("the usual language can be changed", speech.default(), own["id"])
check("a usual language that is not there is refused", "list" in refused(speech.set_default, "nope"))
speech.remove(own["id"])
check("removing it leaves the folder alone", (folder / "model.bin").is_file())
check("and goes back to English", speech.default(), "en")
where = speech.folder(m)
speech.remove(m["id"])
check("removing a downloaded one deletes it", where.exists(), False)
check("a video in a language that was removed is explained", "removed" in refused(speech.writer, m["id"]))
check("only English and Nepali are left", [c["id"] for c in speech.choices()], ["en", "ne", "auto"])

# ---- which model writes what
told, heard, may_give_up = [], [], []
whisper_write, speech.whisper.transcribe_with = (
    speech.whisper.transcribe_with,
    lambda folder, lang, audio, p=None, optional=False: (may_give_up.append(optional), heard.append((folder.name, lang))) and [],
)
fast, speech.transcribe.transcribe = speech.transcribe.transcribe, lambda audio, p=None: heard.append(("fast", "en")) or []
ready, speech.transcribe.model_ready = speech.transcribe.model_ready, lambda: True


def wrote(writer):
    heard.clear()
    writer(None)
    return heard[0]


hub["status"] = 503
speech.get_ready("en", told.append)
check("English still works when the accurate model can't be fetched", wrote(speech.writer("en")), ("fast", "en"))
check("Nepali says so instead", "couldn't download the speech model" in refused(speech.get_ready, "ne"))
os.environ["RONBCLIPS_FETCH_MODEL"] = "0"
hub["asked"].clear()
speech.get_ready("en")
check("nothing is fetched when asked not to", hub["asked"], [])
os.environ.pop("RONBCLIPS_FETCH_MODEL")
hub["status"] = 200
hub["sha"], speech.NEPTRANS_SHA256 = hashlib.sha256(BIG).hexdigest(), hashlib.sha256(BIG).hexdigest()
speech.get_ready("en", told.append)
check("an English video downloads the accurate model", [c["ready"] for c in speech.choices()], [True, True, True])
check("and says how far it is", any("%" in t for t in told))
name = speech.folder(speech._neptrans()).name
check("English videos use it", wrote(speech.writer("en")), (name, "en"))
check("Nepali videos use it", wrote(speech.writer("ne")), (name, "ne"))
check("so do clips found with YouTube's own words", wrote(speech.writer_again("en", "en-US")), (name, "en"))
check("in the language YouTube says", wrote(speech.writer_again("auto", "ne")), (name, "ne"))
check("only that work may give up when memory is full", may_give_up[-4:], [False, False, True, True])
check("a language with no model keeps YouTube's words", speech.writer_again("en", "fr"), None)
speech.transcribe.REMOTE = "http://10.0.0.2:9000"
check("a speech machine somebody set up still does English", wrote(speech.writer("en")), ("fast", "en"))
speech.transcribe.REMOTE = ""
speech.whisper.transcribe_with, speech.transcribe.transcribe, speech.transcribe.model_ready = whisper_write, fast, ready

# ---- choosing clips by hand
user = auth.local_user()
with ctx.as_user(user.id):
    job = jobs.create({"type": "file", "path": "", "name": "talk.mp4"}, {"language": "ne", "pick": "me"}, enqueue=False)
    check("a video still being worked on takes no clips", "still being" in refused(jobs.add_clip, job["id"], 1, 20))
    job.update(status="done", duration=60.0, title="Talk", uploader="")
    jobs.write_words(job, [w("एक", 9.6, 10.4), w("दुई", 12.0, 12.5), w("तीन", 29.8, 30.6)])
    c = jobs.add_clip(job["id"], 10, 30, hook="H" * 90, title="T", hashtags=["#nepal"])
    check("a clip never starts or ends inside a word", (c["start"], c["end"]), (9.6, 30.6))
    check("it is queued, and kept with the video", (c["id"], c["status"], len(job["clips"]), len(c["hook"])), ("clip01", "queued", 1, 60))
    check("the next one gets its own name", jobs.add_clip(job["id"], 40, 900)["id"], "clip02")
    check("a clip ends where the video does", job["clips"][1]["end"], 60.0)
    check("too short is refused", "3 to 180" in refused(jobs.add_clip, job["id"], 40, 41))
    check("nonsense times are refused", "valid" in refused(jobs.add_clip, job["id"], float("nan"), 41))
    jobs.set_captions(job["id"], "clip01", [{"start": 9.6, "end": 12, "text": "Ek\x07 dui"}])
    check("captions can be put in by hand", [x["w"] for x in c["fixed_words"]], ["Ek", "dui"])
    check("and are used as they are", [x["w"] for x in jobs._caption_words(job, c, [], 0)], ["Ek", "dui"])
    check(
        "captions outside the clip are refused",
        "inside the clip" in refused(jobs.set_captions, job["id"], "clip01", [{"start": 50, "end": 55, "text": "x"}]),
    )

print("\n" + ("ALL PASSED" if not fails else f"{len(fails)} failed"))
sys.exit(1 if fails else 0)
