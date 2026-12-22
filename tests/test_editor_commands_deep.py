"""Editing with commands: shapes, keyframes, speed, transitions, groups, through the API and MCP. ffmpeg is real."""

import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DATA = Path(tempfile.mkdtemp(prefix="ronbclips-commands-"))
os.environ["RONBCLIPS_DATA"] = str(DATA)
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_ENCODER="x264",
    RONBCLIPS_PORT="8765",
    RONBCLIPS_PUBLIC_URL="http://127.0.0.1:8765",
    PYTHONIOENCODING="utf-8",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from studio import auth, ctx, db, editor, elements, jobs, mcp, render, server, shapes  # noqa: E402
from studio import editor_commands as commands  # noqa: E402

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


work = Path(tempfile.mkdtemp(prefix="ronbclips-commands-files-"))
for name, look, tone in (("red", "color=red:s=320x180:r=30:d=4", 440), ("blue", "color=blue:s=320x180:r=30:d=4", 880)):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", look, "-f", "lavfi", "-i", f"sine={tone}:d=4"]
        + ["-pix_fmt", "yuv420p", str(work / f"{name}.mp4")],
        check=True,
    )
pid = c.post("/api/editor", json={"name": "t"}, headers=ORIGIN).json()["id"]
for name in ("red", "blue"):
    with (work / f"{name}.mp4").open("rb") as f:
        c.post(f"/api/editor/{pid}/assets", files={"file": (f"{name}.mp4", f)}, headers=ORIGIN)
assets = c.get(f"/api/editor/{pid}").json()["assets"]
RED, BLUE = (a["id"] for a in assets)


def run(*wanted, on=None):
    return commands.run(on or editor.empty_timeline(), assets, list(wanted))


def refused(*wanted, on=None):
    try:
        run(*wanted, on=on)
        return ""
    except editor.Problem as error:
        return str(error)


# ---- speed is not cutting
TWO_KEYS = [{"t": 0, "x": 0, "e": "in"}, {"t": 2, "x": 1}]
moving = run({"do": "add_shape", "id": "s", "shape": "star", "len": 2, "keys": TWO_KEYS})
fast = run({"do": "set_speed", "id": "s", "len": 1}, on=moving)["shapes"][0]
check("faster: the whole movement in half the time", (fast["len"], [(k["t"], k["x"]) for k in fast["keys"]]), (1.0, [(0, 0), (1.0, 1)]))
cut = run({"do": "trim", "id": "s", "end": 1}, on=moving)["shapes"][0]
check("trimmed: the same speed, and it stops half way", (cut["len"], cut["keys"][-1]["t"], cut["keys"][-1]["x"]), (1.0, 1.0, 0.125))
video = run({"do": "add_clip", "id": "v", "asset": RED, "in": 1, "len": 2}, {"do": "set_speed", "id": "v", "times": 2})["main"][0]
check("a video plays the same piece faster", (video["in"], video["len"], video["speed"]), (1, 1.0, 2.0))
video = run({"do": "add_clip", "id": "v", "asset": RED}, {"do": "set_speed", "id": "v", "times": 40})["main"][0]
check("...at most ten times", (video["speed"], video["len"]), (10, 0.4))
halves = run({"do": "add_clip", "id": "v", "asset": RED, "speed": 2, "len": 2}, {"do": "split", "id": "v", "at": 1, "new_id": "w"})["main"]
check(
    "a sped-up video is split at the right place in its file",
    [(x["in"], x["len"], x["speed"]) for x in halves],
    [(0, 1.0, 2), (2.0, 1.0, 2)],
)
longest = editor.clean_timeline({"main": [{"asset": RED, "len": 50, "speed": 2}]}, assets)["main"][0]["len"]
check("nothing lasts longer than its file does at that speed", longest, 2.0)

