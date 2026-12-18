"""The framing that follows whoever is talking.

Faces and voices are made up here, so the decisions can be checked exactly and nothing is downloaded. The last part
draws a real two-colour video and renders it, to see that ffmpeg really shows what the plan says, when it says it.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

DATA = Path(tempfile.mkdtemp(prefix="ronbclips-speaker-"))
os.environ["RONBCLIPS_DATA"] = str(DATA)
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_ENCODER="x264",
    PYTHONIOENCODING="utf-8",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from studio import captions, render, speaker  # noqa: E402

fails = []


def check(name, got, expected):
    ok = got == expected
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got {got!r}, expected {expected!r}"))
    if not ok:
        fails.append(name)


FPS = speaker.FPS
random = np.random.default_rng(1)
WIDE, HIGH = speaker.PATCH[0] + 2 * speaker.MARGIN, speaker.PATCH[1] + 2 * speaker.MARGIN
STILL = random.integers(0, 255, (HIGH, WIDE)).astype(np.float32)


def face(x, talking=False, y=200, h=100):
    mouth = random.integers(0, 255, (HIGH, WIDE)).astype(np.float32) if talking else STILL
    return {"box": (float(x), float(y), h * 0.8, float(h)), "mouth": mouth, "upper": STILL}


def scene(who, lefts=(100.0, 600.0)):
    """Looks at two people side by side: who[i] is the one moving their mouth at look i."""
    return [[face(x, talking=who[i] == k) for k, x in enumerate(lefts)] for i in range(len(who))]


def flat(n):
    return [np.zeros((36, 64), np.float32)] * n


def sides(plan):
    return [(a, b, "-" if not box else "left" if box[0] + box[2] / 2 < 480 else "right") for a, b, box in plan]


BLANK = {0: np.full((540, 960), 128, np.uint8)}

# ---- cuts, and who is who
thumbs = flat(20) + [np.full((36, 64), 200, np.float32)] * 15
check("a change of camera starts a new shot", speaker.shots(thumbs), [(0, 20), (20, 35)])
check("no video, no shots", speaker.shots([]), [])
two = scene([0] * 30)
two[5].append(face(350))  # a face seen once is not a person
tracks = speaker.people(two, 0, 30)
check("two people, left to right; a flicker is left out", [round(t[0]["box"][0]) for t in tracks], [100, 600])

# ---- mouths
moving = [speaker.mouth_movement(t, 0, 60) for t in speaker.people(scene([0] * 30 + [1] * 30), 0, 60)]
check("the talking mouth moves, the other does not", [float(m[5:25].mean()) > 5 for m in moving], [True, False])
check("...and then the other way round", [float(m[35:55].mean()) > 5 for m in moving], [False, True])
path = speaker.who_talks(np.stack(moving), np.ones(60))
check("the picture goes to whoever is talking", (path[10], path[50]), (0, 1))
nod = np.zeros((2, 60), np.float32)
nod[0], nod[1, 20:24] = 3.0, 30.0
check("a brief movement by the listener does not move it", set(speaker.who_talks(nod, np.ones(60))), {0})
check("in silence nothing changes", set(speaker.who_talks(np.stack(moving), np.r_[np.ones(30), np.zeros(30)])), {0})

# ---- turns
path = [0] * 30 + [1] * 30
got = [(round(a, 2), round(b, 2), who) for a, b, who in speaker.turns(path, [(3.3, 3.6)])]
check("a change falls just before the word it starts on", got, [(0.0, 3.2, 0), (3.2, 6.0, 1)])
short = [0] * 30 + [1] * 5 + [0] * 25
check("a turn under a second is not shown", speaker.turns(short, []), [(0.0, 6.0, 0)])
check("nothing seen, no turns", speaker.turns([], []), [])

# ---- voices belonging to faces
voice_at = np.r_[np.zeros(30), np.ones(30)].astype(int)
movement = np.stack([np.r_[np.full(30, 1.0), np.full(30, 8.0)], np.r_[np.full(30, 4.0), np.full(30, 2.0)]])
# here the second face moves more while voice 0 talks than at other times, and the first while voice 1 talks
chosen = speaker.faces_for_voices(voice_at, [([0, 1], movement)], [(0, 60)])[0]
check("a voice goes to the face that moves more when it is heard", chosen, {0: 1, 1: 0})
alone = speaker.faces_for_voices(np.zeros(60, int), [([0, 1], movement)], [(0, 60)])[0]
check("with one voice, the busiest mouth is its owner", alone, {0: 0})
silent = np.full(60, -1)
silent[20:40] = 1
check("silence keeps whoever was there", speaker.follow_voices(silent, {1: 1})[::20], [1, 1, 1])
same = speaker.seats([speaker.people(scene([0] * 20), 0, 20), speaker.people(scene([0] * 20), 0, 20)], [0, 0])
check("the same places on screen are the same seats after a cut", same, [[0, 1], [0, 1]])

# two camera angles with other people in some of the same places: three on one, four on the other
looks = [np.full((36, 64), shade, np.float32) for shade in (0, 60, 0)]
cuts = [(0, 100), (100, 200), (200, 500)]
angles = speaker.cameras([looks[0]] * 100 + [looks[1]] * 100 + [looks[2]] * 300, cuts)
check("a camera that comes back is recognised", angles, [0, 1, 0])
three = [{0: face(x)} for x in (100, 430, 760)]
four = [{0: face(x)} for x in (100, 320, 540, 760)]
places = speaker.seats([three, four, three], angles)
check("another camera has its own seats", set(places[0]) & set(places[1]), set())


def mouths(count, talker, length):
    moving = np.full((count, length), 0.2)
    moving[talker] = 5.0
    return moving


# one voice throughout: the left person on the first camera, the right one on the second
heard_at = np.zeros(500, int)
watched = list(zip(places, [mouths(3, 0, 100), mouths(4, 3, 100), mouths(3, 0, 300)], strict=True))
picked = speaker.faces_for_voices(heard_at, watched, cuts)
check("each camera finds its own talker among three or four people", picked[:2], [{0: 0}, {0: 3}])

# ---- the box around a person in a video call
call = np.full((540, 960), 90, np.uint8)
call[60:480, 40:470] = random.integers(60, 180, (420, 430))
call[55:485, 36:40] = call[55:485, 470:474] = call[55:60, 36:474] = call[480:485, 36:474] = 255
edges = speaker.box_borders(call, (200, 180, 100, 130))
check("the border of a call box is found, and left outside", edges, (42, 62, 468, 478))
room = random.integers(0, 255, (540, 960)).astype(np.uint8)
check("a room has no border: the whole picture", speaker.box_borders(room, (400, 180, 100, 130)), (0, 0, 960, 540))

# ---- the cut
x, y, w, h = speaker.cut_for((430, 150, 100, 130), (0, 0, 960, 540), 9 / 16)
check("a cut is the screen's shape, the face in the middle", (round(w / h, 3), round(x + w / 2)), (0.562, 480))
x, y, w, h = speaker.cut_for((400, 100, 200, 250), (0, 0, 960, 540), 9 / 16)
check("a close face gets a wider cut, so hair and headphones fit", (200 / w <= speaker.FACE_FILL + 0.001, h), (True, 540))
x, y, w, h = speaker.cut_for((880, 150, 60, 80), (500, 0, 960, 540), 9 / 16)
check("the cut never leaves the person's own box", (x >= 500, x + w <= 960), (True, True))

# ---- the whole answer
words = [(i * 0.5, i * 0.5 + 0.4) for i in range(16)]
faces = scene([0] * 40 + [1] * 40)
plan = speaker.arrange(faces, flat(80), BLANK, (960, 540), words, 960, 540)
check("the plan shows the left person, then the right one", [s for *_, s in sides(plan)], ["left", "right"])
check("...changing where the speaker does", abs(plan[0][1] - 4.0) <= 0.6, True)


def voices_swapped():
    return [(0.0, 4.0, 0), (4.0, 8.0, 1)]


heard = speaker.arrange(faces, flat(80), BLANK, (960, 540), words, 960, 540, hear=voices_swapped)
check("with voices too, the same answer", [s for *_, s in sides(heard)], ["left", "right"])
asked = []
speaker.arrange([[face(400)]] * 30, flat(30), BLANK, (960, 540), words, 960, 540, hear=lambda: asked.append(1))
check("with one person on screen the voices are not even asked for", asked, [])
check("nobody on screen: no plan", speaker.arrange([[]] * 30, flat(30), BLANK, (960, 540), words, 960, 540), None)
mixed = speaker.arrange([[face(400)]] * 30 + [[]] * 30, flat(30) + thumbs[20:] * 2, BLANK, (960, 540), words, 960, 540)
check("a stretch with nobody (a chart) is left whole", [bool(box) for *_, box in mixed], [True, False])

# ---- the picture ffmpeg is asked for
check("the layout is offered", "speaker" in render.LAYOUTS, True)
check("its captions sit where the full-screen ones do", captions.geometry(1920, 1080, "speaker")[1:], (render.H, 300, 1380))
many = [(i, i + 1, (0, 0, 200 + 20 * i, 360 + 36 * i)) for i in range(6)]
graph = render._speaker_filter(many, 960, 540)
check("never more than a few sizes of cut", graph.count("]crop="), render.SIZES)
with patch.object(speaker, "available", return_value=False):
    check("without the face finder there is no plan", speaker.plan("x.mp4", 0, 10, words, 960, 540), None)

# ---- a real render
work = Path(tempfile.mkdtemp(prefix="ronbclips-speaker-video-"))
src = work / "two.mp4"
subprocess.run(
    ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=320x360:r=30:d=6", "-f", "lavfi"]
    + ["-i", "color=blue:s=320x360:r=30:d=6", "-filter_complex", "hstack", "-pix_fmt", "yuv420p", str(src)],
    check=True,
    timeout=120,
)


def colour(video, at, x=540):
    shot = work / "f.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(at), "-i", str(video), "-frames:v", "1", str(shot)], check=True, timeout=60)
    r, g, b = Image.open(shot).convert("RGB").getpixel((x, 960))
    return "red" if r > 150 and b < 90 else "blue" if b > 150 and r < 90 else "mixed"


# left for two seconds (a cut wider than the screen's shape), right for two, then nobody
planned = [(0.0, 2.0, (0, 0, 320, 360)), (2.0, 4.0, (398, 0, 202, 358)), (4.0, 6.0, None)]
clip = {"start": 0.0, "end": 6.0, "layout": "speaker", "captions": False}
render.install_fonts()
with patch.object(speaker, "plan", return_value=planned):
    made = render.render_clip(src, work / "out", "a", clip, [], 640, 360)
video = work / "out" / "a.mp4"
check("the clip is made and remembers the choice", (video.is_file(), made["layout"]), (True, "speaker"))
check("first the left person, then the right", (colour(video, 1.0), colour(video, 3.0)), ("red", "blue"))
check("with nobody to show, the whole frame: both halves", (colour(video, 5.0, 270), colour(video, 5.0, 810)), ("red", "blue"))

with patch.object(speaker, "plan", return_value=None):
    made = render.render_clip(src, work / "out", "b", clip, [], 640, 360)
both = (colour(work / "out" / "b.mp4", 1.0, 270), colour(work / "out" / "b.mp4", 1.0, 810))
check("when nobody can be followed the whole frame is shown", both, ("red", "blue"))

# ---- the voice models, when the models folder cannot be written to (inside the desktop app)
import io  # noqa: E402
import tarfile  # noqa: E402

from studio import config, voices  # noqa: E402

packed, writable = work / "program" / "models", DATA / "models" / "voices"
(packed / "voices").mkdir(parents=True)
packed.chmod(0o555)  # nothing can be added to it, as in the app's own folder
(packed / "voices").chmod(0o555)


def fake_download(url, sha, to):
    if url == voices.SPLIT_URL:
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:bz2") as z:
            info = tarfile.TarInfo(voices.SPLIT_FILE)
            info.size = 5
            z.addfile(info, io.BytesIO(b"split"))
        to.write_bytes(out.getvalue())
    else:
        to.write_bytes(b"same")


with patch.object(config, "MODELS_DIR", packed), patch.object(voices, "_download", fake_download):
    check("a program folder that cannot be written to: the data folder is used", voices._folder(), writable)
    voices.ensure()
    check("the voice models are fetched into it", sorted(f.name for f in writable.iterdir()), ["embedding.onnx", "segmentation.onnx"])
    check("and are found there afterwards", voices.ready(), True)
    shutil.rmtree(writable)
    for name in ("segmentation.onnx", "embedding.onnx"):  # models that came with the program are used as they are
        (packed / "voices").chmod(0o755)
        (packed / "voices" / name).write_bytes(b"x")
    check("models that came with the program are used", voices._folder(), packed / "voices")
packed.chmod(0o755)

shutil.rmtree(work, ignore_errors=True)
shutil.rmtree(DATA, ignore_errors=True)
print("ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
