"""Computers with little memory: heavy things take turns, the speech model's memory is given back, and a clip is still
made when there is no room for the model. The memory readings are pretended: nothing here fills the memory."""

import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["RONBCLIPS_DATA"] = tempfile.mkdtemp(prefix="pc-memory-")
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_WHISPER_DEVICE="cpu",
)
sys.path.insert(0, ".")
import numpy as np  # noqa: E402

from studio import auth, ctx, db, halt, jobs, load, speech, whisper  # noqa: E402

db.init()
owner = auth.local_user()
fails = []


def check(name, got, expected=True):
    ok = expected(got) if callable(expected) else got == expected
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    if not ok:
        fails.append(name)


def until(ready, seconds=10.0):
    end = time.time() + seconds
    while time.time() < end:
        if ready():
            return True
        time.sleep(0.02)
    return False


total, free = load._memory_gb()
check("the memory of this computer can be read", total > 1 and 0 < free <= max(total, 99))
memory = {"now": (32.0, 20.0)}
load._memory_gb = lambda: memory["now"]

# ---- when things take turns
for now, want in (((32.0, 20.0), False), ((8.2, 6.0), True), ((32.0, 2.0), True), ((38.7, 99.0), False), ((8.6, 99.0), True)):
    memory["now"] = now
    check(f"{now[0]:g} GB with {now[1]:g} free: one thing at a time is {want}", load.low_memory(), want)
memory["now"] = (8.0, 1.0)
for by_hand, want in (("0", False), ("1", True)):
    load.LOW_MEMORY = by_hand
    check(f"RONBCLIPS_LOW_MEMORY={by_hand} decides by hand", load.low_memory(), want)
load.LOW_MEMORY = "auto"


