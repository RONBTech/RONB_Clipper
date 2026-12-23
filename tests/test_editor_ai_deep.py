"""The editor's AI chat, its animations and layouts, through the web routes. ffmpeg is real; the AIs are stand-ins."""

import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DATA = Path(tempfile.mkdtemp(prefix="ronbclips-editor-ai-"))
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

from studio import ai, db, editor, editor_ai, jobs, programs, render, server  # noqa: E402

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


work = Path(tempfile.mkdtemp(prefix="ronbclips-editor-ai-files-"))
for name, colour in (("one", "red"), ("two", "lime"), ("three", "blue"), ("facecam", "white")):
    ffmpeg("-f", "lavfi", "-i", f"color={colour}:s=320x180:r=30:d=2", "-pix_fmt", "yuv420p", str(work / f"{name}.mp4"))

# ---- the sealed box: strangers' code runs there, so its rules are checked word for word
box = c.get("/media/anim-box")
rules = box.headers["content-security-policy"]
check("the box has no origin of its own", rules.startswith("sandbox allow-scripts;") and "allow-same-origin" not in rules)
check("...and no network", "default-src 'none'" in rules and "connect-src" not in rules)
check("...and only the app may show it", (box.headers["x-frame-options"], "frame-ancestors 'self'" in rules), ("SAMEORIGIN", True))
check("...and refuses to run without its seal", box.text.count("self.origin") >= 2)
check("every other page still can't be framed", c.get("/").headers["x-frame-options"], "DENY")
check("...and has no eval", "unsafe-eval" not in c.get("/").headers["content-security-policy"])

# ---- reading an answer
got = editor_ai.read_answer('Did it.\n```anim name=a duration=99\nfunction draw(){}\n```\n```edit\n[{"do": "remove"}]\n```')
check(
    "words, code and commands are told apart",
    (got["words"], got["animations"][0]["name"], got["animations"][0]["duration"], got["commands"], got["ask"]),
    ("Did it.", "a", 15.0, [{"do": "remove"}], None),
)
got = editor_ai.read_answer("I can't mask.")
check("an answer of only words changes nothing", (got["words"], got["animations"], got["commands"]), ("I can't mask.", [], None))
got = editor_ai.read_answer('```ask\n{"question": "Which?", "options": ["A", "B", "C", "D", "E"]}\n```')
check("a question comes with at most four answers", got["ask"], {"question": "Which?", "options": ["A", "B", "C", "D"]})
try:
    editor_ai.read_answer("x\n```edit\n{broken\n```")
    check("broken commands are refused", False)
except editor.Problem as error:
    check("broken commands are refused", "valid JSON" in str(error))

# ---- a whole turn of the chat, with a stand-in for the AI
pid = c.post("/api/editor", json={"name": "t"}, headers=ORIGIN).json()["id"]
ids = {}
for name in ("one", "two", "three", "facecam"):
    with (work / f"{name}.mp4").open("rb") as f:
        r = c.post(f"/api/editor/{pid}/assets", files={"file": (f"{name}.mp4", f)}, headers=ORIGIN).json()
    ids[name] = (r.get("assets") or [r])[-1]["id"]
asked = []


def ask(*answers, message="do it", timeline=None, provider="claude", model="", at=0.5, drawn="ask"):
    """One turn, with these answers from the AI: the last one is given again if it is asked more often."""
    left = list(answers)
    editor_ai._ask, real = (
        (lambda p, m, prompt: asked.append((p, m, prompt)) or (left.pop(0) if len(left) > 1 else left[0])),
        editor_ai._ask,
    )
    try:
        tid = c.post(
            f"/api/editor/{pid}/chat",
            json={
                "provider": provider,
                "model": model,
                "message": message,
                "timeline": timeline or editor.empty_timeline(),
                "at": at,
                "drawn": drawn,
            },
            headers=ORIGIN,
        ).json()["id"]
        for _ in range(100):
            task = c.get(f"/api/tasks/{tid}").json()
            if task["status"] != "running":
                return task
            time.sleep(0.05)
        return task
    finally:
        editor_ai._ask = real


