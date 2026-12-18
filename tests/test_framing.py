"""Zoom and Custom layouts: the box somebody drew is the box ffmpeg makes."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATA = Path(tempfile.mkdtemp(prefix="ronbclips-framing-"))
os.environ["RONBCLIPS_DATA"] = str(DATA)
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_ENCODER="x264",
    PYTHONIOENCODING="utf-8",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image  # noqa: E402

from studio import auth, captions, creators, ctx, db, jobs, render  # noqa: E402

db.init()

fails = []


def check(name, got, expected):
    ok = got == expected
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got {got!r}, expected {expected!r}"))
    if not ok:
        fails.append(name)


def refused(value):
    try:
        captions.clean_frame(value)
    except ValueError:
        return True
    return False


# ---- the numbers
check("nothing chosen is the whole screen", captions.clean_frame({}), captions.FRAME)
wild = captions.clean_frame({"top": 0.9, "bottom": 0.1, "zoom": 99, "x": -3, "y": "0.25"})
check("every number is kept inside its range, and the box keeps a height", (wild["top"], wild["bottom"], wild["zoom"]), (0.8, 1.0, 4.0))
check("...and the text ones are read", (wild["x"], wild["y"]), (0.0, 0.25))
check("nonsense is refused", (refused("big"), refused({"top": "x"}), refused({"zoom": float("nan")})), (True, True, True))
check("the box in pixels", captions.frame_box({"top": 0.25, "bottom": 0.75}), (480, 960))
check("Zoom fills the screen", captions.geometry(1920, 1080, "zoom")[:2], ("zoom", render.H))
check("...with no blurred bands", "split" in render._filter("zoom", render.H), False)
check("text goes around a custom box", captions.geometry(1920, 1080, "custom", {"top": 0.25, "bottom": 0.7}), ("custom", 864, 290, 1524))
check("...and on it when it fills the screen", captions.geometry(1920, 1080, "custom", {})[2:], (300, 1380))
check("a custom box is used for an upright video too", captions.geometry(1080, 1920, "custom", {"top": 0.3})[0], "custom")

# ---- what is saved
check(
    "the old Fill screen choice means Zoom", (jobs.clean_options({"layout": "crop"})["layout"], "crop" in render.LAYOUTS), ("zoom", False)
)
check("a framing is kept with the options", jobs.clean_options({"frame": {"top": 0.1}})["frame"]["top"], 0.1)
with ctx.as_user(auth.LOCAL_ID):
    made = creators.create({"name": "Framing", "layout": "custom", "frame": {"top": 0.2, "bottom": 0.8}})
check("a creator remembers their box", (made["layout"], made["frame"]["top"], made["frame"]["bottom"]), ("custom", 0.2, 0.8))

# ---- a real render: red on the left, blue on the right
work = Path(tempfile.mkdtemp(prefix="ronbclips-framing-video-"))
src = work / "two.mp4"
subprocess.run(
    ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=320x360:r=30:d=2", "-f", "lavfi"]
    + ["-i", "color=blue:s=320x360:r=30:d=2", "-filter_complex", "hstack", "-pix_fmt", "yuv420p", str(src)],
    check=True,
    timeout=120,
)


def colour(video, y):
    shot = work / "f.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1", "-i", str(video), "-frames:v", "1", str(shot)], check=True, timeout=60)
    r, g, b = Image.open(shot).convert("RGB").getpixel((540, y))
    # the blurred fill around the box is dimmed, so it is never this bright
    return "red" if r > 200 and b < 60 else "blue" if b > 200 and r < 60 else "other"


render.install_fonts()
base = {"start": 0.0, "end": 2.0, "layout": "custom", "captions": False}
for name, x, expected in (("left", 0.0, "red"), ("right", 1.0, "blue")):
    clip = dict(base, frame={"top": 0.25, "bottom": 0.75, "zoom": 2, "x": x})
    out = render.render_clip(src, work / "out", name, clip, [], 640, 360)
    video = work / "out" / f"{name}.mp4"
    check(f"moved to the {name}, the box shows that side", (colour(video, 960), out["layout"]), (expected, "custom"))
    check(f"...inside its edges only ({name})", (colour(video, 300), colour(video, 1700)), ("other", "other"))

shutil.rmtree(work, ignore_errors=True)
shutil.rmtree(DATA, ignore_errors=True)
print("ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
