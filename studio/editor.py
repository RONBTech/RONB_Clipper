"""The manual editor: clipping by hand, on a timeline.

A project holds the files its owner brought in (video, pictures, sound) and a timeline that says what is on screen and
when. Nothing is decided for them: they cut, place and Export, and ffmpeg makes exactly that. "Show Potential Clips"
is the one AI step: it listens to a video and asks the AI which stretches are worth cutting out. It only suggests.

Everything is kept in the owner's data folder, under editor/<project>/. The timeline has five kinds of thing:

    main      video and pictures that play one after another, with no gaps
    overlays  pictures or video laid on top, from a moment to a moment
    shapes    drawn objects with keyframes, above the overlays (see shapes.py)
    texts     words on screen
    sounds    music or voice added underneath
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import brain, captions, config, ctx, jobs, logs, media, render, roman, safe, shapes, speech, usage
from .media import NO_WINDOW

SHAPES = {
    "9:16": (1080, 1920),  # TikTok, Reels, Shorts, Stories
    "16:9": (1920, 1080),  # YouTube
    "1:1": (1080, 1080),  # square posts
    "4:5": (1080, 1350),  # Instagram and Facebook feed
    "4:3": (1440, 1080),
    "3:4": (1080, 1440),
    "2:3": (1080, 1620),  # Pinterest
    "1.91:1": (1200, 628),  # Facebook and Instagram landscape, link posts
    "21:9": (2520, 1080),  # cinema
}
# what can be made: the file's ending, the name shown, and the ffmpeg encoders it can be made with
VIDEO_FORMATS = {
    "mp4": ("mp4", "MP4 (H.264)", ("libx264",)),
    "hevc": ("mp4", "H.265 (HEVC)", ("libx265",)),
    "mov": ("mov", "MOV (ProRes)", ("prores_ks",)),
    "mkv": ("mkv", "MKV (H.264)", ("libx264",)),
    "vp9": ("webm", "WebM (VP9)", ("libvpx-vp9",)),
    "av1": ("webm", "WebM (AV1)", ("libsvtav1", "libaom-av1")),
}
AUDIO_FORMATS = {
    "wav": ("wav", "WAV (PCM)", ("pcm_s16le",)),
    "mp3": ("mp3", "MP3", ("libmp3lame",)),
    "aac": ("m4a", "AAC", ("aac",)),
    "flac": ("flac", "FLAC", ("flac",)),
    "opus": ("ogg", "OGG (Opus)", ("libopus",)),
    "vorbis": ("ogg", "OGG (Vorbis)", ("libvorbis",)),
}
SOUND_ARGS = {
    "wav": ["-c:a", "pcm_s16le"],
    "mp3": ["-c:a", "libmp3lame", "-b:a", "192k"],
    "aac": ["-c:a", "aac", "-b:a", "192k"],
    "flac": ["-c:a", "flac"],
    "opus": ["-c:a", "libopus", "-b:a", "128k"],
    "vorbis": ["-c:a", "libvorbis", "-q:a", "5"],
}
# the sound that goes inside each kind of video file
SOUND_IN_VIDEO = {"mp4": "aac", "hevc": "aac", "mkv": "aac", "mov": "wav", "vp9": "opus", "av1": "opus"}
VIDEO = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
PICTURE = {".png", ".jpg", ".jpeg", ".webp"}
SOUND = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}
# what ffprobe may say a file is. Anything else (a playlist dressed up as a video, say) is turned away
FORMATS = ("mov,", "matroska", "mp3", "wav", "ogg", "aac")
PLAYS_IN_BROWSER = {"h264", "vp8", "vp9", "av1"}
LIMITS = {"main": 100, "overlays": 30, "shapes": 60, "texts": 30, "sounds": 100}
# how one clip can give way to the next: our name -> (ffmpeg's name, the name shown). The page draws the same ones
TRANSITIONS = {
    "dissolve": ("fade", "Dissolve"),
    "black": ("fadeblack", "Through black"),
    "white": ("fadewhite", "Flash white"),
    "wipeleft": ("wipeleft", "Wipe left"),
    "wiperight": ("wiperight", "Wipe right"),
    "wipeup": ("wipeup", "Wipe up"),
    "wipedown": ("wipedown", "Wipe down"),
    "slideleft": ("slideleft", "Push left"),
    "slideright": ("slideright", "Push right"),
    "slideup": ("slideup", "Push up"),
    "slidedown": ("slidedown", "Push down"),
    "circle": ("circleopen", "Circle"),
}
SPEEDS = (0.1, 10)
MAX_KEYS = 60  # keyframes on one item
SIZE_RANGE = {"main": (1, 4), "overlays": (0.05, 2), "shapes": (0.005, 4), "texts": (30, 220)}  # what a keyframe's size means, per kind
EASES = ("in", "out", "inout", "outin")  # how the move from a keyframe to the next goes; none of these: at one speed
MAX_ASSETS = 100
EXPORT_SECONDS = 3600

_lock = threading.RLock()
_working: set = set()  # (project, kind, asset) being worked on right now, in this run of the app
_downloads = threading.Semaphore(2)  # links being fetched at once


def _later(fn):
    """Downloads have threads of their own, so one never waits behind a long video in the queue."""
    threading.Thread(target=ctx.bind(fn), daemon=True).start()


class Problem(ValueError):
    """Something the owner can put right, in words meant for them."""


# ---------------------------------------------------------------- projects


def _root() -> Path:
    return config.user_dir(ctx.uid()) / "editor"


def folder(pid: str) -> Path:
    if not re.fullmatch(r"p[0-9a-f]{16}", pid or ""):
        raise KeyError(pid)
    return _root() / pid


def _read(pid: str) -> dict:
    try:
        project = json.loads((folder(pid) / "project.json").read_text(encoding="utf-8"))
        project["timeline"].setdefault("shapes", [])  # made before there were shapes
        return project
    except (OSError, ValueError) as error:
        raise KeyError(pid) from error


def _write(project: dict):
    d = folder(project["id"])
    project["updated"] = time.time()
    tmp = d / "project.json.tmp"
    tmp.write_text(json.dumps(project), encoding="utf-8")
    tmp.replace(d / "project.json")


def _change(pid: str, fn) -> dict:
    """Read, change and save a project in one step, so two background threads cannot undo each other."""
    with _lock:
        project = _read(pid)
        fn(project)
        _write(project)
    ctx.bump()
    return project


def empty_timeline() -> dict:
    return {
        "shape": "9:16",
        "main": [],
        "overlays": [],
        "shapes": [],
        "texts": [],
        "sounds": [],
        "captions": {"on": False, "style": "bounce"},
    }


def _name(value, fallback: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(value or "")).strip()[:80] or fallback


def create(name: str = "") -> dict:
    pid = "p" + secrets.token_hex(8)
    project = {
        "id": pid,
        "name": _name(name, "New edit"),
        "created": time.time(),
        "assets": [],
        "timeline": empty_timeline(),
        "analysis": {},
        "export": {},
    }
    (folder(pid) / "assets").mkdir(parents=True)
    _write(project)
    ctx.bump()
    return project


def projects() -> list:
    out = []
    for f in _root().glob("p*/project.json"):
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
            out.append(
                {
                    "id": p["id"],
                    "name": p["name"],
                    "updated": p["updated"],
                    "assets": len(p["assets"]),
                    "clips": sum(1 for x in p["timeline"]["main"] if not x.get("gap")),
                }
            )
        except (OSError, ValueError, KeyError):
            continue
    return sorted(out, key=lambda p: -p["updated"])


def get(pid: str) -> dict:
    """The project as the page sees it. Work that was cut off when the app closed is marked as failed."""
    with _lock:
        project = _read(pid)
        stale = False
        states = [(("export", ""), project.get("export") or {})]
        states += [(("link", ""), project.get("link") or {})]
        states += [(("windows", ""), project.get("windows_export") or {})]
        states += [(("find", aid), a) for aid, a in project.get("analysis", {}).items()]
        states += [(("proxy", a["id"]), a["preview"]) for a in project["assets"] if isinstance(a.get("preview"), dict)]
        for (kind, aid), state in states:
            if state.get("state") == "working" and (pid, kind, aid) not in _working:
                state.update(state="error", error="This stopped when RONB Clips closed. Start it again.")
                stale = True
        if stale:
            _write(project)
    return {**project, "formats": formats()}


def formats() -> dict:
    """The kinds of file this computer's ffmpeg can make."""
    have = render._has_encoder()

    def usable(table):
        return [{"id": key, "label": label} for key, (_, label, needs) in table.items() if any(n in have for n in needs)]

    return {"video": usable(VIDEO_FORMATS), "audio": usable(AUDIO_FORMATS)}


