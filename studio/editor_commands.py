"""Every change that can be made to an editor's timeline, as commands.

One list, used by everyone who edits without a mouse: the AI chat in the editor, Codex and Claude Code through MCP
(edit_timeline), and programs through the API (POST /api/editor/{id}/commands). The guide they are given is written from
this same list, so it can't say something the commands don't do. A person does the same things by hand in the editor.

Commands run in order, all or none. What comes out is checked by editor.clean_timeline, like a timeline from the page.
"""

from __future__ import annotations

import copy
import json
import math
import re
import secrets

from . import editor, elements, shapes

MOST = 200
TRACKS = ("main", "overlays", "shapes", "texts", "sounds")
SIZE = {"main": "zoom", "overlays": "w", "shapes": "w", "texts": "size"}
ON_TOP = ("overlays", "shapes", "texts", "sounds")

COMMANDS: dict = {}  # name -> (what it does, {field: what it is}, the needed fields, the function)

LOOK = {"rotate": "degrees, clockwise", "opacity": "0 to 1", "fade": "seconds it fades in and out"}
WHERE = {"x": "its CENTRE, 0 (left) to 1 (right)", "y": "its CENTRE, 0 (top) to 1 (bottom)"}
WHEN = {"start": "when it appears, in seconds", "len": "how long it lasts, in seconds"}
KEYS = (
    "movement: [{t, x, y, s, r, o, d, p, e}]. t: seconds from the item's own start. x, y: centre. s: size (w; for text its size; "
    "for a main clip its zoom). r: degrees. Shapes only: o opacity, d how much is drawn, p how far along the line it follows. "
    "e: how it goes on to the next key: in, out, inout, outin (leave out for even speed). What a key leaves out stays as the item has it"
)
NEW = {"id": "a short name of your own for it, to use in later commands"}
SHAPE = {
    "shape": "one of " + ", ".join(shapes.KINDS),
    "w": "its width as a share of the frame's width",
    "ratio": "its height divided by its width (left out: natural)",
    "fill": "#rrggbb, or empty for none",
    "stroke": "line colour #rrggbb, or empty for none",
    "line": "line thickness in pixels on a 1080 wide frame",
    "dash": "solid, dashed or dotted",
    "radius": "rect only: round corners, 0 to 0.5",
    "shadow": "true for a soft shadow",
    "draw": "how much of its line is drawn, 0 to 1",
    "paths": "drawing only: [{d, fill, stroke, line}], each an SVG path in a box of 0 to 100 both ways, stretched to w by w*ratio",
    "along": "the id of another shape whose first line it travels along",
    "turn": "with along: point the way it is going (the usual). Its front is its right side",
    "travel": "with along and no keys: how far along, 0 to 1",
    "name": "what the person sees it called",
}


def command(says: str, needs: tuple = (), **fields):
    def keep(fn):
        COMMANDS[fn.__name__] = (says, fields, needs, fn)
        return fn

    return keep


class Edit:
    """A timeline being changed, and the project's files."""

    def __init__(self, timeline: dict, assets: list):
        self.t = timeline
        self.assets = {a["id"]: a for a in assets}
        self.files: list = []  # new files the project needs: videos taken from the Shapes list
        self.keep: list = []  # what goes into the Shapes list once every command has worked
        self.listed: set = set()  # ids that came from the list, or go into it

    def asset(self, given) -> dict:
        found = self.assets.get(given) or next((a for a in self.assets.values() if a["name"] == given), None)
        if not found:
            raise editor.Problem(f"There is no file {str(given)[:60]!r}.")
        return found

    def find(self, ident) -> tuple:
        for track in TRACKS:
            for item in self.t[track]:
                if item["id"] == ident:
                    return track, item
        raise editor.Problem(f"There is nothing on the timeline with the id {str(ident)[:40]!r}.")

    def many(self, args: dict) -> list:
        """The items named by `id`, `ids` or `group`."""
        several = args.get("ids")
        wanted = several if isinstance(several, list) else [args["id"]] if args.get("id") else []
        found = [self.find(i) for i in wanted]
        if args.get("group"):
            found += [(track, x) for track in TRACKS for x in self.t[track] if x.get("group") == args["group"]]
        if not found:
            raise editor.Problem("Say which with id, ids or group.")
        return found

    def fresh(self, args: dict) -> str:
        ident = str(args.get("id") or secrets.token_hex(4))
        if not re.fullmatch(r"[\w\-]{1,24}", ident):
            raise editor.Problem("An id is 1 to 24 letters, numbers, - or _.")
        if any(x["id"] == ident for track in TRACKS for x in self.t[track]):
            raise editor.Problem(f"The id {ident!r} is taken.")
        return ident

    def begins(self, track: str, item: dict) -> float:
        if track != "main":
            return item["start"]
        at = 0.0
        for x in self.t["main"]:
            if x is item:
                break
            at += x["len"]
        return round(at, 3)

    def put(self, track: str, item: dict, args: dict, *names) -> dict:
        self.t[track].append({**item, **{k: args[k] for k in names if k in args}})
        return self.t[track][-1]


