"""Shapes on the editor's timeline: drawn things that are not a video but real objects, with keyframes.

A shape is one or more outlines in a box of 100 by 100, plus where it is, how big, turned how far, how see-through, how
much of its line is drawn, and how far along another shape's line it has travelled. Each of those can have keyframes,
so making a shape shorter in time makes it move faster instead of cutting it off.

The export draws them here, with OpenCV, so it works with no page open. The preview draws the same outlines in the page
(frontend/src/shapes.tsx). The two must agree: change them together. The ready-made outlines are in shapes.json.
"""

from __future__ import annotations

import functools
import json
import math
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import native
from .media import NO_WINDOW

READY = json.loads((Path(__file__).parent / "shapes.json").read_text(encoding="utf-8"))
KINDS = ("rect", *READY, "drawing")  # drawing: outlines of its own
DASHES = ("solid", "dashed", "dotted")
FINER = 2  # drawn this many times bigger, then made smaller, for smooth edges
NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
TAKES = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}


# ---------------------------------------------------------------- outlines


def _bend(points: list, count: int) -> list:
    """Points along a curve with one or two handles, without its first point."""
    p = np.array(points, float)
    t = np.arange(1, count + 1)[:, None] / count
    if len(p) == 3:
        got = (1 - t) ** 2 * p[0] + 2 * (1 - t) * t * p[1] + t**2 * p[2]
    else:
        got = (1 - t) ** 3 * p[0] + 3 * (1 - t) ** 2 * t * p[1] + 3 * (1 - t) * t**2 * p[2] + t**3 * p[3]
    return [tuple(x) for x in got]


def _arc(x1, y1, rx, ry, turn, large, sweep, x2, y2) -> list:
    """Points along an SVG arc, without its first point (the way the SVG standard works it out)."""
    rx, ry = abs(rx), abs(ry)
    if not rx or not ry or (x1 == x2 and y1 == y2):
        return [(x2, y2)]
    a = math.radians(turn)
    c, s = math.cos(a), math.sin(a)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    px, py = c * dx + s * dy, -s * dx + c * dy
    grow = max(1.0, math.sqrt(px * px / (rx * rx) + py * py / (ry * ry)))
    rx, ry = rx * grow, ry * grow
    below = rx * rx * py * py + ry * ry * px * px
    k = math.sqrt(max(0.0, (rx * rx * ry * ry - below) / below)) * (-1 if bool(large) == bool(sweep) else 1)
    qx, qy = k * rx * py / ry, -k * ry * px / rx
    cx, cy = c * qx - s * qy + (x1 + x2) / 2, s * qx + c * qy + (y1 + y2) / 2
    start = math.atan2((py - qy) / ry, (px - qx) / rx)
    swept = math.atan2((-py - qy) / ry, (-px - qx) / rx) - start
    if sweep and swept < 0:
        swept += 2 * math.pi
    if not sweep and swept > 0:
        swept -= 2 * math.pi
    out = []
    for n in range(1, 33):
        b = start + swept * n / 32
        out.append((cx + c * rx * math.cos(b) - s * ry * math.sin(b), cy + s * rx * math.cos(b) + c * ry * math.sin(b)))
    return out