class Newer(Exception):
    """The project was changed from outside (by an assistant) after the page last read it."""


def save(pid: str, timeline=None, name=None, outside: int | None = None) -> dict:
    """`outside`: how many changes from outside the page knows of. If there are more, its timeline is an old one."""

    def change(project):
        if timeline is not None and outside is not None and outside < project.get("outside", 0):
            raise Newer
        if name is not None:
            project["name"] = _name(name, project["name"])
        if timeline is not None:
            project["timeline"] = clean_timeline(timeline, project["assets"])

    return _change(pid, change)


def delete(pid: str):
    with _lock:
        _read(pid)
        shutil.rmtree(folder(pid), ignore_errors=True)
    ctx.bump()


# ---------------------------------------------------------------- the timeline, checked


def _colour(value) -> str:
    return value.lower() if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) else ""


def _outlines(raw) -> list:
    """A drawing's own outlines, each checked to be one that can be drawn."""
    out = []
    for x in raw[:40] if isinstance(raw, list) else []:
        d = x.get("d") if isinstance(x, dict) else x
        if not isinstance(d, str) or not 3 < len(d) <= 8000:
            continue
        try:
            points = [p for p, _ in shapes.flat(d)]
        except (ValueError, OverflowError) as error:
            raise Problem(str(error)) from error
        if any(not np.isfinite(p).all() or abs(p).max() > 1000 for p in points):
            raise Problem("An outline goes too far outside its box (0 to 100).")
        one: dict = {"d": d}
        if isinstance(x, dict):
            for key in ("fill", "stroke"):
                if key in x:
                    one[key] = _colour(x[key])
            if "line" in x:
                one["line"] = _num(x["line"], 0, 200, 0)
        out.append(one)
    return out