def _n(value, name: str, low: float = 0, high: float = 36000) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise editor.Problem(f"{name} must be a number from {low:g} to {high:g}.")
    return float(value)


def _natural(asset: dict, args: dict) -> float:
    """How long a file lasts on the timeline when nothing is said."""
    if asset["kind"] == "image":
        return 4
    return round((asset["duration"] - _n(args.get("in", 0), "in")) / _n(args.get("speed", 1), "speed", *editor.SPEEDS), 3)


# ---------------------------------------------------------------- adding


@command(
    "Add a video or picture to the main row, where clips play one after another.",
    ("asset",),
    asset="the file's id",
    **{"in": "seconds into the file where it starts"},
    len="seconds on the timeline",
    before="id of the main clip to put it in front of (left out: at the end)",
    fit="fill (crop to fill the frame) or fit (show all of it)",
    zoom="1 to 4",
    x="which part shows, 0 to 1",
    y="which part shows, 0 to 1",
    volume="0 to 2",
    speed="0.1 to 10; 2 is twice as fast",
    keys=KEYS,
    **NEW,
)
def add_clip(e: Edit, a: dict):
    asset = e.asset(a["asset"])
    if asset["kind"] not in ("video", "image"):
        raise editor.Problem("Only a video or a picture goes on the main row.")
    item = {
        "id": e.fresh(a),
        "asset": asset["id"],
        "in": 0,
        "len": _natural(asset, a),
        "fit": "fill",
        "x": 0.5,
        "y": 0.5,
        "zoom": 1,
        "volume": 1,
    }
    item |= {k: a[k] for k in ("in", "len", "fit", "x", "y", "zoom", "volume", "speed", "keys") if k in a}
    _insert(e, item, a)


@command(
    "Add empty time (black and silent) to the main row, for example while only overlays are on screen.",
    ("len",),
    len="seconds",
    before="id of the main clip to put it in front of (left out: at the end)",
    **NEW,
)
def add_gap(e: Edit, a: dict):
    _insert(e, {"id": e.fresh(a), "gap": True, "asset": "", "len": _n(a["len"], "len", 0.05)}, a)


def _insert(e: Edit, item: dict, a: dict):
    main = e.t["main"]
    if a.get("before"):
        track, other = e.find(a["before"])
        if track != "main":
            raise editor.Problem("before must name a clip on the main row.")
        main.insert(main.index(other), item)
    else:
        main.append(item)


@command(
    "Lay a video, picture or animation on top of the main row.",
    ("asset",),
    asset="the file's id",
    **{"in": "seconds into the file where it starts"},
    **WHEN,
    **WHERE,
    w="its width as a share of the frame's width",
    h="height as a share of the frame's height: the picture is cropped to fill a w by h box",
    volume="0 to 2 (0 unless you set it)",
    speed="0.1 to 10",
    keys=KEYS,
    **LOOK,
    **NEW,
)
def add_overlay(e: Edit, a: dict):
    asset = e.asset(a["asset"])
    if asset["kind"] == "audio":
        raise editor.Problem("That is a sound: use add_sound.")
    whole = asset["kind"] == "anim"
    item = {"id": e.fresh(a), "asset": asset["id"], "in": 0, "start": 0, "len": _natural(asset, a), "x": 0.5, "y": 0.5}
    item |= {"w": 1 if whole else 0.6, "volume": 0}
    e.put("overlays", item, a, "in", "start", "len", "x", "y", "w", "h", "volume", "speed", "keys", *LOOK)


