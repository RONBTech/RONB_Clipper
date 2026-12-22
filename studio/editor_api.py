"""Routes for the manual editor. The work is in editor.py."""

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from . import anim_box, config, ctx, editor, editor_ai, editor_clip, editor_commands, editor_windows, elements, media, tasks
from . import api_common as common

router = APIRouter()


class NewProject(BaseModel):
    name: str = ""


class ProjectChanges(BaseModel):
    name: str | None = None
    timeline: dict[str, Any] | None = None
    outside: int | None = None


class ExportChoice(BaseModel):
    what: str = "av"
    format: str = ""


class WindowList(BaseModel):
    windows: list[Any] = []


class WindowRender(BaseModel):
    ids: list[str] = []
    how: str = "separate"
    shape: str = "9:16"
    fit: str = "fill"
    captions: bool = False


class FromLink(BaseModel):
    url: str


class FromVideo(BaseModel):
    job: str


class ChatAsk(BaseModel):
    provider: str
    model: str = ""
    message: str
    history: list[Any] = []
    timeline: dict[str, Any]
    at: float = 0
    drawn: str = "ask"


class CommandList(BaseModel):
    commands: list[Any]


class NewElement(BaseModel):
    name: str
    frame: str = "9:16"
    shapes: list[Any] = []
    texts: list[Any] = []


class ElementName(BaseModel):
    name: str


class UseElement(BaseModel):
    frame: str = "9:16"
    at: float = 0


class FindClips(BaseModel):
    asset: str
    language: str = ""


def _do(fn, *args) -> Any:
    """Run an editor action, turning its refusals into answers the page can show."""
    try:
        return fn(*args)
    except KeyError as error:
        raise HTTPException(404, "That project or file is no longer there.") from error
    except (ValueError, TypeError) as error:
        raise HTTPException(400, str(error)) from error


@router.get("/api/editor")
def projects():
    return {"projects": editor.projects()}


@router.post("/api/editor")
def create(body: NewProject):
    common.throttle("editnew:" + ctx.uid(), 30, 600)
    common.quota()
    return editor.create(body.name)


@router.get("/api/editor/{pid}")
def project(pid: str):
    return _do(editor.get, pid)


@router.put("/api/editor/{pid}")
def change(pid: str, body: ProjectChanges):
    """`outside` is how many changes by assistants or programs the page has taken in. When there are newer ones, its
    timeline is not saved over them (409)."""
    try:
        return _do(editor.save, pid, body.timeline, body.name, body.outside)
    except editor.Newer as error:
        raise HTTPException(409, "This edit was changed from outside.") from error


@router.get("/api/editor/{pid}/outside")
def outside(pid: str):
    """How many times something other than the page changed this edit. An open editor asks every few seconds."""
    return {"outside": _do(editor.get, pid).get("outside", 0)}


@router.get("/api/editor-commands")
def commands():
    """Every command that can change a timeline, and what each takes."""
    return {"commands": editor_commands.listing()}


@router.post("/api/editor/{pid}/commands")
def run_commands(pid: str, body: CommandList):
    """Change the timeline with commands (GET /api/editor-commands lists them). They run in order, all or none."""
    return _do(editor_commands.apply, pid, body.commands)


@router.get("/api/elements")
def shapes_list():
    """The person's own elements in the Shapes list, the newest first."""
    return {"elements": elements.every()}


@router.post("/api/elements")
def save_element(body: NewElement):
    """Keep shapes and words from a timeline in the list."""

    def go():
        ours = editor.clean_timeline({"shape": body.frame, "shapes": body.shapes, "texts": body.texts}, [])
        return elements.keep(body.name, "", shapes=ours["shapes"], texts=ours["texts"], frame=ours["shape"])

    return _do(go)


@router.put("/api/elements/{eid}")
def rename_element(eid: str, body: ElementName):
    return _do(elements.rename, eid, body.name)


@router.delete("/api/elements/{eid}")
def delete_element(eid: str):
    _do(elements.delete, eid)
    return {"ok": True}


@router.post("/api/editor/{pid}/elements/{eid}")
def use_element(pid: str, eid: str, body: UseElement):
    """An element ready for this edit's timeline. The page puts it there."""
    _do(editor.get, pid)
    return _do(elements.use, pid, eid, body.frame, max(0.0, body.at))


@router.delete("/api/editor/{pid}")
def delete(pid: str):
    _do(editor.delete, pid)
    common.forget_disk(ctx.uid())
    return {"ok": True}


@router.post("/api/editor/{pid}/assets")
def add_asset(pid: str, file: UploadFile = File(...)):
    common.throttle("editfile:" + ctx.uid(), 200, 600)
    _do(editor.get, pid)
    name = Path(file.filename or "file").name[:120]
    updir = config.TMP_DIR / "uploads"
    updir.mkdir(exist_ok=True)
    tmp = updir / f"{os.urandom(8).hex()}{Path(name).suffix.lower()[:8]}"
    limit, size = config.MAX_UPLOAD_MB * 1024 * 1024, 0
    try:
        with tmp.open("wb") as out:
            while chunk := file.file.read(4 * 1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"That file is too big. The limit is {config.MAX_UPLOAD_MB} MB.")
                out.write(chunk)
        asset = _do(editor.add_asset, pid, tmp, name)
    finally:
        tmp.unlink(missing_ok=True)
    common.forget_disk(ctx.uid())
    return asset


