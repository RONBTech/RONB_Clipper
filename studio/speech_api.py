"""Speech settings routes: the languages, the built-in model and models people add themselves."""

from fastapi import APIRouter, HTTPException

from . import api_common as common
from . import ctx, speech
from .models import OkView, SpeechDefaultInput, SpeechModelInput, SpeechView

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
