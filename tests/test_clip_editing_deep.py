"""Editing a finished clip (same cut, new look, text put by hand) and clipping mode in the manual editor (windows made
into files, or into one video). ffmpeg is real; the speech model is not needed."""

import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

DATA = Path(tempfile.mkdtemp(prefix="ronbclips-clipedit-"))
os.environ["RONBCLIPS_DATA"] = str(DATA)
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_ENCODER="x264",
    PYTHONIOENCODING="utf-8",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from studio import auth, captions, ctx, db, jobs, render, server  # noqa: E402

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


def length(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(out.stdout)


work = Path(tempfile.mkdtemp(prefix="ronbclips-clipedit-files-"))
ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=40", "-f", "lavfi", "-i", "sine=f=300:d=40", "-shortest", str(work / "talk.mp4"))

# ---- where the big text and the captions are put
check("nothing put by hand is nothing", (captions.clean_place(None), captions.clean_place({})), ({}, {}))
check(
    "a placement is whole numbers kept on the screen",
    captions.clean_place({"hook_y": 5000, "cap_y": "40.6"}),
    {"hook_y": 1820, "cap_y": 100},
)
check("a part left out stays out", captions.clean_place({"cap_y": 900}), {"cap_y": 900})


def refused(value):
    try:
        captions.clean_place(value)
    except ValueError:
        return True
    return False


check("nonsense is refused", (refused("up"), refused({"hook_y": "x"}), refused({"cap_y": float("nan")})), (True, True, True))

# ---- the same cut with a new look
shot = work / "talk.mp4"
user = auth.local_user().id
with ctx.as_user(user):
    job = jobs.create({"type": "file", "name": "Edit me"}, {}, enqueue=False)
    clip = {"id": "clip1", "start": 12.0, "end": 20.0, "status": "done", "hook": "OLD", "title": "t", "layout": "blur", "captions": True}
    job.update(status="done", source_path=str(shot), width=320, height=180, duration=40.0, clips=[clip])
    jobs.save(job)
    clip = job["clips"][0]
    with patch.object(jobs._q, "put") as queue:
        got = server.rerender(job["id"], "clip1", {"hook": "NEW", "place": {"hook_y": 9999, "cap_y": 10}})["clips"][0]
        check("asking for a new look keeps the cut", (got["start"], got["end"]), (12.0, 20.0))
        check("...and keeps where the text was put, inside the screen", got["place"], {"hook_y": 1820, "cap_y": 100})
        check("...and the clip waits to be made", (queue.called, got["hook"]), (True, "NEW"))
        clip["status"] = "done"  # the first one has been made
        cleared = server.rerender(job["id"], "clip1", {"place": None})["clips"][0]
        check("putting the text back clears it", cleared["place"], {})
        clip["status"] = "done"
        try:
            server.rerender(job["id"], "clip1", {"place": "high"})
            bad = None
        except HTTPException as error:
            bad = error.status_code
        check("a placement that is not one is turned away", bad, 400)

    # ---- the renderer puts the text where it was put
    def drawn(place):
        with (
            patch.object(render, "build_ass", wraps=render.build_ass) as ass,
            patch.object(render, "_render_in", return_value={"file": "x.mp4"}),
        ):
            render.render_clip(shot, work / "out", "x", dict(clip, start=0, end=4, place=place), [], 320, 180)
        return ass.call_args.args[6], ass.call_args.args[7]

    auto = drawn(None)
    check("without a placement the layout decides", auto, lambda a: a[0] != 900 and a[1] != 1500)
    check("a placement puts both where they were put", drawn({"hook_y": 900, "cap_y": 1500}), (900, 1500))
    check("one of them can be put and the other left", drawn({"cap_y": 1500}), (auto[0], 1500))

    # ---- the picture the edit screen draws on
    r = c.get(f"/api/jobs/{job['id']}/clips/clip1/still")
    check(
        "the edit screen gets a picture from the video",
        (r.status_code, r.headers["content-type"], len(r.content) > 500),
        (200, "image/jpeg", True),
    )
    check("a clip that is not there has none", c.get(f"/api/jobs/{job['id']}/clips/nope/still").status_code, 404)
    job["source_path"] = str(work / "gone.mp4")
    check("a video that was deleted has none", c.get(f"/api/jobs/{job['id']}/clips/clip1/still").status_code, 404)
    job["source_path"] = str(shot)

# ---- clipping mode
project = c.post("/api/editor", json={"name": "Windows"}, headers=ORIGIN).json()
pid = project["id"]
asset = c.post(f"/api/editor/{pid}/assets", files={"file": ("talk.mp4", io.BytesIO(shot.read_bytes()))}, headers=ORIGIN).json()
aid = asset["id"]
put = lambda windows: c.put(f"/api/editor/{pid}/windows", json={"windows": windows}, headers=ORIGIN)
saved = put(
    [
        {"id": "late", "asset": aid, "in": 20, "len": 6, "name": "  Second\n"},
        {"id": "early", "asset": aid, "in": 4, "len": 5},
        {"id": "ghost", "asset": "nothing", "in": 1, "len": 5},
        {"id": "wild", "asset": aid, "in": 39.9, "len": 500},
    ]
).json()["windows"]
check("windows are kept in the order they play, and none for a missing file", [w["id"] for w in saved], ["early", "late", "wild"])
check("a name is tidied", saved[1]["name"], "Second")
check("a window stays inside its video", (saved[2]["in"], saved[2]["len"]), lambda v: v[0] <= 39.5 and v[0] + v[1] <= 40.01 and v[1] >= 0.5)
check("too many windows are turned away", put([{"asset": aid, "in": 1, "len": 1}] * 41).status_code, 400)
check("windows are saved with the project", [w["id"] for w in c.get(f"/api/editor/{pid}").json()["windows"]], ["early", "late", "wild"])

render_ = lambda ids, how, **more: c.post(f"/api/editor/{pid}/windows/render", json={"ids": ids, "how": how, **more}, headers=ORIGIN)
check("nothing chosen is turned away", render_([], "separate").status_code, 400)
check("an unknown way is turned away", render_(["early"], "somehow").status_code, 400)
check("an unknown shape is turned away", render_(["early"], "single", shape="7:3").status_code, 400)

done = render_(["early", "late"], "separate").json()["windows_export"]
check(
    "each window can be made into a file of its own", (done["state"], [f["label"] for f in done["files"]]), ("done", ["Clip 1", "Second"])
)
files = [DATA / "users" / "u_local" / "editor" / pid / "windows" / f["name"] for f in done["files"]]
check("...as long as the windows are", [round(length(f)) for f in files], [5, 6])
shapes = [
    subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(f)],
        capture_output=True,
        text=True,
    ).stdout.strip()
    for f in files
]
check("...in the shape asked for (upright by default)", shapes, ["1080,1920", "1080,1920"])
check("the page can fetch a made file", c.get(f"/media/editor/{pid}/{done['files'][0]['name']}").status_code, 200)
check(
    "...and download it under its own name",
    c.get(f"/media/editor/{pid}/{done['files'][1]['name']}?download=1&label=Second").headers["content-disposition"],
    lambda h: "Second.mp4" in h,
)
check("no other file can be fetched this way", c.get(f"/media/editor/{pid}/win-nothing.mp4").status_code, 404)