@command(
    "Lay several videos or pictures out in a grid over the whole frame. columns 1 stacks them in rows. "
    "To cut to another clip afterwards, the main row needs a gap as long as the grid before that clip.",
    ("assets",),
    assets="the files' ids, in reading order",
    columns="how many next to each other (left out: 1)",
    space="room between them, 0 to 0.1 of the frame's width",
    **WHEN,
    volume="0 to 2, for all of them (0 unless you set it)",
)
def arrange(e: Edit, a: dict):
    files = [e.asset(x) for x in a["assets"]] if isinstance(a["assets"], list) else []
    if not 1 <= len(files) <= 16:
        raise editor.Problem("assets must be a list of 1 to 16 files.")
    across = int(_n(a.get("columns", 1), "columns", 1, 8))
    down = math.ceil(len(files) / across)
    width, height = editor.SHAPES[e.t["shape"]]
    gap = _n(a.get("space", 0), "space", 0, 0.1)
    tall = gap * width / height
    w, h = (1 - gap * (across - 1)) / across, (1 - tall * (down - 1)) / down
    length = a.get("len") or min(_natural(f, {}) for f in files)
    for n, asset in enumerate(files):
        col, row = n % across, n // across
        spot = {"x": round(w / 2 + col * (w + gap), 4), "y": round(h / 2 + row * (h + tall), 4), "w": round(w, 4), "h": round(h, 4)}
        item = {
            "id": secrets.token_hex(4),
            "asset": asset["id"],
            "in": 0,
            "start": a.get("start", 0),
            "len": length,
            "volume": a.get("volume", 0),
        }
        e.t["overlays"].append(item | spot)


@command(
    "Add a shape: a real object the person can select, recolour and keyframe. For a trail behind something, add a drawing with a "
    "dotted line and keys for d from 0 to 1, then the thing with along set to it and keys for p with the same times and easing.",
    ("shape",),
    **SHAPE,
    **WHEN,
    **WHERE,
    keys=KEYS,
    **LOOK,
    **NEW,
    group="a group's name: things in one group are selected, moved and sped up together",
)
def add_shape(e: Edit, a: dict):
    if a["shape"] not in shapes.KINDS:
        raise editor.Problem(f"There is no shape {str(a['shape'])[:30]!r}. There are: {', '.join(shapes.KINDS)}.")
    line = shapes.READY.get(a["shape"], {}).get("line") or a["shape"] == "drawing"
    item = {"id": e.fresh(a), "start": 0, "len": 3, "x": 0.5, "y": 0.5, "w": 0.3}
    if not any(
        isinstance(p, dict) and (p.get("fill") or p.get("stroke")) for p in a.get("paths") or []
    ):  # parts with colours of their own need none
        item |= {"stroke": "#ffffff"} if line and "fill" not in a else {"fill": "#ffffff"} if "stroke" not in a else {}
    e.put("shapes", item, a, *SHAPE, "start", "len", "x", "y", "keys", *LOOK, "group")


@command(
    "Add words on screen.",
    ("text",),
    text="the words",
    **WHEN,
    **WHERE,
    size="30 to 220, in pixels on a 1080 wide frame",
    style="box (dark on white) or outline (white with a black edge)",
    keys=KEYS,
    **LOOK,
    **NEW,
    group="a group's name, to tie it to shapes",
)
def add_text(e: Edit, a: dict):
    item = {"id": e.fresh(a), "start": 0, "len": 3, "x": 0.5, "y": 0.2, "size": 80, "style": "box"}
    e.put("texts", item, a, "text", "start", "len", "x", "y", "size", "style", "keys", *LOOK, "group")


@command(
    "Add music or a voice underneath.",
    ("asset",),
    asset="the id of a file with sound",
    **{"in": "seconds into the file where it starts"},
    **WHEN,
    volume="0 to 2",
    speed="0.1 to 10",
    **NEW,
)
def add_sound(e: Edit, a: dict):
    asset = e.asset(a["asset"])
    if not asset.get("has_audio"):
        raise editor.Problem("That file has no sound.")
    item = {"id": e.fresh(a), "asset": asset["id"], "in": 0, "start": 0, "len": _natural(asset, a), "volume": 1}
    e.put("sounds", item, a, "in", "start", "len", "volume", "speed")


