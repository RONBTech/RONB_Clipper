"""The accurate speech to text, used for every video that is not live: English, Nepali, and any model people add themselves.

These are Whisper models in the CTranslate2 format (a folder with model.bin, config.json and a vocabulary). One model
is in memory at a time, one video is worked on at a time, and the memory is given back after a few quiet minutes, or at
once on a computer with little memory: such a model needs 2 to 3 GB while it works. It runs on an NVIDIA card when one
is set up, and otherwise on the processor."""

import ctypes.util
import functools
import json
import os
import sys
import threading
import zlib
from pathlib import Path

import numpy as np

from . import config, load, logs, transcribe

SR = 16000
WINDOW = 30  # seconds of sound the model hears at once
IDLE_SECONDS = 180  # how long a model nobody is using stays in memory
IDLE_SECONDS_LOW = 2  # the same on a computer with little memory: loading it again takes a few seconds
ROOM_GB = 2.5  # free memory to wait for before the model is loaded
ROOM_WAIT = float(config.env("RONBCLIPS_MEMORY_WAIT", "60"))  # seconds to wait for that
# How many pieces of sound a graphics card listens to at once. Two fit on a 4 GB card while clips are being made on it
# too; four did not. It goes down by itself on a card with less memory. A processor does one at a time.
BATCH = max(1, int(config.env("RONBCLIPS_WHISPER_BATCH") or 2))
MIN_STRETCH = 45  # seconds: sound shorter than two of these is listened to in one go, from start to end
_use = threading.RLock()  # one piece of work at a time: two would not fit in the memory of a small machine
_loaded: dict = {"path": None, "model": None, "batch": 1}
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
    """Where it runs: "cuda" (an NVIDIA card that is set up for it) or "cpu". RONBCLIPS_WHISPER_DEVICE decides by hand.

    On "auto" the card is used only after the person installed NVIDIA's libraries for it ("Download and install" in Settings, or
    scripts/setup_gpu_speech.py). Most laptops have one
    card, and it also draws the screen: a video being written down on it can leave the whole screen frozen. Finding
    NVIDIA's libraries somewhere on the computer is not a reason to take the card."""
    asked = config.env("RONBCLIPS_WHISPER_DEVICE", "auto").strip().lower()
    if asked == "cpu" or _card_failed:
        return "cpu"
    if asked != "cuda" and not transcribe.card_library_folders():
        return "cpu"  # NVIDIA's libraries were never installed for RONB Clips: nobody asked for the card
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
    roots = transcribe.card_library_folders()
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
    _loaded.update(path=str(folder), model=model, vocabulary=_Vocabulary(folder), device=where, batch=BATCH if where == "cuda" else 1)
    return model


class NoRoom(RuntimeError):
    """Too little free memory for the model, for work that can be done another way."""


def unload():
    """Give the memory back."""
    with _use:
        _loaded.update(path=None, model=None, vocabulary=None)
        load.give_back()


def _unload_if_idle():
    """What the timer does. When the model is at work again it is left alone: that work sets a new timer when it ends."""
    if _use.acquire(blocking=False):
        try:
            unload()
        finally:
            _use.release()


def _make_room(folder: Path, optional: bool):
    """Before the model is loaded: wait a moment for enough free memory. Work that has to be done goes on without it."""
    if (_loaded["model"] is not None and _loaded["path"] == str(folder)) or device() == "cuda":
        return
    load.big_blocks_apart()
    if not load.wait_for_room(ROOM_GB, ROOM_WAIT) and optional:
        raise NoRoom("There is not enough free memory for the speech model.")


def _idle_again():
    global _idle
    if _idle:
        _idle.cancel()
    _idle = threading.Timer(IDLE_SECONDS_LOW if load.low_memory() else IDLE_SECONDS, _unload_if_idle)
    _idle.daemon = True
    _idle.start()


def _encode(sounds: list):
    import ctranslate2

    model = _loaded["model"]
    heard = np.stack([_features(s, model.n_mels) for s in sounds])
    return model.encode(ctranslate2.StorageView.from_array(heard), to_cpu=False)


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


