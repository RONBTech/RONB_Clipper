"""Speech settings routes: the languages, the built-in model and models people add themselves."""

from fastapi import APIRouter, HTTPException

from . import api_common as common
from . import ctx, eleven, gpu, speech
from .models import ElevenKeyInput, GraphicsView, OkView, SpeechDefaultInput, SpeechModelInput, SpeechView

router = APIRouter()


def _try(fn, *args):
    try:
        return fn(*args)
    except speech.Problem as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/speech", response_model=SpeechView)
def get_speech():
    return speech.public()


@router.put("/api/speech", response_model=SpeechView)
def set_speech(body: SpeechDefaultInput):
    _try(speech.set_default, body.default)
    return speech.public()


@router.post("/api/speech/models", response_model=SpeechView)
def add_model(body: SpeechModelInput):
    common.throttle("speechadd:" + ctx.uid(), 20, 600)
    _try(speech.add, body.lang, body.source, body.name)
    return speech.public()


@router.post("/api/speech/models/{mid}/download", response_model=SpeechView)
def download_model(mid: str):
    _try(speech.start_download, mid)
    return speech.public()


@router.post("/api/speech/models/{mid}/stop", response_model=OkView)
def stop_model(mid: str):
    speech.stop_download(mid)
    return {"ok": True}


@router.delete("/api/speech/models/{mid}", response_model=SpeechView)
def remove_model(mid: str):
    _try(speech.remove, mid)
    return speech.public()


@router.put("/api/speech/elevenlabs", response_model=SpeechView)
def save_eleven_key(body: ElevenKeyInput):
    common.throttle("elevenkey:" + ctx.uid(), 20, 600)
    try:
        eleven.save_key(body.key)
    except eleven.Problem as e:
        raise HTTPException(400, str(e)) from e
    return speech.public()


@router.delete("/api/speech/elevenlabs", response_model=SpeechView)
def remove_eleven_key():
    eleven.remove_key()
    return speech.public()


@router.get("/api/speech/graphics", response_model=GraphicsView)
def graphics():
    return gpu.public()


@router.post("/api/speech/graphics/download", response_model=GraphicsView)
def download_graphics():
    common.throttle("graphics:" + ctx.uid(), 10, 600)
    gpu.start()
    return gpu.public()
