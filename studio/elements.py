"""A person's own elements: things drawn once and kept in the Shapes list, to use again in any edit.

The list starts empty beside the basic shapes. It fills up as the AI builds things in the editor's chat, as assistants
save them (the save_element command), and when the person presses Save on something of their own. An element is either
    layers    shapes and words that belong together, with their keyframes: on the timeline they are a group
    a video   the code of an animation (see anim_box.py), drawn again in each edit it is used in
Kept in elements.json in the person's own folder.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from pathlib import Path

from . import config, ctx, editor

MOST = 300
_lock = threading.RLock()


def _file() -> Path:
    return config.user_dir(ctx.uid()) / "elements.json"


def every() -> list:
    """All of them, the newest first."""
    try:
        found = json.loads(_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    return found if isinstance(found, list) else []


def _write(elements: list):
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(elements), encoding="utf-8")
    tmp.replace(path)
    ctx.bump()


def find(which) -> dict:
    """By its id, or by its name."""
    known = every()
    wanted = str(which).strip().lower()
    found = next((x for x in known if x["id"] == which), None) or next((x for x in known if x["name"].lower() == wanted), None)
    if not found:
        raise editor.Problem(f"There is no element {str(which)[:60]!r} in the Shapes list.")
    return found


def _called(name, taken: set) -> str:
    """A tidy name that no other element has: "rocket-launch" becomes "Rocket launch", a second one "Rocket launch 2"."""
    tidy = re.sub(r"[\x00-\x1f\x7f_\-]+", " ", str(name or "")).strip()[:40] or "Element"
    tidy = tidy[0].upper() + tidy[1:]
    out, n = tidy, 2
    while out.lower() in taken:
        out, n = f"{tidy} {n}", n + 1
    return out


def _tidy(shapes: list, texts: list, frame: str) -> dict:
    """The same things as a set of their own: checked, counted from the first one's start, named s0, s1..."""
    first = min((x["start"] for x in shapes + texts), default=0)
    names = {x["id"]: f"s{n}" for n, x in enumerate(shapes + texts)}

    def own(x):
        out = {k: v for k, v in x.items() if k != "group"} | {"id": names[x["id"]], "start": round(x["start"] - first, 3)}
        if x.get("along"):
            out["along"] = names.get(x["along"], "")
        return out

    clean = editor.clean_timeline({"shape": frame, "shapes": [own(x) for x in shapes], "texts": [own(x) for x in texts]}, [])
    return {"frame": clean["shape"], "shapes": clean["shapes"], "texts": clean["texts"]}


def keep(name, words="", *, shapes=(), texts=(), frame="9:16", code="", duration=0.0) -> dict:
    """Put something in the list. The very same thing is not kept twice."""
    if code:
        what: dict = {"kind": "video", "code": str(code)[:40_000], "len": round(float(duration), 3)}
    else:
        what = {"kind": "layers", **_tidy(list(shapes), list(texts), frame)}
        both = what["shapes"] + what["texts"]
        if not both:
            raise editor.Problem("There is nothing drawn to keep.")
        what["len"] = round(max(x["start"] + x["len"] for x in both), 3)
    with _lock:
        known = every()
        for x in known:
            if all(x.get(k) == v for k, v in what.items()):
                return x
        if len(known) >= MOST:
            raise editor.Problem(f"The Shapes list is full: at most {MOST} elements of your own. Delete some first.")
        element = {
            "id": "e" + secrets.token_hex(6),
            "name": _called(name, {x["name"].lower() for x in known}),
            "words": re.sub(r"\s+", " ", str(words or "")).strip()[:300],  # more to find it by
            "made": time.time(),
            **what,
        }
        _write([element, *known])
    return element


def rename(ident: str, name: str) -> dict:
    with _lock:
        known = every()
        one = next((x for x in known if x["id"] == ident), None)
        if not one:
            raise KeyError(ident)
        one["name"] = _called(name, {x["name"].lower() for x in known if x["id"] != ident})
        _write(known)
    return one


