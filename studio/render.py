"""Turns a source range into a vertical clip: layout, ffmpeg encode, cover and ASS sidecar."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import captions as _captions
from . import config, load, quality, speaker
from .media import NO_WINDOW, run

W, H = config.OUT_W, config.OUT_H
STYLES = _captions.STYLES
HOOK = _captions.HOOK
FONT_FILES = _captions.FONT_FILES
CAP_MAX_W = _captions.CAP_MAX_W
CAPTION_LEAD = _captions.CAPTION_LEAD
_Font = _captions.Font

# Compatibility names: caption construction lives in captions.py, while these names remain available to callers.
_ts = _captions.ts
_clean = _captions.clean
_key = _captions.key
_groups = _captions.groups
geometry = _captions.geometry
_hook_events = _captions.hook_events
build_ass = _captions.build_ass


LAYOUTS = {
    "blur": "Full frame + blurred fill",
    "zoom": "Zoomed in, fills the whole 9:16 screen",
    "custom": "Custom: drag to choose what shows",
    "gameplay": "Gameplay fills the screen, facecam in the corner",
    "speaker": "Follow whoever is talking (podcasts and interviews)",
}
# "Fill the screen" was its own choice until Zoom did the same: clips and creators that still say it get Zoom.
OLD_LAYOUTS = {"crop": "zoom"}
SIZES = 3  # how many different sizes of cut one clip may use; each costs some rendering time

PIP_W = 380
PIP_MARGIN = 26
RENDER_SECONDS = 600


def install_fonts():
    """Copy bundled caption fonts next to the data folder."""
    src = Path(__file__).resolve().parent / "fonts"
    for font in src.glob("*.ttf"):
        if not (config.FONTS_DIR / font.name).exists():
            shutil.copyfile(font, config.FONTS_DIR / font.name)


# The blurred, dimmed fill behind a picture that does not cover the screen. It is blurred, so it is shrunk and stretched
# the quick way, and coloured while it is still small.
_BLURRED = (
    "scale=270:480:force_original_aspect_ratio=increase:flags=fast_bilinear,crop=270:480,boxblur=6:2,"
    f"eq=brightness=-0.14:saturation=1.15,scale={W}:{H}:flags=fast_bilinear"
)


def _filter(layout, fg_h, facecam=None, crop_at=None, frame=None):
    if layout == "custom":
        f = _captions.clean_frame(frame or _captions.FRAME)
        top, height = _captions.frame_box(f)
        # the part of the video that shows: the box's shape, as large as fits, made smaller again by the zoom
        fill = f"max({W}/iw,{height}/ih)*{f['zoom']}"
        cut = (
            f"crop=w='2*floor({W}/({fill})/2)':h='2*floor({height}/({fill})/2)':x='(iw-ow)*{f['x']}':y='(ih-oh)*{f['y']}',"
            f"scale={W}:{height}"
        )
        if height >= H:
            return f"[0:v]fps={config.OUT_FPS},{cut},setsar=1[v0];"
        return f"[0:v]fps={config.OUT_FPS},split=2[a][b];[a]{_BLURRED}[bg];[b]{cut}[fg];[bg][fg]overlay=0:{top},setsar=1[v0];"
    if layout == "gameplay" and facecam:
        fx, fy, fw, fh = (int(v) for v in facecam)
        if fw > 8 and fh > 8:
            pip_h = max(2, int(round(PIP_W * fh / fw)))
            return (
                f"[0:v]fps={config.OUT_FPS},split=2[base][fc];"
                f"[base]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1[b];"
                f"[fc]crop={fw}:{fh}:{fx}:{fy},scale={PIP_W}:{pip_h},setsar=1[p];"
                f"[b][p]overlay={W - PIP_W - PIP_MARGIN}:{PIP_MARGIN}[v0];"
            )
    if layout in ("crop", "zoom") or (layout == "gameplay" and not facecam):
        x = "" if crop_at is None else f":x='(iw-{W})*{crop_at}':y=0"  # a share of the way the cut can slide sideways
        return f"[0:v]fps={config.OUT_FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}{x},setsar=1[v0];"
    return (
        f"[0:v]fps={config.OUT_FPS},split=2[a][b];"
        f"[a]{_BLURRED}[bg];"
        f"[b]scale={W}:{fg_h}:force_original_aspect_ratio=increase,crop={W}:{fg_h}[fg];"
        f"[bg][fg]overlay=0:(H-h)/2,setsar=1[v0];"
    )


def _sum(parts) -> str:
    return "+".join(parts)


def _speaker_filter(segments: list, src_w: int, src_h: int) -> str:
    """The picture that follows the speaker: `segments` is (from, to, box or None) from speaker.plan.

    ffmpeg can move a cut while a clip plays but cannot change its size, so there is one cut per size, each switched on
    for its own times over one blurred copy of the whole frame. That copy shows above and below a cut that is wider
    than the screen's shape, and behind the whole frame in a stretch with nobody to show (box None)."""
    whole = (0, 0, src_w, src_h)
    used: dict = {}  # (width, height) -> seconds it is on screen
    for a, b, box in segments:
        if box:
            used[box[2:]] = used.get(box[2:], 0) + b - a
    sizes = sorted(used, key=lambda s: -used[s])[:SIZES]
    cuts: dict = {}  # (width, height) -> (x, y, when)
    for n, (a, b, box) in enumerate(segments):
        end = 100000 if n == len(segments) - 1 else b  # the last one holds to the very last frame
        x, y, w, h = box or whole
        if box and (w, h) not in sizes:  # one size too many: the nearest size, around the same middle
            cw, ch = min(sizes, key=lambda s: abs(s[1] - h))
            x = max(0, min(x + (w - cw) // 2, src_w - cw))
            y = max(0, min(y + (h - ch) // 2, src_h - ch))
            w, h = cw, ch
        cuts.setdefault((w, h), []).append((x, y, f"gte(t,{a if n else 0:.2f})*lt(t,{end:.2f})"))
    # how tall each cut is once it is as wide as the screen
    talls = {size: min(H, int(round(W * size[1] / size[0] / 2)) * 2) for size in cuts}
    background = any(tall < H - 8 for tall in talls.values())
    names = [f"s{i}" for i in range(len(cuts))] + (["back"] if background else [])
    graph = f"[0:v]fps={config.OUT_FPS},split={len(names)}" + "".join(f"[{n}]" for n in names) + ";"
    top = ""
    if background:
        graph += f"[back]{_BLURRED}[bg];"
        top = "bg"
    for i, (size, parts) in enumerate(cuts.items()):
        x, y = ("+".join(f"{p[axis]}*{p[2]}" for p in parts) for axis in (0, 1))
        tall = H if talls[size] >= H - 8 else talls[size]
        graph += f"[s{i}]crop={size[0]}:{size[1]}:x='{x}':y='{y}',scale={W}:{tall},setsar=1[c{i}];"
        if not top:
            top = f"c{i}"
            continue
        graph += f"[{top}][c{i}]overlay=0:(H-h)/2:enable='{'+'.join(p[2] for p in parts)}'[o{i}];"
        top = f"o{i}"
    return graph + f"[{top}]null[v0];"


def _hook_y(layout, hook_y, facecam=None):
    if layout == "gameplay" and facecam and len(facecam) == 4 and facecam[2] > 8:
        return PIP_MARGIN + int(round(PIP_W * facecam[3] / facecam[2])) + 32
    return hook_y


ENCODERS = {
    "nvenc": ("h264_nvenc", "nv12", ["-preset", "p4", "-rc", "vbr", "-cq", "23", "-b:v", "0"]),
    "qsv": ("h264_qsv", "nv12", ["-global_quality", "23", "-preset", "fast"]),
    "amf": ("h264_amf", "nv12", ["-rc", "cqp", "-qp_i", "23", "-qp_p", "23"]),
    "videotoolbox": ("h264_videotoolbox", "yuv420p", ["-q:v", "58"]),
    "x264": ("libx264", "yuv420p", ["-crf", "19", "-preset", "faster"]),
}
ENCODER_ORDER = ("nvenc", "qsv", "amf", "videotoolbox")
_dead: set = set()
_listed: list = [None]


def ffmpeg_threads() -> int:
    """Give ffmpeg a share of the processor: fewer while the machine is busy, with an optional fixed setting.

    Without this, x264 uses every core for every clip, even when several videos are being made at once. The number
    is read on each render, so a busy server really does render more gently.
    """
    set_by_hand = (config.env("RONBCLIPS_FFMPEG_THREADS", "") or "").strip()
    if set_by_hand:
        try:
            return max(1, int(set_by_hand))
        except ValueError:
            pass
    cpus = os.cpu_count() or 4
    per_render = max(2, min(8, cpus // 2))  # 4 cores -> 2 threads, 8 -> 4, 16 or more -> 8
    return max(1, per_render // 2) if load.busy() else per_render


def _has_encoder() -> set:
    if _listed[0] is None:
        try:
            out = subprocess.run(
                ["ffmpeg", "-hide_banner", "-encoders"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=NO_WINDOW,
                timeout=30,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        names = set()
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].startswith(("V", "A", "S")):
                names.add(parts[1])
        _listed[0] = names
    return _listed[0]


def encoders() -> list:
    forced = (config.env("RONBCLIPS_ENCODER") or "").strip().lower()
    have = _has_encoder()
    if forced in ENCODERS:
        order = [forced]
    else:
        order = [key for key in ENCODER_ORDER if ENCODERS[key][0] in have]
    if "x264" not in order:
        order.append("x264")
    out = []
    for key in order:
        if key in _dead:
            continue
        args = [ENCODERS[key][1], "-c:v", ENCODERS[key][0], *ENCODERS[key][2]]
        if key == "x264":  # hardware encoders choose their own number of threads
            args += ["-threads", str(ffmpeg_threads())]
        out.append((key, args))
    return out


def _same_disk(a: Path, b: Path) -> bool:
    def volume(p: Path):
        p = Path(p)
        for _ in range(8):
            try:
                return os.stat(p).st_dev
            except OSError:
                if p == p.parent:
                    return None
                p = p.parent
        return None

    one, two = volume(a), volume(b)
    return one is None or two is None or one == two


LOUD_TARGET = "I=-14:TP=-1.5:LRA=11"
LOUD_MEASURED = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")


def _loudness_filter(src: Path, start: float, length: float) -> str:
    """The audio filter that brings a clip to the same loudness as every other clip.

    ffmpeg's one-pass mode has to guess while it listens, and on game audio (quiet, then a shout) it pumps the
    volume up and down. So the clip's sound is measured first (audio only, a second or two of work) and the
    measurement is handed to the second pass, which then applies one steady correction. If the measuring fails
    for any reason, the one-pass filter is used, which is what every clip had before."""
    plain = f"loudnorm={LOUD_TARGET}"
    try:
        proc = subprocess.run(
            ["ffmpeg", "-v", "info", "-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", str(src), "-vn"]
            + ["-map", "0:a:0?", "-af", f"{plain}:print_format=json", "-f", "null", "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=NO_WINDOW,
            timeout=300,
        )
        text = proc.stderr
        got = json.loads(text[text.rindex("{") : text.rindex("}") + 1])
        values = {k: float(got[k]) for k in LOUD_MEASURED}
    except Exception:  # noqa: BLE001 - no measurement is not a failure; the one-pass filter still works
        return plain
    if any(v != v or abs(v) == float("inf") for v in values.values()):  # silence measures as -inf or nan
        return plain
    return (
        f"{plain}:measured_I={values['input_i']}:measured_TP={values['input_tp']}:measured_LRA={values['input_lra']}"
        f":measured_thresh={values['input_thresh']}:offset={values['target_offset']}:linear=true"
    )


def _frame_score(path: Path) -> float:
    """How good a still picture is as a cover: how sharp it is, and not nearly black or washed out."""
    import numpy as np
    from PIL import Image, ImageFilter

    with Image.open(path) as im:
        grey = im.convert("L")
        edges = np.asarray(grey.filter(ImageFilter.FIND_EDGES), dtype=np.float32)
        brightness = float(np.asarray(grey, dtype=np.float32).mean())
    return float(edges.var()) * (1.0 if 35 <= brightness <= 220 else 0.3)


def _make_cover(work: Path, target: Path, name: str, length: float):
    """The picture shown for the clip in lists. Two frames a second are looked at over the first few seconds of
    the finished clip, and the sharpest well-lit one is used; a blurry mid-motion frame or a dark one makes a
    poor cover. If that fails, the frame at 1.2 seconds is used, as before."""
    first = min(1.2, length / 2)

    def one(at: float, out: str, scale: str = ""):
        run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.2f}", "-i", str(target), "-frames:v", "1"] + scale.split() + ["-q:v", "3", out],
            cwd=work,
        )

    try:
        start, span = min(0.5, length / 4), min(6.0, max(0.5, length * 0.6))
        looks = work / "cover"
        looks.mkdir(exist_ok=True)
        run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-t", f"{span:.2f}", "-i", str(target)]
            + ["-vf", "fps=2,scale=270:-2", "-q:v", "3", str(looks / "f%02d.jpg")],
            cwd=work,
        )
        frames = sorted(looks.glob("f*.jpg"))
        if not frames:
            raise RuntimeError("no frames")
        best = max(range(len(frames)), key=lambda i: _frame_score(frames[i]))
        one(start + best * 0.5, f"{name}.jpg")
    except Exception:  # noqa: BLE001 - a plain cover is better than a failed clip
        one(first, f"{name}.jpg")
    finally:
        shutil.rmtree(work / "cover", ignore_errors=True)
    if not (work / f"{name}.jpg").is_file():
        one(first, f"{name}.jpg")


def render_clip(src: Path, out_dir: Path, name: str, clip: dict, words: list, src_w: int, src_h: int) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    start, end = clip["start"], clip["end"]
    layout, fg_h, hook_y, cap_y = geometry(src_w, src_h, clip.get("layout", "blur"), clip.get("frame"))
    face = clip.get("facecam")
    if layout == "gameplay" and not (face and len(face) == 4):
        layout = "crop"
    follow = None
    if layout == "speaker":
        follow = speaker.plan(src, start, end, clip.get("speech"), src_w, src_h, threads=ffmpeg_threads())
        if not follow:  # nobody to follow: the whole frame, so nobody is cut off
            layout, fg_h, hook_y, cap_y = geometry(src_w, src_h, "blur")
    hook_y = _hook_y(layout, hook_y, face)
    hook_y, cap_y = (clip.get("place") or {}).get("hook_y", hook_y), (clip.get("place") or {}).get("cap_y", cap_y)  # put by hand
    crop_at = None
    if config.SMART_CROP and layout in ("crop", "zoom") and src_w / max(1, src_h) > W / H * 1.05:  # a picture wider than the screen
        crop_at = quality.crop_position(quality.motion_center(src, start, end), (W / H) / (src_w / src_h))
    ass = build_ass(
        words if clip.get("captions", True) else [],
        start,
        end,
        clip.get("hook", ""),
        clip.get("style", "bounce"),
        clip.get("highlight_words", []),
        hook_y,
        cap_y,
    )
    work = Path(tempfile.mkdtemp(prefix="pk"))
    try:
        graph = _speaker_filter(follow, src_w, src_h) if follow else None
        if layout == "custom":
            graph = _filter(layout, fg_h, frame=clip.get("frame"))
        made = _render_in(work, src, out_dir, name, start, end, layout, fg_h, ass, face=face, crop_at=crop_at, graph=graph)
        if clip.get("layout") == "speaker":
            made["layout"] = "speaker"  # the choice is kept, so making the clip again looks for the speaker again
        return made
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _render_in(
    work: Path, src: Path, out_dir: Path, name: str, start, end, layout, fg_h, ass: str, face=None, crop_at=None, graph=None
) -> dict:
    (work / f"{name}.ass").write_text(ass, encoding="utf-8")
    (work / "f").mkdir()
    for font in config.FONTS_DIR.glob("*.ttf"):
        try:
            os.link(font, work / "f" / font.name)
        except OSError:
            shutil.copyfile(font, work / "f" / font.name)
    fc = (graph or _filter(layout, fg_h, face, crop_at)) + f"[v0]ass={name}.ass:fontsdir=f[v]"
    base = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-filter_threads",
        str(ffmpeg_threads()),
        "-ss",
        f"{start:.2f}",
        "-t",
        f"{end - start:.2f}",
        "-i",
        str(src),
        "-filter_complex",
        fc,
        "-map",
        "[v]",
        "-map",
        "0:a:0?",  # the ? lets a video with no sound still make a clip, a silent one
        "-af",
        _loudness_filter(src, start, end - start),
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        "-pix_fmt",
    ]
    final = out_dir / f"{name}.mp4"
    in_work = _same_disk(work, out_dir) or len(str(final)) > 180
    target = Path(f"{name}.mp4") if in_work else final
    error, failed = None, []
    for label, encoder in encoders():
        proc = subprocess.run(
            base + encoder + [str(target)],
            cwd=work,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=NO_WINDOW,
            timeout=RENDER_SECONDS,
        )
        if proc.returncode == 0:
            # Only now is it clear the earlier encoders were at fault, and not the video: skip them from here on.
            _dead.update(failed)
            break
        error = proc.stderr[-1200:]
        failed.append(label)
    else:
        if not in_work:
            final.unlink(missing_ok=True)
        raise RuntimeError(f"Render failed: {error}")
    _make_cover(work, target, name, end - start)
    if in_work:
        shutil.move(str(work / f"{name}.mp4"), str(final))
    for ext in ("jpg", "ass"):
        shutil.move(str(work / f"{name}.{ext}"), str(out_dir / f"{name}.{ext}"))
    return {"file": f"{name}.mp4", "cover": f"{name}.jpg", "layout": layout}
