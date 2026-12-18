"""ASS caption styles, text measurement and event construction."""

import re
import struct
from pathlib import Path

from . import config, roman

W, H = config.OUT_W, config.OUT_H

STYLES = {
    "bounce": {
        "label": "Bounce",
        "font": "Poppins ExtraBold",
        "size": 132,
        "base": "FFFFFF",
        "active": "00F0FF",
        "strong": "FFFFFF",
        "outline": 7,
        "pop": 112,
        "upper": True,
        "per": 3,
    },
    "hype": {
        "label": "Hype",
        "font": "Anton",
        "size": 152,
        "base": "FFFFFF",
        "active": "3C3CFF",
        "strong": "00D7FF",
        "outline": 7,
        "pop": 114,
        "upper": True,
        "per": 2,
    },
    "clean": {
        "label": "Clean",
        "font": "Poppins ExtraBold",
        "size": 100,
        "base": "FFFFFF",
        "active": "6BD7FF",
        "strong": "FFFFFF",
        "outline": 5,
        "pop": 106,
        "upper": False,
        "per": 4,
    },
}
HOOK = {"font": "Poppins ExtraBold", "size": 96, "ink": "14100E", "box": "FFFFFF", "pad_x": 36, "pad_y": 22, "radius": 26, "max_w": 900}
FONT_FILES = {"Poppins ExtraBold": "Poppins-ExtraBold.ttf", "Anton": "Anton-Regular.ttf", "Archivo Black": "ArchivoBlack-Regular.ttf"}
CAP_MAX_W = 960
CAPTION_LEAD = 0.0


class Font:
    _cache = {}

    def __init__(self, name):
        path = Path(__file__).resolve().parent / "fonts" / FONT_FILES.get(name, FONT_FILES["Poppins ExtraBold"])
        data = path.read_bytes()
        tables = {}
        for i in range(struct.unpack(">H", data[4:6])[0]):
            tag, _checksum, off, _length = struct.unpack(">4sIII", data[12 + 16 * i : 28 + 16 * i])
            tables[tag] = off
        self.upm = struct.unpack(">H", data[tables[b"head"] + 18 : tables[b"head"] + 20])[0]
        o = tables[b"OS/2"]
        self.asc, self.desc = struct.unpack(">HH", data[o + 74 : o + 78])
        self.cap = struct.unpack(">h", data[o + 88 : o + 90])[0] or int(self.upm * 0.7)
        self.path = str(path)
        self._pil = {}

    @classmethod
    def get(cls, name):
        if name not in cls._cache:
            cls._cache[name] = cls(name)
        return cls._cache[name]

    def em(self, size):
        return size * self.upm / (self.asc + self.desc)

    def width(self, text, size):
        try:
            from PIL import ImageFont

            if "f" not in self._pil:
                self._pil["f"] = ImageFont.truetype(self.path, 200)
            return self._pil["f"].getlength(text) * self.em(size) / 200
        except Exception:
            return len(text) * self.em(size) * 0.62

    def cap_shift(self, size):
        return ((self.asc - self.desc) / 2 - self.cap / 2) * size / (self.asc + self.desc)


def ts(t):
    cs = max(0, int(round(t * 100)))
    h, m, s = cs // 360000, cs // 6000 % 60, cs % 6000 / 100
    return f"{h}:{m:02d}:{s:05.2f}"


def clean(text):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", re.sub(r"[{}\\]", "", str(text))).strip()


def key(word):
    return re.sub(r"[^a-z0-9']", "", word.lower())


def groups(words, per):
    out, cur = [], []
    for w in words:
        if cur and (
            len(cur) >= per
            or sum(len(x["w"]) for x in cur) + len(w["w"]) > 16
            or w["s"] - cur[-1]["e"] > 0.45
            or cur[-1]["w"][-1:] in ".?!"
        ):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


# The "custom" layout: a box as wide as the screen, with its top and bottom edges wherever they were dragged to, and the
# video moved and enlarged inside it. top and bottom are shares of the screen's height; x and y say which part of the
# video shows (0 = left or top edge, 0.5 = middle); zoom 1 is the video just large enough to fill the box.
FRAME = {"top": 0.0, "bottom": 1.0, "zoom": 1.0, "x": 0.5, "y": 0.5}
FRAME_LIMITS = {"top": (0.0, 0.8), "bottom": (0.2, 1.0), "zoom": (1.0, 4.0), "x": (0.0, 1.0), "y": (0.0, 1.0)}
FRAME_SHORTEST = 0.2  # the box is never shorter than this share of the screen


