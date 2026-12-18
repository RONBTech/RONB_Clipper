"""Dashboard-wide routes: status, feedback, notifications and background tasks."""

import re

from fastapi import APIRouter, HTTPException

from . import api_common as common
from . import auth, config, ctx, feedback, load, notices, render, selfupdate, speech, tasks, updates, usage
from . import tools as _tools
from .models import FeedbackInput, IdView, NoticesView, OkView, StatusView, TaskView

router = APIRouter()


def _rgb(bgr: str) -> str:
    """Caption colours are stored the way the subtitle renderer wants them (blue first); the page wants red first."""
    return "#" + bgr[4:6] + bgr[2:4] + bgr[0:2]


def _look(st: dict) -> dict:
    """What the page needs to draw a sample of a caption style."""
    return {
        "font": st["font"],
        "base": _rgb(st["base"]),
        "active": _rgb(st["active"]),
        "strong": _rgb(st["strong"]),
        "outline": st["outline"],
        "upper": st["upper"],
        "per": st["per"],
        "size": st["size"],
    }


def _source_version() -> str:
    """The version when running from the source code (the desktop app tells the server its own version instead)."""
    import re
    from pathlib import Path

    try:
        text = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf-8")
        found = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
        return found.group(1) if found else ""
    except OSError:
        return ""


@router.get("/api/status", response_model=StatusView, response_model_exclude_unset=True)
def status():
    from . import accounts

    return {
        "user": auth.public(auth.local_user()),
        "version": selfupdate.VERSION or _source_version(),
        "update": updates.latest(),
        "app_update": selfupdate.public(),
        "disk_full": load.disk_full(),
        "no_ffmpeg": bool(_tools.missing()),
        "links": {
            "repo": config.REPO_URL,
            "follow": config.FOLLOW_URL,
            "socials": {"instagram": config.FOLLOW_URL, "facebook": config.FACEBOOK_URL},
        },
        "ai": usage.brief(),
        "unread": notices.unread(),
        "tour": not accounts.settings()["tour_done"],
        "youtube": accounts.youtube_ready(),
        "connect": {p: accounts.can_connect(p) for p in accounts.PLATFORM_NAMES},
        "max_upload_mb": config.MAX_UPLOAD_MB,
        "upload_part_mb": config.UPLOAD_PART_MB,
        "max_batch": config.MAX_ACTIVE_JOBS_PER_USER,
        "styles": {k: v["label"] for k, v in render.STYLES.items()},
        "layouts": render.LAYOUTS,
        "languages": speech.choices(),
        "language": speech.default(),
        "style_looks": {k: _look(v) for k, v in render.STYLES.items()},
    }


@router.get("/api/update", response_model=dict | None)
def app_update():
    """The update on offer for the desktop app (the page asks every moment while one is downloading)."""
    return selfupdate.public()


@router.post("/api/update/install", response_model=dict | None)
def install_update():
    """Download the new version and let the desktop app put it in place and start again."""
    common.throttle("selfupdate:" + ctx.uid(), 10, 600)
    try:
        selfupdate.start_install()
    except selfupdate.Problem as e:
        raise HTTPException(400, str(e)) from e
    return selfupdate.public()


@router.post("/api/update/restart", response_model=dict | None)
def restart_for_update():
    """The update is downloaded: put it in place and open RONB Clips again."""
    common.throttle("selfupdate:" + ctx.uid(), 10, 600)
    try:
        selfupdate.restart()
    except selfupdate.Problem as e:
        raise HTTPException(400, str(e)) from e
    return selfupdate.public()


@router.post("/api/feedback", response_model=IdView, response_model_exclude_unset=True)
def send_feedback(body: FeedbackInput):
    try:
        auth.throttle("feedback:" + ctx.uid(), 10, 3600)
        return feedback.submit(ctx.uid(), body.kind, body.message, body.page, body.context)
    except auth.AuthError as e:
        raise HTTPException(429, "You've sent a lot of messages in the last hour. Try again a bit later.") from e
    except feedback.Refused as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/notifications", response_model=NoticesView, response_model_exclude_unset=True)
def notifications_list(limit: int = 40, offset: int = 0):
    limit, offset = common.bounds(limit, offset, 200)
    return notices.mine(limit, offset)


@router.get("/api/tasks/{tid}", response_model=TaskView, response_model_exclude_unset=True)
def task_status(tid: str):
    """State of a long running background call, for a page that does not want to wait for it."""
    if not re.fullmatch(r"[0-9a-f]{32}", tid):
        raise HTTPException(404, "No such task")
    return tasks.get(tid)


@router.post("/api/notifications/read", response_model=OkView, response_model_exclude_unset=True)
def notifications_read():
    notices.read_all()
    return {"ok": True}
