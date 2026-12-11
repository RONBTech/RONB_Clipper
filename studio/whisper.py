"""The accurate speech to text, used for every video that is not live: English, Nepali, and any model people add themselves.

These are Whisper models in the CTranslate2 format (a folder with model.bin, config.json and a vocabulary). One model
is in memory at a time, one video is worked on at a time, and the memory is given back after a few quiet minutes: such
a model needs about 3 GB while it works. It runs on an NVIDIA card when one is set up, and otherwise on the processor."""

import ctypes.util
import functools
import json
import os
import site
import sys
import threading
import zlib
from pathlib import Path

import numpy as np

from . import config, logs, transcribe

SR = 16000
WINDOW = 30  # seconds of sound the model hears at once
IDLE_SECONDS = 180  # how long a model nobody is using stays in memory
_use = threading.RLock()  # one piece of work at a time: two would not fit in the memory of a small machine
_loaded: dict = {"path": None, "model": None}
_idle: threading.Timer | None = None
_card_failed = False
# Languages written without spaces between words: every character or two is its own caption word there.
NO_SPACES = ("zh", "ja", "th", "lo", "my", "yue", "km")
_STUCK = set(",.:;!?%।॥…)]}'’”\"")  # a "word" starting with one of these belongs to the word before it


class NotAModel(ValueError):
    """The folder is not a model RONB Clips can use. The message says why, in plain words."""


def check_folder(folder: Path) -> None:
    """Raise NotAModel unless the folder holds a Whisper model in the CTranslate2 format."""
    folder = Path(folder)
    if not folder.is_dir():
        raise NotAModel("That folder isn't there. Check its path.")
    if not (folder / "model.bin").is_file():
        if any(folder.glob("*.safetensors")) or (folder / "pytorch_model.bin").is_file():
            raise NotAModel(
                "This model is in the Transformers format. It has to be converted to the CTranslate2 (faster-whisper) format first."
            )
        raise NotAModel("This isn't a faster-whisper model: there is no model.bin in it.")
    if not (folder / "config.json").is_file() or not _vocabulary_file(folder):
        raise NotAModel("This model is missing its config.json or its vocabulary file.")


def _vocabulary_file(folder: Path) -> Path | None:
    return next((folder / n for n in ("vocabulary.json", "vocabulary.txt") if (folder / n).is_file()), None)


# ---------------------------------------------------------------- what the model hears
def _hz_to_mel(hz):
    hz = np.asarray(hz, dtype=np.float64)
    return np.where(hz >= 1000.0, 15.0 + np.log(np.maximum(hz, 1e-9) / 1000.0) / (np.log(6.4) / 27.0), hz / (200.0 / 3))


def _mel_to_hz(mel):
    return np.where(mel >= 15.0, 1000.0 * np.exp(np.log(6.4) / 27.0 * (mel - 15.0)), mel * (200.0 / 3))


@functools.lru_cache(maxsize=4)
def _filters(bands: int) -> np.ndarray:
    bins = np.fft.rfftfreq(400, 1.0 / SR)
    edges = _mel_to_hz(np.linspace(_hz_to_mel(0.0), _hz_to_mel(SR / 2), bands + 2))
    width = np.diff(edges)
    ramps = edges[:, None] - bins[None, :]
    down, up = -ramps[:-2] / width[:-1, None], ramps[2:] / width[1:, None]
    weights = np.maximum(0.0, np.minimum(down, up))
    return (weights * (2.0 / (edges[2:] - edges[:-2]))[:, None]).astype(np.float32)


