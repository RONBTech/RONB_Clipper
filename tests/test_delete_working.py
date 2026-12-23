"""Deleting a clip or a video while it is waiting or being made: the work really stops, its files go, and nothing that
was deleted is shown or posted. Uses the real worker and real ffmpeg, with its own empty data folder."""

import atexit
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["RONBCLIPS_DATA"] = tempfile.mkdtemp(prefix="pc-delwork-")
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_PUBLIC_URL="http://127.0.0.1:8765",
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_JOB_WORKERS="1",
)
sys.path.insert(0, ".")
from fastapi.testclient import TestClient  # noqa: E402

from studio import auth, ctx, db, halt, jobs, quality, server  # noqa: E402

atexit.register(shutil.rmtree, os.environ["RONBCLIPS_DATA"], ignore_errors=True)
db.init()
fails = []
BASE = "http://127.0.0.1:8765"
c = TestClient(server.app, base_url=BASE, follow_redirects=False)
owner = auth.local_user()


def check(name, got, expected=True):
    ok = expected(got) if callable(expected) else got == expected
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    if not ok:
        fails.append(name)


def until(ready, seconds=30.0):
    end = time.time() + seconds
    while time.time() < end:
        if ready():
            return True
        time.sleep(0.05)
    return False


# ---- a program ends when its work is no longer wanted
flag = threading.Event()
threading.Timer(0.5, flag.set).start()
t0 = time.time()
try:
    with halt.watching(flag.is_set):
        halt.run([sys.executable, "-c", "import time; time.sleep(30)"])
    ended = False
except halt.Stopped:
    ended = True
check("a program is ended when its work is no longer wanted", ended and time.time() - t0 < 5)
with halt.watching(lambda: False):
    r = halt.run(
        [sys.executable, "-c", "import sys, time; t = sys.stdin.read(); time.sleep(0.8); print(t * 2)"],
        input="ab",
        capture_output=True,
        text=True,
        timeout=30,
    )
    check("one that is wanted gets its input and gives its answer", (r.returncode, r.stdout.strip()), (0, "abab"))
    try:
        halt.run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.5)
        late = False
    except subprocess.TimeoutExpired:
        late = True
    check("and still has its own time limit", late)


# ---- a download ends too (yt-dlp carries on after many kinds of error, and must not after this one)
class Drip(http.server.BaseHTTPRequestHandler):
    """A video file that arrives slowly: ten seconds for the whole of it."""

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", "2000000")
        self.end_headers()
        try:
            for _ in range(100):
                self.wfile.write(b"x" * 20000)
                time.sleep(0.1)
        except OSError:
            pass

    do_HEAD = do_GET

    def log_message(self, *_a):
        pass


site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Drip)
threading.Thread(target=site.serve_forever, daemon=True).start()
parts, folder = [], Path(tempfile.mkdtemp(prefix="dl", dir=os.environ["RONBCLIPS_DATA"]))


def unwanted_soon(part):
    parts.append(part)
    if len(parts) > 2:
        raise halt.Stopped


t0 = time.time()
try:
    with jobs.media._ydl({"outtmpl": str(folder / "source.%(ext)s"), "progress_hooks": [lambda d: unwanted_soon(d["status"])]}) as ydl:
        ydl.download([f"http://127.0.0.1:{site.server_port}/film.mp4"])
    ended = "it was downloaded to the end"
except halt.Stopped:
    ended = "stopped"
check("a download is ended when it is no longer wanted", (ended, time.time() - t0 < 8), ("stopped", True))
site.shutdown()

