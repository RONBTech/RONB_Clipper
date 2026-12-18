"""The manual editor and saved AI keys, through the web routes: bring files in, build a timeline, export it, ask for
potential clips. ffmpeg is real; the AI and the speech model are stand-ins."""

import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DATA = Path(tempfile.mkdtemp(prefix="ronbclips-editor-"))
os.environ["RONBCLIPS_DATA"] = str(DATA)
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_ENCODER="x264",
    RONBCLIPS_AI_PROVIDER="",
    RONBCLIPS_AI_MODELS="",
    RONBCLIPS_AI_KEY="",
    RONBCLIPS_AI_KEY_FILE="",
    RONBCLIPS_AI_BASE_URL="",
    RONBCLIPS_PUBLIC_URL="http://127.0.0.1:8765",
    PYTHONIOENCODING="utf-8",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from studio import ai, auth, db, editor, jobs, media, render, server, speech  # noqa: E402

db.init()
render.install_fonts()
jobs.submit = lambda fn: fn()  # no worker thread here: the work is done at once
BASE = "http://127.0.0.1:8765"
ORIGIN = {"Origin": BASE}
c = TestClient(server.app, base_url=BASE)
fails = []


def check(name, got, want=True):
    ok = want(got) if callable(want) else got == want
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    ok or fails.append(name)


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, timeout=300)


work = Path(tempfile.mkdtemp(prefix="ronbclips-editor-files-"))
ffmpeg("-f", "lavfi", "-i", "color=red:s=320x240:r=30:d=40", "-f", "lavfi", "-i", "sine=f=300:d=40", "-shortest", str(work / "talk.mp4"))
ffmpeg("-f", "lavfi", "-i", "sine=f=500:d=6", str(work / "music.mp3"))
Image.new("RGB", (640, 640), (0, 200, 0)).save(work / "green.png")
Image.new("RGBA", (200, 200), (0, 0, 255, 255)).save(work / "blue.png")

# ---- several AI keys
put = lambda body: c.put("/api/ai", json=body, headers=ORIGIN)
check("no keys saved to begin with", c.get("/api/ai").json()["saved"], [])
one = put({"provider": "gemini", "models": "gemini-2.5-flash", "key": "gemini-key-1234567890", "id": "new", "name": "Mine"}).json()
two = put({"provider": "groq", "models": "llama-3.3-70b-versatile", "key": "groq-key-abcdefghij", "id": "new"}).json()
check("both are kept and the newest is in use", [(e["name"], e["provider"]) for e in two["saved"]], [("Mine", "gemini"), ("Groq", "groq")])
check("...in use", (two["provider"], two["active"]), ("groq", two["saved"][1]["id"]))
check("a key is never sent back, only its end", ("gemini-key" in json.dumps(two), two["saved"][0]["key_hint"]), (False, "7890"))
back = c.post("/api/ai/use", json={"id": one["active"]}, headers=ORIGIN).json()
check("switching takes one click and uses that key", (back["provider"], ai.key()), ("gemini", "gemini-key-1234567890"))
renamed = put({"provider": "gemini", "models": "gemini-2.5-pro", "key": None, "id": one["active"], "name": "Work"}).json()
check(
    "changing a saved one keeps its key",
    (renamed["models"], ai.key(), len(renamed["saved"])),
    (["gemini-2.5-pro"], "gemini-key-1234567890", 2),
)
left = c.delete(f"/api/ai/{one['active']}", headers=ORIGIN).json()
check("removing the one in use moves to another", (left["provider"], len(left["saved"]), left["ready"]), ("groq", 1, True))
check("a key that is gone can't be chosen", c.post("/api/ai/use", json={"id": one["active"]}, headers=ORIGIN).status_code, 404)
none = c.delete(f"/api/ai/{left['active']}", headers=ORIGIN).json()
check("removing the last one leaves the AI not set up", (none["saved"], none["ready"]), ([], False))

# ---- a project and its files
check("the editor page opens", c.get("/editor").status_code, 200)
project = c.post("/api/editor", json={"name": "Test edit"}, headers=ORIGIN).json()
pid = project["id"]
check("a new project is empty", (project["name"], project["assets"], project["timeline"]["main"]), ("Test edit", [], []))