def _features(sound: np.ndarray, bands: int) -> np.ndarray:
    """The picture of the sound Whisper reads: 30 seconds, in 10 ms columns."""
    x = np.zeros(WINDOW * SR, dtype=np.float32)
    x[: min(len(sound), len(x))] = sound[: len(x)]
    x = np.pad(x, 200, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(x, 400)[::160][: WINDOW * 100]
    hann = np.hanning(401)[:-1].astype(np.float32)
    power = np.abs(np.fft.rfft(frames * hann, axis=1)).astype(np.float32) ** 2
    mel = np.log10(np.maximum(_filters(bands) @ power.T, 1e-10))
    return np.ascontiguousarray((np.maximum(mel, mel.max() - 8.0) + 4.0) / 4.0, dtype=np.float32)


# ---------------------------------------------------------------- the words it writes
@functools.lru_cache(maxsize=1)
def _bytes_of() -> dict:
    """Whisper's vocabulary spells every byte as a visible character. This is the way back to bytes."""
    seen = [*range(33, 127), *range(161, 173), *range(174, 256)]
    spelled, extra = list(seen), 0
    for b in range(256):
        if b not in seen:
            seen.append(b)
            spelled.append(256 + extra)
            extra += 1
    return {chr(c): b for c, b in zip(spelled, seen, strict=True)}


class _Vocabulary:
    def __init__(self, folder: Path):
        f = _vocabulary_file(folder)
        if f is None:
            raise NotAModel("This model has no vocabulary file.")
        text = f.read_text(encoding="utf-8")
        self.tokens: list = json.loads(text) if f.suffix == ".json" else text.split("\n")
        self.ids = {t: i for i, t in enumerate(self.tokens)}
        try:
            self.end, self.start = self.ids["<|endoftext|>"], self.ids["<|startoftranscript|>"]
            self.transcribe, self.zero = self.ids["<|transcribe|>"], self.ids["<|0.00|>"]
        except KeyError as e:
            raise NotAModel("This isn't a Whisper speech model.") from e

    def raw(self, token: int) -> bytes:
        table = _bytes_of()
        return b"".join(bytes([table[ch]]) if ch in table else ch.encode() for ch in self.tokens[token])

    def text(self, tokens) -> str:
        return b"".join(self.raw(t) for t in tokens).decode("utf-8", errors="ignore")

    def split(self, tokens: list, spaced: bool) -> list:
        """The tokens grouped into words: [(word, [tokens])]. A letter can be cut across two tokens, so a group is
        only closed where the bytes so far make whole letters."""
        groups: list[list] = []
        for t in tokens:
            raw = self.raw(t)
            whole = bool(groups) and _decodes(groups[-1], self)
            new_word = raw[:1] in (b" ", b"\n") or self.text(groups[-1]).endswith("।") if spaced and groups else True
            if groups and not (whole and new_word):
                groups[-1].append(t)
            else:
                groups.append([t])
        return [(self.text(g).strip(), g) for g in groups]


def _decodes(tokens, vocabulary) -> bool:
    try:
        b"".join(vocabulary.raw(t) for t in tokens).decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def tidy(words: list) -> list:
    """Pull apart-written pieces together: "20 ,000" -> "20,000", "0 .07" -> "0.07", and a comma on its own onto the
    word it follows."""
    out: list = []
    for w in words:
        text = w["w"].strip()
        if not text:
            continue
        before = out[-1]["w"] if out else ""
        joined = text[0] in _STUCK and before and w["s"] - out[-1]["e"] < 1.0
        # "1." then "5": only the two halves of one number
        half = before[-1:] in ".," and before[-2:-1].isdigit() and text[0].isdigit() and out and w["s"] - out[-1]["e"] < 0.05
        if joined or half:
            out[-1] = dict(out[-1], w=before + text, e=max(out[-1]["e"], w["e"]))
        else:
            out.append(dict(w, w=text))
    return out


# ---------------------------------------------------------------- the model itself
def device() -> str:
    """Where it runs: "cuda" (an NVIDIA card that is set up for it) or "cpu". RONBCLIPS_WHISPER_DEVICE decides by hand."""
    asked = config.env("RONBCLIPS_WHISPER_DEVICE", "auto").strip().lower()
    if asked == "cpu" or _card_failed:
        return "cpu"
    return "cuda" if _card_usable() else "cpu"


@functools.lru_cache(maxsize=1)
def _card_usable() -> bool:
    """Is there an NVIDIA card, and are NVIDIA's own libraries here? They are looked for first, because the speech
    library ends the whole program, rather than just failing, when one of them is missing half way."""
    if sys.platform == "darwin":
        return False
    try:
        import ctranslate2

        if not ctranslate2.get_cuda_device_count():
            return False
    except Exception:  # noqa: BLE001 - no card, or its driver does not answer
        return False
    roots = [Path(p) / "nvidia" for p in {*site.getsitepackages(), *sys.path} if p]
    names = ("cublas", "cudnn_ops", "cudnn_cnn", "cudnn_graph")
    if os.name == "nt":
        folders = [f for r in roots for f in r.glob("*/bin")] + [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
        found = all(any(any(f.glob(f"{n}64_*.dll")) for f in folders) for n in names)
    else:
        folders = [f for r in roots for f in r.glob("*/lib")] + [Path(p) for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
        found = all(any(any(f.glob(f"lib{n}.so.*")) for f in folders) or ctypes.util.find_library(n) for n in names)
    return bool(found)


def _load(folder: Path):
    """The model in this folder, ready to use. Anything else that was in memory is let go first."""
    global _card_failed
    import ctranslate2

    if _loaded["path"] == str(folder):
        return _loaded["model"]
    unload()
    check_folder(folder)
    where = device()
    threads = int(config.env("RONBCLIPS_ASR_THREADS") or max(2, (os.cpu_count() or 4) // 2))
    if where == "cuda":
        transcribe._find_card_libraries()
        try:
            model = ctranslate2.models.Whisper(str(folder), device="cuda", compute_type="int8_float16")
        except Exception as e:  # noqa: BLE001 - too little memory on the card, or a driver too old
            logs.emit("speech.card_failed", "warning", msg="The graphics card could not load this model.", error=str(e)[:300])
            _card_failed, where = True, "cpu"
    if where == "cpu":
        model = ctranslate2.models.Whisper(str(folder), device="cpu", compute_type="int8", intra_threads=threads)
    _loaded.update(path=str(folder), model=model, vocabulary=_Vocabulary(folder), device=where)
    return model


def unload():
    """Give the memory back."""
    with _use:
        _loaded.update(path=None, model=None, vocabulary=None)


def _idle_again():
    global _idle
    if _idle:
        _idle.cancel()
    _idle = threading.Timer(IDLE_SECONDS, unload)
    _idle.daemon = True
    _idle.start()


def _encode(sound: np.ndarray):
    import ctranslate2

    model = _loaded["model"]
    return model.encode(ctranslate2.StorageView.from_array(_features(sound, model.n_mels)[None]), to_cpu=False)


def _loudness(sound: np.ndarray) -> np.ndarray:
    """How loud each tenth of a second is."""
    n = len(sound) // 1600
    return np.sqrt((sound[: n * 1600].reshape(n, 1600) ** 2).mean(axis=1)) if n else np.zeros(1)


def _finished_part(tokens: list, zero: int, length: float) -> tuple[list, float]:
    """The part of the model's answer that is whole, and how many seconds of the sound it covers.

    Between sentences the model writes time marks: one where a sentence ends and one where the next begins. It often
    stops in the middle of the sound, even in the middle of a word, without saying so. So only what lies before its
    last pair of marks is kept, and the rest of the sound is listened to again from there."""
    marks = [i for i, t in enumerate(tokens) if t >= zero]
    if not marks or len(marks) == 1:
        return tokens, length
    if marks[-1] == len(tokens) - 1 and marks[-2] != marks[-1] - 1:  # it ended by closing its last sentence
        return tokens, min(length, (tokens[-1] - zero) * 0.02)
    pairs = [i for i in marks if i - 1 in marks]
    if not pairs:
        return tokens, length
    cut = pairs[-1]
    return tokens[:cut], min(length, (tokens[cut - 1] - zero) * 0.02)


def _hear(sound: np.ndarray, lang: str) -> tuple[list, float]:
    """The words in up to 30 seconds of sound, timed from its start, and how far into it the model got."""
    model, voc = _loaded["model"], _loaded["vocabulary"]
    length = len(sound) / SR
    encoded = _encode(sound)
    start = [voc.start, voc.ids[f"<|{lang}|>"], voc.transcribe] if model.is_multilingual else [voc.start]
    got = None
    for block_repeats in (0, 4):  # a model that gets stuck saying the same thing is asked once more, told not to
        got = model.generate(
            encoded,
            [start],
            beam_size=1,
            max_length=448,
            max_initial_timestamp_index=50,
            return_scores=True,
            return_no_speech_prob=True,
            no_repeat_ngram_size=block_repeats,
        )[0]
        said = voc.text([t for t in got.sequences_ids[0] if t < voc.end]).encode()
        if len(said) < 120 or len(said) / len(zlib.compress(said)) < 3.0:
            break
    assert got is not None
    tokens = got.sequences_ids[0]
    if got.no_speech_prob > 0.6 and got.scores[0] < -1.0:
        return [], length  # music or noise: nothing was said, whatever it wrote
    tokens, reached = _finished_part(tokens, voc.zero, length)
    text = [t for t in tokens if t < voc.end]
    if not text:
        return [], length
    found = model.align(encoded, start, [text], max(1, int(reached * 100)))[0]
    ti = np.array([p[0] for p in found.alignments])
    xi = np.array([p[1] for p in found.alignments])
    if not len(ti):
        return [], length
    first = np.pad(np.diff(ti), (1, 0), constant_values=1).astype(bool)
    at = xi[first] / 50.0
    words, i = [], 0
    for word, group in voc.split(text, lang not in NO_SPACES):
        a = float(at[min(i, len(at) - 1)])
        i += len(group)
        b = float(at[min(i, len(at) - 1)])
        if word:
            words.append({"w": word, "s": min(a, reached), "e": min(max(b, a + 0.08), reached)})
    return words, reached


def transcribe_with(folder: Path, lang: str, audio: np.ndarray, on_progress=None) -> list:
    """[{'w': word, 's': start, 'e': end}, ...] for the whole audio (16 kHz whole numbers), like transcribe.transcribe."""
    global _card_failed
    words: list = []
    if not len(audio):
        return words
    loud = _loudness(audio.astype(np.float32) / 32768.0)
    speech = loud[loud > 0.003]
    quiet = max(0.004, float(np.percentile(speech, 60)) * 0.35) if len(speech) else 0.004
    with _use:
        _load(folder)
        pos, gone = 0, 0
        while pos < len(audio):
            # at most 30 seconds, up to the quietest moment of the last few, so no word is cut in half
            end = pos + next((b for _, b in transcribe._chunks(audio[pos : pos + 35 * SR], 22.0, 29.5)), len(audio) - pos)
            sound = audio[pos:end].astype(np.float32) / 32768.0
            took = len(sound)
            if len(sound) >= 4800 and float(np.sqrt((sound**2).mean())) >= 0.003:
                try:
                    got, reached = _hear(sound, lang)
                except RuntimeError as e:
                    if _loaded.get("device") != "cuda":
                        raise
                    # the card ran out of memory, or something else on this computer took it: the processor carries on
                    logs.emit("speech.card_failed", "warning", msg="The graphics card stopped part way.", error=str(e)[:300])
                    _card_failed = True
                    unload()
                    _load(folder)
                    got, reached = _hear(sound, lang)
                words += [dict(w, s=round(w["s"] + pos / SR, 2), e=round(w["e"] + pos / SR, 2)) for w in got]
                rest = loud[int((pos / SR + reached) * 10) + 1 : int(end / SR * 10)]
                if reached >= 1.0 and int((rest > quiet).sum()) >= 4:  # it stopped early, and somebody is still talking
                    took = int(reached * SR)
            pos += took
            if on_progress and pos - gone >= 5 * SR:
                gone = pos
                on_progress(min(1.0, pos / len(audio)))
        _idle_again()
    words = tidy(words)
    for i, w in enumerate(words):  # a word lasts until the next one starts, capped so pauses stay pauses
        nxt = words[i + 1]["s"] if i + 1 < len(words) else w["e"] + 0.4
        w["e"] = round(max(w["s"] + 0.08, min(nxt, max(w["e"], w["s"] + 0.6))), 2)
    return words


def which_language(folder: Path, audio: np.ndarray, among: tuple) -> str:
    """Which of these languages is spoken, judged from three places in the sound."""
    scores = dict.fromkeys(among, 0.0)
    with _use:
        model = _load(folder)
        if not model.is_multilingual:
            return among[0]
        for part in (0.15, 0.45, 0.75):
            a = int(len(audio) * part) if len(audio) > 90 * SR else 0
            for name, p in model.detect_language(_encode(audio[a : a + WINDOW * SR].astype(np.float32) / 32768.0))[0]:
                if name.strip("<|>") in scores:
                    scores[name.strip("<|>")] += p
            if not a:
                break
        _idle_again()
    return max(scores, key=lambda k: scores[k])