def _num(value, low: float, high: float, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    if number != number:  # not a number
        return fallback
    return round(max(low, min(high, number)), 3)


def clean_timeline(raw, assets: list) -> dict:
    """The timeline from the page with every number inside its range, and nothing that points at a missing file."""
    if not isinstance(raw, dict):
        raise Problem("That timeline isn't valid.")
    have = {a["id"]: a for a in assets}
    out = empty_timeline()
    out["shape"] = raw.get("shape") if raw.get("shape") in SHAPES else "9:16"
    got_cap = raw.get("captions")
    cap: dict = got_cap if isinstance(got_cap, dict) else {}
    out["captions"] = {"on": bool(cap.get("on")), "style": cap.get("style") if cap.get("style") in captions.STYLES else "bounce"}

    def items(key):
        got = raw.get(key)
        got = [x for x in got if isinstance(x, dict)] if isinstance(got, list) else []
        if len(got) > LIMITS[key]:
            raise Problem(f"That is too much for one video: at most {LIMITS[key]} items of this kind.")
        return got

    def ident(x):
        return str(x.get("id") or "") if re.fullmatch(r"[\w\-]{1,24}", str(x.get("id") or "")) else secrets.token_hex(4)

    def pace(x, asset):
        """How fast it plays. `len` is always how long it lasts on the timeline."""
        speed = _num(x.get("speed"), *SPEEDS, 1)
        return {"speed": speed} if asset["kind"] != "image" and speed != 1 else {}

    def look(x):
        """Turned, see-through, fading and belonging to a group: only what isn't the usual."""
        extra: dict = {}
        if turned := _num(x.get("rotate"), -3600, 3600, 0):
            extra["rotate"] = turned
        if (solid := _num(x.get("opacity"), 0, 1, 1)) != 1:
            extra["opacity"] = solid
        if fade := _num(x.get("fade"), 0, 3, 0):
            extra["fade"] = fade
        return extra | grouped(x)

    def grouped(x):
        return {"group": x["group"]} if re.fullmatch(r"[\w\-]{1,24}", str(x.get("group") or "")) else {}

    def piece(x, asset):
        """Where in its own file an item starts, and for how long."""
        if asset["kind"] == "image":
            return 0.0, _num(x.get("len"), 0.1, 600, 4)
        start = _num(x.get("in"), 0, max(0, asset["duration"] - 0.1), 0)
        rest = max(0.1, round((asset["duration"] - start) / (pace(x, asset).get("speed") or 1), 3))
        return start, _num(x.get("len"), 0.1, rest, rest)

    def keys(x, kind):
        """Keyframes: where an item is, and how big, at moments counted from its own start. What one leaves out is as
        the item has it. Things on top may come from outside the frame."""
        got = x.get("keys")
        low, high = SIZE_RANGE[kind]
        left, right = (0, 1) if kind == "main" else (-1, 2)
        size = x.get({"main": "zoom", "texts": "size"}.get(kind, "w"))
        usual = _num(size, low, high, {"main": 1, "overlays": 0.6, "shapes": 0.3, "texts": 80}[kind])
        found = {}
        for k in got[:MAX_KEYS] if isinstance(got, list) else []:
            if isinstance(k, dict):
                at = _num(k.get("t"), 0, 36000, 0)
                found[at] = {
                    "t": at,
                    "x": _num(k.get("x", x.get("x")), left, right, 0.5),
                    "y": _num(k.get("y", x.get("y")), left, right, 0.5),
                    "s": _num(k.get("s"), low, high, usual),
                }
                if kind != "main" and "r" in k:
                    found[at]["r"] = _num(k["r"], -3600, 3600, 0)
                for name in ("o", "d", "p") if kind == "shapes" else ():
                    if name in k:
                        found[at][name] = _num(k[name], 0, 1, 1)
                if k.get("e") in EASES:
                    found[at]["e"] = k["e"]
        return {"keys": [found[at] for at in sorted(found)]} if found else {}

    for x in items("main"):
        if x.get("gap"):  # empty time left by a delete: black and silent
            length = _num(x.get("len"), 0.05, 36000, 1)
            if out["main"] and out["main"][-1].get("gap"):
                out["main"][-1]["len"] = round(out["main"][-1]["len"] + length, 3)
            else:
                out["main"].append({"id": ident(x), "gap": True, "asset": "", "len": length})
            continue
        asset = have.get(x.get("asset"))
        if not asset or asset["kind"] in ("audio", "anim"):  # an animation is see-through: it only goes on top
            continue
        start, length = piece(x, asset)
        out["main"].append(
            {
                "id": ident(x),
                "asset": asset["id"],
                "in": start,
                "len": length,
                "fit": "fit" if x.get("fit") == "fit" else "fill",
                "x": _num(x.get("x"), 0, 1, 0.5),
                "y": _num(x.get("y"), 0, 1, 0.5),
                "zoom": _num(x.get("zoom"), 1, 4, 1),
                "volume": _num(x.get("volume"), 0, 2, 1),
                **pace(x, asset),
                **grouped(x),
                **keys(x, "main"),
            }
        )
        change = x.get("transition")
        if isinstance(change, dict) and change.get("kind") in TRANSITIONS and len(out["main"]) > 1:
            longest = min(3, out["main"][-1]["len"], out["main"][-2]["len"])
            out["main"][-1]["transition"] = {"kind": change["kind"], "len": _num(change.get("len"), 0.1, max(0.1, longest), 0.5)}
    while out["main"] and out["main"][-1].get("gap"):  # nothing comes after it, so it isn't a gap
        out["main"].pop()
    for x in items("overlays"):
        asset = have.get(x.get("asset"))
        if not asset or asset["kind"] == "audio":
            continue
        start, length = piece(x, asset)
        out["overlays"].append(
            {
                "id": ident(x),
                "asset": asset["id"],
                "in": start,
                "len": length,
                "start": _num(x.get("start"), 0, 36000, 0),
                "x": _num(x.get("x"), 0, 1, 0.5),
                "y": _num(x.get("y"), 0, 1, 0.3),
                "w": _num(x.get("w"), 0.05, 2, 0.5),
                "volume": _num(x.get("volume"), 0, 2, 0),
                **({"h": _num(x.get("h"), 0.05, 1, 1)} if x.get("h") else {}),  # a box the picture is cropped to fill
                **pace(x, asset),
                **look(x),
                **keys(x, "overlays"),
            }
        )
    for x in items("shapes"):
        kind = x.get("shape") if x.get("shape") in shapes.KINDS else "rect"
        own = _outlines(x.get("paths")) if kind == "drawing" else []
        if kind == "drawing" and not own:
            continue
        usual = 1 if kind in ("rect", "drawing") else shapes.READY[kind]["ratio"]
        fill, stroke = _colour(x.get("fill")), _colour(x.get("stroke"))
        shape = {
            "id": ident(x),
            "shape": kind,
            "name": _name(str(x.get("name") or ""), ""),
            "start": _num(x.get("start"), 0, 36000, 0),
            "len": _num(x.get("len"), 0.1, 36000, 3),
            "x": _num(x.get("x"), -1, 2, 0.5),
            "y": _num(x.get("y"), -1, 2, 0.5),
            "w": _num(x.get("w"), 0.005, 4, 0.3),
            "ratio": _num(x.get("ratio"), 0.01, 20, usual),  # its height as a share of its width
            "fill": fill,
            "stroke": stroke if fill or stroke or any(o.get("fill") or o.get("stroke") for o in own) else "#ffffff",
            "line": _num(x.get("line"), 0, 200, 10),  # pixels, on a picture 1080 across its shorter side
            "dash": x.get("dash") if x.get("dash") in shapes.DASHES else "solid",
            **({"paths": own} if own else {}),
            **({"radius": _num(x.get("radius"), 0, 0.5, 0)} if kind == "rect" else {}),
            **({"shadow": True} if x.get("shadow") else {}),
            **({"draw": _num(x.get("draw"), 0, 1, 1)} if x.get("draw") is not None else {}),
            **look(x),
            **keys(x, "shapes"),
        }
        if x.get("along"):  # it travels along another shape's line; the usual is all the way
            shape |= {"along": str(x["along"])[:24], "turn": x.get("turn") is not False, "travel": _num(x.get("travel"), 0, 1, 1)}
        out["shapes"].append(shape)
    known = {x["id"] for x in out["shapes"]}
    for shape in out["shapes"]:
        if shape.get("along") and (shape["along"] not in known or shape["along"] == shape["id"]):
            for key in ("along", "turn", "travel"):
                shape.pop(key)
    for x in items("texts"):
        words = re.sub(r"[\x00-\x09\x0b-\x1f\x7f]+", " ", str(x.get("text") or ""))[:200]
        out["texts"].append(
            {
                "id": ident(x),
                "text": words,
                "start": _num(x.get("start"), 0, 36000, 0),
                "len": _num(x.get("len"), 0.1, 36000, 3),
                "x": _num(x.get("x"), 0, 1, 0.5),
                "y": _num(x.get("y"), 0, 1, 0.2),
                "size": _num(x.get("size"), 30, 220, 80),
                "style": "outline" if x.get("style") == "outline" else "box",
                **look(x),
                **keys(x, "texts"),
            }
        )
    for x in items("sounds"):
        asset = have.get(x.get("asset"))
        if not asset or not asset.get("has_audio"):
            continue
        start, length = piece(x, asset)
        out["sounds"].append(
            {
                "id": ident(x),
                "asset": asset["id"],
                "in": start,
                "len": length,
                "start": _num(x.get("start"), 0, 36000, 0),
                "volume": _num(x.get("volume"), 0, 2, 1),
                **pace(x, asset),
                **grouped(x),
            }
        )
    return out


# ---------------------------------------------------------------- files brought in


def _probe(path: Path, kind: str) -> dict:
    """What a video or sound file is. Only real media files get through."""
    command = ["ffprobe", "-protocol_whitelist", "file", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    try:
        data = json.loads(media.run(command, timeout=120))
        fmt = data["format"]["format_name"]
        length = float(data["format"]["duration"])
    except (RuntimeError, ValueError, KeyError) as error:
        raise Problem("RONB Clips can't read this file. Is it a normal video or sound file?") from error
    if not fmt.startswith(FORMATS):
        raise Problem("This kind of file can't be used. Try an MP4, MP3 or WAV.")
    if not 0 < length <= config.MAX_VIDEO_HOURS * 3600 + 60:
        raise Problem("This file is too long.")
    video = next((s for s in data["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    has_audio = any(s["codec_type"] == "audio" for s in data["streams"])
    out = {"duration": round(length, 3), "has_audio": has_audio, "width": 0, "height": 0, "codec": ""}
    if kind == "video":
        if not video:
            raise Problem("This file has no picture in it.")
        w, h = int(video["width"]), int(video["height"])
        if w * h > 3840 * 2160 or w < 16 or h < 16:
            raise Problem("This video's resolution isn't supported (4K is the largest).")
        rotation = str((video.get("side_data_list") or [{}])[0].get("rotation", "0"))
        if rotation.lstrip("-") in ("90", "270"):
            w, h = h, w
        out.update(width=w, height=h, codec=video.get("codec_name", ""))
    elif not has_audio:
        raise Problem("This file has no sound in it.")
    return out


def _thumb(src: Path, target: Path, at: float):
    command = ["ffmpeg", "-y", "-v", "error", "-protocol_whitelist", "file", "-ss", f"{at:.2f}", "-i", str(src)]
    command += ["-frames:v", "1", "-vf", "scale=240:-2", str(target)]
    try:
        media.run(command, timeout=120)
    except RuntimeError:
        pass  # a file with no picture to show still works


def add_asset(pid: str, source: Path, filename: str) -> dict:
    """Take a file that is already on this computer (an upload) into the project."""
    ext = Path(filename).suffix.lower()
    kind = "video" if ext in VIDEO else "image" if ext in PICTURE else "audio" if ext in SOUND else ""
    if not kind:
        raise Problem("Bring in a video (MP4, MOV, WEBM, MKV), a picture (PNG, JPG, WEBP) or a sound (MP3, WAV, M4A).")
    if len(_read(pid)["assets"]) >= MAX_ASSETS:
        raise Problem(f"A project holds at most {MAX_ASSETS} files.")
    aid = "a" + secrets.token_hex(6)
    d = folder(pid) / "assets"
    if kind == "image":
        dest = d / f"{aid}.png"
        try:
            with Image.open(source) as opened:
                if opened.width * opened.height > 40_000_000:
                    raise Problem("This picture is too large.")
                picture = ImageOps.exif_transpose(opened).convert("RGBA")
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            raise Problem("RONB Clips can't read this picture.") from error
        picture.thumbnail((4096, 4096))
        picture.save(dest)
        info = {"duration": 0, "has_audio": False, "width": picture.width, "height": picture.height, "codec": ""}
        picture.thumbnail((240, 240))
        picture.save(d / f"{aid}.thumb.png")
    else:
        dest = d / f"{aid}{ext}"
        shutil.move(str(source), dest)
        try:
            info = _probe(dest, kind)
        except Problem:
            dest.unlink(missing_ok=True)
            raise
        if kind == "video":
            _thumb(dest, d / f"{aid}.thumb.png", min(1.0, info["duration"] / 2))
    asset = {"id": aid, "kind": kind, "name": _name(Path(filename).name, aid), "file": dest.name, **info}
    needs_copy = kind == "video" and (info["codec"] not in PLAYS_IN_BROWSER or dest.suffix == ".mkv")
    if needs_copy:
        asset["preview"] = {"state": "working"}
    _change(pid, lambda p: p["assets"].append(asset))
    if needs_copy:  # a copy the browser can show while editing; the export still uses the file itself
        _working.add((pid, "proxy", aid))
        jobs.submit(lambda: _make_proxy(pid, aid))
    return asset


def _make_proxy(pid: str, aid: str):
    state: dict = {"state": "error", "error": "A preview could not be made for this file. Exporting it still works."}
    try:
        asset = _asset(_read(pid), aid)
        out = folder(pid) / "assets" / f"{aid}.preview.mp4"
        command = ["ffmpeg", "-y", "-v", "error", "-threads", str(render.ffmpeg_threads()), "-i", str(path_of(pid, asset))]
        command += ["-vf", "scale=-2:'min(720,ih)'", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p"]
        command += ["-c:a", "aac", "-movflags", "+faststart", str(out)]
        media.run(command, timeout=EXPORT_SECONDS)
        state = {"state": "done", "file": out.name}
    except (RuntimeError, KeyError, OSError) as error:
        logs.emit("editor.preview_failed", "warning", msg="No preview copy.", error=str(error)[:200])
    finally:
        _working.discard((pid, "proxy", aid))

        def change(project):
            for a in project["assets"]:
                if a["id"] == aid:
                    a["preview"] = state

        try:
            _change(pid, change)
        except KeyError:
            pass  # the project was deleted meanwhile


# ---------------------------------------------------------------- animations the AI wrote (see editor_ai.py)
# An animation is a file of its own kind: its code, and, once the page has drawn it, a see-through video of it.

ANIM_FPS = 30


def animation_records(animations: list, shape: str) -> list:
    """New animations as files of the project: {id, name, duration, code} each. Their pictures are drawn later."""
    width, height = SHAPES[shape]
    return [
        {
            "id": a["id"],
            "kind": "anim",
            "name": _name(a["name"], a["id"]),
            "file": f"{a['id']}.mov",
            "code": a["code"],
            "duration": round(a["duration"], 3),
            "width": width,
            "height": height,
            "has_audio": False,
            "codec": "",
            "ready": False,
        }
        for a in animations
    ]


def add_animations(pid: str, records: list) -> dict:
    def change(project):
        if len(project["assets"]) + len(records) > MAX_ASSETS:
            raise Problem(f"A project holds at most {MAX_ASSETS} files. Remove some in Uploads.")
        project["assets"] += records

    return _change(pid, change)


def frame_count(asset: dict) -> int:
    return max(1, round(asset["duration"] * ANIM_FPS))


def add_frames(pid: str, aid: str, frames: list):
    """Drawn pictures from the page: (number, PNG bytes)."""
    asset = _asset(_read(pid), aid)
    if asset["kind"] != "anim":
        raise Problem("This isn't an animation.")
    d = folder(pid) / "assets" / f"{aid}.frames"
    d.mkdir(exist_ok=True)
    for number, data in frames:
        if not 0 <= number < frame_count(asset) or len(data) > 8 * 1024 * 1024:
            raise Problem("That picture doesn't belong to this animation.")
        try:
            with Image.open(io.BytesIO(data)) as picture:
                if picture.format != "PNG" or picture.size != (asset["width"], asset["height"]):
                    raise Problem("That picture doesn't belong to this animation.")
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            raise Problem("That picture can't be read.") from error
        (d / f"{number:05d}.png").write_bytes(data)


def finish_animation(pid: str, aid: str) -> dict:
    """Every picture is in: make the see-through video the export lays on top."""
    asset = _asset(_read(pid), aid)
    d = folder(pid) / "assets" / f"{aid}.frames"
    count = frame_count(asset) if asset["kind"] == "anim" else 0
    if not count or any(not (d / f"{n:05d}.png").is_file() for n in range(count)):
        raise Problem("The animation wasn't drawn completely. Try again.")
    out = folder(pid) / "assets" / asset["file"]
    command = ["ffmpeg", "-y", "-v", "error", "-protocol_whitelist", "file", "-framerate", str(ANIM_FPS), "-i", str(d / "%05d.png")]
    media.run([*command, "-c:v", "qtrle", "-pix_fmt", "argb", str(out)], timeout=EXPORT_SECONDS)
    with Image.open(d / f"{count // 2:05d}.png") as opened:
        picture = opened.convert("RGBA")
    picture = Image.alpha_composite(Image.new("RGBA", picture.size, "#222222"), picture)
    picture.thumbnail((240, 240))
    picture.save(folder(pid) / "assets" / f"{aid}.thumb.png")
    shutil.rmtree(d, ignore_errors=True)

    def change(project):
        _asset(project, aid)["ready"] = True

    return _change(pid, change)


def import_video(pid: str, path: str, name: str) -> dict:
    """Bring in a video RONB Clips already has, without uploading it again."""
    src = Path(path or "")
    name = _file_name(name)
    if not src.is_file():
        raise Problem("The original video is no longer on this computer.")
    with tempfile.TemporaryDirectory(dir=folder(pid)) as tmp:
        copy = Path(tmp) / ("in" + src.suffix.lower())
        try:
            os.link(src, copy)  # no second copy of a large file
        except OSError:
            shutil.copyfile(src, copy)
        ext = src.suffix.lower()
        return add_asset(pid, copy, name if name.lower().endswith(ext) else name + ext)


def _file_name(title: str) -> str:
    """A video's title as a file name: a slash in it must not be read as a folder."""
    return _name(re.sub(r"[/\\]+", "-", title), "Video")


def from_link(pid: str, url: str) -> dict:
    """Start bringing a video into the project from a YouTube, Twitch or Kick link."""
    url = str(url or "").strip()[:500]
    if not media.site_allowed(url):
        raise Problem("Paste a full link to a YouTube, Twitch or Kick video.")
    media.check_youtube(url)
    key = (pid, "link", "")
    with _lock:
        _read(pid)
        if key in _working:
            raise Problem("A link is already downloading. Wait for it to finish.")
        _working.add(key)
    _change(pid, lambda p: p.update(link={"state": "working", "stage": "Looking at the link", "progress": 0}))
    _later(lambda: _from_link(pid, url))
    return get(pid)


def _from_link(pid: str, url: str):
    last = [-1.0]

    def set_state(state):
        try:
            _change(pid, lambda p: p.update(link=state))
        except KeyError:
            pass  # the project was deleted meanwhile

    def say(part):
        if part - last[0] >= 0.03:
            last[0] = part
            set_state({"state": "working", "stage": "Downloading the video", "progress": round(min(part, 0.99), 2)})

    result = {"state": "error", "error": "Something went wrong."}
    try:
        with _downloads:
            about = media.info(url)
            if about["kind"] != "video":
                raise Problem("That link is a channel or playlist, not a single video.")
            if about["is_live"]:
                raise Problem("This is still live. Bring it in once the stream has ended.")
            if about["duration"] > config.MAX_VIDEO_HOURS * 3600:
                raise Problem(f"That video is longer than {config.MAX_VIDEO_HOURS:g} hours, which is the limit.")
            say(0.0)
            height = 1080 if about["duration"] <= 1800 else 720  # long videos at full size take gigabytes
            with tempfile.TemporaryDirectory(prefix="pk", dir=config.TMP_DIR) as tmp:
                got = media.download(url, Path(tmp), height, say)
                title = _file_name(about["title"])[: 80 - len(got.suffix)]
                add_asset(pid, got, title + got.suffix)
        result = {"state": "done"}
    except Exception as error:  # noqa: BLE001 - whatever it was, the page says so
        logs.emit("editor.link_failed", "warning", msg="A link could not be brought in.", error=str(error)[-300:])
        result = {"state": "error", "error": safe.friendly(error, 300)}
    finally:
        set_state(result)
        _working.discard((pid, "link", ""))


def _asset(project: dict, aid: str) -> dict:
    found = next((a for a in project["assets"] if a["id"] == aid), None)
    if not found:
        raise KeyError(aid)
    return found


def path_of(pid: str, asset: dict) -> Path:
    return folder(pid) / "assets" / asset["file"]


def file_for(pid: str, name: str, at: float | None = None) -> Path:
    """The file behind one of the addresses the page plays: a source, a thumbnail or the finished export."""
    project = _read(pid)
    if name.startswith("export."):
        if name != (project.get("export") or {}).get("file", "export.mp4"):
            raise KeyError(name)
        return folder(pid) / name
    aid, _, what = name.partition(".")
    asset = _asset(project, aid)
    if what == "thumb":
        if at is not None and asset["kind"] == "video" and at == at:  # a picture from this moment of the video, not the first one
            return _frame_at(pid, asset, at)
        return folder(pid) / "assets" / f"{aid}.thumb.png"
    copy = asset.get("preview") or {}
    return folder(pid) / "assets" / (copy["file"] if copy.get("state") == "done" else asset["file"])


def _frame_at(pid: str, asset: dict, at: float) -> Path:
    """The thumbnail of a piece cut from a video: its own first picture. Kept beside the file, named by the tenth of a
    second, so cutting a video many times makes a picture for each piece once."""
    tenth = int(max(0.0, min(float(at), max(0.0, asset["duration"] - 0.1))) * 10)
    target = folder(pid) / "assets" / f"{asset['id']}.t{tenth}.png"
    if not target.is_file():
        _thumb(path_of(pid, asset), target, tenth / 10)
    return target if target.is_file() else folder(pid) / "assets" / f"{asset['id']}.thumb.png"


def remove_asset(pid: str, aid: str) -> dict:
    def change(project):
        _asset(project, aid)
        project["assets"] = [a for a in project["assets"] if a["id"] != aid]
        project["analysis"].pop(aid, None)
        project["windows"] = [w for w in project.get("windows", []) if w["asset"] != aid]
        project["timeline"] = clean_timeline(project["timeline"], project["assets"])

    project = _change(pid, change)
    for f in (folder(pid) / "assets").glob(f"{aid}.*"):
        if f.is_dir():  # an animation that was still being drawn
            shutil.rmtree(f, ignore_errors=True)
        else:
            f.unlink(missing_ok=True)
    return project


WAVE_PER_SECOND = 20


def wave(pid: str, aid: str) -> dict:
    """How loud a file is through its length, to draw it on the timeline: 20 numbers from 0 to 100 for each second.
    Worked out once and kept beside the file."""
    asset = _asset(_read(pid), aid)
    if not asset.get("has_audio"):
        raise KeyError(aid)
    kept = folder(pid) / "assets" / f"{aid}.wave.json"
    try:
        return json.loads(kept.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    each = 8000 // WAVE_PER_SECOND  # this many samples of the sound make one number
    peaks: list = []
    command = ["ffmpeg", "-v", "error", "-protocol_whitelist", "file", "-i", str(path_of(pid, asset)), "-vn", "-ac", "1"]
    command += ["-ar", "8000", "-f", "s16le", "-"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW) as running:
        assert running.stdout
        while block := running.stdout.read(each * 2 * 1000):  # a little at a time: the file may be hours long
            sound = np.abs(np.frombuffer(block[: len(block) // 2 * 2], np.int16).astype(np.int32))
            tops = [int(sound[i : i + each].max()) for i in range(0, len(sound), each)]
            peaks += [round(100 * (min(top, 32767) / 32767) ** 0.5) for top in tops]  # the root keeps quiet talk visible
    out = {"per_second": WAVE_PER_SECOND, "peaks": peaks}
    if running.returncode == 0:
        half = kept.with_suffix(".tmp")
        half.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
        half.replace(kept)
    return out


# ---------------------------------------------------------------- listening, and Show Potential Clips


def _listen(pid: str, asset: dict, language: str, say) -> dict:
    """The words of one video, and how loud it is each second. Worked out once and kept."""
    choice = speech.pick(language)
    cache = folder(pid) / "assets" / f"{asset['id']}.words.json"
    try:
        kept = json.loads(cache.read_text(encoding="utf-8"))
        if kept["choice"] == choice:
            return kept
    except (OSError, ValueError, KeyError):
        pass
    speech.get_ready(choice, lambda text: say(text, 0.02))
    say("Taking out the sound", 0.05)
    with tempfile.TemporaryDirectory(prefix="pk") as tmp:
        wav = Path(tmp) / "a.wav"
        media.extract_audio(path_of(pid, asset), wav)
        audio = media.load_audio(wav)
    loud = [round(float(x), 3) for x in media.loudness_per_second(audio)]
    model = speech.work_out(audio) if choice == "auto" else choice
    say("Listening to the video", 0.08)
    write = speech.writer(model)
    words = write(audio, lambda part: say("Listening to the video", 0.08 + 0.72 * part))
    lang = speech.heard(write, model)
    out = {"choice": choice, "lang": "" if lang == "en" else lang, "words": words, "loud": loud}
    cache.write_text(json.dumps(out), encoding="utf-8")
    return out


def find(pid: str, aid: str, language: str = "") -> dict:
    """Start looking for potential clips in one video. The AI is required: there is no guessing without it."""
    if not config.ai_ready():
        raise Problem("Add an AI key, or choose Claude Code or Codex under Settings, AI, first. Show Potential Clips needs one.")
    asset = _asset(_read(pid), aid)
    if asset["kind"] != "video" or not asset.get("has_audio"):
        raise Problem("Choose a video with talking in it.")
    key = (pid, "find", aid)
    with _lock:
        if key in _working:
            return get(pid)
        _working.add(key)
    _change(pid, lambda p: p["analysis"].update({aid: {"state": "working", "stage": "Waiting to start", "progress": 0}}))
    jobs.submit(lambda: _find(pid, aid, language))
    return get(pid)


def _find(pid: str, aid: str, language: str):
    last = [0.0]

    def set_state(state):
        try:
            _change(pid, lambda p: p["analysis"].update({aid: state}))
        except KeyError:
            pass  # deleted meanwhile

    def say(stage, progress):
        if progress - last[0] >= 0.03 or progress < 0.08:
            last[0] = progress
            set_state({"state": "working", "stage": stage, "progress": round(progress, 2)})

    result = {"state": "error", "error": "Something went wrong."}
    try:
        project = _read(pid)
        asset = _asset(project, aid)
        heard = _listen(pid, asset, language, say)
        if not heard["words"]:
            raise Problem("No talking was found in this video.")
        set_state({"state": "working", "stage": "The AI is choosing the best moments", "progress": 0.85})
        usage.set_context(None, f"Editor: {project['name']}")
        trouble: list = []
        found, how = brain.find_clips(
            heard["words"],
            np.array(heard["loud"], np.float32),
            asset["duration"],
            title=Path(asset["name"]).stem,
            max_clips=8,
            min_len=15,
            max_len=60,
            log=trouble.append,
        )
        if not how.get("model"):  # the guess by loudness is not what was asked for
            raise Problem(trouble[-1].split("failed: ", 1)[-1][:300] if trouble else "The AI did not answer. Check it under Settings, AI.")
        clips = [{k: c.get(k) for k in ("start", "end", "score", "title", "hook", "reason")} for c in found]
        result = {"state": "done", "clips": clips}
    except Exception as error:  # noqa: BLE001 - whatever it was, the page says so
        result = {"state": "error", "error": safe.friendly(error, 300)}
    finally:
        _working.discard((pid, "find", aid))
        set_state(result)


# ---------------------------------------------------------------- export


def text_picture(item: dict, width: int) -> Image.Image:
    """Words on a clear background, as they will sit on the video. Sizes are for a video 1080 wide."""
    size = int(item["size"])
    font = ImageFont.truetype(str(config.FONTS_DIR / captions.FONT_FILES["Poppins ExtraBold"]), size)
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    limit = width * 0.88
    lines: list = []
    for paragraph in item["text"].split("\n"):
        line = ""
        for word in paragraph.split():
            trial = f"{line} {word}".strip()
            if line and probe.textlength(trial, font=font) > limit:
                lines.append(line)
                line = word
            else:
                line = trial
        if line:
            lines.append(line)
    lines = lines or [" "]
    ascent, descent = font.getmetrics()
    step = ascent + descent
    widest = max(probe.textlength(line, font=font) for line in lines)
    pad = max(8, size // 4)
    picture = Image.new("RGBA", (int(min(widest, width * 2) + 2 * pad) // 2 * 2, int(step * len(lines) + 2 * pad) // 2 * 2))
    draw = ImageDraw.Draw(picture)
    if item["style"] == "box":
        draw.rounded_rectangle((0, 0, picture.width - 1, picture.height - 1), radius=pad, fill="#FFFFFF")
    for i, line in enumerate(lines):
        x, y = (picture.width - draw.textlength(line, font=font)) / 2, pad + i * step
        if item["style"] == "box":
            draw.text((x, y), line, font=font, fill="#0E1014")
        else:
            draw.text((x, y), line, font=font, fill="#FFFFFF", stroke_width=max(2, size // 14), stroke_fill="#000000")
    return picture


def _spoken(pid: str, project: dict, timeline: dict, say) -> list:
    """The words of the main track, at the times they are heard in the finished video."""
    out: list = []
    at = 0.0
    heard: dict = {}
    for item in timeline["main"]:
        if item.get("gap"):
            at += item["len"]
            continue
        asset = _asset(project, item["asset"])
        if asset["kind"] == "video" and asset["has_audio"] and item["volume"] > 0:
            if asset["id"] not in heard:
                got = _listen(pid, asset, "", lambda stage, progress: say("Writing the captions", 0.05))
                heard[asset["id"]] = roman.words(got["words"], got["lang"])
            speed = item.get("speed", 1)
            start, end = item["in"], item["in"] + item["len"] * speed
            out += [
                dict(w, s=(w["s"] - start) / speed + at, e=(min(w["e"], end) - start) / speed + at)
                for w in heard[asset["id"]]
                if start <= w["s"] < end - 0.05
            ]
        at += item["len"]
    return out


def _length(t: dict) -> float:
    """How long the finished file is: as long as the video track, or without one, as the last thing on any other."""
    if t["main"]:
        return round(sum(x["len"] for x in t["main"]), 3)
    return round(max((x["start"] + x["len"] for key in ("overlays", "shapes", "texts", "sounds") for x in t.get(key, [])), default=0), 3)


def caption_screen(shape: str) -> tuple:
    """(width, height, where the captions sit) for the caption styles on this shape, 1080 across its shorter side.
    The line sits low: at 1380 of 1920 on an upright video, nearer the bottom edge the wider the video is. The same
    place as captionPlace() in editorModel.ts."""
    width, height = SHAPES[shape]
    k = min(width, height) / 1080
    width, height = round(width / k), round(height / k)
    return width, height, round(height - 195 - (height - 1080) * 345 / 840)


def _eased(ease: str | None, part: str) -> str:
    """How far along a move is, for `part` of its time gone (0 to 1). The same curves as eased() in editorModel.ts."""
    if ease == "in":  # starts slowly
        return f"pow({part},3)"
    if ease == "out":  # ends slowly
        return f"(1-pow(1-{part},3))"
    if ease == "inout":  # slow at both ends
        return f"if(lt({part},0.5),4*pow({part},3),1-4*pow(1-{part},3))"
    if ease == "outin":  # slow in the middle
        return f"(0.5+4*pow({part}-0.5,3))"
    return part


def _tempo(speed: float) -> str:
    """ffmpeg filters that play sound faster or slower without changing its pitch. One filter does up to twice as fast."""
    out = []
    while speed > 2:
        out.append("atempo=2")
        speed /= 2
    while speed < 0.5:
        out.append("atempo=0.5")
        speed *= 2
    if abs(speed - 1) > 0.001:
        out.append(f"atempo={speed:.5f}")
    return "".join(f"{x}," for x in out)


def _curve(keys: list, prop: str, when: str) -> str:
    """An ffmpeg expression that glides from each keyframe's value to the next, and holds before and after."""
    out = str(keys[-1][prop])
    for a, b in reversed(list(zip(keys[:-1], keys[1:], strict=True))):
        span = max(0.001, b["t"] - a["t"])
        ramp = str(a[prop])
        if b[prop] != a[prop]:
            gone = _eased(a.get("e"), f"clip(({when}-{a['t']})/{span:.3f},0,1)")
            ramp += f"+({b[prop] - a[prop]:.5f})*{gone}"
        out = f"if(lt({when},{b['t']}),{ramp},{out})"
    return out


def build(pid: str, project: dict, work: Path, words: list, picture: bool = True, sound: bool = True) -> tuple:
    """(ffmpeg inputs, filter graph, seconds) for this timeline. Files it needs are put into `work` under short names.
    `picture` and `sound` say which halves are wanted: both, only the video, or only the audio."""
    t = project["timeline"]
    total = _length(t)
    if total <= 0:
        raise Problem("Put something on the timeline first.")
    width, height = SHAPES[t["shape"]]
    fps = config.OUT_FPS
    inputs: list = []
    graph: list = []
    count = 0
    audible = False

    def bring(asset: dict, flatten: bool = False) -> str:
        if asset["kind"] == "anim" and not asset.get("ready"):
            raise Problem(f'The animation "{asset["name"]}" is still being drawn. Try again in a moment.')
        source = path_of(pid, asset)
        name = asset["id"] + ("f" if flatten else "") + source.suffix
        if not (work / name).exists():
            if flatten:  # see-through parts of a picture on the main track show black
                with Image.open(source) as opened:
                    image = opened.convert("RGBA")
                Image.alpha_composite(Image.new("RGBA", image.size, "#000000"), image).convert("RGB").save(work / name)
            else:
                try:
                    os.link(source, work / name)
                except OSError:
                    shutil.copyfile(source, work / name)
        return name

    def add(name: str, kind: str, start: float, length: float) -> int:
        nonlocal count
        if kind == "image":
            inputs.extend(["-loop", "1", "-framerate", str(fps), "-t", f"{length:.3f}", "-i", name])
        else:  # two threads each: many cuts mean many decoders open at once
            inputs.extend(["-protocol_whitelist", "file", "-threads", "2", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", name])
        count += 1
        return count - 1

    def silence(i: int, length: float):
        graph.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={length}[a{i}]")

    def paced(k: int, speed: float) -> str:
        """The picture of input `k`, played at its speed."""
        return f"[{k}:v]" + (f"setpts=(PTS-STARTPTS)/{speed}," if speed != 1 else "")

    def screen(k: int, item: dict, length: float, out: str, gone: float = 0):
        """A clip on the whole screen for `length` seconds, starting `gone` seconds into it."""
        end = f"setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration={length},trim=duration={length},setpts=PTS-STARTPTS[{out}]"
        if k < 0:
            graph.append(f"color=c=black:s={width}x{height}:r={fps},{end}")
            return
        source, moving = paced(k, item.get("speed", 1)), item.get("keys")
        if moving:  # it travels and grows: laid on a black screen, placed afresh for every frame
            when = f"(t+{gone})" if gone else "t"
            grow = f"max({width}/iw,{height}/ih)*({_curve(moving, 's', when)})"
            graph.append(f"color=c=black:s={width}x{height}:r={fps}:d={length}[g{out}]")
            graph.append(f"{source}fps={fps},setpts=PTS-STARTPTS,scale=w='2*ceil(iw*{grow}/2)':h='2*ceil(ih*{grow}/2)':eval=frame[s{out}]")
            place = f"x='-(w-W)*({_curve(moving, 'x', when)})':y='-(h-H)*({_curve(moving, 'y', when)})'"
            graph.append(f"[g{out}][s{out}]overlay={place}:eval=frame,{end}")
        elif item["fit"] == "fit":  # all of it, with a blurred copy filling the rest
            graph.append(f"{source}fps={fps},split=2[b{out}][f{out}]")
            graph.append(
                f"[b{out}]scale={width // 4}:{height // 4}:force_original_aspect_ratio=increase,crop={width // 4}:{height // 4},"
                f"boxblur=6:2,eq=brightness=-0.14,scale={width}:{height}[g{out}]"
            )
            graph.append(f"[f{out}]scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2[s{out}]")
            graph.append(f"[g{out}][s{out}]overlay=(W-w)/2:(H-h)/2,{end}")
        else:  # filling the screen, moved and enlarged as chosen
            grow = f"max({width}/iw,{height}/ih)*{item['zoom']}"
            graph.append(
                f"{source}fps={fps},scale=w='2*ceil(iw*{grow}/2)':h='2*ceil(ih*{grow}/2)',"
                f"crop={width}:{height}:x='(iw-ow)*{item['x']}':y='(ih-oh)*{item['y']}',{end}"
            )

    main = t["main"] or [{"gap": True, "len": total}]
    leaving: list = []  # sound of clips that are still heard while the next one comes in: (input, clip, when, how long)
    at = 0.0
    for i, item in enumerate(main):
        length = item["len"]
        asset = None if item.get("gap") else _asset(project, item["asset"])
        speaks = bool(asset and asset["kind"] == "video" and asset["has_audio"] and item["volume"] > 0)
        speed = item.get("speed", 1)
        k = -1
        if asset and (picture or speaks):
            k = add(bring(asset, flatten=asset["kind"] == "image"), asset["kind"], item["in"], length * speed)
        change = item.get("transition") if i else None
        if picture:
            screen(k, item, length, f"n{i}" if change else f"v{i}")
        softly = ""
        if change:
            # The clip before plays on underneath while this one comes in, so nothing on the timeline shifts. At the end
            # of its file it stands still.
            took, before = min(change["len"], length), main[i - 1]
            old = None if before.get("gap") else _asset(project, before["asset"])
            j, used = -1, 0.0
            if old:
                used = before["in"] + before["len"] * before.get("speed", 1)
                speaking = sound and old["kind"] == "video" and old["has_audio"] and before["volume"] > 0 and old["duration"] - used > 0.05
                if picture or speaking:
                    last = used if old["kind"] == "image" else max(0, min(used, old["duration"] - 0.12))
                    j = add(bring(old, flatten=old["kind"] == "image"), old["kind"], last, took * before.get("speed", 1))
                if speaking:
                    leaving.append((j, before, at, took))
            if picture:
                screen(j, before, took, f"p{i}", before["len"])
                same = f"fps={fps},settb=1/{fps}"
                graph.append(f"[p{i}]{same}[q{i}];[n{i}]{same}[r{i}]")
                graph.append(f"[q{i}][r{i}]xfade=transition={TRANSITIONS[change['kind']][0]}:duration={took}:offset=0,settb=AVTB[v{i}]")
            softly = f"afade=t=in:d={took},"
        at = round(at + length, 3)
        if sound and speaks:
            audible = True
            graph.append(
                f"[{k}:a]aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo,{_tempo(speed)}volume={item['volume']},{softly}"
                f"apad,atrim=duration={length},asetpts=PTS-STARTPTS[a{i}]"
            )
        elif sound:
            silence(i, length)
    n = len(main)
    joined = "".join((f"[v{i}]" if picture else "") + (f"[a{i}]" if sound else "") for i in range(n))
    graph.append(joined + f"concat=n={n}:v={int(picture)}:a={int(sound)}" + ("[base]" if picture else "") + ("[voice]" if sound else ""))

    top, sounds, step = "base", [], 0

    def lay(k: int, item: dict, start: float, length: float, size: str, widest: float = 0):
        """Put a picture or video on top of what is there so far. `widest`: corner to corner at its biggest, if it grows."""
        nonlocal top, step
        step += 1
        moving = item.get("keys")
        if (solid := item.get("opacity", 1)) != 1:
            size += f"format=rgba,colorchannelmixer=aa={solid},"
        turns = [{**q, "r": q.get("r", item.get("rotate", 0))} for q in moving] if moving else []
        if any(q["r"] for q in turns) or (not moving and item.get("rotate")):  # on a clear square that holds it at every angle
            turned = _curve(turns, "r", "t") if turns else item["rotate"]
            longest = str(math.ceil(widest / 2) * 2 + 4) if moving else "ceil(hypot(iw,ih)/2)*2"
            size += f"format=rgba,{'pad=w=' + longest + ':h=' + longest + ':x=(ow-iw)/2:y=(oh-ih)/2:color=black@0:eval=frame,' if moving else ''}"
            size += f"rotate=a='({turned})*PI/180':c=black@0" + ("," if moving else f":ow='{longest}':oh='{longest}',")
        if fade := min(item.get("fade") or 0, length / 2):
            size += f"format=rgba,fade=t=in:st=0:d={fade}:alpha=1,fade=t=out:st={length - fade:.3f}:d={fade}:alpha=1,"
        graph.append(
            f"{paced(k, item.get('speed', 1))}fps={fps},setpts=PTS-STARTPTS,{size}format=rgba,setpts=PTS-STARTPTS+{start}/TB[o{step}]"
        )
        if moving:
            when = f"(t-{start})"
            x = f"'{width}*({_curve(moving, 'x', when)})-w/2'"
            place = f"x={x}:y='{height}*({_curve(moving, 'y', when)})-h/2':eval=frame"
        else:
            place = f"x={width * item['x']:.1f}-w/2:y={height * item['y']:.1f}-h/2"
        graph.append(f"[{top}][o{step}]overlay={place}:eof_action=pass:enable='between(t,{start},{start + length:.3f})'[c{step}]")
        top = f"c{step}"

    def mix(k: int, start: float, volume: float, speed: float = 1, going: float = 0):
        nonlocal audible
        audible = True
        label = f"m{len(sounds)}"
        gone = f"atrim=duration={going},afade=t=out:d={going}," if going else ""
        graph.append(
            f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,{_tempo(speed)}volume={volume},{gone}adelay={int(start * 1000)}:all=1[{label}]"
        )
        sounds.append(label)

    for k, item, start, took in leaving:
        mix(k, start, item["volume"], item.get("speed", 1), took)

    for item in t["overlays"]:
        asset = _asset(project, item["asset"])
        length = min(item["len"], total - item["start"])
        heard = sound and asset["kind"] == "video" and asset["has_audio"] and item["volume"] > 0
        if length <= 0 or not (picture or heard):
            continue
        k = add(bring(asset), asset["kind"], item["in"], length * item.get("speed", 1))
        if picture:
            moving = item.get("keys")
            if moving:
                size = f"scale=w='2*ceil({width}*({_curve(moving, 's', 't')})/2)':h=-2:eval=frame,"
            elif item.get("h"):
                bw, bh = max(2, int(width * item["w"]) // 2 * 2), max(2, int(height * item["h"]) // 2 * 2)
                size = f"scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
            else:
                size = f"scale={max(2, int(width * item['w']) // 2 * 2)}:-2,"
            biggest = max(q["s"] for q in moving) * width if moving else 0
            lay(k, item, item["start"], length, size, biggest * math.hypot(1, (asset["height"] or 1) / (asset["width"] or 1)))
        if heard:
            mix(k, item["start"], item["volume"], item.get("speed", 1))
    drawn = t.get("shapes") or []
    for j, (start, end, still) in enumerate(shapes.runs(drawn, total, width, height, fps) if picture else []):
        name = f"s{j}.png" if still else f"s{j}.mov"
        if still:
            Image.fromarray(shapes.picture(drawn, start + 0.001 / fps, width, height)).save(work / name)
        else:
            shapes.film(drawn, start, end, width, height, fps, work / name, render.ffmpeg_threads())
        # it ends half a frame early, so that two parts are never on screen together
        lay(
            add(name, "image" if still else "anim", 0, end - start),
            {"x": 0.5, "y": 0.5},
            round(start, 4),
            round(end - start - 0.5 / fps, 4),
            "",
        )
    for j, item in enumerate(t["texts"] if picture else []):
        length = min(item["len"], total - item["start"])
        if length <= 0 or not item["text"].strip():
            continue
        moving = item.get("keys")
        biggest = max(k["s"] for k in moving) if moving else item["size"]
        words_on = text_picture({**item, "size": biggest}, width)
        words_on.save(work / f"t{j}.png")
        size = f"scale=w='2*ceil(iw*({_curve(moving, 's', 't')})/{biggest}/2)':h=-2:eval=frame," if moving else ""
        lay(add(f"t{j}.png", "image", 0, length), item, item["start"], length, size, math.hypot(*words_on.size))
    for item in t["sounds"] if sound else []:
        asset = _asset(project, item["asset"])
        length = min(item["len"], total - item["start"])
        if length <= 0 or item["volume"] <= 0:
            continue
        speed = item.get("speed", 1)
        mix(add(bring(asset), "audio", item["in"], length * speed), item["start"], item["volume"], speed)

    if picture:
        if words:
            style = t["captions"]["style"]
            across, down, line = caption_screen(t["shape"])
            text = captions.build_ass(words, 0.0, total, "", style, [], 300, line, (across, down))
            (work / "c.ass").write_text(text, encoding="utf-8")
            (work / "f").mkdir(exist_ok=True)
            for font in config.FONTS_DIR.glob("*.ttf"):
                shutil.copyfile(font, work / "f" / font.name)
            graph.append(f"[{top}]ass=c.ass:fontsdir=f[v]")
        else:
            graph.append(f"[{top}]null[v]")
    if sound:
        if not picture and not audible:
            raise Problem("There is no sound on the timeline to export.")
        if sounds:
            graph.append(
                "[voice]"
                + "".join(f"[{s}]" for s in sounds)
                + f"amix=inputs={len(sounds) + 1}:duration=first:normalize=0,alimiter=limit=0.95[a]"
            )
        else:
            graph.append("[voice]anull[a]")
    return inputs, ";".join(graph), total


def _video_args(kind: str) -> list:
    """The ways to try encoding this kind of picture, best first. Only H.264 uses the graphics card."""
    threads = str(render.ffmpeg_threads())
    if kind in ("mp4", "mkv"):
        return [["-pix_fmt", *args] for _, args in render.encoders()]
    if kind == "hevc":  # the hvc1 tag is what lets Apple devices play it
        args = ["-pix_fmt", "yuv420p", "-c:v", "libx265", "-crf", "23", "-preset", "fast", "-tag:v", "hvc1"]
    elif kind == "mov":
        args = ["-pix_fmt", "yuv422p10le", "-c:v", "prores_ks", "-profile:v", "2", "-vendor", "apl0"]
    elif kind == "vp9":
        args = ["-pix_fmt", "yuv420p", "-c:v", "libvpx-vp9", "-crf", "31", "-b:v", "0", "-cpu-used", "4", "-row-mt", "1"]
    elif "libsvtav1" in render._has_encoder():
        args = ["-pix_fmt", "yuv420p", "-c:v", "libsvtav1", "-crf", "32", "-preset", "8"]
    else:
        args = ["-pix_fmt", "yuv420p", "-c:v", "libaom-av1", "-crf", "32", "-b:v", "0", "-cpu-used", "6", "-row-mt", "1"]
    return [[*args, "-threads", threads]]


def _run_ffmpeg(work: Path, inputs: list, graph: str, total: float, progress, what: str, kind: str) -> str:
    """Make the file in `work` and say how far it has got. Gives back the file's name."""
    ext = (AUDIO_FORMATS if what == "audio" else VIDEO_FORMATS)[kind][0]
    base = ["ffmpeg", "-y", "-v", "error", "-nostats", "-progress", "pipe:1", "-filter_threads", str(render.ffmpeg_threads())]
    base += inputs
    if len(graph) < 20000:
        base += ["-filter_complex", graph]
    else:  # too long for a command line on Windows: handed over in a file
        (work / "graph.txt").write_text(graph, encoding="utf-8")
        base += ["-filter_complex_script", "graph.txt"]
    if what != "audio":
        base += ["-map", "[v]"]
    if what != "video":
        base += ["-map", "[a]", *SOUND_ARGS[kind if what == "audio" else SOUND_IN_VIDEO[kind]], "-ar", "48000"]
    base += ["-t", f"{total:.3f}"]
    if ext in ("mp4", "mov", "m4a"):
        base += ["-movflags", "+faststart"]
    name = f"out.{ext}"
    error = ""
    for encoder in [[]] if what == "audio" else _video_args(kind):
        with (work / "error.txt").open("w", encoding="utf-8") as errors:
            proc = subprocess.Popen(
                base + encoder + [name], cwd=work, stdout=subprocess.PIPE, stderr=errors, text=True, creationflags=NO_WINDOW
            )
            stop = threading.Timer(EXPORT_SECONDS, proc.kill)
            stop.start()
            try:
                for line in proc.stdout or []:
                    key, _, value = line.strip().partition("=")
                    if key == "out_time_us" and value.isdigit():
                        progress(min(0.99, int(value) / 1e6 / total))
                proc.wait()
            finally:
                stop.cancel()
                if proc.poll() is None:
                    proc.kill()
        if proc.returncode == 0:
            return name
        error = (work / "error.txt").read_text(encoding="utf-8", errors="replace")[-600:]
    raise RuntimeError(f"The file could not be made: {error}")


def export(pid: str, what: str = "av", kind: str = "", then=None) -> dict:
    """Start making the finished file from the timeline as it is saved now: video and audio ("av"), only the
    "video", or only the "audio"."""
    project = _read(pid)
    if what not in ("av", "video", "audio"):
        raise Problem("Choose video, audio or both.")
    group = "audio" if what == "audio" else "video"
    kind = kind or ("mp3" if what == "audio" else "mp4")
    if kind not in [f["id"] for f in formats()[group]]:
        raise Problem("This computer can't make that kind of file.")
    if _length(project["timeline"]) <= 0:
        raise Problem("Put something on the timeline first.")
    key = (pid, "export", "")
    with _lock:
        if key in _working:
            if then:  # something is waiting for this one to end, so it must be a new one
                raise Problem("This edit is being exported right now. Wait for that to finish.")
            return get(pid)
        _working.add(key)
    _change(pid, lambda p: p.update(export={"state": "working", "stage": "Waiting to start", "progress": 0}))
    jobs.submit(lambda: _export(pid, what, kind, then))
    return get(pid)


def _export(pid: str, what: str, kind: str, then=None):
    last = [-1.0]

    def set_state(state):
        try:
            _change(pid, lambda p: p.update(export=state))
        except KeyError:
            pass

    def say(stage, progress):
        if progress - last[0] >= 0.02:
            last[0] = progress
            set_state({"state": "working", "stage": stage, "progress": round(progress, 2)})

    result = {"state": "error", "error": "Something went wrong."}
    try:
        project = _read(pid)
        picture, sound = what != "audio", what != "video"
        words: list = []
        if picture and project["timeline"]["captions"]["on"]:
            words = _spoken(pid, project, project["timeline"], say)
        last[0] = -1.0
        stage = "Making your audio" if what == "audio" else "Making your video"
        say(stage, 0.05)
        render.install_fonts()
        with tempfile.TemporaryDirectory(prefix="pk") as tmp:  # short paths: see render.render_clip
            work = Path(tmp)
            inputs, graph, total = build(pid, project, work, words, picture, sound)
            made = _run_ffmpeg(work, inputs, graph, total, lambda part: say(stage, 0.05 + 0.94 * part), what, kind)
            for old in folder(pid).glob("export.*"):
                old.unlink(missing_ok=True)
            target = folder(pid) / ("export" + Path(made).suffix)
            shutil.move(str(work / made), str(target))
        result = {"state": "done", "at": time.time(), "duration": total, "size": target.stat().st_size, "file": target.name}
    except Exception as error:  # noqa: BLE001
        logs.emit("editor.export_failed", "warning", msg="An export failed.", error=str(error)[-600:])
        result = {"state": "error", "error": safe.friendly(error, 300)}
    finally:
        _working.discard((pid, "export", ""))
        set_state(result)
        if then:
            try:
                then(result)
            except Exception as error:  # noqa: BLE001
                logs.emit("editor.export_after_failed", "warning", msg="What follows an export failed.", error=str(error)[-600:])
