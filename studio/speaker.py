"""Who is talking, and where they are in the picture.

A podcast or an interview made into a vertical clip has to show the person who is speaking, close and whole. Cutting
the middle out of the frame shows the table between two people, or half a face.

So the clip's stretch of video is looked at ten times a second:

1. Faces are found (YuNet, a small model that ships with RONB Clips).
2. Cuts in the video are found, so a change of camera changes the framing at once.
3. Where two or more people are on screen, the voices are told apart by sound (`voices.py`). Each mouth is watched,
   and a voice belongs to the face whose mouth moves when that voice is heard, added up over every shot from the same
   camera. Without the voice models, the mouths alone decide, which is right far less often.
4. The picture is cut around that person. In a video call, where each person has a box of their own, the cut stays
   inside the box, so the borders and the neighbour are not in it.

The answer is a list of (from, to, box) with the box in source pixels, or None for a stretch with nobody to show (a
chart, a title card), which is then shown whole. Nothing here draws anything: `render.py` does.
"""

from __future__ import annotations

import itertools
import subprocess
import time
from pathlib import Path

import numpy as np

from . import halt, logs, voices
from .media import NO_WINDOW

MODEL = Path(__file__).resolve().parent / "faces" / "face_detection_yunet_2023mar.onnx"
FPS = 10  # looks per second: a mouth opens and closes several times a second
LOOK_W = 960  # width the video is looked at; faces are found on a smaller copy still
FIND_W = 640
SURE = 0.7  # how sure the model must be that it is a face
SMALL_FACE = 0.06  # a face shorter than this share of the picture is someone far off, or a poster
CUT = 22.0  # average change of a tiny grey copy between two looks that means the camera changed
SAME_CAMERA = 14.0  # two shots whose tiny grey copies differ by less than this are the same camera angle come back
PRESENT = 0.35  # a face must be there for this much of a shot to count as a person in it
PATCH = (32, 20)  # mouths are compared at one size, so a near face and a far one weigh the same
MARGIN = 4  # spare pixels around each piece, to line one look up with the next
STILL_MOUTH = 1.0  # movement below this is noise, not talking
SWITCH_COST = 8.0  # how much clearer the other person must be, for how long, before the picture moves to them
SHORTEST = 1.0  # seconds: the picture never stays on a person for less than this
NEAR_WORD = 0.6  # seconds: a change of person is moved to the start of a word this close to it
FACE_FILL = 0.48  # a face is never wider than this share of the cut: hair and headphones need room too
FACE_SHARE = 0.16  # a face smaller than this share of the cut is brought closer...
CLOSEST = 0.7  # ...but the cut is never less than this share of the height it started with
EYES_AT = 0.42  # where the middle of the face sits, from the top of the clip
EDGE_STEP = 25  # the jump in brightness that marks the border of a video-call box
EDGE_LINE = 0.92  # and how much of the line it must run along
LOOK_SECONDS = 240


def available() -> bool:
    """Is what is needed to look for faces here?"""
    if not MODEL.is_file():
        return False
    try:
        import cv2
    except ImportError:
        return False
    return hasattr(cv2, "FaceDetectorYN")


# ---- looking at the video


def _patch(cv2, grey, x: float, y: float, half_w: float):
    """A small piece of the picture around a point, at one size, with a margin."""
    wide, high = PATCH[0] + 2 * MARGIN, PATCH[1] + 2 * MARGIN
    zoom = PATCH[0] / (2 * half_w)
    move = np.array([[zoom, 0, wide / 2 - zoom * x], [0, zoom, high / 2 - zoom * y]], np.float32)
    return cv2.warpAffine(grey, move, (wide, high), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)