# ---- groups
pair = run(
    {"do": "add_shape", "id": "a", "shape": "rect", "start": 1, "len": 2, "group": "g", "keys": TWO_KEYS},
    {"do": "add_shape", "id": "b", "shape": "heart", "start": 3, "len": 2, "group": "g"},
    {"do": "add_text", "id": "c", "text": "alone", "start": 1},
    {"do": "set_speed", "group": "g", "times": 2},
)
check("a group speeds up as one", [(x["start"], x["len"]) for x in pair["shapes"]], [(1, 1.0), (2.0, 1.0)])
check("...and what isn't in it stays", pair["texts"][0]["len"], 3)
one = run({"do": "set_speed", "id": "a", "times": 2}, on=pair)["shapes"]
check("...or only one of it", [x["len"] for x in one], [0.5, 1.0])
later = run({"do": "move", "group": "g", "start": 5}, on=pair)["shapes"]
check("a group moves as one", [x["start"] for x in later], [5.0, 6.0])

# ---- wrong commands: said plainly, and nothing half done
check("an unknown command is named, with the ones there are", refused({"do": "explode"}), lambda s: "explode" in s and "set_speed" in s)
check("an unknown field is named", refused({"do": "add_text", "text": "x", "colour": "red"}), lambda s: "colour" in s)
check("a missing one too", refused({"do": "add_clip"}), lambda s: "asset" in s)
check("a file that isn't there", refused({"do": "add_clip", "asset": "nope"}), lambda s: "nope" in s)
check(
    "the wrong one is numbered", refused({"do": "add_text", "text": "x"}, {"do": "remove", "id": "zz"}), lambda s: s.startswith("Command 2")
)
check("an odd value is refused", refused({"do": "add_gap", "len": "long"}), lambda s: "len" in s)
check(
    "a transition needs something before it",
    bool(refused({"do": "add_clip", "id": "v", "asset": RED}, {"do": "transition", "id": "v", "kind": "black"})),
)
check("not a list", c.post(f"/api/editor/{pid}/commands", json={"commands": []}, headers=ORIGIN).status_code, 400)
check("a project that isn't there", c.post("/api/editor/p0/commands", json={"commands": [{"do": "x"}]}, headers=ORIGIN).status_code, 404)
check("the list of commands can be read", {x["do"] for x in c.get("/api/editor-commands").json()["commands"]}, set(commands.COMMANDS))
check("...and the guide has every one", all(f"\n{name}: " in "\n" + commands.guide() for name in commands.COMMANDS))

# ---- shapes, checked
bad = [
    {"shape": "drawing", "paths": [{"d": "M0 0L10 url(x)"}]},
    {"shape": "drawing", "paths": [{"d": "M0 0L99999 5"}]},
    {"shape": "drawing", "paths": [{"d": "M0 0L1"}]},
]
check("outlines that can't be drawn are refused", all(refused({"do": "add_shape", **x}) for x in bad))
plain = editor.clean_timeline({"shapes": [{"shape": "rect", "fill": "red;}", "x": 99, "along": "ghost", "group": "a b"}]}, [])["shapes"][0]
check("odd colours and places are put right", (plain["fill"], plain["stroke"], plain["x"]), ("", "#ffffff", 2))
check("...and it follows nothing that isn't there", "along" in plain or "group" in plain, False)
half = editor.clean_timeline({"shapes": [{"shape": "star", "w": 0.4, "y": 0.7, "keys": [{"t": 0, "d": 0}]}]}, [])["shapes"][0]["keys"][0]
check("a keyframe takes what it leaves out from the shape", (half["s"], half["y"], half["d"]), (0.4, 0.7, 0))
for d, want in (
    ("M0 0h10v10H0z", [(0, 0), (10, 0), (10, 10), (0, 10)]),
    ("m5 5 l5 0 0 5", [(5, 5), (10, 5), (10, 10)]),
    ("M0 0Q5 10 10 0T20 0", (20, 0)),
    ("M0 0C0 5 10 5 10 0S20-5 20 0", (20, 0)),
    ("M0 0A5 5 0 0 1 10 0", (10, 0)),
):
    points = shapes.flat(d)[0][0]
    near = np.allclose(points, want) if isinstance(want, list) else np.allclose(points[-1], want)
    check(f"the outline {d} is read right", bool(near))