def bring(name, data=None):
    body = data if data is not None else (work / name).read_bytes()
    return c.post(f"/api/editor/{pid}/assets", files={"file": (name, io.BytesIO(body))}, headers=ORIGIN)


talk, music, green, blue = (bring(n).json() for n in ("talk.mp4", "music.mp3", "green.png", "blue.png"))
check("a video, a sound and pictures come in", [a["kind"] for a in (talk, music, green, blue)], ["video", "audio", "image", "image"])
check("...with what is known about them", (talk["width"], talk["has_audio"], round(talk["duration"])), (320, True, 40))
check("a file that isn't media is turned away", bring("notes.txt", b"hello").status_code, 400)
playlist = b"#EXTM3U\n#EXTINF:5,\nfile:///etc/hostname\n#EXT-X-ENDLIST\n"
check("...and so is a playlist dressed up as a video", bring("sneaky.mp4", playlist).status_code, 400)
check("the page can play a file", c.get(f"/media/editor/{pid}/{talk['id']}").status_code, 200)
check("...and see its picture", c.get(f"/media/editor/{pid}/{green['id']}.thumb").status_code, 200)
check("no other file can be asked for", c.get(f"/media/editor/{pid}/project.json").status_code, 404)

# ---- the timeline
empty = c.post(f"/api/editor/{pid}/export", headers=ORIGIN)
check("there is nothing to export yet", empty.status_code, 400)
timeline = {
    "shape": "9:16",
    "main": [
        {"id": "m1", "asset": talk["id"], "in": 5, "len": 3, "fit": "fill"},
        {"id": "m2", "asset": green["id"], "len": 2, "fit": "fit"},
        {"id": "m3", "asset": "nothing", "len": 2},
    ],
    "overlays": [{"id": "o1", "asset": blue["id"], "start": 1, "len": 1, "x": 0.5, "y": 0.2, "w": 0.3}],
    "texts": [{"id": "t1", "text": "Hello there", "start": 0, "len": 2, "y": 0.8, "size": 90}],
    "sounds": [{"id": "s1", "asset": music["id"], "start": 1, "len": 99, "volume": 0.5}],
    "captions": {"on": False},
}
saved = c.put(f"/api/editor/{pid}", json={"timeline": timeline}, headers=ORIGIN).json()["timeline"]
check("an item with a missing file is dropped", [x["id"] for x in saved["main"]], ["m1", "m2"])
check("a length is never more than the file has", saved["sounds"][0]["len"], lambda n: 5.9 < n < 6.1)
done = c.post(f"/api/editor/{pid}/export", headers=ORIGIN).json()
check("the export finishes", done["export"].get("state"), "done")
out = DATA / "users" / "u_local" / "editor" / pid / "export.mp4"
if not out.is_file():
    out = next(DATA.rglob("export.mp4"), out)


def look(at, x, y):
    shot = work / "shot.png"
    ffmpeg("-ss", str(at), "-i", str(out), "-frames:v", "1", str(shot))
    im = Image.open(shot).convert("RGB")
    r, g, b = im.getpixel((x, y))
    return (
        "red"
        if r > 180 and g < 80
        else "green"
        if g > 150 and r < 80
        else "blue"
        if b > 180 and r < 80
        else "white"
        if min(r, g, b) > 200
        else "other"
    )