@functools.lru_cache(maxsize=512)
def flat(d: str) -> tuple:
    """An SVG outline as straight pieces: ((points, is it closed), ...). Raises ValueError on one that can't be read."""
    out: list = []
    line: list = []
    x = y = sx = sy = 0.0
    handle = None  # the last curve's second handle, for S and T
    if re.search(r"[^MLHVCSQTAZmlhvcsqtazeE\d\s,.+\-]", d):
        raise ValueError("That outline has letters an SVG path doesn't use.")
    for letter, rest in re.findall(r"([MLHVCSQTAZmlhvcsqtaz])([^MLHVCSQTAZmlhvcsqtaz]*)", d):
        kind, near = letter.upper(), letter.islower()
        numbers = [float(n) for n in NUMBER.findall(rest)]
        if kind == "Z":
            if len(line) > 1:
                out.append((np.array(line), True))
            x, y, line, handle = sx, sy, [(sx, sy)], None
            continue
        need = TAKES[kind]
        if not numbers or len(numbers) % need:
            raise ValueError("That outline has a wrong number of numbers in it.")
        for i in range(0, len(numbers), need):
            n = numbers[i : i + need]
            if near:
                if kind == "H":
                    n = [n[0] + x]
                elif kind == "V":
                    n = [n[0] + y]
                elif kind == "A":
                    n = [*n[:5], n[5] + x, n[6] + y]
                else:
                    n = [v + (y if j % 2 else x) for j, v in enumerate(n)]
            if kind == "M" and i == 0:
                if len(line) > 1:
                    out.append((np.array(line), False))
                sx, sy = n
                line, handle = [(sx, sy)], None
            elif kind in "ML":
                line.append((n[0], n[1]))
                handle = None
            elif kind == "H":
                line.append((n[0], y))
                handle = None
            elif kind == "V":
                line.append((x, n[0]))
                handle = None
            elif kind in "CS":
                if kind == "S":
                    n = [*((2 * x - handle[0], 2 * y - handle[1]) if handle and handle[2] == "C" else (x, y)), *n]
                line += _bend([(x, y), n[0:2], n[2:4], n[4:6]], 24)
                handle = (n[2], n[3], "C")
            elif kind in "QT":
                if kind == "T":
                    n = [*((2 * x - handle[0], 2 * y - handle[1]) if handle and handle[2] == "Q" else (x, y)), *n]
                line += _bend([(x, y), n[0:2], n[2:4]], 16)
                handle = (n[0], n[1], "Q")
            else:
                line += _arc(x, y, *n)
                handle = None
            x, y = line[-1]
    if len(line) > 1:
        out.append((np.array(line), False))
    if not out:
        raise ValueError("That outline is empty.")
    return tuple(out)


def rect_path(radius: float, ratio: float) -> str:
    """A rectangle with round corners. `radius` is a share of its shorter side."""
    if radius <= 0:
        return "M0 0L100 0L100 100L0 100Z"
    r = min(0.5, radius) * min(1, ratio)
    a, b = 100 * r, 100 * r / ratio
    m, n = a * 0.4477, b * 0.4477
    return (
        f"M{a:.3f} 0L{100 - a:.3f} 0C{100 - m:.3f} 0 100 {n:.3f} 100 {b:.3f}L100 {100 - b:.3f}"
        f"C100 {100 - n:.3f} {100 - m:.3f} 100 {100 - a:.3f} 100L{a:.3f} 100"
        f"C{m:.3f} 100 0 {100 - n:.3f} 0 {100 - b:.3f}L0 {b:.3f}C0 {n:.3f} {m:.3f} 0 {a:.3f} 0Z"
    )


def paths(item: dict) -> list:
    if item["shape"] == "drawing":
        return item["paths"]
    if item["shape"] == "rect":
        return [{"d": rect_path(item.get("radius", 0), item["ratio"])}]
    return READY[item["shape"]]["paths"]


# ---------------------------------------------------------------- keyframes

REST = {"r": ("rotate", 0.0), "o": ("opacity", 1.0), "d": ("draw", 1.0), "p": ("travel", 1.0)}


def eased(ease: str | None, p: float) -> float:
    if ease == "in":
        return p**3
    if ease == "out":
        return 1 - (1 - p) ** 3
    if ease == "inout":
        return 4 * p**3 if p < 0.5 else 1 - 4 * (1 - p) ** 3
    if ease == "outin":
        return 0.5 + 4 * (p - 0.5) ** 3
    return p


def values(item: dict, local: float, size: str = "w") -> dict:
    """Where an item is, how big, turned, see-through, drawn and travelled, `local` seconds after it starts."""
    still = {"x": item["x"], "y": item["y"], "s": item[size]} | {k: item.get(name, usual) for k, (name, usual) in REST.items()}
    keys = item.get("keys") or []
    if not keys:
        return still
    if local <= keys[0]["t"]:
        return still | {k: v for k, v in keys[0].items() if k in still}
    if local >= keys[-1]["t"]:
        return still | {k: v for k, v in keys[-1].items() if k in still}
    n = next(i for i, k in enumerate(keys) if local < k["t"])
    a, b = still | keys[n - 1], still | keys[n]
    part = eased(keys[n - 1].get("e"), (local - a["t"]) / max(0.001, b["t"] - a["t"]))
    return {k: a[k] + (b[k] - a[k]) * part for k in still}