@command(
    "Use an element from the person's own Shapes list. It becomes a group of ordinary shapes and words (or one animation), and "
    "looks and moves as it was made.",
    ("element",),
    element="its name or id",
    start="when it appears, in seconds",
    len="how long it lasts: its movement is made faster or slower to fit (left out: as it was made)",
    size="how many times as big, 0.1 to 5",
    right="moved right by so much of the frame's width, -1 to 1",
    down="moved down by so much of the frame's height, -1 to 1",
    id="a short name of your own: for the group, or for the one item if it is just one",
)
def add_element(e: Edit, a: dict):
    found = elements.find(a["element"])
    start, size = _n(a.get("start", 0), "start"), _n(a.get("size", 1), "size", 0.1, 5)
    right, down = _n(a.get("right", 0), "right", -1, 1), _n(a.get("down", 0), "down", -1, 1)
    name = e.fresh(a)
    if any(x.get("group") == name for track in TRACKS for x in e.t[track]):
        raise editor.Problem(f"There is a group called {name!r} already.")
    if found["kind"] == "video":
        file = elements.record(found, e.t["shape"])
        e.files.append(file)
        e.assets[file["id"]] = file
        item = {"id": name, "asset": file["id"], "in": 0, "start": start, "len": found["len"], "volume": 0}
        e.t["overlays"].append(item | {"x": round(0.5 + right, 4), "y": round(0.5 + down, 4), "w": size})
        which = {"id": name}
    else:
        both = elements.place(found, e.t["shape"], start, size, right, down)
        items = both["shapes"] + both["texts"]
        which = {"group": name} if len(items) > 1 else {"id": name}
        for x in items:
            x |= which
        for track in ("shapes", "texts"):
            e.t[track] += both[track]
        e.listed |= {x["id"] for x in items}
    if "len" in a:
        set_speed(e, {**which, "len": a["len"]})


@command(
    "Keep something drawn in the person's Shapes list, to use again in any edit. Do this for every new thing you draw.",
    ("name",),
    name="what it is, in one to three words: Rocket, Subscribe button",
    words="other words to find it by",
    id="which (for an animation, the id of its overlay)",
    ids="or several",
    group="or a whole group",
)
def save_element(e: Edit, a: dict):
    found = e.many(a)
    if any(track not in ("shapes", "texts", "overlays") for track, _ in found):
        raise editor.Problem("Only things that are drawn go in the Shapes list: shapes, words and animations.")
    films = [e.assets.get(x["asset"], {}) for track, x in found if track == "overlays"]
    if films and (len(found) > 1 or films[0].get("kind") != "anim"):
        raise editor.Problem("An animation is kept on its own, and videos and pictures can't be kept in the Shapes list.")
    e.keep.append((str(a["name"]), str(a.get("words") or ""), [x["id"] for _, x in found], films[0] if films else None))
    e.listed |= {x["id"] for _, x in found} | {f["id"] for f in films}


# ---------------------------------------------------------------- changing

ANYTHING = ("in", "fit", "zoom", "volume", "x", "y", "w", "h", "size", "style", "text", "keys", *LOOK, *SHAPE)


@command(
    "Change how something looks or where it is. Give only what changes. For time use move, trim or set_speed.",
    (),
    id="which",
    ids="or several",
    group="or a whole group",
    **{k: "as in the add_ command of its kind" for k in ANYTHING},
)
def change(e: Edit, a: dict):
    values = {k: a[k] for k in ANYTHING if k in a}
    if not values:
        raise editor.Problem("Say what to change.")
    for _, item in e.many(a):
        if "keys" not in values and item.get("keys"):  # it has keyframes: a new place or size holds for all of them
            for name, short in (("x", "x"), ("y", "y"), ("rotate", "r"), ("opacity", "o"), ("w", "s"), ("size", "s"), ("zoom", "s")):
                if name in values:
                    for k in item["keys"]:
                        k[short] = values[name]
        item.update(copy.deepcopy(values))