def clean_frame(value) -> dict:
    """A custom framing with every number inside its range. Raises ValueError when it isn't one at all."""
    if not isinstance(value, dict):
        raise ValueError("That framing isn't valid.")
    out = {}
    for key, (low, high) in FRAME_LIMITS.items():
        try:
            number = float(value.get(key, FRAME[key]))
        except (TypeError, ValueError):
            raise ValueError("That framing isn't valid.") from None
        if number != number:  # not a number
            raise ValueError("That framing isn't valid.")
        out[key] = round(max(low, min(high, number)), 4)
    out["bottom"] = round(max(out["bottom"], out["top"] + FRAME_SHORTEST), 4)
    return out


PLACE_LIMITS = (100, 1820)  # how high or low (pixels from the top of a 1920 tall clip) the big text and captions may be put


def clean_place(value) -> dict:
    """Where the person put the big text (`hook_y`) and the captions (`cap_y`). A part left out stays where the layout
    would put it. Raises ValueError when it isn't a pair of numbers at all."""
    if value in (None, {}):
        return {}
    if not isinstance(value, dict):
        raise ValueError("That placement isn't valid.")
    out = {}
    for key in ("hook_y", "cap_y"):
        if value.get(key) is None:
            continue
        try:
            number = float(value[key])
        except (TypeError, ValueError):
            raise ValueError("That placement isn't valid.") from None
        if number != number:
            raise ValueError("That placement isn't valid.")
        out[key] = int(round(max(PLACE_LIMITS[0], min(PLACE_LIMITS[1], number))))
    return out


def frame_box(frame) -> tuple:
    """(top, height) of the custom box, in pixels of the finished clip."""
    f = clean_frame(frame or FRAME)
    top, bottom = (int(round(f[k] * H / 2)) * 2 for k in ("top", "bottom"))
    return top, bottom - top


def geometry(src_w, src_h, layout, frame=None):
    if layout == "custom":  # the person chose the box, so it is used for any shape of video
        top, height = frame_box(frame)
        bottom = top + height
        hook_y = max(230, top - 190) if top >= 420 else max(300, top + 60)  # above the box when there is room
        cap_y = bottom + 180 if bottom <= 1400 else min(1380, bottom - 200)  # below it when there is room
        return layout, height, hook_y, cap_y
    if src_h >= src_w and layout != "crop":
        layout = "crop"
    if layout == "blur":
        fg_h = min(H, int(round(W * src_h / src_w / 2)) * 2)
    else:
        fg_h = H
    top = (H - fg_h) // 2
    if layout in ("crop", "zoom", "gameplay", "speaker"):
        return layout, fg_h, 300, 1380
    return layout, fg_h, max(230, top - 190), min(1640, top + fg_h + 180)


def hook_events(hook, dur, y):
    f, size = Font.get(HOOK["font"]), HOOK["size"]
    words = hook.split()
    if not words:
        return []
    lines = [" ".join(words)]
    if f.width(lines[0], size) > HOOK["max_w"] and len(words) > 1:
        cut = min(range(1, len(words)), key=lambda i: max(f.width(" ".join(words[:i]), size), f.width(" ".join(words[i:]), size)))
        lines = [" ".join(words[:cut]), " ".join(words[cut:])]
    widest = max(f.width(line, size) for line in lines)
    if widest > HOOK["max_w"]:
        size = max(40, int(size * HOOK["max_w"] / widest))
        widest = max(f.width(line, size) for line in lines)
    line_h = f.em(size) * 1.16
    bw = widest + 2 * HOOK["pad_x"]
    bh = line_h * len(lines) + 2 * HOOK["pad_y"]
    x0, y0 = (W - bw) / 2, y - bh / 2
    x1, y1 = x0 + bw, y0 + bh
    r = min(HOOK["radius"], bh / 2)
    n = lambda v: f"{v:.0f}"
    box = (
        f"m {n(x0 + r)} {n(y0)} l {n(x1 - r)} {n(y0)} b {n(x1)} {n(y0)} {n(x1)} {n(y0)} {n(x1)} {n(y0 + r)} "
        f"l {n(x1)} {n(y1 - r)} b {n(x1)} {n(y1)} {n(x1)} {n(y1)} {n(x1 - r)} {n(y1)} "
        f"l {n(x0 + r)} {n(y1)} b {n(x0)} {n(y1)} {n(x0)} {n(y1)} {n(x0)} {n(y1 - r)} "
        f"l {n(x0)} {n(y0 + r)} b {n(x0)} {n(y0)} {n(x0)} {n(y0)} {n(x0 + r)} {n(y0)}"
    )
    span = f"{ts(0)},{ts(dur)}"
    ev = [f"Dialogue: 3,{span},Hook,,0,0,0,,{{\\an7\\pos(0,0)\\fad(160,0)\\c&H{HOOK['box']}&\\p1}}{box}{{\\p0}}"]
    for i, line in enumerate(lines):
        cy = y - line_h * (len(lines) - 1) / 2 + i * line_h - f.cap_shift(size)
        ev.append(f"Dialogue: 4,{span},Hook,,0,0,0,,{{\\an5\\pos({W // 2},{cy:.0f})\\fad(160,0)\\fs{size}}}{line}")
    return ev


