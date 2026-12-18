"""Clip text, re-render and AI rewrite endpoints."""

import subprocess
from pathlib import Path

from fastapi import HTTPException

from . import brain, ctx, jobs, tasks, usage
from .media import NO_WINDOW


def rerender(jid: str, cid: str, body: dict, job_or_404, throttle):
    job = job_or_404(jid)
    clip = next((c for c in job["clips"] if c["id"] == cid), None)
    if not clip:
        raise HTTPException(404, "No such clip")
    if job["status"] in ("queued", "running") or clip.get("status") in ("queued", "rendering"):
        raise HTTPException(409, "This clip is still being made. Try again when it has finished.")
    throttle("render:" + ctx.uid(), 20, 600, "That's a lot of re-makes in a short time. Wait a few minutes.")
    try:
        jobs.request_render(jid, cid, body)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    return jobs.public(job)


def clip_text(jid: str, cid: str, body: dict, job_or_404, throttle):
    job = job_or_404(jid)
    clip = next((c for c in job["clips"] if c["id"] == cid), None)
    if not clip:
        raise HTTPException(404, "No such clip")
    throttle("cliptext:" + ctx.uid(), 120, 600)
    try:
        jobs.save_post_text(job, clip, body)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    return jobs.public(job)


def clip_write(jid: str, cid: str, job_or_404, throttle):
    job = job_or_404(jid)
    clip = next((c for c in job["clips"] if c["id"] == cid), None)
    if not clip:
        raise HTTPException(404, "No such clip")
    throttle("clipwrite:" + ctx.uid(), 20, 600, "That's a lot of rewrites in a short time. Wait a few minutes.")
    usage.set_context(job.get("creator"), job.get("title") or "")
    return {"id": tasks.submit("Write post text", _write_post_text, job, clip)}


def _write_post_text(job, clip):
    """The AI call itself; its answer or error is read through /api/tasks/{id}."""
    return brain.post_text(jobs.spoken_in(job, clip), job.get("title") or "", job.get("uploader") or "", game=job.get("game") or None)


def still(jid: str, cid: str, job_or_404, throttle) -> Path:
    """One picture from the middle of a clip, taken from the original video, for the edit screen to draw on."""
    job = job_or_404(jid)
    clip = next((c for c in job["clips"] if c["id"] == cid), None)
    if not clip:
        raise HTTPException(404, "No such clip")
    src = Path(clip["src"]) if clip.get("src") else Path(job.get("source_path") or "")
    if not src.is_file():
        raise HTTPException(404, "The original video is no longer here.")
    at = max(0.0, (clip["start"] + clip["end"]) / 2 - clip.get("src_offset", 0.0))
    folder = Path(job["dir"]) / "clips"
    target = folder / f"{cid}.still{int(at * 10)}.jpg"
    if not target.is_file():
        throttle("still:" + ctx.uid(), 120, 600)
        folder.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{at:.2f}",
            "-i",
            str(src),
            "-frames:v",
            "1",
            "-vf",
            "scale='min(1280,iw)':-2",
            "-q:v",
            "3",
            str(target),
        ]
        try:
            subprocess.run(cmd, capture_output=True, timeout=60, creationflags=NO_WINDOW, check=True)
        except (subprocess.SubprocessError, OSError) as error:
            target.unlink(missing_ok=True)
            raise HTTPException(404, "A picture could not be taken from the video.") from error
    return target