joined = render_(["late", "early"], "single", shape="16:9", fit="fit").json()["windows_export"]
check("windows can be put back to back in one video", (joined["state"], len(joined["files"])), ("done", 1))
path = DATA / "users" / "u_local" / "editor" / pid / "windows" / joined["files"][0]["name"]
check("...as long as all of them together, in the order they play", round(length(path)), 11)
size = subprocess.run(
    ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
    capture_output=True,
    text=True,
).stdout.strip()
check("...in the shape asked for", size, "1920,1080")
check("the files of the last time are gone", [p.name for p in path.parent.glob("win-*.mp4")], [joined["files"][0]["name"]])

gone = c.delete(f"/api/editor/{pid}/assets/{aid}", headers=ORIGIN).json()
check("removing a video takes its windows away", gone.get("windows"), [])

# ---- the thumbnail of a piece cut from a video is its own first picture
project2 = c.post("/api/editor", json={"name": "Thumbs"}, headers=ORIGIN).json()
aid2 = c.post(f"/api/editor/{project2['id']}/assets", files={"file": ("talk.mp4", io.BytesIO(shot.read_bytes()))}, headers=ORIGIN).json()[
    "id"
]
pic = lambda at: c.get(f"/media/editor/{project2['id']}/{aid2}.thumb" + ("" if at is None else f"?at={at}"))
check("a video still has its one thumbnail", (pic(None).status_code, pic(None).headers["content-type"]), (200, "image/png"))
check("a piece cut from it gets a picture of its own start", (pic(3).status_code, pic(3).content != pic(25).content), (200, True))
check("...also for the very first second", pic(0).status_code, 200)
check("a moment past the end gives the last picture, not an error", pic(9999).status_code, 200)