arc = shapes.flat("M0 0A5 5 0 0 1 10 0")[0][0]
check("...an arc keeps its distance", bool(np.allclose(np.hypot(arc[:, 0] - 5, arc[:, 1]), 5)))

line = {
    "id": "l",
    "shape": "line",
    "start": 0,
    "len": 1,
    "x": 0.5,
    "y": 0.5,
    "w": 0.8,
    "ratio": 0.02,
    "fill": "",
    "stroke": "#ffffff",
    "line": 10,
}
rider = {**line, "id": "r", "shape": "plane", "along": "l", "turn": True, "keys": [{"t": 0, "p": 0}, {"t": 1, "p": 1}]}
both = {"l": line, "r": rider}
spots = [shapes.place(rider, t, both, 1000, 1000) for t in (0, 0.5, 0.999)]
check("a shape travels along another one's line", [round(p["x"], 2) for p in spots], [0.1, 0.5, 0.9])
upright = {**line, "rotate": 90}
check("...and points where it is going", round(shapes.place(rider, 0.5, {"l": upright, "r": rider}, 1000, 1000)["r"]), 90)
drawn = shapes.picture([{**line, "draw": 0.5}], 0.5, 1000, 1000)
check("half a line is half drawn", (int(drawn[500, 300, 3]), int(drawn[500, 700, 3])), (255, 0))
check("a shape that isn't on screen isn't drawn", int(shapes.picture([line], 2, 200, 200)[..., 3].max()), 0)

crossing = {**line, "id": "m", "start": 3, "len": 4, "keys": [{"t": 0, "x": 0.1}, {"t": 1, "x": 0.9}]}
parts = shapes.runs([{**line, "len": 10}, crossing], 12, 540, 960, 30)
check(
    "still parts are one picture, moving ones a film",
    [(round(a, 2), round(b, 2), s) for a, b, s in parts][:3],
    [(0, 3, True), (3, 4, False), (4, 7, True)],
)


# ---- the person's own Shapes list
ctx.set_uid(auth.LOCAL_ID)


def mine():
    return c.get("/api/elements").json()["elements"]


check("the list starts empty", mine(), [])
FILMS = [{"id": "a1", "kind": "anim", "name": "smoke", "duration": 2, "code": "function draw(){}", "width": 1080, "height": 1920}]
TRAIL = {
    "do": "add_shape",
    "id": "line",
    "shape": "drawing",
    "paths": [{"d": "M0 90L100 10", "line": 20}],
    "w": 1,
    "ratio": 1.7778,
    "start": 2,
    "len": 3,
}
BADGE = [
    {**TRAIL, "group": "g"},
    {
        "do": "add_shape",
        "id": "top",
        "shape": "plane",
        "along": "line",
        "start": 2,
        "len": 3,
        "keys": [{"t": 0, "p": 0}, {"t": 3, "p": 1}],
        "group": "g",
    },
    {"do": "add_text", "id": "say", "text": "Go", "start": 3, "len": 1, "y": 0.8, "size": 100, "group": "g"},
    {"do": "save_element", "group": "g", "name": "fly-away", "words": "plane ticket"},
]
kept = commands.keep(commands.work(editor.empty_timeline(), assets, BADGE))[0]
check("a drawn thing is kept, with a tidy name", (kept["name"], kept["kind"], kept["len"]), ("Fly away", "layers", 3))
check("...counted from its own start", ([x["start"] for x in kept["shapes"]], kept["texts"][0]["start"]), ([0, 0], 1))
commands.keep(commands.work(editor.empty_timeline(), assets, BADGE))
check("the very same thing is kept once", len(mine()), 1)
used = run({"do": "add_element", "element": "fly away", "id": "again", "start": 5, "len": 1.5})
check("it can be used by its name, faster", [(x["start"], x["len"], x["group"]) for x in used["shapes"]], [(5, 1.5, "again")] * 2)
check(
    "...its words come too, in time", (used["texts"][0]["start"], used["texts"][0]["len"], used["texts"][0]["group"]), (5.5, 0.5, "again")
)
check("...and it follows its own copy of the line", used["shapes"][1]["along"], used["shapes"][0]["id"])
wide = elements.place(kept, "16:9", 0)


