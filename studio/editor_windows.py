"""Clipping mode of the manual editor: windows laid over one video, each a piece to keep.

A window is a stretch of one of the project's videos. Windows can be made into one file each, or put back to back
into a single video, like a trailer. The picture, the sound and the captions are made by the same code as the normal
export (editor.build), so a window looks the way the same piece would look on the timeline."""

import re
import secrets
import shutil
import tempfile
from pathlib import Path

from . import editor, jobs, logs, render, safe
from .editor import Problem

MAX_WINDOWS = 40
SHORTEST = 0.5  # seconds


def clean(raw, assets: list) -> list:
    """The windows from the page, each inside the video it belongs to, in the order they play."""
    if not isinstance(raw, list):
        raise Problem("Those windows aren't valid.")
    if len(raw) > MAX_WINDOWS:
        raise Problem(f"That is too many windows. The most is {MAX_WINDOWS}.")
    have = {a["id"]: a for a in assets if a["kind"] == "video"}
    order = {a["id"]: i for i, a in enumerate(assets)}
    out, used = [], set()
    for x in raw:
        asset = have.get(x.get("asset")) if isinstance(x, dict) else None
        if not asset or asset["duration"] < SHORTEST:
            continue
        start = editor._num(x.get("in"), 0, asset["duration"] - SHORTEST, 0)
        length = editor._num(x.get("len"), SHORTEST, min(600, asset["duration"] - start), SHORTEST)
        wid = str(x.get("id") or "")
        if not re.fullmatch(r"[\w\-]{1,24}", wid) or wid in used:
            wid = secrets.token_hex(4)
        used.add(wid)
        name = re.sub(r"[\x00-\x1f\x7f]+", " ", str(x.get("name") or "")).strip()[:60]
        out.append({"id": wid, "asset": asset["id"], "in": start, "len": length, **({"name": name} if name else {})})
    return sorted(out, key=lambda w: (order[w["asset"]], w["in"]))


def save(pid: str, raw) -> dict:
    def change(project):
        project["windows"] = clean(raw, project["assets"])

    return editor._change(pid, change)


def _label(window: dict, number: int) -> str:
    return window.get("name") or f"Clip {number}"


def render_all(pid: str, ids: list, how: str, shape: str, fit: str, captions: bool) -> dict:
    """Start making files from the chosen windows. `how` is "separate" (a file for each) or "single" (one video)."""
    project = editor._read(pid)
    if how not in ("separate", "single"):
        raise Problem("Choose one file for each window, or all in one video.")
    if shape not in editor.SHAPES:
        raise Problem("That shape isn't one this editor makes.")
    wanted = {str(i) for i in ids or []}
    chosen = [w for w in project.get("windows", []) if w["id"] in wanted]
    if not chosen:
        raise Problem("Choose at least one window first.")
    key = (pid, "windows", "")
    with editor._lock:
        if key in editor._working:
            return editor.get(pid)
        editor._working.add(key)
    editor._change(pid, lambda p: p.update(windows_export={"state": "working", "stage": "Waiting to start", "progress": 0, "files": []}))
    jobs.submit(lambda: _render(pid, [w["id"] for w in chosen], how, shape, "fit" if fit == "fit" else "fill", bool(captions)))
    return editor.get(pid)


def _render(pid: str, ids: list, how: str, shape: str, fit: str, captions: bool):
    state = {"state": "working", "stage": "Starting", "progress": 0, "files": []}

    def put(**changes):
        state.update(changes)
        try:
            editor._change(pid, lambda p: p.update(windows_export=dict(state)))
        except KeyError:
            pass

    try:
        project = editor._read(pid)
        windows = [w for w in project.get("windows", []) if w["id"] in ids]
        groups = [[w] for w in windows] if how == "separate" else [windows]
        out = editor.folder(pid) / "windows"
        shutil.rmtree(out, ignore_errors=True)  # the files of the last time
        out.mkdir()
        render.install_fonts()
        number = {w["id"]: i + 1 for i, w in enumerate(project.get("windows", []))}
        for n, group in enumerate(groups):
            timeline = editor.empty_timeline()
            timeline["shape"] = shape
            timeline["captions"] = {"on": captions, "style": project["timeline"]["captions"]["style"]}
            timeline["main"] = [
                {"id": w["id"], "asset": w["asset"], "in": w["in"], "len": w["len"], "fit": fit, "x": 0.5, "y": 0.5, "zoom": 1, "volume": 1}
                for w in group
            ]
            made = dict(project, timeline=timeline)
            label = _label(group[0], number[group[0]["id"]]) if how == "separate" else f"{len(group)} windows back to back"
            low, share = n / len(groups), 1 / len(groups)

            def say(stage, progress, low=low, share=share):
                put(stage=stage, progress=round(low + share * min(1.0, progress), 3))

            words = editor._spoken(pid, made, timeline, say) if captions else []
            with tempfile.TemporaryDirectory(prefix="pk") as tmp:  # short paths: see render.render_clip
                work = Path(tmp)
                inputs, graph, total = editor.build(pid, made, work, words)
                name = editor._run_ffmpeg(
                    work, inputs, graph, total, lambda part, say=say, label=label: say(f"Making {label}", 0.1 + 0.89 * part), "av", "mp4"
                )
                target = out / f"win-{secrets.token_hex(4)}.mp4"
                shutil.move(str(work / name), str(target))
            state["files"] = [*state["files"], {"name": target.name, "label": label, "duration": total, "size": target.stat().st_size}]
            put(progress=round(low + share, 3))
        put(state="done", stage="Done", progress=1)
    except Exception as error:  # noqa: BLE001
        logs.emit("editor.windows_failed", "warning", msg="Making windows failed.", error=str(error)[-600:])
        put(state="error", error=safe.friendly(error, 300))
    finally:
        editor._working.discard((pid, "windows", ""))


def file_path(pid: str, name: str) -> Path:
    """One of the files made from windows, by the name the page was given."""
    files = (editor._read(pid).get("windows_export") or {}).get("files") or []
    if name not in [f["name"] for f in files]:
        raise KeyError(name)
    return editor.folder(pid) / "windows" / name