def _stuck(tokens: list) -> bool:
    """Did the model get stuck saying the same thing over and over?"""
    voc = _loaded["vocabulary"]
    said = voc.text([t for t in tokens if t < voc.end]).encode()
    return len(said) >= 120 and len(said) / len(zlib.compress(said)) >= 3.0


def _hear(sounds: list, lang: str) -> list:
    """For each of these pieces of sound (up to 30 seconds each): its words, timed from its start, and how far into it
    the model got. The pieces are listened to at the same time, which a graphics card does faster than one by one."""
    model, voc = _loaded["model"], _loaded["vocabulary"]
    start = [voc.start, voc.ids[f"<|{lang}|>"], voc.transcribe] if model.is_multilingual else [voc.start]
    how = {"beam_size": 1, "max_length": 448, "max_initial_timestamp_index": 50, "return_scores": True, "return_no_speech_prob": True}
    encoded = _encode(sounds)
    answers = model.generate(encoded, [start] * len(sounds), **how)
    for i, got in enumerate(answers):
        if _stuck(got.sequences_ids[0]):  # asked once more, told not to repeat itself
            answers[i] = model.generate(_encode([sounds[i]]), [start], no_repeat_ngram_size=4, **how)[0]
    texts, reached = [], []
    for sound, got in zip(sounds, answers, strict=True):
        length = len(sound) / SR
        if got.no_speech_prob > 0.6 and got.scores[0] < -1.0:
            tokens, upto = [], length  # music or noise: nothing was said, whatever it wrote
        else:
            tokens, upto = _finished_part(got.sequences_ids[0], voc.zero, length)
        texts.append([t for t in tokens if t < voc.end])
        reached.append(upto if texts[-1] else length)
    if not any(texts):
        return [([], upto) for upto in reached]
    # a piece with no words still has to be handed something to time; what comes back for it is not used
    timed = model.align(encoded, start, [t or [0] for t in texts], [max(1, int(upto * 100)) for upto in reached])
    out = []
    for text, upto, found in zip(texts, reached, timed, strict=True):
        ti = np.array([p[0] for p in found.alignments])
        xi = np.array([p[1] for p in found.alignments])
        words: list = []
        if not text or not len(ti):
            out.append((words, upto))
            continue
        first = np.pad(np.diff(ti), (1, 0), constant_values=1).astype(bool)
        at = xi[first] / 50.0
        i = 0
        for word, group in voc.split(text, lang not in NO_SPACES):
            a = float(at[min(i, len(at) - 1)])
            i += len(group)
            b = float(at[min(i, len(at) - 1)])
            if word:
                words.append({"w": word, "s": min(a, upto), "e": min(max(b, a + 0.08), upto)})
        out.append((words, upto))
    return out


def _hear_safely(folder: Path, sounds: list, lang: str) -> list:
    """_hear, with less at once when the graphics card runs out of memory, and the processor when even one piece is
    too much for it (something else on this computer may be using the card)."""
    global _card_failed
    out: list = []
    while len(out) < len(sounds):
        size = _loaded["batch"]
        try:
            out += _hear(sounds[len(out) : len(out) + size], lang)
        except RuntimeError as e:
            if _loaded.get("device") != "cuda":
                raise
            if size > 1:
                logs.emit("speech.card_smaller", msg="The graphics card takes fewer pieces of sound at once.", error=str(e)[:300])
                _loaded["batch"] = size // 2
                continue
            logs.emit("speech.card_failed", "warning", msg="The graphics card stopped part way.", error=str(e)[:300])
            _card_failed = True
            unload()
            _load(folder)
    return out