# ---- a real video, and clips whose making takes a while
film = Path(os.environ["RONBCLIPS_DATA"]) / "film.mp4"
subprocess.run(
    ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=60", "-f", "lavfi", "-i", "sine=d=60"]
    + ["-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(film)],
    check=True,
)


def clip(n, start, end, **more):
    base = {"id": f"clip{n:02d}", "start": start, "end": end, "score": 50, "hook": "Hook", "title": "T", "description": "", "hashtags": []}
    return jobs.Clip.model_validate(
        {**base, "style": "bounce", "layout": "blur", "captions": False, "status": "queued", "version": 0, **more}
    )


def video(clips, **more):
    j = jobs.create({"type": "file", "path": "", "name": "v.mp4"}, {"captions": False}, enqueue=False)
    source = Path(j["dir"]) / "source.mp4"
    shutil.copyfile(film, source)
    j["source"]["path"] = str(source)
    j.update(source_path=str(source), width=640, height=360, duration=60.0, **more)
    j["clips"] = clips
    (Path(j["dir"]) / "words.json").write_text(json.dumps(words), encoding="utf-8")
    jobs.save(j)
    return j


def left_of(job, cid):
    return sorted(p.name for p in (Path(job["dir"]) / "clips").glob(f"{cid}*"))


made = []
jobs.on_clip_ready[:] = [lambda job, k: made.append(k["id"])]
encoding, real_run, slow = threading.Event(), halt.run, {"on": True}


def run(command, **how):
    """The real ffmpeg, slowed to the speed of the video while `slow` is on, so there is time to press Delete."""
    if slow["on"] and "-filter_complex" in command:
        command = [command[0], "-re", *command[1:]]
        encoding.set()
    return real_run(command, **how)


halt.run = run
scans = []
quality.static_ranges = lambda path: scans.append(path) or []
jobs.load.start = lambda: None
words = [{"w": "word", "s": i * 0.5, "e": i * 0.5 + 0.4} for i in range(100)]
jobs.speech.get_ready, jobs.speech.work_out = lambda *_a: None, lambda audio: "en"  # no speech model is fetched here
jobs.speech.writer, jobs.speech.heard = lambda language: lambda audio, tp=None: words, lambda *_a: "en"
jobs.start()

# ---- after a restart: every moment is chosen, the clips are waiting
with ctx.as_user(owner.id):
    j = video([clip(1, 0, 40), clip(2, 5, 45), clip(3, 10, 14), clip(4, 20, 24)], resume=True, done_blocks=6)
    jobs.enqueue(j)
    check("the first clip starts", until(lambda: encoding.is_set() and any(k["status"] == "rendering" for k in j["clips"])))
    check("a video whose moments are all chosen is not searched for ad breaks again", scans, [])

    r = c.delete(f"/api/jobs/{j['id']}/clips/clip04")
    check("a clip waiting its turn can be deleted", (r.status_code, [k["id"] for k in j["clips"]]), (200, ["clip01", "clip02", "clip03"]))
    r = c.post("/api/bulk/delete", json={"clips": [[j["id"], "clip01"], [j["id"], "clip02"]]})
    check("clips being made can be deleted, several at once", r.json(), {"videos": 0, "clips": 2, "skipped": 0})
    t0 = time.time()
    slow["on"] = False
    check("the video goes on with the clip that is left, at once", until(lambda: j["status"] == "done", 25) and time.time() - t0 < 25)
    check("only that clip was made, and only it is offered for posting", (made, [k["status"] for k in j["clips"]]), (["clip03"], ["done"]))
    check("the deleted clips left no files", [left_of(j, x) for x in ("clip01", "clip02", "clip04")], [[], [], []])
    check("the clip that stayed has its video", "clip03.mp4" in left_of(j, "clip03"))
    check("the page is not told about the numbering", "last_number" in jobs.public(j), False)

    k = jobs.add_clip(j["id"], 1, 6)
    check("a deleted clip's number is not used again", k["id"], "clip05")
    check("the new clip is made, and offered for posting", until(lambda: k["status"] == "done" and k["id"] in made))

    # ---- making one clip again, deleted meanwhile
    slow["on"], made[:] = True, []
    encoding.clear()
    k = jobs.add_clip(j["id"], 0, 50)
    check("another clip starts", until(encoding.is_set))
    check("it can be deleted too", c.delete(f"/api/jobs/{j['id']}/clips/{k['id']}").status_code, 200)
    check("its files go when the work has ended", until(lambda: not left_of(j, k["id"]), 5))
    check("and it is never offered for posting", made, [])

    # ---- every clip deleted: the video ends quietly
    e = video([clip(1, 0, 50)], resume=True, done_blocks=6)
    encoding.clear()
    jobs.enqueue(e)
    until(encoding.is_set)
    c.delete(f"/api/jobs/{e['id']}/clips/clip01")
    check("with every clip deleted the video is done", until(lambda: e["status"] == "done", 10) and e["stage"] == "Done")

    # ---- a whole video deleted while it is being made; the next one in line gets its turn
    a, b = video([clip(1, 0, 50), clip(2, 0, 50)], resume=True, done_blocks=6), video([clip(1, 0, 4)], resume=True, done_blocks=6)
    encoding.clear()
    jobs.enqueue(a)
    jobs.enqueue(b)
    until(encoding.is_set)
    check("a video being made can be deleted", c.delete("/api/jobs/" + a["id"]).status_code, 200)
    check("it is gone from the list", a["id"] in [x["id"] for x in c.get("/api/jobs").json()], False)
    slow["on"] = False
    check("the next video in line is made", until(lambda: b["status"] == "done" and b["clips"][0]["status"] == "done"))
    check("nothing of the deleted video is left", until(lambda: not Path(a["dir"]).exists(), 10))
    check("no helper of it is remembered", a["id"] in jobs._pools, False)

    # ---- a video deleted while the AI is choosing: no clips yet, only the main work to stop
    thinking = threading.Event()

    def think(*_a, **_k):
        thinking.set()
        while True:
            time.sleep(0.05)
            halt.check()

    jobs.brain.find_clips = think
    jobs.media.youtube_words = lambda url: None
    f = video([])
    f["options"]["language"] = "en"
    jobs.enqueue(f)
    check("the moments are being chosen", until(thinking.is_set))
    check("it can be deleted then too", c.delete("/api/jobs/" + f["id"]).status_code, 200)
    check("and nothing of it is left", until(lambda: not Path(f["dir"]).exists() and jobs.running_now() == 0, 10))

print("ALL PASSED" if not fails else f"{len(fails)} failed")
jobs.drain(timeout=5)
db.engine.dispose()
sys.exit(1 if fails else 0)
