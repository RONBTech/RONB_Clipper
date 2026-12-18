"""Ad breaks and static screens.

Twitch and YouTube stitch commercials into a stream, and a "be right back" slate
can sit where the good moment is. A clip taken from there is worthless, so those
seconds are found and left out.

Metric: mean absolute luma difference between consecutive frames
(tblend=difference + signalstats). Measured on real captures:

    ad slate         ~0.19
    gameplay clip    ~1.6 - 2.5

A flat 0-255 luma difference separates them with a wide margin, so no OCR, no
reference image and no model is needed. The frames are read once for the whole
video, and clips are then checked against that map.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np

from . import config

_FFMPEG = "ffmpeg"

_PTS = re.compile(r"pts_time:([0-9.]+)")
_YAVG = re.compile(r"lavfi\.signalstats\.YAVG=([0-9.]+)")


def motion_map(path: str | Path, bucket: float = 2.0) -> list[tuple[float, float]]:
    """(time, motion) for every bucket of the video, or nothing if it cannot be read.

    Motion is the mean luma difference between consecutive frames: near zero for a
    frozen screen, high for anything actually moving."""
    try:
        proc = subprocess.run(
            [
                _FFMPEG,
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(path),
                "-vf",
                # every few pixels are looked at, not all of them: several times faster, and the same readings (they are
                # picked, not averaged, which would have quietened the movement and changed what counts as frozen)
                "scale=320:-2:flags=neighbor,tblend=all_mode=difference,signalstats,metadata=print:file=-",
                "-an",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=900,
        )
    except Exception:  # noqa: BLE001 - a missing ffmpeg must not stop a job
        return []
    times: list[float] = []
    vals: list[float] = []
    at = 0.0
    for line in (proc.stdout or "").splitlines():
        m = _PTS.search(line)
        if m:
            at = float(m.group(1))
            continue
        m = _YAVG.search(line)
        if m:
            times.append(at)
            vals.append(float(m.group(1)))
    if len(vals) > 1:
        times, vals = times[1:], vals[1:]  # the first blended frame is against black
    if not vals:
        return []
    buckets: dict[int, list[float]] = {}
    for t, v in zip(times, vals, strict=False):
        buckets.setdefault(int(t / bucket), []).append(v)
    return [(i * bucket, sum(v) / len(v)) for i, v in sorted(buckets.items())]


def static_ranges(
    path: str | Path, bucket: float = 2.0, threshold: float | None = None, min_seconds: float | None = None
) -> list[tuple[float, float]]:
    """The stretches that look like an ad break, a slate or a frozen screen."""
    threshold = config.STATIC_THRESHOLD if threshold is None else threshold
    min_seconds = config.STATIC_MIN_SECONDS if min_seconds is None else min_seconds
    pairs = motion_map(path, bucket)
    if not pairs:
        return []
    runs: list[tuple[float, float]] = []
    start = None
    for t, v in pairs:
        if v < threshold:
            if start is None:
                start = t
        elif start is not None:
            runs.append((start, t))
            start = None
    if start is not None:
        runs.append((start, pairs[-1][0] + bucket))
    return [(a, b) for a, b in runs if b - a >= min_seconds]


def static_overlap(start: float, end: float, ranges: list[tuple[float, float]]) -> float:
    """How much of a clip (in seconds) sits inside a static stretch."""
    total = 0.0
    for a, b in ranges:
        lo, hi = max(a, start), min(b, end)
        if hi > lo:
            total += hi - lo
    return total


MOTION_W, MOTION_H = 96, 54
EDGE_X, EDGE_Y = 0.08, 0.12  # sides, top and bottom are mostly chat boxes, a minimap and health bars, not the action
MIN_MOTION = 0.5  # the mean change per pixel below which there is nothing to follow
DEAD_ZONE = 0.08  # how far from the middle the movement must be before the picture moves at all
FOLLOW = 0.7  # how much of the way to the movement the picture goes


def motion_center(path: str | Path, start: float, end: float) -> float | None:
    """Where, left to right, things are moving in a stretch of video: 0.0 is the left edge, 1.0 the right.

    Four small grey pictures a second are compared one with the next, and the change is added up column by column.
    The edges are left out because that is where overlays sit. None when nothing moves enough to follow, or the
    video cannot be read: the caller then cuts the middle, as it always did."""
    try:
        proc = subprocess.run(
            [_FFMPEG, "-v", "error", "-ss", f"{max(0.0, start):.2f}", "-t", f"{max(0.5, end - start):.2f}", "-i", str(path)]
            + ["-an", "-vf", f"fps=4,scale={MOTION_W}:{MOTION_H},format=gray", "-f", "rawvideo", "-"],
            capture_output=True,
            timeout=300,
        )
        raw = proc.stdout if proc.returncode == 0 else b""
    except Exception:  # noqa: BLE001 - a missing ffmpeg must not stop a clip
        return None
    size = MOTION_W * MOTION_H
    n = len(raw) // size
    if n < 3:
        return None
    frames = np.frombuffer(raw[: n * size], dtype=np.uint8).reshape(n, MOTION_H, MOTION_W).astype(np.float32)
    change = np.abs(np.diff(frames, axis=0))
    y0, y1 = int(MOTION_H * EDGE_Y), int(MOTION_H * (1 - EDGE_Y))
    x0, x1 = int(MOTION_W * EDGE_X), int(MOTION_W * (1 - EDGE_X))
    inside = change[:, y0:y1, x0:x1]
    if inside.mean() < MIN_MOTION:
        return None
    column = inside.sum(axis=(0, 1))
    if column.sum() <= 0:
        return None
    return float((np.arange(x0, x1) * column).sum() / column.sum() + 0.5) / MOTION_W


def crop_position(center: float | None, window: float) -> float | None:
    """Where the cut goes for movement at `center`, as a share of the way the cut could slide (0 = leftmost, 1 =
    rightmost). `window` is how much of the width the cut keeps. None means the middle: no movement to follow, or
    it is already near the middle."""
    if center is None or window >= 1.0 or abs(center - 0.5) <= DEAD_ZONE:
        return None
    target = 0.5 + FOLLOW * (center - 0.5)
    left = max(0.0, min(1.0 - window, target - window / 2))
    return round(left / (1.0 - window), 3)