# ---------------------------------------------------------------- one shape at one moment


def _shade(colour: str, dark: float) -> tuple:
    return tuple(round(int(colour[i : i + 2], 16) * (1 - dark)) for i in (1, 3, 5))


def _onto(points, now: dict, ratio: float, width: int, height: int):
    """Outline points (0 to 100) to pixels of the picture."""
    w = now["s"] * width
    p = (points / 100 - 0.5) * (w, w * ratio)
    a = math.radians(now["r"])
    c, s = math.cos(a), math.sin(a)
    return p @ np.array([[c, s], [-s, c]]) + (now["x"] * width, now["y"] * height)


def _measure(line):
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])


def _between(line, far, a: float, b: float):
    """The piece of a line from `a` to `b` pixels along it."""
    inside = line[(far > a) & (far < b)]
    ends = [np.array([np.interp(v, far, line[:, 0]), np.interp(v, far, line[:, 1])]) for v in (a, b)]
    return np.vstack([ends[0], *inside, ends[1]])


def _ring(line, closed: bool):
    return np.vstack([line, line[:1]]) if closed else line


def place(item: dict, at: float, everyone: dict, width: int, height: int) -> dict:
    """The item's values at `at` seconds on the timeline, moved onto the line it follows if it follows one."""
    now = values(item, at - item["start"])
    lead = everyone.get(item.get("along") or "")
    if lead and lead["id"] != item["id"]:
        where = values(lead, min(max(at - lead["start"], 0), lead["len"]))
        line, closed = flat(paths(lead)[0]["d"])[0]
        line = _onto(_ring(line, closed), where, lead["ratio"], width, height)
        far = _measure(line)
        spot = min(max(now["p"], 0), 1) * far[-1]
        here = _between(line, far, spot, spot)[0]
        now["x"], now["y"] = here[0] / width, here[1] / height
        if item.get("turn"):
            reach = max(2.0, far[-1] * 0.01)
            two = _between(line, far, max(0, spot - reach), min(far[-1], spot + reach))
            now["r"] += math.degrees(math.atan2(*(two[-1] - two[0])[::-1]))
    fade = min(item.get("fade") or 0, item["len"] / 2)
    if fade:
        now["o"] *= min(max(min(at - item["start"], item["start"] + item["len"] - at) / fade, 0), 1)
    return now


class Canvas:
    """One see-through picture (colours already multiplied by how solid they are). The sums for every pixel are done in C
    (native/paint.c) where that was built, and else here: the same sums, so change them together."""

    def __init__(self, width: int, height: int):
        self.width, self.height = width, height
        self.pixels = np.zeros((height, width, 4), np.float32)
        self.touched: list = []  # the parts with something on them: only those are worked out at the end

    def lay(self, mask, left: int, top: int, colour: tuple, solid: float):
        """Colour the picture through a mask (0 to 255) whose corner is at left, top."""
        x0, y0 = max(left, 0), max(top, 0)
        x1, y1 = min(left + mask.shape[1], self.width), min(top + mask.shape[0], self.height)
        if x1 <= x0 or y1 <= y0 or solid <= 0:
            return
        self.touched.append((y0, y1, x0, x1))
        if native.paint:
            mask = np.ascontiguousarray(mask, np.uint8)
            canvas, through = self.pixels.ctypes.data, mask.ctypes.data
            native.paint.paint_lay(canvas, self.width, through, mask.shape[1], x0, y0, x1, y1, left, top, solid / 255, *colour)
            return
        a = mask[y0 - top : y1 - top, x0 - left : x1 - left, None].astype(np.float32) * (solid / 255)
        part = self.pixels[y0:y1, x0:x1]
        part *= 1 - a
        part += a * np.array([*colour, 255], np.float32)

    def rgba(self) -> np.ndarray:
        out = np.zeros(self.pixels.shape, np.uint8)
        for y0, y1, x0, x1 in self.touched:
            if native.paint:
                native.paint.paint_rgba(self.pixels.ctypes.data, out.ctypes.data, self.width, x0, y0, x1, y1)
                continue
            part = self.pixels[y0:y1, x0:x1]
            solid = part[..., 3:]
            out[y0:y1, x0:x1, :3] = np.clip(part[..., :3] * (255 / np.maximum(solid, 1)) + 0.5, 0, 255)
            out[y0:y1, x0:x1, 3:] = np.clip(solid + 0.5, 0, 255)
        return out