if out.is_file():
    probe = json.loads(
        subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(out)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    check(
        "it is an upright video of the right length",
        (video["width"], video["height"], round(float(probe["format"]["duration"]))),
        (1080, 1920, 5),
    )
    check("it has sound", any(s["codec_type"] == "audio" for s in probe["streams"]))
    check("the first part is the video", look(0.5, 540, 900), "red")
    check("the picture on top shows only when asked", (look(1.5, 540, 384), look(2.5, 540, 384)), ("blue", "red"))
    check("the words sit where they were put", look(0.5, 400, 1490), lambda v: v in ("white", "other"))
    check("then comes the picture", look(4, 540, 960), "green")
check("the finished video can be downloaded", c.get(f"/media/editor/{pid}/export.mp4?download=1").status_code, 200)

# ---- Show Potential Clips
ask = lambda: c.post(f"/api/editor/{pid}/potential", json={"asset": talk["id"]}, headers=ORIGIN)
refused = ask()
check("it needs an AI key, and says so", (refused.status_code, "AI key" in refused.json().get("detail", "")), (400, True))
put({"provider": "gemini", "models": "gemini-2.5-flash", "key": "gemini-key-1234567890", "id": "new"})
words = [{"w": ("word" + ("." if i % 8 == 7 else "")), "s": i * 0.5, "e": i * 0.5 + 0.4} for i in range(80)]
speech.get_ready = lambda *a, **k: None
speech.writer = lambda choice: lambda audio, on_progress=None: [dict(w) for w in words]
suggestion = {"start": 4.0, "end": 24.0, "score": 91, "title": "The good bit", "hook": "LOOK", "reason": "It is funny."}
ai.call = lambda model, prompt, schema, timeout=None: ([dict(suggestion, index=0, id=0)], 10, 5)
found = ask().json()["analysis"][talk["id"]]
check("the AI's moments are listed", (found["state"], [x["title"] for x in found.get("clips", [])]), ("done", ["The good bit"]))


def broken(*a, **k):
    raise ai.AIError("HTTP 401 bad key")


ai.call = broken
failed = ask().json()["analysis"][talk["id"]]
check("when the AI fails it says so, and makes nothing up", (failed["state"], "clips" in failed), ("error", False))

# ---- captions on an export
timeline = dict(saved, captions={"on": True, "style": "bounce"}, overlays=[], texts=[], sounds=[])
c.put(f"/api/editor/{pid}", json={"timeline": timeline}, headers=ORIGIN)
check("an export with captions finishes", c.post(f"/api/editor/{pid}/export", headers=ORIGIN).json()["export"].get("state"), "done")

# these checks make far more files than anyone would in ten minutes, so the limit on exports is out of the way here
auth.throttle = lambda *a, **k: None

# ---- captions on every shape, and the sound's shape for the timeline
from PIL import ImageChops  # noqa: E402


def frame_at(at):
    shot = work / "cap.png"
    ffmpeg("-ss", str(at), "-i", str(out), "-frames:v", "1", str(shot))
    return Image.open(shot).convert("RGB")


for shape in ("16:9", "1:1", "4:5"):
    frames = []
    for on in (False, True):
        c.put(f"/api/editor/{pid}", json={"timeline": dict(timeline, shape=shape, captions={"on": on, "style": "bounce"})}, headers=ORIGIN)
        done = c.post(f"/api/editor/{pid}/export", headers=ORIGIN).json()["export"]
        out = next(DATA.rglob(done["file"]))
        frames.append([frame_at(at / 4) for at in range(1, 8)])
    size = frames[1][0].size
    boxes = [ImageChops.difference(a, b).point(lambda v: 255 if v > 90 else 0).getbbox() for a, b in zip(*frames, strict=True)]
    boxes = [b for b in boxes if b]
    check(f"captions are written on a {shape} video", bool(boxes), True)
    if boxes:
        left, top, right, bottom = boxes[0]
        check(
            f"...low down, in the middle ({shape})",
            (round(top / size[1], 2), round((left + right) / 2 / size[0], 2), round(bottom / size[1], 2)),
            lambda v: v[0] > 0.65 and abs(v[1] - 0.5) < 0.08 and v[2] < 0.95,
        )

heard = c.get(f"/api/editor/{pid}/assets/{talk['id']}/wave").json()
check(
    "a sound's shape is 20 numbers for each second of it",
    (heard["per_second"], abs(len(heard["peaks"]) / 20 - talk["duration"]) < 0.3, max(heard["peaks"]) > 10),
    (20, True, True),
)
check("...and is kept for next time", c.get(f"/api/editor/{pid}/assets/{talk['id']}/wave").json() == heard, True)
check("a file without sound has no shape", c.get(f"/api/editor/{pid}/assets/{green['id']}/wave").status_code, 404)

# ---- gaps, movement, shapes and the kinds of file
timeline = {
    "shape": "1:1",
    "main": [
        {"id": "g1", "asset": green["id"], "len": 1, "fit": "fill"},
        {"id": "g2", "gap": True, "len": 0.5},
        {"id": "g3", "gap": True, "len": 0.5},
        {
            "id": "g4",
            "asset": talk["id"],
            "in": 2,
            "len": 2,
            "volume": 0,
            "keys": [{"t": 0, "x": 0.5, "y": 0.5, "s": 1}, {"t": 2, "x": 0.5, "y": 0.5, "s": 2}],
        },
        {"id": "g5", "gap": True, "len": 9},
    ],
    "overlays": [
        {
            "id": "o2",
            "asset": blue["id"],
            "start": 0,
            "len": 1,
            "w": 0.2,
            "keys": [{"t": 0, "x": 0.2, "y": 0.2, "s": 0.2}, {"t": 1, "x": 0.8, "y": 0.8, "s": 0.2}],
        }
    ],
    "texts": [
        {
            "id": "t2",
            "text": "Moving",
            "start": 2,
            "len": 2,
            "size": 60,
            "keys": [{"t": 0, "x": 0.5, "y": 0.1, "s": 60}, {"t": 2, "x": 0.5, "y": 0.9, "s": 120}],
        }
    ],
    "sounds": [{"id": "s2", "asset": talk["id"], "in": 2, "len": 2, "start": 2}],
    "captions": {"on": False},
}
saved2 = c.put(f"/api/editor/{pid}", json={"timeline": timeline}, headers=ORIGIN).json()["timeline"]
check(
    "gaps side by side become one, and one at the end goes",
    [(x["id"], x.get("gap", False), x["len"]) for x in saved2["main"]],
    [("g1", False, 1), ("g2", True, 1.0), ("g4", False, 2)],
)
check("keyframes are kept", [k["s"] for k in saved2["main"][2]["keys"]], [1, 2])
offered = c.get(f"/api/editor/{pid}").json()["formats"]
check(
    "the page is told which files can be made",
    ([f["id"] for f in offered["video"]][:1], [f["id"] for f in offered["audio"]][:1]),
    (["mp4"], ["wav"]),
)


def make(what, kind):
    got = c.post(f"/api/editor/{pid}/export", json={"what": what, "format": kind}, headers=ORIGIN).json()
    state = got.get("export", {})
    if state.get("state") != "done":
        return None, state.get("error") or got
    path = next(DATA.rglob(state["file"]))
    info = json.loads(
        subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    return path, info


def kinds(info):
    return sorted((s["codec_type"], s["codec_name"]) for s in info["streams"])


out, info = make("av", "mp4")
check("an export with gaps and movement finishes", True if out else info)
if out:
    check(
        "...square and as long as the video track",
        (info["streams"][0]["width"], info["streams"][0]["height"], round(float(info["format"]["duration"]))),
        (1080, 1080, 4),
    )
    check(
        "the moving picture starts on the left and ends on the right",
        (look(0.05, 216, 216), look(0.95, 864, 864), look(0.95, 216, 216)),
        ("blue", "blue", "green"),
    )
    shot = work / "gap.png"
    ffmpeg("-ss", "1.5", "-i", str(out), "-frames:v", "1", str(shot))
    check("empty time is black", max(Image.open(shot).convert("RGB").getpixel((540, 540))), lambda v: v < 30)
    check("the video that was zooming shows", look(3.5, 540, 540), "red")

made = {
    "mp4": ("mp4", "h264", "aac"),
    "hevc": ("mp4", "hevc", "aac"),
    "mov": ("mov", "prores", "pcm_s16le"),
    "mkv": ("mkv", "h264", "aac"),
    "vp9": ("webm", "vp9", "opus"),
    "av1": ("webm", "av1", "opus"),
}
have = [f["id"] for f in offered["video"]]
for kind in have:
    out, info = make("av", kind)
    ext, vcodec, acodec = made[kind]
    check(f"video and audio as {kind}", (out.suffix[1:], kinds(info)) if out else info, (ext, [("audio", acodec), ("video", vcodec)]))
out, info = make("video", "mp4")
check("only the video", kinds(info) if out else info, [("video", "h264")])
sounds_made = {
    "wav": ("wav", "pcm_s16le"),
    "mp3": ("mp3", "mp3"),
    "aac": ("m4a", "aac"),
    "flac": ("flac", "flac"),
    "opus": ("ogg", "opus"),
    "vorbis": ("ogg", "vorbis"),
}
for kind in [f["id"] for f in offered["audio"]]:
    out, info = make("audio", kind)
    ext, codec = sounds_made[kind]
    check(
        f"only the audio as {kind}",
        (out.suffix[1:], kinds(info), round(float(info["format"]["duration"]))) if out else info,
        (ext, [("audio", codec)], 4),
    )
# ---- easing: the export must be where the preview shows it


def left_edge(at):
    """Where the blue square starts, as a part of the picture's width."""
    shot = work / "ease.png"
    ffmpeg("-ss", str(at), "-i", str(out), "-frames:v", "1", str(shot))
    im = Image.open(shot).convert("RGB")
    blue_at = [x for x in range(im.width) if (lambda p: p[2] > 150 and p[0] < 100 and p[1] < 100)(im.getpixel((x, im.height // 2)))]
    return round((blue_at[0] + blue_at[-1]) / 2 / im.width, 2) if blue_at else None


# how far a move from 0.2 to 0.8 has got after a quarter and after half of its time
EASED = {
    None: (0.35, 0.50),
    "in": (0.21, 0.28),
    "out": (0.55, 0.72),
    "inout": (0.24, 0.50),
    "outin": (0.46, 0.50),
}
for ease, (quarter, half) in EASED.items():
    moving = {
        "shape": "1:1",
        "main": [{"id": "e1", "asset": green["id"], "len": 2, "fit": "fill"}],
        "overlays": [
            {
                "id": "e2",
                "asset": blue["id"],
                "start": 0,
                "len": 2,
                "w": 0.2,
                "keys": [{"t": 0, "x": 0.2, "y": 0.5, "s": 0.2, "e": ease}, {"t": 2, "x": 0.8, "y": 0.5, "s": 0.2}],
            }
        ],
        "captions": {"on": False},
    }
    kept = c.put(f"/api/editor/{pid}", json={"timeline": moving}, headers=ORIGIN).json()["timeline"]
    check(f"the easing {ease} is kept", kept["overlays"][0]["keys"][0].get("e"), ease)
    out, info = make("video", "mp4")
    got = (left_edge(0.5), left_edge(1.0)) if out else info
    check(
        f"...and the exported move follows it ({ease})",
        got,
        lambda v, q=quarter, h=half: abs(v[0] - q) <= 0.03 and abs(v[1] - h) <= 0.03,
    )

# every kind of movement, with as many keyframes as an item may have: the longest sum ffmpeg is ever handed
many = [{"t": round(i * 2 / 59, 3), "x": 0.2 + 0.6 * (i % 2), "y": 0.2 + 0.6 * (i % 2), "s": 1 + i % 2, "e": "inout"} for i in range(60)]
crowded = {
    "shape": "1:1",
    "main": [{"id": "e3", "asset": green["id"], "len": 2, "fit": "fill", "keys": many}],
    "overlays": [{"id": "e4", "asset": blue["id"], "start": 0, "len": 2, "w": 0.2, "keys": [dict(k, s=0.2) for k in many]}],
    "texts": [{"id": "e5", "text": "Busy", "start": 0, "len": 2, "size": 60, "keys": [dict(k, s=60 * k["s"]) for k in many]}],
    "captions": {"on": False},
}
kept = c.put(f"/api/editor/{pid}", json={"timeline": crowded}, headers=ORIGIN).json()["timeline"]
check("sixty eased keyframes on three items are kept", [len(kept[k][0]["keys"]) for k in ("main", "overlays", "texts")], [60, 60, 60])
out, info = make("video", "mp4")
check("...and they export", True if out else info)
kept = c.put(
    f"/api/editor/{pid}",
    json={"timeline": dict(crowded, main=[dict(crowded["main"][0], keys=[dict(many[0], e="bounce")])])},
    headers=ORIGIN,
).json()["timeline"]
check("an easing that does not exist is dropped", "e" in kept["main"][0]["keys"][0], False)

# put back what the checks below expect
c.put(f"/api/editor/{pid}", json={"timeline": timeline}, headers=ORIGIN)
out, info = make("audio", "opus")

check("only the newest export is kept", len(list(DATA.rglob("export.*"))), 1)
check(
    "it downloads under its own ending",
    c.get(f"/media/editor/{pid}/export.ogg?download=1").headers.get("content-disposition", ""),
    lambda v: ".ogg" in v,
)
check("an older name is gone", c.get(f"/media/editor/{pid}/export.mp4").status_code, 404)
check(
    "a made-up format is turned away",
    c.post(f"/api/editor/{pid}/export", json={"what": "av", "format": "exe"}, headers=ORIGIN).status_code,
    400,
)
for shape, size in [("4:5", (1080, 1350)), ("21:9", (2520, 1080)), ("1.91:1", (1200, 628))]:
    c.put(f"/api/editor/{pid}", json={"timeline": dict(saved2, shape=shape)}, headers=ORIGIN)
    out, info = make("video", "mp4")
    video = info["streams"][0] if out else {}
    check(f"the {shape} shape", (video.get("width"), video.get("height")) if out else info, size)

only_sound = dict(saved2, main=[], overlays=[], texts=[], sounds=[{"id": "s3", "asset": music["id"], "start": 1, "len": 3}])
c.put(f"/api/editor/{pid}", json={"timeline": only_sound}, headers=ORIGIN)
out, info = make("audio", "mp3")
check("sound with no video track can be exported", round(float(info["format"]["duration"])) if out else info, 4)
c.put(f"/api/editor/{pid}", json={"timeline": dict(saved2, main=[saved2["main"][0]], sounds=[])}, headers=ORIGIN)
out, info = make("audio", "mp3")
check("a silent timeline says there is no sound", (out, "no sound" in str(info)), (None, True))

c.put(f"/api/editor/{pid}", json={"timeline": saved}, headers=ORIGIN)

# ---- tidying away
after = c.delete(f"/api/editor/{pid}/assets/{talk['id']}", headers=ORIGIN).json()
# ---- a video from a link: the site and the download are stand-ins
editor._later = lambda fn: fn()
about = {"kind": "video", "is_live": False, "duration": 40.0, "title": "Talk / part 2", "uploader": "", "thumbnail": ""}
media.info = lambda url: dict(about)


def fetch(url, folder, height=720, on_progress=None):
    on_progress(0.5)
    got = Path(folder) / "source.mp4"
    got.write_bytes((work / "talk.mp4").read_bytes())
    return got


media.download = fetch


def paste(url):
    return c.post(f"/api/editor/{pid}/from-link", json={"url": url}, headers=ORIGIN)


check("a link to another site is turned away", paste("https://example.com/video").status_code, 400)
linked = paste("https://www.youtube.com/watch?v=abc").json()
check("a YouTube link brings the video in", (linked["link"]["state"], linked["assets"][-1]["name"]), ("done", "Talk - part 2.mp4"))
about["is_live"] = True
refused = paste("https://youtu.be/abc").json()["link"]
check("a stream that is still live is turned away", (refused["state"], "live" in refused["error"]), ("error", True))
about.update(is_live=False, kind="playlist")
check("...and so is a playlist", paste("https://youtu.be/abc").json()["link"]["state"], "error")

check("removing a file takes it off the timeline", [x["id"] for x in after["timeline"]["main"]], ["m2"])
check("deleting a project removes it", c.delete(f"/api/editor/{pid}", headers=ORIGIN).status_code, 200)
check("...and it is gone", c.get(f"/api/editor/{pid}").status_code, 404)

print("ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