rows = [
    {"id": f"o{n}", "asset": ids[name], "in": 0, "len": 1, "start": 0, "x": 0.5, "y": (n + 0.5) / 3, "w": 1, "h": 1 / 3}
    for n, name in enumerate(("one", "two", "three"))
]
plan = {
    "shape": "9:16",
    "main": [{"id": "g", "gap": True, "len": 1}, {"id": "m", "asset": ids["facecam"], "in": 0, "len": 1}],
    "overlays": [*rows, {"id": "p", "asset": "plane", "in": 0, "len": 0.2, "start": 1.4, "x": 0.5, "y": 0.5, "w": 1}],
}
commands = [
    {"do": "add_gap", "len": 1},
    {"do": "add_clip", "asset": ids["facecam"], "len": 1},
    {"do": "arrange", "assets": [ids["one"], ids["two"], ids["three"]], "start": 0, "len": 1},
    {"do": "add_overlay", "asset": "plane", "start": 1.4, "len": 0.2},
]
ANIM = "```anim name=plane duration=0.2\nfunction draw(ctx){}\n```\n"


def edit(*list_of):
    return "```edit\n" + json.dumps(list(list_of)) + "\n```"


answer = "Stacked.\n" + ANIM + edit(*commands)
task = ask(answer, model="sonnet")
result = task["result"]
check("the commands are explained to it", all(x in asked[-1][2] for x in ("set_speed", "add_shape", "dissolve", "Layers I can edit")))
check("the chosen AI and model are asked", asked[-1][:2], ("claude", "sonnet"))
check("...and told the files' names and the wish", all(x in asked[-1][2] for x in ("facecam.mp4", "THE PERSON ASKS\ndo it")))
anim = result["assets"][-1]
check(
    "the animation joins the files, not yet drawn",
    (anim["kind"], anim["ready"], anim["width"], anim["height"]),
    ("anim", False, 1080, 1920),
)
check("...and the timeline points at it", result["timeline"]["overlays"][-1]["asset"], anim["id"])
check("boxes keep their height", [round(x.get("h", 0), 3) for x in result["timeline"]["overlays"]], [0.333, 0.333, 0.333, 0])
check("nothing is saved until the page does it", c.get(f"/api/editor/{pid}").json()["timeline"]["overlays"], [])
loose = ask("Here.\n```anim name=x duration=1\nfunction draw(){}\n```", at=0.5)["result"]["timeline"]["overlays"]
check("an animation left unplaced goes to the playhead", [(x["start"], x["w"]) for x in loose], [(0.5, 1)])
# ---- layers or a video: the AI asks, the person picks, or has picked for good
wish = ask('```ask\n{"question": "How?", "options": ["Layers I can edit", "One video"]}\n```')["result"]
check("a question changes nothing", (wish["timeline"], wish["reply"], wish["ask"]["options"][0]), (None, "How?", "Layers I can edit"))
ask("ok", drawn="layers")
check("chosen for good: it is told, not asked", "chose LAYERS" in asked[-1][2] and "has not chosen" not in asked[-1][2])

# ---- mistakes: one chance to put them right, and nothing half done
before = len(c.get(f"/api/editor/{pid}").json()["assets"])
count = len(asked)
wrong, right = ANIM + edit({"do": "fly"}), "Better.\n" + edit({"do": "add_text", "text": "Hi"})
fixed = ask(wrong, right)["result"]
check("a wrong command goes back to the AI once", (len(asked) - count, "no command 'fly'" in asked[-1][2]), (2, True))
check("...and the better answer is used", (fixed["reply"], fixed["timeline"]["texts"][0]["text"]), ("Better.", "Hi"))
failed = ask(wrong)
check("wrong twice: said plainly", (failed["status"], "nothing was changed" in failed["error"]), ("error", True))
check("...and no animation is left behind", len(c.get(f"/api/editor/{pid}").json()["assets"]), before)


# ---- what it builds goes into the Shapes list
def names():
    return [x["name"] for x in c.get("/api/elements").json()["elements"]]