@router.post("/api/editor/{pid}/from-link")
def from_link(pid: str, body: FromLink):
    common.throttle("editlink:" + ctx.uid(), 20, 600)
    common.quota()
    try:
        return _do(editor.from_link, pid, body.url)
    except media.YouTubeBlocked as error:
        raise HTTPException(503, str(error)) from error


@router.post("/api/editor/{pid}/from-video")
def from_video(pid: str, body: FromVideo):
    common.throttle("editfile:" + ctx.uid(), 200, 600)
    common.quota()
    job = common.job_or_404(body.job)
    path = job.get("source_path") or (job.get("source") or {}).get("path") or ""
    return _do(editor.import_video, pid, path, str(job.get("title") or "Video"))


@router.delete("/api/editor/{pid}/assets/{aid}")
def remove_asset(pid: str, aid: str):
    out = _do(editor.remove_asset, pid, aid)
    common.forget_disk(ctx.uid())
    return out


@router.get("/api/editor/{pid}/assets/{aid}/wave")
def wave(pid: str, aid: str):
    return _do(editor.wave, pid, aid)


@router.post("/api/editor/{pid}/potential")
def potential(pid: str, body: FindClips):
    common.throttle("editfind:" + ctx.uid(), 30, 600)
    return _do(editor.find, pid, body.asset, body.language)


@router.post("/api/editor/{pid}/export")
def export(pid: str, body: ExportChoice | None = None):
    common.throttle("editexport:" + ctx.uid(), 30, 600)
    common.quota()
    choice = body or ExportChoice()
    return _do(editor.export, pid, choice.what, choice.format)


@router.post("/api/editor/{pid}/save-clip")
def save_clip(pid: str):
    """For an edit that came from a clip: make the video in the background and put it in the clip's place."""
    common.throttle("editsave:" + ctx.uid(), 30, 600)
    common.quota()
    return _do(editor_clip.save, pid)


@router.put("/api/editor/{pid}/windows")
def windows(pid: str, body: WindowList):
    return _do(editor_windows.save, pid, body.windows)


@router.post("/api/editor/{pid}/windows/render")
def render_windows(pid: str, body: WindowRender):
    common.throttle("editwin:" + ctx.uid(), 30, 600)
    common.quota()
    return _do(editor_windows.render_all, pid, body.ids, body.how, body.shape, body.fit, body.captions)


@router.get(anim_box.PATH, include_in_schema=False)
def animation_box():
    return HTMLResponse(anim_box.PAGE)


@router.get("/api/editor-ai")
def chat_options():
    return editor_ai.options()


@router.post("/api/editor/{pid}/chat")
def chat(pid: str, body: ChatAsk):
    """Ask the chosen AI. The answer is read through /api/tasks/{id}."""
    common.throttle("editorchat:" + ctx.uid(), 30, 600, "That's a lot of requests in a short time. Wait a few minutes.")
    _do(editor.get, pid)
    return {
        "id": tasks.submit(
            "Editor chat", editor_ai.chat, pid, body.provider, body.model, body.message, body.history, body.timeline, body.at, body.drawn
        )
    }


@router.post("/api/editor/{pid}/assets/{aid}/frames")
def add_frames(pid: str, aid: str, files: list[UploadFile] = File(...)):
    def read():
        if len(files) > 40:
            raise editor.Problem("Too many pictures at once.")
        frames = []
        for f in files:
            name = f.filename or ""
            if not name.removesuffix(".png").isdigit():
                raise editor.Problem("Each picture is named by its number.")
            frames.append((int(name.removesuffix(".png")), f.file.read(8 * 1024 * 1024 + 1)))
        editor.add_frames(pid, aid, frames)
        return {"ok": True}

    return _do(read)


@router.post("/api/editor/{pid}/assets/{aid}/drawn")
def animation_drawn(pid: str, aid: str):
    return _do(editor.finish_animation, pid, aid)


@router.get("/media/editor/{pid}/{name}")
def media_file(pid: str, name: str, download: int = 0, label: str = "", at: float | None = None):
    if name.startswith("win-"):
        path = _do(editor_windows.file_path, pid, name)
        if not path.is_file():
            raise HTTPException(404, "No such file")
        pretty = "".join(c for c in label if c not in '\\/:*?"<>|\n\r')[:80].strip() or "clip"
        return FileResponse(path, filename=f"{pretty}.mp4" if download else None, headers={"Cache-Control": "private, no-cache"})
    path = _do(editor.file_for, pid, name, at)
    if not path.is_file():
        raise HTTPException(404, "No such file")
    filename = None
    if download:
        filename = f"{_do(editor.get, pid)['name']}{path.suffix}"
    return FileResponse(path, filename=filename, headers={"Cache-Control": "private, no-cache"})