def most_at_once(clips=4):
    """How many clips are ever made at the same time."""
    now, most, done = set(), [0], []

    def one(n):
        with load.turn(n):
            now.add(n)
            most[0] = max(most[0], len(now))
            time.sleep(0.05)
            now.discard(n)
            done.append(n)

    threads = [threading.Thread(target=one, args=(n,)) for n in range(clips)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    return most[0], len(done)


check("with little memory, one clip is made at a time, and all are made", most_at_once(), (1, 4))
memory["now"] = (32.0, 20.0)
check("with plenty, several are made at once", most_at_once(), lambda r: r[0] > 1 and r[1] == 4)

memory["now"] = (8.0, 3.0)
stuck, let_go = threading.Event(), threading.Event()


def hang():
    with load.turn("stuck", longest=1.5):
        stuck.set()
        let_go.wait(20)


threading.Thread(target=hang, daemon=True).start()
stuck.wait(5)
gone = {"now": False}
left = []


def deleted_while_waiting():
    try:
        with halt.watching(lambda: gone["now"]), load.turn("waiting"):
            left.append("made")
    except halt.Stopped:
        left.append("stopped")


w = threading.Thread(target=deleted_while_waiting)
w.start()
time.sleep(0.2)
gone["now"] = True
w.join(5)
check("a clip deleted while it waits for its turn stops waiting", left, ["stopped"])
check("a clip that hangs does not keep its turn for ever", most_at_once(2), (1, 2))
let_go.set()

order = []


def work(name, **how):
    with load.turn(name, **how):
        order.append(name)
        time.sleep(0.3)


line = [threading.Thread(target=work, args=("clip 1",)), threading.Thread(target=work, args=("next part",), kwargs={"after_clips": True})]
line.append(threading.Thread(target=work, args=("clip 2",)))
for x in line:
    x.start()
    time.sleep(0.08)
for x in line:
    x.join(10)
check("clips that wait go before the transcript of the next part", order, ["clip 1", "clip 2", "next part"])

# ---- waiting for room
memory["now"] = (8.0, 1.0)
threading.Timer(0.4, lambda: memory.update(now=(8.0, 3.0))).start()
check("waiting ends when there is room", load.wait_for_room(2.5, 10))
memory["now"] = (8.0, 1.0)
t0 = time.time()
check("and gives up after its time", (load.wait_for_room(2.5, 0.6), time.time() - t0 < 5), (False, True))


# ---- the speech model
class Model:
    is_multilingual = True


loads = []


def pretend_load(folder):
    if whisper._loaded["model"] is None:
        loads.append(str(folder))
        whisper._loaded.update(path=str(folder), model=Model(), vocabulary=None, device="cpu", batch=1)
    return whisper._loaded["model"]


whisper._load = pretend_load
whisper._hear_safely = lambda folder, sounds, lang: [([{"w": "word", "s": 0.0, "e": 0.5}], len(s) / whisper.SR) for s in sounds]
whisper.ROOM_WAIT, whisper.IDLE_SECONDS_LOW = 0.3, 0.2
sound = (np.random.default_rng(0).normal(0, 0.1, 16000 * 5) * 32767).astype(np.int16)
where = Path("model")

memory["now"] = (8.0, 1.0)
try:
    whisper.transcribe_with(where, "ne", sound, optional=True)
    said = "went on"
except whisper.NoRoom:
    said = "no room"
check("work that can be done another way does not load the model without room", (said, loads), ("no room", []))
check(
    "a transcript that has to be written is written anyway", (len(whisper.transcribe_with(where, "ne", sound)) > 0, len(loads)), (True, 1)
)
check("with little memory the model's memory is given back at once", until(lambda: whisper._loaded["model"] is None, 5))
memory["now"] = (32.0, 20.0)
whisper.transcribe_with(where, "ne", sound)
time.sleep(0.5)
check("with plenty the model stays ready for the next clip", whisper._loaded["model"] is not None)

with whisper._use:  # at work on something else when the timer rings
    t = threading.Thread(target=whisper._unload_if_idle)
    t.start()
    t.join(3)
    check("the timer never waits to unload a model that is at work", (t.is_alive(), whisper._loaded["model"] is not None), (False, True))
whisper._unload_if_idle()
check("and unloads one that is not", whisper._loaded["model"], None)

# ---- a clip is still made, with YouTube's words, and the person is told once
speech._find = lambda choice: {"lang": "ne"} if choice else None
speech.folder = lambda model: where
speech.downloaded = lambda model: True
speech.get_ready = lambda *_a: None
work_out = []
speech.work_out = lambda audio: work_out.append(1) or "ne"
jobs.media.load_audio = lambda p: np.zeros(16000 * 60, dtype=np.int16)
jobs.media.extract_audio = lambda *_a: Path(_a[1]).write_bytes(b"")
jobs.media.probe = lambda p: {"width": 640, "height": 360, "duration": 60.0}
jobs.media.info = lambda url: {"title": "V", "uploader": "U", "duration": 60.0, "is_live": False, "kind": "video", "thumbnail": ""}
jobs.media.save_thumb = lambda *_a, **_k: False
asked = []
jobs.media.youtube_words = lambda url: asked.append(url)


def pretend_video(url, d, *_a):
    (Path(d) / "source.mp4").write_bytes(b"x")
    return Path(d) / "source.mp4"


jobs.media.download = pretend_video
jobs.media.download_audio = lambda url, d, tell=None: pretend_video(url, d).with_name("a.m4a").parent / "a.m4a"
drawn, status_then = [], []


def draw(src, out, name, clip, words, w, h):
    drawn.append([x["w"] for x in words])
    out.mkdir(exist_ok=True)
    return {"file": f"{name}.mp4", "cover": f"{name}.jpg", "layout": "blur"}


jobs.render.render_clip = draw
jobs.brain.english_captions = lambda raw, *_a, **_k: raw
real_with = whisper.transcribe_with


def listening(*a, **k):
    status_then.append([c["status"] for c in job["clips"]])
    return real_with(*a, **k)


whisper.transcribe_with = listening
with ctx.as_user(owner.id):
    job = jobs.create(
        {"type": "url", "url": "https://www.youtube.com/watch?v=abcdefghijk", "name": "v"}, {"language": "auto"}, enqueue=False
    )
    (Path(job["dir"]) / "words.json").write_text(
        jobs.json.dumps([{"w": f"yt{i}", "s": i * 1.0, "e": i + 0.5} for i in range(50)]), encoding="utf-8"
    )
    base = {"score": 5, "hook": "H", "title": "T", "description": "", "hashtags": [], "style": "clean", "layout": "blur", "captions": True}
    job["clips"] = [
        jobs.Clip.model_validate({**base, "id": f"clip0{n}", "start": n * 5, "end": n * 5 + 8, "status": "queued", "version": 0})
        for n in (1, 2)
    ]
    job.update(resume=True, done_blocks=1, transcript_from="youtube", lang="ne", duration=60.0, title="V", uploader="U")
    memory["now"] = (8.0, 1.0)
    jobs._run_job(job)
    check("without room for the model the clips are still made", [c["status"] for c in job["clips"]], ["done", "done"])
    check("with YouTube's words", all(words and words[0].startswith("yt") for words in drawn))
    with db.engine.connect() as c:
        rows = c.execute(db.notices.select()).fetchall()
    check("and the person is told once", sum("YouTube" in str(r) for r in rows), 1)
    check("while its captions are written, a clip is shown as being made and the next as waiting", status_then[0], ["rendering", "queued"])
    check("after a restart the language is not worked out again, and YouTube is not asked again", (work_out, asked), ([], []))

print("ALL PASSED" if not fails else f"{len(fails)} failed")
whisper.unload()
db.engine.dispose()
shutil.rmtree(os.environ["RONBCLIPS_DATA"], ignore_errors=True)
sys.exit(1 if fails else 0)