@command(
    "Move things in time. On the main row, clips keep their order: use reorder.",
    (),
    id="which",
    ids="or several, which keep their distances",
    group="or a whole group",
    start="when the first of them begins, in seconds",
    by="or how many seconds later (minus: earlier)",
)
def move(e: Edit, a: dict):
    items = e.many(a)
    if any(track == "main" for track, _ in items):
        raise editor.Problem("Clips on the main row play one after another. Use reorder, or add_gap in front.")
    first = min(x["start"] for _, x in items)
    by = _n(a["start"], "start") - first if "start" in a else _n(a.get("by", 0), "by", -36000)
    for _, x in items:
        x["start"] = round(max(0, x["start"] + by), 3)


@command(
    "Put a main clip in another place in the order.", ("id",), id="which", before="id of the main clip it goes in front of (left out: last)"
)
def reorder(e: Edit, a: dict):
    track, item = e.find(a["id"])
    if track != "main":
        raise editor.Problem("Only clips on the main row have an order. Use move or layer.")
    if a.get("before") == a["id"]:
        return
    e.t["main"].remove(item)
    _insert(e, item, a)


@command("Put something in front of or behind the others of its kind.", ("id",), id="which", to="front (the usual) or back")
def layer(e: Edit, a: dict):
    track, item = e.find(a["id"])
    if track in ("main", "sounds"):
        raise editor.Problem("Only things on top have an order in depth.")
    e.t[track].remove(item)
    e.t[track].insert(0 if a.get("to") == "back" else len(e.t[track]), item)


@command(
    "Cut something shorter (or let more of it show) without changing its speed: what is cut off is not shown.",
    ("id",),
    id="which",
    start="cut its beginning to here, in seconds on the timeline",
    end="cut its end to here, in seconds on the timeline",
)
def trim(e: Edit, a: dict):
    track, item = e.find(a["id"])
    begins = e.begins(track, item)
    ends = begins + item["len"]
    start = _n(a.get("start", begins), "start")
    end = _n(a.get("end", ends), "end")
    speed = item.get("speed", 1)
    timed = item.get("asset") and e.asset(item["asset"])["kind"] != "image"
    if timed:
        start = max(start, begins - item["in"] / speed)
    if end - start < 0.1:
        raise editor.Problem("That leaves nothing of it.")
    _cut(track, item, start - begins, end - start, bool(timed))
    if track != "main":
        item["start"] = round(start, 3)


def _cut(track: str, item: dict, gone: float, length: float, timed: bool):
    """Keep `length` seconds of an item from `gone` seconds in, with its movement as it was."""
    if timed:
        item["in"] = round(item["in"] + gone * item.get("speed", 1), 3)
    if item.get("keys") and track in SIZE:
        old = item["keys"]
        kept = [{**k, "t": round(k["t"] - gone, 3)} for k in old if gone <= k["t"] <= gone + length]
        for at, edge, outside in (
            (0, gone, any(k["t"] < gone for k in old)),
            (length, gone + length, any(k["t"] > gone + length for k in old)),
        ):
            if outside and not any(abs(k["t"] - at) < 0.02 for k in kept):
                now = shapes.values(item, edge, SIZE[track])
                ease = next((k["e"] for k in reversed(old) if k["t"] <= edge and k.get("e")), None)
                kept.append(
                    {
                        "t": round(at, 3),
                        **{k: round(v, 4) for k, v in now.items() if k in "xys" or k in old[0]},
                        **({"e": ease} if ease else {}),
                    }
                )
        item["keys"] = sorted(kept, key=lambda k: k["t"])
    item["len"] = round(length, 3)