class _Stretch:
    """A part of the sound, listened to from its start to its end, about half a minute at a time."""

    def __init__(self, audio: np.ndarray, start: int, end: int):
        self.audio, self.pos, self.end = audio, start, end
        self.words: list = []

    def next(self) -> np.ndarray | None:
        """The next piece with anything to hear in it: at most 30 seconds, up to the quietest moment of the last few,
        so no word is cut in half. Nothing when the stretch is done."""
        while self.pos < self.end:
            rest = self.audio[self.pos : min(self.end, self.pos + 35 * SR)]
            length = next((b for _, b in transcribe._chunks(rest, 22.0, 29.5)), len(rest))
            sound = rest[:length].astype(np.float32) / 32768.0
            if length >= 4800 and float(np.sqrt((sound**2).mean())) >= 0.003:
                return sound
            self.pos += length
        return None

    def heard(self, length: int, words: list, reached: float, loud: np.ndarray, quiet: float):
        self.words += [dict(w, s=round(w["s"] + self.pos / SR, 2), e=round(w["e"] + self.pos / SR, 2)) for w in words]
        rest = loud[int((self.pos / SR + reached) * 10) + 1 : int((self.pos + length) / SR * 10)]
        if reached >= 1.0 and int((rest > quiet).sum()) >= 4:  # it stopped early, and somebody is still talking
            length = int(reached * SR)
        self.pos += length


def _stretches(audio: np.ndarray, count: int) -> list:
    """The sound in about this many equal stretches, parted at quiet moments. Short sound makes fewer of them."""
    count = min(count, max(1, int(len(audio) / SR // MIN_STRETCH)))
    each = len(audio) / SR / count
    return (
        [_Stretch(audio, a, b) for a, b in transcribe._chunks(audio, each * 0.9, each * 1.1)]
        if count > 1
        else [_Stretch(audio, 0, len(audio))]
    )


def transcribe_with(folder: Path, lang: str, audio: np.ndarray, on_progress=None, optional=False) -> list:
    """[{'w': word, 's': start, 'e': end}, ...] for the whole audio (16 kHz whole numbers), like transcribe.transcribe.
    With optional=True it raises NoRoom, rather than going on, when there is too little free memory."""
    if not len(audio):
        return []
    loud = _loudness(audio.astype(np.float32) / 32768.0)
    speech = loud[loud > 0.003]
    quiet = max(0.004, float(np.percentile(speech, 60)) * 0.35) if len(speech) else 0.004
    with _use:
        _make_room(folder, optional)
        _load(folder)
        stretches = _stretches(audio, _loaded["batch"])
        busy, told = list(stretches), 0.0
        while busy:
            turn = [(s, sound) for s in busy[: _loaded["batch"]] if (sound := s.next()) is not None]
            for (s, sound), (words, reached) in zip(turn, _hear_safely(folder, [x[1] for x in turn], lang), strict=True):
                s.heard(len(sound), words, reached, loud, quiet)
            busy = [s for s in busy if s.pos < s.end]
            done = 1.0 - sum(s.end - s.pos for s in busy) / len(audio)
            if on_progress and (done - told) * len(audio) >= 5 * SR:
                told = done
                on_progress(min(1.0, done))
        _idle_again()
    words = tidy([w for s in stretches for w in s.words])
    for i, w in enumerate(words):  # a word lasts until the next one starts, capped so pauses stay pauses
        nxt = words[i + 1]["s"] if i + 1 < len(words) else w["e"] + 0.4
        w["e"] = round(max(w["s"] + 0.08, min(nxt, max(w["e"], w["s"] + 0.6))), 2)
    return words


def which_language(folder: Path, audio: np.ndarray, among: tuple) -> str:
    """Which of these languages is spoken, judged from three places in the sound."""
    scores = dict.fromkeys(among, 0.0)
    with _use:
        _make_room(folder, False)
        model = _load(folder)
        if not model.is_multilingual:
            return among[0]
        for part in (0.15, 0.45, 0.75):
            a = int(len(audio) * part) if len(audio) > 90 * SR else 0
            for name, p in model.detect_language(_encode([audio[a : a + WINDOW * SR].astype(np.float32) / 32768.0]))[0]:
                if name.strip("<|>") in scores:
                    scores[name.strip("<|>")] += p
            if not a:
                break
        _idle_again()
    return max(scores, key=lambda k: scores[k])