def where(both, frame, at):
    """Its place on screen in pixels from the middle, and how wide it is."""
    w, h = editor.SHAPES[frame]
    spot = shapes.place(both["shapes"][1], at, {x["id"]: x for x in both["shapes"]}, w, h)
    return np.array([(spot["x"] - 0.5) * w, (spot["y"] - 0.5) * h, spot["s"] * w])


ratio = 1080 / 1920
tall = elements.place(kept, "9:16", 0)
check("in a wide frame it looks the same, only smaller", bool(np.allclose(where(wide, "16:9", 2), where(tall, "9:16", 2) * ratio, atol=1)))
check("...its lines too", wide["shapes"][0]["paths"][0]["line"], round(20 * ratio, 2))
film = commands.keep(
    commands.work(
        editor.empty_timeline(),
        FILMS,
        [{"do": "add_overlay", "id": "o", "asset": "a1"}, {"do": "save_element", "id": "o", "name": "Smoke"}],
    )
)[0]
check("an animation is kept as its code", (film["kind"], film["len"], "shapes" in film), ("video", 2, False))
check(
    "a video of the person's can't be",
    refused({"do": "add_overlay", "id": "o", "asset": RED}, {"do": "save_element", "id": "o", "name": "x"}),
    lambda s: "can't be kept" in s,
)
check("something not in the list is named", refused({"do": "add_element", "element": "ghost"}), lambda s: "ghost" in s)
wrong = [{"do": "add_shape", "id": "q", "shape": "star"}, {"do": "save_element", "id": "q", "name": "Star"}, {"do": "nope"}]
check("a failed batch keeps nothing", (bool(refused(*wrong)), len(mine())), (True, 2))

made = c.post(
    "/api/elements", json={"name": "Fly away", "shapes": [{"id": "x", "shape": "heart", "w": 0.2, "fill": "#ff0000"}]}, headers=ORIGIN
)
check("the page can keep one: a taken name gets a number", (made.status_code, made.json()["name"]), (200, "Fly away 2"))
check("nothing drawn is refused", c.post("/api/elements", json={"name": "x"}, headers=ORIGIN).status_code, 400)
ident = made.json()["id"]
check("...renamed", c.put(f"/api/elements/{ident}", json={"name": "Love"}, headers=ORIGIN).json()["name"], "Love")
got = c.post(f"/api/editor/{pid}/elements/{ident}", json={"frame": "9:16", "at": 2}, headers=ORIGIN).json()
check("...used at the playhead, as one thing", (got["shapes"][0]["start"], "group" in got["shapes"][0], got["assets"]), (2, False, None))
got = c.post(f"/api/editor/{pid}/elements/{film['id']}", json={"frame": "9:16", "at": 1}, headers=ORIGIN).json()
check(
    "an animation joins the edit's files, to be drawn",
    (got["assets"][-1]["id"], got["assets"][-1]["ready"]),
    (got["overlays"][0]["asset"], False),
)
c.delete(f"/api/editor/{pid}/assets/{got['overlays'][0]['asset']}", headers=ORIGIN)
check("...deleted", (c.delete(f"/api/elements/{ident}", headers=ORIGIN).status_code, len(mine())), (200, 2))
check("one that is gone", c.delete(f"/api/elements/{ident}", headers=ORIGIN).status_code, 404)

# ---- MCP: the same commands, and an open page that doesn't lose them
c.put("/api/assistant", json={"on": True}, headers=ORIGIN)


