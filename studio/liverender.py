"""Turning a moment into a clip: copy its pieces out of the buffer, line the clocks up, and render."""

import re
import time

import numpy as np

from . import brain, creators, facecam, halt, hashtags, jobs, media, transcribe
from .livebase import PAD, media_safe
from .liverecord import Recorder
from .models import Clip


def _clip_span(clip, src_offset, src_end):
    """Limit a clip to the picture that was actually recorded."""
    if clip["end"] > src_end + 1:
        return None
    return max(clip["start"], src_offset), min(clip["end"], src_end)


class Renderer(Recorder):
    def _find_facecam(self, src):
        """Where the webcam is in the stream, once. Only a sure answer is used.

        One frame goes to the AI as well, and whatever it says is measured again on the
        picture. A stream where the webcam is a square picture along the right edge, or
        one where there is no webcam at all and the game has panels of its own, is told
        apart from a real camera by what moves: a person sits still, the game does not."""
        try:
            box = facecam.detect(src, ask=brain.look_for_facecam)
        except Exception:  # noqa: BLE001 - a missing facecam is not a failure
            return None
        if not box or box.get("conf") != "high":
            return None
        self.job["facecam"] = [box["x"], box["y"], box["w"], box["h"]]
        return self.job["facecam"]

    def _add_clip(self, c):
        c = Clip.model_validate(c)  # the render worker must update the copy stored in the job
        with self.lock:
            self.n += 1
            c.update(
                id=f"clip{self.n:03d}",
                style=self.settings["style"],
                layout=self.settings["layout"],
                frame=self.settings.get("frame"),
                captions=self.job["options"].get("captions", True),
                status="queued",
                version=0,
                made_at=time.time(),
            )
            hashtags.apply(
                c, [{"w": w["w"], "s": w["s"], "e": w["e"]} for w in self.words], self.job["title"], self.job["uploader"], self._game()
            )
            self.job["clips"].append(c)
        jobs.save(self.job)
        jobs.submit_live(lambda: self._render(c))

    def _render(self, clip):
        """Runs on the render worker. A clip deleted meanwhile is dropped, with its files."""
        try:
            with halt.watching(lambda: jobs._unwanted(self.job, clip)):
                halt.check()
                self._render_now(clip)
        except halt.Stopped:
            jobs.drop_files(self.job, clip)

    def _render_now(self, clip):
        """Copy the needed buffer pieces, then make the clip."""
        with self.lock:
            # The buffer must not throw these pieces away while they are being copied.
            self.reading[clip["id"]] = clip["start"] - PAD - 5
        try:
            deadline = time.time() + 45
            while time.time() < deadline:
                halt.check()
                self._scan_segments()
                if self.ended or (self.segments and self.segments[-1][2] >= clip["end"] + 1):
                    break
                time.sleep(1)
            with self.lock:
                segs = [s for s in self.segments if s[2] > clip["start"] - PAD and s[1] < clip["end"] + PAD and s[0].exists()]
            if not segs or segs[0][1] > clip["start"] + 2:
                clip.update(status="error", error="That part of the stream is no longer in the buffer.")
                jobs.save(self.job)
                return
            if "width" not in self.job:
                try:
                    meta = media.probe(segs[0][0])
                except Exception as e:  # noqa: BLE001 - a half-written last piece: say so instead of staying "queued"
                    clip.update(status="error", error=media_safe(e))
                    jobs.save(self.job)
                    return
                self.job.update(width=meta["width"], height=meta["height"])
            lst = self.dir / "clips" / f"{clip['id']}.txt"
            lst.write_text("".join(f"file '{s[0].as_posix()}'\n" for s in segs), encoding="utf-8")
            src = self.dir / "clips" / f"{clip['id']}.src.ts"
            try:
                media.run(
                    ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(src)], timeout=300
                )
            except Exception as e:  # noqa: BLE001
                clip.update(status="error", error=media_safe(e))
                jobs.save(self.job)
                return
            finally:
                lst.unlink(missing_ok=True)
            # Only the gameplay layout uses a webcam, and only once the clip's own file is written: the
            # webcam is looked for in it, once per stream.
            if clip.get("layout") == "gameplay":
                if not self.facecam_checked:
                    self.facecam_box = self._find_facecam(src)
                    self.facecam_checked = True
                if self.facecam_box:
                    clip["facecam"] = self.facecam_box
            dur = segs[-1][2] - segs[0][1]
            offset, aligned = self._align(src, segs[0][1] + self.clock_fix, dur)
            if aligned:
                self.clock_fix = offset - segs[0][1]  # the two clocks drift ~4 s an hour; start the next clip from here
            else:
                # Too little speech to line the two clocks up (music, or a silent moment like the one that caused the
                # clip). Keep the last good correction instead of writing a guess back as if it were measured.
                creators.log(self.job["creator"], "Could not line this clip's sound up with the transcript; used the last known offset")
            clip.update(src=str(src), src_offset=round(offset, 2), src_end=round(offset + dur, 2))
            span = _clip_span(clip, clip["src_offset"], clip["src_end"])
            if span is None:
                clip.update(status="error", error="That moment was not fully recorded.")
                jobs.save(self.job)
                return
            clip["start"], clip["end"] = span
            jobs.render_one(self.job, clip, list(self.words))
        finally:
            with self.lock:
                self.reading.pop(clip["id"], None)  # the buffer may throw these pieces away now

    def _align(self, src, guess, dur):
        """Where `src` really starts on the transcript clock, and whether that was measured or only guessed. The
        video pieces and the audio feed keep separate clocks that drift apart, so transcribe the clip's own audio
        and line its words up with the live words. Local speech model only: no AI calls."""
        key = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())
        try:
            wav = src.with_suffix(".wav")
            media.extract_audio(src, wav)
            try:
                heard = transcribe.transcribe(media.load_audio(wav))
            finally:
                wav.unlink(missing_ok=True)
            with self.lock:
                near = [w for w in self.words if guess - 15 <= w["s"] <= guess + dur + 15]
            diffs = []
            for h in heard:
                k = key(h["w"])
                if len(k) < 3:
                    continue
                m = [w["s"] for w in near if key(w["w"]) == k and abs(w["s"] - (guess + h["s"])) < 8]
                if m:
                    diffs.append(min(m, key=lambda s: abs(s - (guess + h["s"]))) - h["s"])
            if len(diffs) >= 4:
                return float(np.median(diffs)), True
        except Exception:  # noqa: BLE001 - fall back to the piece clock
            pass
        return guess, False