had = names()
check("the animations it made are there", "Plane" in had)
two = [{"do": "add_shape", "id": f"r{n}", "shape": x, "group": "space-rocket"} for n, x in enumerate(("rect", "triangle"))]
done = ask(edit(*two), message="a rocket please")["result"]
check("something built is kept, even when the AI forgets to", (done["saved"], names()[0]), (["Space rocket"], "Space rocket"))
check("...and the AI hears of it next time", "Space rocket" in (ask("ok") and asked[-1][2]))
check("...it can be found by what was asked", "rocket please" in c.get("/api/elements").json()["elements"][0]["words"])
done = ask(edit(*two, {"do": "save_element", "group": "space-rocket", "name": "My ship"}), timeline=None)["result"]
check("named by the AI: kept once", (done["saved"], len(names())), (["Space rocket"], len(had) + 1))
done = ask(edit({"do": "add_shape", "shape": "star"}))["result"]
check("a plain star isn't kept", (done["saved"], len(names())), ([], len(had) + 1))
done = ask(edit({"do": "add_element", "element": "Space rocket"}))["result"]
check("using one doesn't keep it again", (done["saved"], len(done["timeline"]["shapes"]), len(names())), ([], 2, len(had) + 1))
check("an odd model name is refused", ask("x", model="a; rm")["status"], "error")
check("an empty wish is refused", ask("x", message="  ")["status"], "error")
bad = {**plan, "main": [{"id": "m", "asset": anim["id"], "len": 1}]}
check("an animation can't go on the video row", editor.clean_timeline(bad, result["assets"])["main"], [])

# ---- drawing it, and the finished file
c.put(f"/api/editor/{pid}", json={"timeline": result["timeline"]}, headers=ORIGIN)
frames = f"/api/editor/{pid}/assets/{anim['id']}/frames"


