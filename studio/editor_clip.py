"""Editing a finished clip in the manual editor.

"Edit clip" puts the clip on a timeline (its piece of the original video, the big text, the captions setting) in a
project that remembers which clip it came from. Pressing Save there makes the video in the background and puts it in
the clip's place, so the person can look at other clips meanwhile."""

import json
import shutil
import tempfile
from pathlib import Path

from . import captions, creators, ctx, editor, jobs, logs, render, safe, speech
from .editor import Problem

HOOK_SIZE = 80  # the editor's own size for text; the clip's big text is close to this


def _find(jid: str, cid: str):
    job = jobs.get(jid)
    clip = next((c for c in job["clips"] if c["id"] == cid), None) if job else None
    if not job or not clip:
        raise KeyError(cid)
    return job, clip


def _timeline(job, clip, asset: dict, offset: float) -> dict:
    """What the clip looks like now, as the editor draws things."""
    length = round(clip["end"] - clip["start"], 3)
    frame = captions.clean_frame(clip["frame"]) if clip.get("layout") == "custom" and clip.get("frame") else None
    main = {
        "id": "clip",
        "asset": asset["id"],
        "in": max(0.0, round(clip["start"] - offset, 3)),
        "len": length,
        "fit": "fit" if clip.get("layout") == "blur" else "fill",
        "x": frame["x"] if frame else 0.5,
        "y": frame["y"] if frame else 0.5,
        "zoom": frame["zoom"] if frame else 1,
        "volume": 1,
    }
    texts = []
    if clip.get("hook"):
        _, _, hook_y, _ = captions.geometry(
            job.get("width") or 1920, job.get("height") or 1080, clip.get("layout") or "blur", clip.get("frame")
        )
        hook_y = (clip.get("place") or {}).get("hook_y", hook_y)
        texts.append(
            {
                "id": "hook",
                "text": clip["hook"],
                "start": 0,
                "len": length,
                "x": 0.5,
                "y": round(hook_y / 1920, 3),
                "size": HOOK_SIZE,
                "style": "box",
            }
        )
    return {
        "shape": "9:16",
        "main": [main],
        "overlays": [],
        "texts": texts,
        "sounds": [],
        "captions": {"on": clip.get("captions") is not False, "style": clip.get("style") or "bounce"},
    }


def _lend_words(pid: str, job, clip, asset: dict, offset: float):
    """The words already written down for this video go to the project, so captions need no listening again."""
    words = jobs.read_words(job)
    if clip.get("fixed_words"):  # the clip's own tidied words, where it has them
        words = [w for w in words if not clip["start"] - 1 <= w["s"] <= clip["end"] + 1] + clip["fixed_words"]
        lang = ""
    else:
        lang = job.get("lang") or ""
    words = sorted((dict(w, s=round(w["s"] - offset, 3), e=round(w["e"] - offset, 3)) for w in words), key=lambda w: w["s"])
    kept = {"choice": speech.pick(""), "lang": "" if lang == "en" else lang, "words": words, "loud": [0.0] * int(asset["duration"] + 1)}
    (editor.folder(pid) / "assets" / f"{asset['id']}.words.json").write_text(json.dumps(kept), encoding="utf-8")


def open_clip(jid: str, cid: str) -> str:
    """The editor project for this clip: the one made before if it is still there, or a new one."""
    job, clip = _find(jid, cid)
    if clip.get("status") in ("queued", "rendering"):
        raise Problem("This clip is still being made. Try again when it has finished.")
    if clip.get("edit_project"):
        try:
            editor.get(clip["edit_project"])
            return clip["edit_project"]
        except KeyError:
            pass
    path = clip.get("src") or job.get("source_path") or ""
    if not path or not Path(path).is_file():
        raise Problem("The original video is no longer on this computer, so this clip can't be edited.")
    name = clip.get("title") or clip.get("hook") or "Clip"
    project = editor.create(name)
    pid = project["id"]
    try:
        asset = editor.import_video(pid, path, name)
        offset = float(clip.get("src_offset") or 0) if clip.get("src") else 0.0

        def link(p):
            p["timeline"] = editor.clean_timeline(_timeline(job, clip, asset, offset), p["assets"])
            p["clip"] = {"job": jid, "clip": cid}

        editor._change(pid, link)
        _lend_words(pid, job, clip, asset, offset)
    except Exception:
        editor.delete(pid)
        raise
    clip["edit_project"] = pid
    jobs.save(job)
    return pid


def save(pid: str) -> dict:
    """Make the video from the timeline in the background and put it in the clip's place."""
    project = editor.get(pid)
    link = project.get("clip")
    if not link:
        raise Problem("This edit did not come from a clip.")
    try:
        job, clip = _find(link["job"], link["clip"])
    except KeyError as error:
        raise Problem("The clip this came from has been deleted.") from error
    if clip.get("status") in ("queued", "rendering"):
        raise Problem("This clip is already being made. Wait for it to finish.")
    clip["status"] = "rendering"
    jobs.save(job)
    ctx.bump()
    try:
        editor.export(pid, "av", "mp4", then=lambda result: _put_back(pid, link, result))
    except Exception:
        clip["status"] = "done"
        jobs.save(job)
        raise
    return {"ok": True}


def _put_back(pid: str, link: dict, result: dict):
    """The export has ended: the clip gets the new video, or keeps its old one if it failed."""
    try:
        job, clip = _find(link["job"], link["clip"])
    except KeyError:
        return
    out = Path(job["dir"]) / "clips"
    try:
        if result.get("state") != "done":
            raise RuntimeError(result.get("error") or "The video could not be made.")
        made = editor.folder(pid) / result["file"]
        name = f"{clip['id']}.mp4"
        out.mkdir(parents=True, exist_ok=True)
        fresh = out / f"{clip['id']}.edit.mp4"
        shutil.copyfile(made, fresh)
        with tempfile.TemporaryDirectory(prefix="pk") as tmp:  # short paths: see render.render_clip
            work = Path(tmp)
            render._make_cover(work, fresh, clip["id"], float(result.get("duration") or 5))
            shutil.move(str(work / f"{clip['id']}.jpg"), str(out / f"{clip['id']}.jpg"))
        fresh.replace(out / name)
        clip.update(file=name, cover=f"{clip['id']}.jpg", status="done", version=clip.get("version", 0) + 1, error=None)
        creators.log(job["creator"], f"Clip edited by hand: {clip.get('title') or clip.get('hook')}")
    except Exception as error:  # noqa: BLE001
        (out / f"{clip['id']}.edit.mp4").unlink(missing_ok=True)
        clip["status"] = "done" if clip.get("file") else "error"  # the earlier video is still there to use
        clip["error"] = safe.friendly(error, 300) if clip["status"] == "error" else None
        creators.log(job["creator"], f"Saving the edit of a clip failed: {safe.friendly(error, 200)}")
        logs.emit("editor.clip_save_failed", "warning", msg="Saving an edited clip failed.", error=str(error)[-600:])
    jobs.save(job)
    ctx.bump()