def build_ass(words, start, end, hook, style_name, highlight, hook_y, cap_y, screen=None) -> str:
    """The captions as a subtitle file. `screen` is (width, height) for a shape other than the upright clip; the styles
    keep their size, so it should be 1080 across its shorter side (libass stretches it to the real video)."""
    pw, ph = screen or (W, H)
    widest = CAP_MAX_W + (pw - W)
    st = STYLES.get(style_name, STYLES["bounce"])
    words = [dict(w, s=w["s"] - CAPTION_LEAD, e=w["e"] - CAPTION_LEAD) for w in words]
    strong = {key(h) for h in highlight if key(h)}
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {pw}
PlayResY: {ph}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{st["font"]},{st["size"]},&H00{st["base"]},&H00{st["base"]},&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,{st["outline"]},0,5,0,0,0,1
Style: Hook,{HOOK["font"]},{HOOK["size"]},&H00{HOOK["ink"]},&H00{HOOK["ink"]},&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    dur = end - start
    ev = hook_events(clean(hook), dur, hook_y)
    f = Font.get(st["font"])
    inside = [dict(w, w=clean(w["w"])) for w in words if w["s"] >= start - 0.05 and w["s"] < end]
    inside = sorted((w for w in inside if w["w"]), key=lambda w: w["s"])
    for i, w in enumerate(inside[:-1]):
        w["e"] = max(w["s"], min(w["e"], inside[i + 1]["s"]))
    caption_groups = groups(inside, st["per"])
    for gi, g in enumerate(caption_groups):
        g_start = max(0.0, g[0]["s"] - start)
        g_end = min(g[-1]["e"] + 0.25, caption_groups[gi + 1][0]["s"] if gi + 1 < len(caption_groups) else end) - start
        if g_end - g_start < 0.02:
            continue
        texts = [re.sub(r"[.,;:]+$", "", x["w"]).upper() if st["upper"] else re.sub(r"[.,;:]+$", "", x["w"]) for x in g]
        if not all(roman.drawable(t) for t in texts):
            line = " ".join(texts)
            fs = max(44, min(int(st["size"] * 0.7), int(1500 / max(1, len(line)) * 1.6)))
            ev.append(f"Dialogue: 1,{ts(g_start)},{ts(g_end)},Cap,,60,60,0,,{{\\an5\\pos({pw // 2},{cap_y:.0f})\\q0\\fs{fs}}}{line}")
            continue
        size = st["size"]
        gap = f.width("n n", size) - 2 * f.width("n", size) + (2 * st["outline"] + 6) * size / st["size"]
        total = sum(f.width(t, size) for t in texts) + gap * (len(texts) - 1)
        if total > widest:
            size = max(36, int(size * widest / total))
            gap = f.width("n n", size) - 2 * f.width("n", size) + (2 * st["outline"] + 6) * size / st["size"]
            total = sum(f.width(t, size) for t in texts) + gap * (len(texts) - 1)
        cy = cap_y - f.cap_shift(size)
        x = (pw - total) / 2
        pop = st["pop"]
        for i, (w, text) in enumerate(zip(g, texts, strict=False)):
            wd = f.width(text, size)
            pop = max(104, min(st["pop"], 100 + int(2200 / max(wd, 1))))
            pos = f"\\an5\\pos({x + wd / 2:.0f},{cy:.0f})\\fs{size}"
            x += wd + gap
            a = max(g_start, w["s"] - start)
            b = g[i + 1]["s"] - start if i + 1 < len(g) else g_end
            base = st["strong"] if key(w["w"]) in strong else st["base"]
            if a - g_start >= 0.02:
                ev.append(f"Dialogue: 1,{ts(g_start)},{ts(a)},Cap,,0,0,0,,{{{pos}\\c&H{base}&}}{text}")
            if b - a >= 0.02:
                ev.append(
                    f"Dialogue: 2,{ts(a)},{ts(b)},Cap,,0,0,0,,{{{pos}\\c&H{st['active']}&\\fscx94\\fscy94"
                    f"\\t(0,90,\\fscx{pop}\\fscy{pop})\\t(90,200,\\fscx{pop - 5}\\fscy{pop - 5})}}{text}"
                )
            if g_end - b >= 0.02:
                ev.append(
                    f"Dialogue: 1,{ts(b)},{ts(g_end)},Cap,,0,0,0,,{{{pos}\\c&H{base}&\\fscx{pop - 5}\\fscy{pop - 5}"
                    f"\\t(0,90,\\fscx100\\fscy100)}}{text}"
                )
    return head + "\n".join(ev) + "\n"