def png(size=(1080, 1920)):
    picture = Image.new("RGBA", size, (0, 0, 0, 0))
    picture.paste((255, 0, 255, 255), (0, 0, size[0] // 2, size[1]))  # the left half is drawn, the right is see-through
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def give(*files, to=frames):
    return c.post(to, files=[("files", (n, data, "image/png")) for n, data in files], headers=ORIGIN).status_code


check("a picture of the wrong size is refused", give(("0.png", png((10, 10)))), 400)
check("...and one that isn't a picture", give(("0.png", b"<svg/>")), 400)
check("...and one past the end", give(("6.png", png())), 400)
check("...and one with a path for a name", give(("../0.png", png())), 400)
check("...and one for an ordinary video", give(("0.png", png()), to=f"/api/editor/{pid}/assets/{ids['one']}/frames"), 400)
c.post(f"/api/editor/{pid}/export", json={"what": "video", "format": "mp4"}, headers=ORIGIN)
check("exporting too early says so", "still being drawn" in c.get(f"/api/editor/{pid}").json()["export"].get("error", ""))
check("a half-drawn animation isn't finished", c.post(f"/api/editor/{pid}/assets/{anim['id']}/drawn", headers=ORIGIN).status_code, 400)
check("all its pictures are taken", give(*[(f"{n}.png", png()) for n in range(6)]), 200)
made = c.post(f"/api/editor/{pid}/assets/{anim['id']}/drawn", headers=ORIGIN).json()
check("then it is ready", made["assets"][4]["ready"], True)
c.post(f"/api/editor/{pid}/export", json={"what": "video", "format": "mp4"}, headers=ORIGIN)
state = c.get(f"/api/editor/{pid}").json()["export"]
check("the export works", state["state"], "done")


folder = next(p for p in DATA.rglob(pid) if p.is_dir())


def pixels(at, *spots):
    out = work / "shot.png"
    ffmpeg("-ss", str(at), "-i", str(folder / state["file"]), "-frames:v", "1", str(out))
    with Image.open(out) as shot:
        return ["".join("1" if v > 128 else "0" for v in shot.convert("RGB").getpixel(s)) for s in spots]


check("three rows, each filling its box", pixels(0.5, (20, 320), (1060, 960), (540, 1600)), ["100", "010", "001"])
check("then the facecam", pixels(1.2, (540, 960)), ["111"])
check("the animation on top, see-through where nothing is drawn", pixels(1.5, (200, 960), (900, 960)), ["101", "111"])

faded = editor.clean_timeline({**plan, "overlays": [{**rows[0], "h": None, "w": 4, "len": 2, "fade": 0.8}]}, result["assets"])
check("numbers stay in range", (faded["overlays"][0]["w"], faded["overlays"][0]["fade"], "h" in faded["overlays"][0]), (2, 0.8, False))
c.put(f"/api/editor/{pid}", json={"timeline": {**faded, "main": [{"id": "m", "asset": ids["facecam"], "in": 0, "len": 2}]}}, headers=ORIGIN)
c.post(f"/api/editor/{pid}/export", json={"what": "video", "format": "mp4"}, headers=ORIGIN)
state = c.get(f"/api/editor/{pid}").json()["export"]
check("an overlay fades in", pixels(0.04, (540, 320)) + pixels(1.0, (540, 320)), ["111", "100"])
other = loose[0]["asset"]
give(("0.png", png()), to=f"/api/editor/{pid}/assets/{other}/frames")
check("a file removed while it is drawn leaves nothing", c.delete(f"/api/editor/{pid}/assets/{other}", headers=ORIGIN).status_code, 200)
check("...not even its pictures", list((folder / "assets").glob(f"{other}*")), [])

# ---- who can be asked
real_find, real_codex = programs.find_claude, programs.find_codex
programs.find_claude, programs.find_codex = (lambda: "/x/claude"), (lambda: "/x/codex")
ai.save("openai", ["m-1", "m-2"], "", "sk-secret-secret-1", "Mine")
listed = c.get("/api/editor-ai").json()["providers"]
check("Claude Code, Codex and saved keys are offered", [p["id"] for p in listed][:2] + [listed[2]["id"][:4]], ["claude", "codex", "key:"])
check("...a key with its own models", [m["id"] for m in listed[2]["models"]], ["m-1", "m-2"])
check("...but never the key", "sk-secret" not in json.dumps(listed))

ran = []


def fake_run(command, **kw):
    ran.append((command, kw))
    if "--output-last-message" in command:
        Path(command[command.index("--output-last-message") + 1]).write_text("from codex", encoding="utf-8")
    return subprocess.CompletedProcess(command, 0, json.dumps({"type": "result", "result": "from claude"}), "")


real_run, programs.subprocess.run = subprocess.run, fake_run
try:
    said = [editor_ai._ask("claude", "opus", "hello"), editor_ai._ask("codex", "", "hello")]
finally:
    programs.subprocess.run = real_run
check("both programs answer", said, ["from claude", "from codex"])
claude, codex = ran[0][0], ran[1][0]
check("Claude Code gets the model, and no tools", (claude[claude.index("--model") + 1], claude[claude.index("--tools") + 1]), ("opus", ""))
check("...none of the person's connections either", "--strict-mcp-config" in claude)
check("Codex may only read", codex[codex.index("--sandbox") + 1], "read-only")
check("the question goes in quietly, not on the command line", all("hello" not in x[0] and x[1]["input"].endswith("hello") for x in ran))
programs.find_claude, programs.find_codex = real_find, real_codex

sent = []


class Answer:
    status_code = 200
    headers = {"content-type": "application/json"}

    def __init__(self, data):
        self.data, self.text = data, json.dumps(data)

    def json(self):
        return self.data


ANSWERS = {
    "openai": {"choices": [{"message": {"content": "hi"}}]},
    "anthropic": {"content": [{"type": "text", "text": "hi"}]},
    "gemini": {"candidates": [{"content": {"parts": [{"text": "hi"}]}}]},
}
CUT = {
    "openai": {"choices": [{"message": {"content": "h"}, "finish_reason": "length"}]},
    "anthropic": {"content": [], "stop_reason": "max_tokens"},
    "gemini": {"candidates": [{"finishReason": "MAX_TOKENS"}]},
}
real_post = editor_ai.httpx.post
for service in ANSWERS:
    entry = {"id": "9", "provider": service, "models": ["m"], "base_url": "", "key": "k"}
    editor_ai.httpx.post = lambda url, **kw: sent.append((url, kw)) or Answer(ANSWERS[service])  # noqa: B023
    check(f"{service}: a saved key answers", editor_ai._ask_key(entry, "m", "q"), "hi")
    editor_ai.httpx.post = lambda url, **kw: Answer(CUT[service])  # noqa: B023
    try:
        editor_ai._ask_key(entry, "m", "q")
        check(f"{service}: a cut-off answer is not used", False)
    except RuntimeError as error:
        check(f"{service}: a cut-off answer is not used", "cut off" in str(error))
editor_ai.httpx.post = real_post
check("each goes to its own address", len({x[0].split("/")[2] for x in sent}), 3)

print("ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
