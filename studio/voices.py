"""Telling voices apart: who is speaking when, by sound alone.

Watching mouths is not enough to know who is talking: a listener nods, smiles and scratches a beard. Two voices,
though, are easy to tell apart. Two small models do it, both run here by the speech library RONB Clips already uses:
one finds where each stretch of speech is (pyannote segmentation 3.0, MIT licence), one says which stretches are the
same person (WeSpeaker ResNet34, CC BY 4.0). Together about 34 MB, downloaded once, the first time a clip needs
them. Both are checked against the exact file expected before they are used.

It works for any language. If it cannot run (no internet the first time), the framing falls back to watching mouths.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import tarfile
import threading
import urllib.request
from pathlib import Path

import numpy as np

from . import config, logs, transcribe
from .media import NO_WINDOW

_RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
SPLIT_URL = _RELEASES + "speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
SPLIT_SHA = "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488"
SPLIT_FILE = "sherpa-onnx-pyannote-segmentation-3-0/model.onnx"  # the one file wanted from that download
SAME_URL = _RELEASES + "speaker-recongition-models/wespeaker_en_voxceleb_resnet34.onnx"  # the release is spelt so
SAME_SHA = "6928c40c3b5c695352998c261cb6f2250c4e52a991e324c0f63c2e10fe7c31f8"
ALIKE = 0.8  # how unlike two stretches must sound to be two people: higher finds fewer voices
_lock = threading.Lock()


_FILES = ("segmentation.onnx", "embedding.onnx")


def _folder() -> Path:
    """Where the voice models are. The models folder is used when they are already there. In the desktop app that folder
    is part of the program, which cannot be written to, so they are downloaded into the data folder instead."""
    packed = config.MODELS_DIR / "voices"
    if all((packed / name).is_file() for name in _FILES):
        return packed
    return config.DATA_DIR / "models" / "voices"


def ready() -> bool:
    return all((_folder() / name).is_file() for name in _FILES)


def _download(url: str, sha: str, to: Path):
    """Fetch one file whole, or not at all."""
    with urllib.request.urlopen(url, timeout=60) as r, open(to, "wb") as out:  # nosec B310 - our two fixed addresses
        shutil.copyfileobj(r, out)
    if hashlib.sha256(to.read_bytes()).hexdigest() != sha:
        raise OSError("the downloaded file is not the one expected")


def ensure() -> None:
    """Make sure both models are here. One download at a time; a cut-off download leaves nothing behind."""
    if ready():
        return
    with _lock:
        if ready():
            return
        d = _folder()
        d.mkdir(parents=True, exist_ok=True)
        packed, part = d / "segmentation.tar.bz2", d / "download.part"
        logs.emit("voices.download_started", msg="Downloading the voice models (one time, about 34 MB).")
        try:
            _download(SPLIT_URL, SPLIT_SHA, packed)
            with tarfile.open(packed, "r:bz2") as t:  # only the one file, written where we choose
                member = t.extractfile(SPLIT_FILE)
                if member is None:
                    raise OSError("the download did not contain the model")
                with member as src, open(part, "wb") as out:
                    shutil.copyfileobj(src, out)
            part.replace(d / "segmentation.onnx")
            _download(SAME_URL, SAME_SHA, part)
            part.replace(d / "embedding.onnx")
            logs.emit("voices.download_ready", msg="Voice models ready.")
        finally:
            packed.unlink(missing_ok=True)
            part.unlink(missing_ok=True)


def _sound(path, start: float, end: float) -> np.ndarray:
    command = ["ffmpeg", "-v", "error", "-ss", f"{max(0.0, start):.2f}", "-t", f"{end - start:.2f}", "-i", str(path)]
    command += ["-vn", "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"]
    got = subprocess.run(command, capture_output=True, timeout=300, creationflags=NO_WINDOW)
    return np.frombuffer(got.stdout[: len(got.stdout) // 4 * 4], np.float32)


def who_speaks(path, start: float, end: float, threads: int = 2) -> list | None:
    """(from, to, voice number) in seconds from `start`, or None when the voices cannot be told apart here."""
    try:
        ensure()
        sound = _sound(path, start, end)
        if len(sound) < 16000:
            return None
        sherpa = transcribe._sherpa()
        d = _folder()
        split = sherpa.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(d / "segmentation.onnx")),
            num_threads=threads,
        )
        setup = sherpa.OfflineSpeakerDiarizationConfig(
            segmentation=split,
            embedding=sherpa.SpeakerEmbeddingExtractorConfig(model=str(d / "embedding.onnx"), num_threads=threads),
            clustering=sherpa.FastClusteringConfig(num_clusters=-1, threshold=ALIKE),
            min_duration_on=0.3,
            min_duration_off=0.5,
        )
        found = sherpa.OfflineSpeakerDiarization(setup).process(sound).sort_by_start_time()
        return [(float(x.start), float(x.end), int(x.speaker)) for x in found] or None
    except Exception as e:  # noqa: BLE001 - mouths are watched instead
        logs.emit("voices.failed", "warning", msg="Could not tell the voices apart.", error=f"{type(e).__name__}: {e}"[:300])
        return None