@command(
    "Make things play faster or slower: all of it still happens, in less or more time. Movement (keys) is squeezed or stretched with it.",
    (),
    id="which",
    ids="or several, sped up together as one",
    group="or a whole group",
    times="how many times faster than now (0.5: half as fast)",
    len="or how long all of it should last, in seconds",
)
def set_speed(e: Edit, a: dict):
    items = e.many(a)
    begins = [e.begins(track, x) for track, x in items]
    first = min(begins)
    whole = max(b + x["len"] for b, (_, x) in zip(begins, items, strict=True)) - first
    times = whole / _n(a["len"], "len", 0.1) if "len" in a else _n(a.get("times"), "times", 0.02, 50)
    for begin, (track, x) in zip(begins, items, strict=True):
        timed = x.get("asset") and e.asset(x["asset"])["kind"] != "image"
        now = x.get("speed", 1)
        faster = min(max(now * times, editor.SPEEDS[0]), editor.SPEEDS[1]) / now if timed else times
        x["len"] = round(x["len"] / faster, 3)
        if timed:
            x["speed"] = round(now * faster, 4)
        for k in x.get("keys") or []:
            k["t"] = round(k["t"] / faster, 3)
        if track != "main":
            x["start"] = round(first + (begin - first) / times, 3)


@command("Cut something in two.", ("id", "at"), id="which", at="where, in seconds on the timeline", new_id="the id for the second half")
def split(e: Edit, a: dict):
    track, item = e.find(a["id"])
    begins = e.begins(track, item)
    gone = _n(a["at"], "at") - begins
    if not 0.1 <= gone <= item["len"] - 0.1:
        raise editor.Problem("The cut must be inside it.")
    second = copy.deepcopy(item)
    second["id"] = e.fresh({"id": a.get("new_id")})
    second.pop("transition", None)
    timed = bool(item.get("asset")) and e.asset(item["asset"])["kind"] != "image"
    whole = item["len"]
    _cut(track, item, 0, gone, timed)
    _cut(track, second, gone, whole - gone, timed)
    if track != "main":
        second["start"] = round(begins + gone, 3)
    e.t[track].insert(e.t[track].index(item) + 1, second)


@command(
    "Take things off the timeline. The files stay in the project.",
    (),
    id="which",
    ids="or several",
    group="or a whole group",
    close_gap="true: on the main row, what comes after moves up. Left out: empty time stays",
)
def remove(e: Edit, a: dict):
    for track, item in e.many(a):
        row = e.t[track]
        n = row.index(item)
        if track == "main" and not a.get("close_gap") and not item.get("gap"):
            row[n] = {"id": secrets.token_hex(4), "gap": True, "asset": "", "len": item["len"]}
        else:
            row.pop(n)


@command(
    "How a main clip comes in from the one before it. Nothing moves on the timeline: the clip before plays on underneath.",
    ("kind",),
    id="the clip that comes in (left out: every cut)",
    kind="one of " + ", ".join(editor.TRANSITIONS) + ", or none",
    len="seconds, 0.1 to 3",
)
def transition(e: Edit, a: dict):
    if a["kind"] not in (*editor.TRANSITIONS, "none"):
        raise editor.Problem(f"There is no transition {str(a['kind'])[:30]!r}. There are: {', '.join(editor.TRANSITIONS)}.")
    if a.get("id"):
        track, item = e.find(a["id"])
        if track != "main" or item.get("gap") or item is e.t["main"][0]:
            raise editor.Problem("A transition goes on a clip of the main row that has something before it.")
        items = [item]
    else:
        items = [x for x in e.t["main"][1:] if not x.get("gap")]
    for x in items:
        x.pop("transition", None)
        if a["kind"] != "none":
            x["transition"] = {"kind": a["kind"], "len": _n(a.get("len", 0.5), "len", 0.1, 3)}


@command(
    "Tie things together, so that they are selected, moved and sped up as one.",
    ("ids",),
    ids="which",
    name="the group's name: letters, numbers, - or _",
)
def group(e: Edit, a: dict):
    name = str(a.get("name") or "g" + secrets.token_hex(3))
    if not re.fullmatch(r"[\w\-]{1,24}", name):
        raise editor.Problem("A group's name is 1 to 24 letters, numbers, - or _.")
    for _, item in e.many({"ids": a["ids"]}):
        item["group"] = name


@command("Untie a group.", ("group",), group="its name")
def ungroup(e: Edit, a: dict):
    for _, item in e.many({"group": a["group"]}):
        item.pop("group")