def _mask(size: tuple, corner, fills: list, strokes: list, thick: float):
    import cv2

    big = np.zeros((size[1] * FINER, size[0] * FINER), np.uint8)
    exact = 16  # OpenCV takes whole numbers; these are sixteenths of a pixel

    def whole(line):
        return np.round((line - corner) * FINER * exact - exact / 2).astype(np.int32).reshape(-1, 1, 2)

    if fills:
        cv2.fillPoly(big, [whole(x) for x in fills], 255, cv2.LINE_AA, 4)
    if strokes:
        wide = max(1, round(thick * FINER))
        dots = [x for x in strokes if len(x) == 1]
        lines = [whole(x) for x in strokes if len(x) > 1]
        if lines:
            cv2.polylines(big, lines, False, 255, min(wide, 255), cv2.LINE_AA, 4)
        for x in dots:
            spot = whole(x)[0, 0]
            cv2.circle(big, (int(spot[0]), int(spot[1])), round(thick * FINER / 2 * exact), 255, -1, cv2.LINE_AA, 4)
    return cv2.resize(big, size, interpolation=cv2.INTER_AREA)


def draw(canvas: Canvas, item: dict, at: float, everyone: dict):
    import cv2

    width, height = canvas.width, canvas.height
    now = place(item, at, everyone, width, height)
    if now["o"] <= 0.002 or now["s"] <= 0:
        return
    k = min(width, height) / 1080
    solid, drawn = min(now["o"], 1), min(max(now["d"], 0), 1)
    layers = []  # (mask, left, top, colour, how solid)

    def add(fills: list, strokes: list, thick: float, colour: tuple, strength: float):
        """One flat colour, in a mask just big enough for it."""
        every = np.vstack([*fills, *strokes])
        pad = thick / 2 + 3
        low = np.floor(np.maximum(every.min(0) - pad, (-64, -64))).astype(int)
        high = np.ceil(np.minimum(every.max(0) + pad, (width + 64, height + 64))).astype(int)
        size = (int(high[0] - low[0]), int(high[1] - low[1]))
        if size[0] > 0 and size[1] > 0:
            layers.append((_mask(size, low, fills, strokes, thick), int(low[0]), int(low[1]), colour, strength))

    for one in paths(item):
        fill = one.get("fill", item.get("fill", ""))
        stroke = one.get("stroke", item.get("stroke", ""))
        thick = one.get("line", item.get("line", 0)) * k * now["s"] / item["w"]
        lines = [(_onto(p, now, item["ratio"], width, height), closed) for p, closed in flat(one["d"])]
        areas = [p for p, _ in lines if len(p) > 2]
        if fill and areas:
            add(areas, [], 0, _shade(fill, one.get("shade", 0)), solid * drawn)
        if stroke and thick > 0 and drawn > 0:
            whole, bits = [], []
            for p, closed in lines:
                line = _ring(p, closed)
                far = _measure(line)
                end = far[-1] * drawn
                if item.get("dash") == "dotted":
                    bits += [_between(line, far, v, v)[:1] for v in np.arange(0, end + 0.01, thick * 2.4)]
                elif item.get("dash") == "dashed":
                    bits += [_between(line, far, v, min(end, v + thick * 2.5)) for v in np.arange(0, end, thick * 5)]
                else:
                    whole.append(_between(line, far, 0, end))
            if whole:
                add([], whole, thick, _shade(stroke, 0), solid)
            for n in range(0, len(bits), 10):  # dots don't touch, so a long row of them is done in small pieces
                add([], bits[n : n + 10], thick, _shade(stroke, 0), solid)
    if item.get("shadow"):
        soft = max(1, 10 * k)
        edge = int(soft * 3)
        for mask, left, top, _, strength in layers:
            padded = cv2.copyMakeBorder(mask, edge, edge, edge, edge, cv2.BORDER_CONSTANT, value=0)
            canvas.lay(cv2.GaussianBlur(padded, (0, 0), soft), left - edge, top - edge + round(8 * k), (0, 0, 0), 0.35 * strength)
    for layer in layers:
        canvas.lay(*layer)