# ---- Edit clip opens the clip on the timeline, Save puts the new video back
with ctx.as_user(user):
    r = c.post(f"/api/jobs/{job['id']}/clips/clip1/edit", headers=ORIGIN)
    check("Edit clip gives an editor project", r.status_code, 200)
    pid3 = r.json()["project"]
    got = c.get(f"/api/editor/{pid3}").json()
    t = got["timeline"]
    check("the project knows which clip it came from", got["clip"], {"job": job["id"], "clip": "clip1"})
    check(
        "the clip's piece of the video is on the timeline",
        (t["main"][0]["in"], t["main"][0]["len"], t["main"][0]["fit"]),
        (12.0, 8.0, "fit"),
    )
    check(
        "the big text is a text on the timeline, and captions follow the clip",
        (t["texts"][0]["text"], t["captions"]["on"], t["shape"]),
        ("NEW", True, "9:16"),
    )
    check("asking again opens the same project", c.post(f"/api/jobs/{job['id']}/clips/clip1/edit", headers=ORIGIN).json()["project"], pid3)
    check("a clip that is not there is turned away", c.post(f"/api/jobs/{job['id']}/clips/nope/edit", headers=ORIGIN).status_code, 404)
    words = json.loads((DATA / "users" / "u_local" / "editor" / pid3 / "assets" / f"{got['assets'][0]['id']}.words.json").read_text())
    check("the words already written down are lent to it, so captions need no listening", ("words" in words, words["lang"]), (True, ""))

    clip["status"] = "done"
    clip["file"], clip["cover"], clip["version"] = "clip1.mp4", "clip1.jpg", 1
    clip["status"] = "rendering"
    check("a clip being made cannot be saved over", c.post(f"/api/editor/{pid3}/save-clip", headers=ORIGIN).status_code, 400)
    clip["status"] = "done"
    check(
        "an edit that did not come from a clip cannot be saved to one",
        c.post(f"/api/editor/{pid}/save-clip", headers=ORIGIN).status_code,
        400,
    )
    saved = c.post(f"/api/editor/{pid3}/save-clip", headers=ORIGIN)
    check("Save makes the clip again", saved.status_code, 200)
    made = Path(job["dir"]) / "clips" / "clip1.mp4"
    check(
        "...the clip has its new video, one version later",
        (clip["status"], clip["version"], made.is_file(), round(length(made)), (Path(job["dir"]) / "clips" / "clip1.jpg").is_file()),
        ("done", 2, True, 8, True),
    )
    check("...and the clip's start and end are as before", (clip["start"], clip["end"]), (12.0, 20.0))
    # a failed save leaves the clip with the video it had
    with patch.object(render, "install_fonts", side_effect=RuntimeError("no fonts")):
        c.post(f"/api/editor/{pid3}/save-clip", headers=ORIGIN)
    check("a save that fails keeps the earlier video", (clip["status"], clip["version"], made.is_file()), ("done", 2, True))
    job["source_path"] = str(work / "gone.mp4")
    clip["edit_project"] = ""
    check(
        "a clip whose video is gone cannot be opened in the editor",
        c.post(f"/api/jobs/{job['id']}/clips/clip1/edit", headers=ORIGIN).status_code,
        400,
    )

print("ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