def delete(ident: str):
    """Take one out of the list. Edits that use it keep what they have."""
    with _lock:
        known = every()
        left = [x for x in known if x["id"] != ident]
        if len(left) == len(known):
            raise KeyError(ident)
        _write(left)


def place(element: dict, frame: str, at: float, size: float = 1, right: float = 0, down: float = 0) -> dict:
    """The shapes and words of an element, ready for a timeline: with ids of their own, tied in a group, and as they
    looked in the frame they were made in, also when this one has another shape. `size`: so many times as big.
    `right`, `down`: moved by so much of the frame."""
    (w0, h0), (w1, h1) = editor.SHAPES[element["frame"]], editor.SHAPES[frame]
    k = min(w1 / w0, h1 / h0) * size
    across, tall = w0 * k / w1, h0 * k / h1
    thick = k * min(w0, h0) / min(w1, h1)
    names = {x["id"]: secrets.token_hex(4) for x in element["shapes"] + element["texts"]}
    tie = {"group": "g" + secrets.token_hex(3)} if len(names) > 1 else {}

    def spot(x, sized):
        """Centre and size of an item, or of one of its keyframes."""
        moved = {"x": round(0.5 + (x["x"] - 0.5) * across + right, 4), "y": round(0.5 + (x["y"] - 0.5) * tall + down, 4)}
        return moved | {sized: round(x[sized] * across, 4)}

    def put(x, sized):
        out = {**x, "id": names[x["id"]], "start": round(at + x["start"], 3), **tie, **spot(x, sized)}
        if x.get("keys"):
            out["keys"] = [{**one, **spot(one, "s")} for one in x["keys"]]
        if x.get("along"):
            out["along"] = names[x["along"]]
        if sized == "w":
            out["line"] = round(x["line"] * thick, 2)
            if x.get("paths"):
                out["paths"] = [{**p, "line": round(p["line"] * thick, 2)} if "line" in p else p for p in x["paths"]]
        return out

    return {"shapes": [put(x, "w") for x in element["shapes"]], "texts": [put(x, "size") for x in element["texts"]]}


def record(element: dict, frame: str) -> dict:
    """An element that is a video, as a new file for a project."""
    made = {"id": "a" + secrets.token_hex(6), "name": element["name"], "duration": element["len"], "code": element["code"]}
    return editor.animation_records([made], frame)[0]


def use(pid: str, ident: str, frame: str, at: float) -> dict:
    """For the page: an element at the playhead. The page puts it on the timeline itself, so that Undo works."""
    element = find(ident)
    frame = frame if frame in editor.SHAPES else "9:16"
    if element["kind"] == "layers":
        return {**place(element, frame, at), "overlays": [], "assets": None}
    file = record(element, frame)
    project = editor.add_animations(pid, [file])
    overlay = {"id": secrets.token_hex(4), "asset": file["id"], "in": 0, "start": round(at, 3), "len": element["len"]}
    return {"shapes": [], "texts": [], "overlays": [overlay | {"x": 0.5, "y": 0.5, "w": 1, "volume": 0}], "assets": project["assets"]}


def built(before: dict, after: dict, done: set, words: str) -> list:
    """What an AI drew and did not put in the list itself: every new group, or new drawing on its own. A plain square or
    arrow is in the list already. `done`: ids that came from the list, or went into it."""
    old = {x["id"] for key in ("shapes", "texts") for x in before[key]} | done
    groups: dict = {}
    for key in ("shapes", "texts"):
        for x in after[key]:
            groups.setdefault(x.get("group") or x["id"], {"shapes": [], "texts": []})[key].append(x)
    out = []
    for name, both in groups.items():
        everything = both["shapes"] + both["texts"]
        lone = len(everything) == 1 and everything[0].get("shape") != "drawing"
        if lone or not both["shapes"] or any(x["id"] in old for x in everything):
            continue
        title = name if len(everything) > 1 else both["shapes"][0]["name"]
        out.append(keep(title, words, shapes=both["shapes"], texts=both["texts"], frame=after["shape"]))
    return out