def picture(shapes: list, at: float, width: int, height: int) -> np.ndarray:
    """Every shape on screen at `at`, as one see-through picture (RGBA)."""
    canvas = Canvas(width, height)
    everyone = {x["id"]: x for x in shapes}
    for item in shapes:
        if item["start"] <= at < item["start"] + item["len"]:
            draw(canvas, item, at, everyone)
    return canvas.rgba()


def pose(shapes: list, at: float, width: int, height: int) -> tuple:
    """What the picture at `at` depends on. The same pose is the same picture, so a still shape is drawn only once."""
    everyone = {x["id"]: x for x in shapes}
    showing = [x for x in shapes if x["start"] <= at < x["start"] + x["len"]]
    return tuple((x["id"], *(round(v, 5) for v in place(x, at, everyone, width, height).values())) for x in showing)


# ---------------------------------------------------------------- for the export


def stretches(shapes: list, total: float) -> list:
    """The times when any shape is on screen: [(from, to), ...]."""
    out: list = []
    for a, b in sorted((x["start"], min(total, x["start"] + x["len"])) for x in shapes):
        if b <= a:
            continue
        if out and a <= out[-1][1] + 0.5:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def runs(shapes: list, total: float, width: int, height: int, fps: int, least: float = 2) -> list:
    """The stretches, cut where nothing moves for `least` seconds or more: [(from, to, is it still), ...]. A still
    part is one picture held, so a logo on a long video costs next to nothing."""
    out: list = []
    for start, end in stretches(shapes, total):
        count = max(1, round((end - start) * fps))
        poses = [pose(shapes, start + (n + 0.001) / fps, width, height) for n in range(count)]
        first = busy = 0
        while first < count:
            n = first
            while n < count and poses[n] == poses[first]:
                n += 1
            if n - first >= least * fps:
                if busy < first:
                    out.append((start + busy / fps, start + first / fps, False))
                if poses[first]:
                    out.append((start + first / fps, start + n / fps, True))
                busy = n
            first = n
        if busy < count:
            out.append((start + busy / fps, start + count / fps, False))
    return out


def film(shapes: list, start: float, end: float, width: int, height: int, fps: int, target: Path, threads: int = 4):
    """A see-through video of the shapes between two moments."""
    count = max(1, round((end - start) * fps))
    command = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
    ]
    command += ["-c:v", "qtrle", "-pix_fmt", "argb", str(target)]
    ffmpeg = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    assert ffmpeg.stdin and ffmpeg.stderr
    try:
        hands = max(1, min(threads, 6))
        with ThreadPoolExecutor(hands) as pool:
            step = min(24, max(hands, 100_000_000 // (width * height * 4)))  # so many pictures in memory at once: about 100 MB of them
            last: tuple = ((), np.zeros((height, width, 4), np.uint8))  # the pose and picture before this one
            for first in range(0, count, step):
                moments = [start + (n + 0.001) / fps for n in range(first, min(count, first + step))]
                poses = [pose(shapes, at, width, height) for at in moments]
                new = {p: at for p, at in zip(poses, moments, strict=True) if p != last[0]}
                drawn = dict(zip(new, pool.map(lambda at: picture(shapes, at, width, height), new.values()), strict=True))
                drawn[last[0]] = last[1]
                for p in poses:
                    ffmpeg.stdin.write(drawn[p].data)
                last = (poses[-1], drawn[poses[-1]])
        ffmpeg.stdin.close()
        said = ffmpeg.stderr.read().decode("utf-8", "replace")
        if ffmpeg.wait(timeout=600):
            raise RuntimeError(f"The shapes could not be drawn: {said[-300:]}")
    except BrokenPipeError as error:
        raise RuntimeError("The shapes could not be drawn.") from error
    finally:
        if ffmpeg.poll() is None:
            ffmpeg.kill()