def _change(now, before) -> float:
    """How different a piece is from the look before, after sliding one over the other to the best fit.

    The sliding takes out head movement and the model's small wobble; what is left is a change of shape."""
    import cv2

    inner = now[MARGIN:-MARGIN, MARGIN:-MARGIN]
    inner = inner - inner.mean()
    fit = cv2.matchTemplate(before, inner, cv2.TM_CCOEFF)
    _, _, _, (x, y) = cv2.minMaxLoc(fit)
    same = before[y : y + inner.shape[0], x : x + inner.shape[1]]
    return float(np.abs(inner - (same - same.mean())).mean())


def look(path: str | Path, start: float, end: float, src_w: int, src_h: int, threads: int = 2):
    """(faces per look, tiny grey pictures, grey pictures kept for finding box borders, size looked at).

    A face is a dict: box (x, y, w, h) in looked-at pixels, "mouth" and "upper" pieces for telling who talks."""
    import cv2

    w = min(LOOK_W, src_w) // 2 * 2
    h = int(round(src_h * w / src_w / 2)) * 2
    fw = min(FIND_W, w)
    fh = int(round(h * fw / w))
    cv2.setNumThreads(max(1, threads))
    # the model is handed over as bytes: OpenCV cannot open a path with unusual letters in it on Windows
    finder = cv2.FaceDetectorYN.create("onnx", np.frombuffer(MODEL.read_bytes(), np.uint8), np.empty(0, np.uint8), (fw, fh), SURE, 0.3, 50)
    command = ["ffmpeg", "-v", "error", "-threads", str(max(1, threads)), "-ss", f"{max(0.0, start):.2f}"]
    command += ["-t", f"{end - start:.2f}", "-i", str(path), "-an", "-vf", f"fps={FPS},scale={w}:{h}"]
    command += ["-pix_fmt", "bgr24", "-f", "rawvideo", "-"]
    faces, thumbs, kept = [], [], {}
    began = time.monotonic()
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    out = proc.stdout
    if out is None:
        raise OSError("ffmpeg gave no picture")
    try:
        while True:
            raw = out.read(w * h * 3)
            if len(raw) < w * h * 3:
                break
            halt.check()  # the clip may have been deleted meanwhile
            if time.monotonic() - began > LOOK_SECONDS:
                raise TimeoutError("looking for faces took too long")
            frame = np.frombuffer(raw, np.uint8).reshape(h, w, 3)
            grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            small = cv2.resize(frame, (fw, fh), interpolation=cv2.INTER_AREA) if fw != w else frame
            _, found = finder.detect(small)
            here = []
            for f in np.asarray(found, np.float32) if found is not None else []:
                v = f[:14] * (w / fw)
                if v[3] < SMALL_FACE * h:
                    continue
                mouth_x, mouth_y = (v[10] + v[12]) / 2, (v[11] + v[13]) / 2
                half = max(3.0, 0.8 * float(np.hypot(v[10] - v[12], v[11] - v[13])))
                eyes_x, eyes_y = (v[4] + v[6]) / 2, (v[5] + v[7]) / 2
                here.append(
                    {
                        "box": (float(v[0]), float(v[1]), float(v[2]), float(v[3])),
                        "mouth": _patch(cv2, grey, mouth_x, mouth_y + 0.12 * half, half),
                        "upper": _patch(cv2, grey, eyes_x, eyes_y, half),
                    }
                )
            if len(faces) % FPS == 0:  # one picture a second is enough to find borders that do not move
                kept[len(faces)] = grey.copy()
            thumbs.append(cv2.resize(grey, (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32))
            faces.append(here)
    finally:
        out.close()
        proc.kill()
        proc.wait()
    return faces, thumbs, kept, (w, h)


# ---- making sense of it


def shots(thumbs: list) -> list:
    """(first look, one past the last) of every stretch between two cuts."""
    if not thumbs:
        return []
    starts = [0]
    for i in range(1, len(thumbs)):
        if float(np.abs(thumbs[i] - thumbs[i - 1]).mean()) > CUT and i - starts[-1] >= FPS // 2:
            starts.append(i)
    return list(zip(starts, starts[1:] + [len(thumbs)], strict=True))


def people(faces: list, first: int, last: int) -> list:
    """The faces of one shot put together by person: a list of {look number: face}, left to right."""
    tracks: list[dict] = []
    for i in range(first, last):
        taken = set()
        for face in sorted(faces[i], key=lambda f: -f["box"][3]):
            x, y, w, h = face["box"]
            best, gap = None, 0.7 * max(w, h)
            for n, track in enumerate(tracks):
                if n in taken:
                    continue
                px, py, pw, ph = track[max(track)]["box"]
                d = float(np.hypot(x + w / 2 - px - pw / 2, y + h / 2 - py - ph / 2))
                if d < gap:
                    best, gap = n, d
            if best is None:
                tracks.append({})
                best = len(tracks) - 1
            tracks[best][i] = face
            taken.add(best)
    need = max(2, PRESENT * (last - first))
    real = [t for t in tracks if len(t) >= need]
    return sorted(real, key=lambda t: float(np.median([f["box"][0] for f in t.values()])))


def mouth_movement(track: dict, first: int, last: int) -> np.ndarray:
    """How much this mouth changes at each look, beyond what the upper part of the same face does.

    A nod or a change of light changes both pieces; talking changes the mouth."""
    out = np.zeros(last - first, np.float32)
    for i in range(first + 1, last):
        now, before = track.get(i), track.get(i - 1)
        if not now or not before or any(f.get(k) is None for f in (now, before) for k in ("mouth", "upper")):
            continue
        out[i - first] = max(0.0, _change(now["mouth"], before["mouth"]) - _change(now["upper"], before["upper"]))
    half = FPS // 2
    smooth = np.convolve(np.pad(out, half, mode="edge"), np.ones(2 * half + 1) / (2 * half + 1), mode="valid")
    return np.maximum(0.0, smooth - np.percentile(smooth, 40))  # what the picture does while this person is silent


def who_talks(movement: np.ndarray, talking: np.ndarray) -> list:
    """The person to show at each look: movement is (people, looks), talking says when words are being spoken.

    The whole stretch is decided at once, so the picture does not jump back and forth: moving to someone else has a
    price, and it is only paid when they are clearly the one talking for long enough. In silence nothing changes."""
    k, n = movement.shape
    share = movement / (movement.sum(axis=0) + STILL_MOUTH) * talking
    total = share[:, 0].copy()
    came_from = np.zeros((k, n), dtype=np.int32)
    for t in range(1, n):
        best = int(total.argmax())
        stay = total >= total[best] - SWITCH_COST
        came_from[:, t] = np.where(stay, np.arange(k), best)
        total = np.where(stay, total, total[best] - SWITCH_COST) + share[:, t]
    path = [int(total.argmax())]
    for t in range(n - 1, 0, -1):
        path.append(int(came_from[path[-1], t]))
    return path[::-1]


def turns(path: list, words: list) -> list:
    """(from, to, person) in seconds from the looks: no turn is very short, and a change falls on a word."""
    if not path:
        return []
    changes = [i for i in range(1, len(path)) if path[i] != path[i - 1]]
    starts = [s for s, _ in words]
    out = [[0.0, len(path) / FPS, path[0]]]
    for i in changes:
        at = i / FPS
        near = min(starts, key=lambda s: abs(s - at), default=None)
        if near is not None and abs(near - at) <= NEAR_WORD:
            at = max(0.0, near - 0.1)  # a tenth early: the picture is there as they begin
        if at - out[-1][0] < SHORTEST:
            out[-1][2] = path[i]
            continue
        out[-1][1] = at
        out.append([at, len(path) / FPS, path[i]])
    joined = [out[0]]
    for turn in out[1:]:
        if turn[2] == joined[-1][2]:
            joined[-1][1] = turn[1]
        else:
            joined.append(turn)
    return [tuple(t) for t in joined]


def cameras(thumbs: list, shot_list: list) -> list:
    """A camera number for every shot: a shot that looks like an earlier one is the same camera angle come back."""
    known: list = []
    out = []
    for first, last in shot_list:
        picture = np.median(np.stack(thumbs[first:last]), axis=0)
        gaps = [float(np.abs(picture - other).mean()) for other in known]
        if gaps and min(gaps) < SAME_CAMERA:
            out.append(int(np.argmin(gaps)))
        else:
            known.append(picture)
            out.append(len(known) - 1)
    return out


def seats(shot_tracks: list, shot_cameras: list) -> list:
    """For every shot, a seat number for each of its people. The same place and size on the same camera is the same
    seat, so what was learnt about who sits there is used again when the camera comes back. The same place on another
    camera is someone else."""
    places: list = []
    out = []
    for tracks, camera in zip(shot_tracks, shot_cameras, strict=True):
        here = []
        for track in tracks:
            box = np.median(np.array([f["box"] for f in track.values()]), axis=0)
            cx, cy, h = box[0] + box[2] / 2, box[1] + box[3] / 2, box[3]
            near = [
                n for n, p in enumerate(places) if p[3] == camera and np.hypot(cx - p[0], cy - p[1]) < 0.6 * h and 0.75 < h / p[2] < 1.33
            ]
            if near and near[0] not in here:
                here.append(near[0])
            else:
                places.append((cx, cy, h, camera))
                here.append(len(places) - 1)
        out.append(here)
    return out


def faces_for_voices(voice_at: np.ndarray, seen: list, shot_list: list) -> list:
    """For every shot, {voice: which of its people}. `voice_at` is the voice heard at each look (-1 for none), `seen`
    is (seat numbers, movement per person) for each shot, `shot_list` the shots.

    A voice belongs to the face whose mouth moves when it is heard, and moves less when another voice is."""
    total: dict = {}  # seat -> {voice: [movement added up, looks]}
    for (first, last), (here, movement) in zip(shot_list, seen, strict=True):
        if len(here) < 2:
            continue  # with one face there is nothing to compare, and its mouth is not measured
        for k, seat in enumerate(here):
            for voice in np.unique(voice_at[first:last]):
                if voice < 0:
                    continue
                when = voice_at[first:last] == voice
                sums = total.setdefault(seat, {}).setdefault(int(voice), [0.0, 0])
                sums[0] += float(movement[k][when].sum())
                sums[1] += int(when.sum())

    def points(seat: int, voice: int) -> float:
        heard = total.get(seat, {})
        mine, looks = heard.get(voice, (0.0, 0))
        if not looks:
            return 0.0
        other = [sum(v[i] for who, v in heard.items() if who != voice) for i in (0, 1)]
        if other[1] < FPS:  # only this voice was heard: the busiest mouth is its owner
            return mine / looks
        everything = (mine + other[0]) / (looks + other[1])
        return (mine / looks - other[0] / other[1]) / (everything + 0.3)

    out = []
    for (first, last), (here, _) in zip(shot_list, seen, strict=True):
        heard, counts = np.unique(voice_at[first:last][voice_at[first:last] >= 0], return_counts=True)
        main = [int(v) for v, c in zip(heard, counts, strict=True) if c >= 1.5 * FPS]
        chosen: dict = {}
        if here and 2 <= len(main) <= len(here) <= 6:  # two clear voices are two different people
            best = max(
                itertools.permutations(range(len(here)), len(main)),
                key=lambda p: sum(points(here[k], v) for k, v in zip(p, main, strict=True)),
            )
            chosen = dict(zip(main, best, strict=True))
        for v in heard:
            if here and int(v) not in chosen:
                chosen[int(v)] = max(range(len(here)), key=lambda k: points(here[k], int(v)))
        out.append(chosen)
    return out


def follow_voices(voice_at: np.ndarray, chosen: dict) -> list:
    """The person to show at each look, going by the voices. Silence keeps whoever was there; before anyone has
    spoken, the first to speak is already shown."""
    path = [chosen.get(int(v)) if v >= 0 else None for v in voice_at]
    last = next((p for p in path if p is not None), 0)
    for i, p in enumerate(path):
        last = p if p is not None else last
        path[i] = last
    return path


def box_borders(grey: np.ndarray, face) -> tuple:
    """(left, top, right, bottom) of the video-call box this face is in: the whole picture when it is in none.

    A border is a straight line with a hard step in brightness along nearly all of it, with a plain colour beyond."""
    h, w = grey.shape
    x, y, fw, fh = face
    cx, cy = x + fw / 2, y + fh / 2
    g = grey.astype(np.int16)
    rows = slice(int(max(0, cy - fh)), int(min(h, cy + fh)))
    cols = slice(int(max(0, cx - fw)), int(min(w, cx + fw)))

    def border(inside, outside) -> bool:
        return float((np.abs(inside - outside) > EDGE_STEP).mean()) >= EDGE_LINE and float(outside.std()) < 10

    # two pixels inside any border found, so that none of it is left in the picture
    left = next((c + 2 for c in range(int(x), 0, -1) if border(g[rows, c], g[rows, c - 1])), 0)
    right = next((c - 1 for c in range(int(x + fw), w - 1) if border(g[rows, c], g[rows, c + 1])), w)
    top = next((r + 2 for r in range(int(y), 0, -1) if border(g[r, cols], g[r - 1, cols])), 0)
    bottom = next((r - 1 for r in range(int(y + fh), h - 1) if border(g[r, cols], g[r + 1, cols])), h)
    if bottom - top < max(1.4 * fh, 0.5 * h) or right - left < 1.2 * fw:
        return 0, 0, w, h  # too small to be a box around a person: it was something in the room
    return left, top, right, bottom


def cut_for(face, borders, ratio: float) -> tuple:
    """The piece of the picture to show for a face: (x, y, width, height). `ratio` is the screen's width over height;
    the piece is that shape, or wider when a close face would not fit in it."""
    x, y, fw, fh = face
    left, top, right, bottom = borders
    height = bottom - top
    if fh < FACE_SHARE * height:
        height = max(fh / FACE_SHARE, CLOSEST * height)
    width = max(height * ratio, fw / FACE_FILL)  # wider than the screen's shape when that is what a close face needs
    width = min(width, right - left)
    height = min(height, width / ratio)
    cx = min(max(x + fw / 2, left + width / 2), right - width / 2)
    cy = min(max(y + fh / 2 - EYES_AT * height, top), bottom - height)
    return cx - width / 2, cy, width, height


def _boxes(track: dict, first: int, last: int, a: float, b: float, kept: dict, size, src, ratio) -> list:
    """(from, to, box) for one person between two times: the cut moves only if they really move."""
    lo, hi = max(first, int(a * FPS)), min(last, max(int(a * FPS) + 1, int(round(b * FPS))))
    seen = {i: f["box"] for i, f in track.items() if lo <= i < hi} or {i: f["box"] for i, f in track.items()}
    typical = tuple(np.median(np.array(list(seen.values())), axis=0))
    pictures = [kept[i] for i in sorted(kept) if first <= i < last][:9]
    if not pictures:
        pictures = [kept[min(kept, key=lambda i: abs(i - first))]]
    grey = np.median(np.stack(pictures), axis=0).astype(np.uint8)
    borders = box_borders(grey, typical)
    scale = src[0] / size[0]

    def cut(face):
        x, y, w, h = cut_for(face, borders, ratio)
        w, h = int(w * scale) // 2 * 2, int(h * scale) // 2 * 2
        x, y = max(0, min(int(x * scale), src[0] - w)), max(0, min(int(y * scale), src[1] - h))
        return x, y, w, h

    out, begin, at = [], a, None
    for second in range(lo, hi, FPS):
        now = [seen[i] for i in range(second, min(hi, second + FPS)) if i in seen]
        if not now:
            continue
        face = tuple(np.median(np.array(now), axis=0))
        if at is None:
            at = face
        elif abs(face[0] + face[2] / 2 - at[0] - at[2] / 2) > 0.15 * cut_for(at, borders, ratio)[2]:
            out.append((begin, second / FPS, cut(at)))
            begin, at = second / FPS, face
    out.append((begin, b, cut(at if at is not None else typical)))
    return out


def arrange(faces, thumbs, kept, size, speech, src_w: int, src_h: int, ratio: float = 9 / 16, hear=None) -> list | None:
    """The whole answer from what was seen. `speech` is (start, end) of each word, in seconds from the clip's start.
    `hear()` gives the voices as (start, end, voice); it is only asked when there is more than one face to pick from."""
    n = len(thumbs)
    words = sorted((max(0.0, s), e) for s, e in speech or [] if e > 0)
    talking = np.ones(n, np.float32)
    if words:
        talking[:] = 0
        for s, e in words:
            talking[max(0, int((s - 0.1) * FPS)) : int((e + 0.1) * FPS) + 1] = 1
    shot_list = shots(thumbs)
    tracks_of = [people(faces, first, last) for first, last in shot_list]
    movement_of = [
        np.stack([mouth_movement(t, first, last) for t in tracks]) if len(tracks) > 1 else np.zeros((len(tracks), last - first))
        for (first, last), tracks in zip(shot_list, tracks_of, strict=True)
    ]
    voices_heard = hear() if hear and any(len(t) > 1 for t in tracks_of) else None
    voice_at = np.full(n, -1)
    for s, e, voice in voices_heard or []:
        voice_at[max(0, int(s * FPS)) : int(e * FPS) + 1] = voice
    seated = seats(tracks_of, cameras(thumbs, shot_list))
    chosen_of = faces_for_voices(voice_at, list(zip(seated, movement_of, strict=True)), shot_list)

    out: list = []
    for (first, last), tracks, movement, chosen in zip(shot_list, tracks_of, movement_of, chosen_of, strict=True):
        a, b = first / FPS, last / FPS
        if not tracks:
            out.append((a, b, None))
            continue
        if len(tracks) == 1:
            spoken = [(a, b, 0)]
        else:
            path = follow_voices(voice_at[first:last], chosen) if chosen else who_talks(movement, talking[first:last])
            here = [(s - a, e - a) for s, e in words if a <= s < b]
            spoken = [(a + s, a + e, who) for s, e, who in turns(path, here)]
        for s, e, who in spoken:
            out += _boxes(tracks[who], first, last, s, e, kept, size, (src_w, src_h), ratio)
    if not any(box for _, _, box in out):
        return None
    joined = [out[0]]
    for a, b, box in out[1:]:
        if box == joined[-1][2]:
            joined[-1] = (joined[-1][0], b, box)
        else:
            joined.append((a, b, box))
    return joined


def plan(path: str | Path, start: float, end: float, speech, src_w: int, src_h: int, threads: int = 2) -> list | None:
    """Who to show and when, for the stretch of the video from start to end. None when there is nobody to follow (or
    it cannot be worked out): the caller then shows the whole frame, so nobody is cut off."""
    if not available() or src_w <= 0 or src_h <= 0 or end <= start:
        return None
    try:
        faces, thumbs, kept, size = look(path, start, end, src_w, src_h, threads)
        if not thumbs:
            return None
        return arrange(faces, thumbs, kept, size, speech, src_w, src_h, hear=lambda: voices.who_speaks(path, start, end, threads))
    except Exception as e:  # noqa: BLE001 - a clip framed plainly is better than no clip
        logs.emit("speaker.failed", "warning", msg="Could not work out who is talking.", error=f"{type(e).__name__}: {e}"[:300])
        return None