def tool(name, /, **args):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    r = c.post("/mcp", json=body, headers={"Authorization": f"Bearer {mcp.key()}"}).json()["result"]
    return json.loads(r["content"][0]["text"]), r["isError"]


check("an assistant sees the edits", tool("list_edits")[0]["edits"][0]["edit_id"], pid)
check("...and can read the guide", "add_shape" in tool("editor_guide")[0]["commands"])
check("...and what is in the Shapes list", [x["name"] for x in tool("editor_guide")[0]["shapes_list"]], ["Smoke", "Fly away"])
seen, wrong = tool(
    "edit_timeline",
    edit_id=pid,
    commands=[
        {"do": "add_clip", "id": "one", "asset": RED, "len": 1},
        {"do": "add_clip", "id": "two", "asset": BLUE, "len": 4},
        {"do": "set_speed", "id": "two", "times": 2},
        {"do": "transition", "kind": "wipeleft", "len": 1},
        {"do": "add_shape", "id": "box", "shape": "rect", "fill": "#00ff00", "w": 0.2, "y": 0.2, "start": 0, "len": 2, "keys": TWO_KEYS},
        {
            "do": "add_shape",
            "id": "logo",
            "shape": "rect",
            "fill": "#ffffff",
            "opacity": 0.5,
            "w": 0.2,
            "x": 0.5,
            "y": 0.6,
            "start": 0,
            "len": 3,
        },
        {"do": "set_speed", "id": "box", "len": 1},
    ],
)
check("...and edit one", (wrong, [x["id"] for x in seen["timeline"]["main"]]), (False, ["one", "two"]))
check(
    "a wrong command is explained to it",
    tool("edit_timeline", edit_id=pid, commands=[{"do": "x"}]),
    lambda r: r[1] and "Command 1" in r[0]["error"],
)
check("an edit that isn't there", tool("read_edit", edit_id="../../x")[1])
check("a new one can be started", tool("open_edit", name="From Codex")[0]["name"], "From Codex")
state = c.get(f"/api/editor/{pid}/outside").json()["outside"]
check("an open page is told", state, 1)
old = c.put(f"/api/editor/{pid}", json={"timeline": editor.empty_timeline(), "outside": 0}, headers=ORIGIN)
check("...and an old page can't save over it", (old.status_code, len(c.get(f"/api/editor/{pid}").json()["timeline"]["main"])), (409, 2))
now = c.get(f"/api/editor/{pid}").json()["timeline"]
check("...a page that knows can", c.put(f"/api/editor/{pid}", json={"timeline": now, "outside": 1}, headers=ORIGIN).status_code, 200)

# ---- the finished file
seen, _ = tool("export_edit", edit_id=pid)
check("an assistant can export", seen["export"]["state"], "done")
made = Path(seen["export"]["file"])
took = subprocess.run(
    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(made)], capture_output=True, text=True
)
check("a sped-up clip makes the video shorter", abs(float(took.stdout) - 3) < 0.1)


def colours(at, *spots):
    out = work / "shot.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(at), "-i", str(made), "-frames:v", "1", str(out)], check=True)
    with Image.open(out) as shot:
        return ["".join("1" if v > 128 else "0" for v in shot.convert("RGB").getpixel(s)) for s in spots]


check("half way through the wipe: both clips", colours(1.5, (100, 1600), (1000, 1600)), ["100", "001"])
check("after it: the second one", colours(2.5, (100, 1600)), ["001"])
check("the shape has crossed by the time it was given", colours(0.95, (1050, 384), (540, 384)), ["010", "100"])
raw = subprocess.run(
    ["ffmpeg", "-v", "error", "-ss", "2.2", "-t", "0.5", "-i", str(made), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
    capture_output=True,
)
heard = np.frombuffer(raw.stdout, np.int16).astype(float)
pitch = np.abs(np.fft.rfft(heard)).argmax() * 8000 / len(heard)
check("the sound is faster, not higher", math.isclose(pitch, 880, abs_tol=12))

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