@command(
    "The frame and the captions.",
    (),
    shape="one of " + ", ".join(editor.SHAPES),
    captions="true to write captions from the speech",
    caption_style="the captions' style",
)
def set_video(e: Edit, a: dict):
    if "shape" in a:
        if a["shape"] not in editor.SHAPES:
            raise editor.Problem(f"There is no frame {str(a['shape'])[:20]!r}.")
        e.t["shape"] = a["shape"]
    if "captions" in a:
        e.t["captions"]["on"] = bool(a["captions"])
    if "caption_style" in a:
        e.t["captions"]["style"] = a["caption_style"]


# ---------------------------------------------------------------- running them


def work(timeline: dict, assets: list, commands) -> Edit:
    """Do these commands on a copy of the timeline. One that can't be done stops them all, saying which and why."""
    if not isinstance(commands, list) or not commands:
        raise editor.Problem("commands must be a list of commands.")
    if len(commands) > MOST:
        raise editor.Problem(f"That is too many at once: at most {MOST} commands.")
    e = Edit(copy.deepcopy(timeline), assets)
    for n, given in enumerate(commands, 1):
        name = given.get("do") if isinstance(given, dict) else None
        try:
            if name not in COMMANDS:
                raise editor.Problem(f"There is no command {str(name)[:40]!r}. There are: {', '.join(COMMANDS)}.")
            _, fields, needs, fn = COMMANDS[name]
            args = {k: v for k, v in given.items() if k != "do" and v is not None}
            if unknown := set(args) - set(fields):
                raise editor.Problem(f"It doesn't take {', '.join(sorted(unknown))}.")
            if missing := [x for x in needs if x not in args]:
                raise editor.Problem(f"It needs {', '.join(missing)}.")
            fn(e, args)
        except (editor.Problem, TypeError, KeyError) as error:
            why = str(error) if isinstance(error, editor.Problem) else "Those values aren't valid."
            raise editor.Problem(f"Command {n} ({str(name)[:40]}): {why}") from error
    e.t = editor.clean_timeline(e.t, assets + e.files)
    return e


def run(timeline: dict, assets: list, commands) -> dict:
    """Just the timeline after these commands."""
    return work(timeline, assets, commands).t


def keep(e: Edit) -> list:
    """Put what save_element named in the Shapes list, as it is once every command is done."""
    out = []
    for name, words, ids, film in e.keep:
        if film:
            out.append(elements.keep(name, words, code=film["code"], duration=film["duration"]))
            continue
        drawn, said = ([x for x in e.t[track] if x["id"] in ids] for track in ("shapes", "texts"))
        if drawn or said:
            out.append(elements.keep(name, words, shapes=drawn, texts=said, frame=e.t["shape"]))
    return out


def guide() -> str:
    """The commands, for an assistant to read."""
    lines = []
    for name, (says, fields, needs, _) in COMMANDS.items():
        lines.append(f"{name}: {says}")
        lines += [f"  {field}{' (needed)' if field in needs else ''}: {what}" for field, what in fields.items()]
    return "\n".join(lines)


def listing() -> list:
    return [{"do": n, "says": says, "fields": fields, "needs": list(needs)} for n, (says, fields, needs, _) in COMMANDS.items()]


def apply(pid: str, commands) -> dict:
    """Change a project from outside the page. An open editor notices and shows it (see `outside` in editor.save)."""

    def go(project):
        e = work(project["timeline"], project["assets"], commands)
        if len(project["assets"]) + len(e.files) > editor.MAX_ASSETS:
            raise editor.Problem(f"A project holds at most {editor.MAX_ASSETS} files. Remove some in Uploads.")
        keep(e)
        project["timeline"] = e.t
        project["assets"] += e.files
        project["outside"] = project.get("outside", 0) + 1

    return editor._change(pid, go)


def short(project: dict) -> dict:
    """A project as an assistant needs it."""
    files = []
    for a in project["assets"]:
        one = {"asset": a["id"], "kind": a["kind"], "name": a["name"]}
        if a["kind"] != "image":
            one["seconds"] = a["duration"]
        if a["width"]:
            one |= {"width": a["width"], "height": a["height"]}
        files.append(one)
    return {"edit_id": project["id"], "name": project["name"], "files": files, "timeline": json.loads(json.dumps(project["timeline"]))}
