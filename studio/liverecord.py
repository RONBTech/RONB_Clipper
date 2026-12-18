"""Recording the stream into a rolling buffer of short pieces."""

import subprocess
import time

import numpy as np

from . import media
from .livebase import SEG_SEC, SR, NotLive, media_safe
from .livechat import ChatReader


class Recorder(ChatReader):
    def _ingest(self):
        """Record the stream. However this ends, even when ffmpeg cannot start at all, the session is marked as
        ended, so it stops showing as recording and gives its place to the next one."""
        try:
            self._ingest_loop()
        except Exception as e:  # noqa: BLE001
            self.job["error"] = f"Recording stopped: {media_safe(e)}"
        finally:
            self.ended = True

    def _ingest_loop(self):
        from . import live  # looked up here, not at the top: live.py imports this file. `live.resolve` is the one to ask.

        fails = 0
        url = self.job["source"]["url"]
        while not self.stop_flag.is_set():
            try:
                info = live.resolve(url)
            except NotLive as e:
                fails += 1
                if self.samples == 0 or fails >= 3:
                    if self.samples == 0:
                        self.job["error"] = f"Could not start recording: {e}"
                    break
                self.stop_flag.wait(10)
                continue
            if not self.job.get("uploader"):
                self.job.update(title=info["title"], uploader=info["uploader"])
            self.part += 1
            with self.lock:
                self.seg_clock = max(self.seg_clock, self.samples / SR)
            p = f"p{self.part:02d}"
            cmd = ["ffmpeg", "-v", "error", "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "10"]
            for u in info["urls"]:
                cmd += ["-i", u]
            a_in = "1:a:0" if len(info["urls"]) > 1 else "0:a:0"
            cmd += [
                "-map",
                "0:v:0",
                "-map",
                a_in,
                "-c",
                "copy",
                "-f",
                "segment",
                "-segment_time",
                str(SEG_SEC),
                "-reset_timestamps",
                "1",
                "-segment_format",
                "mpegts",
                "-segment_list",
                f"{p}.csv",
                "-segment_list_type",
                "csv",
                f"{p}_%05d.ts",
                "-map",
                a_in,
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(SR),
                "-f",
                "s16le",
                "pipe:1",
            ]
            with open(self.dir / "ffmpeg.log", "ab") as errlog:
                self.proc = subprocess.Popen(cmd, cwd=self.buf, stdout=subprocess.PIPE, stderr=errlog, creationflags=media.NO_WINDOW)
                got = 0
                while True:
                    if not self.proc.stdout:
                        break
                    data = self.proc.stdout.read(SR * 2)  # one second of 16-bit mono
                    if not data:
                        break
                    data = data[: len(data) // 2 * 2]
                    got += len(data)
                    x = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                    level = float(20 * np.log10(np.sqrt((x**2).mean() + 1e-10))) if len(x) else -100.0
                    with self.lock:
                        self.pending += data
                        self.samples += len(data) // 2
                        self.db.append(level)
                self.proc.wait()
            fails = 0 if got > SR * 2 * 20 else fails + 1
            if fails >= 3:
                break
            self.stop_flag.wait(3)
        self.ended = True

    def _scan_segments(self):
        """Pick up buffer pieces ffmpeg has finished writing."""
        with self.lock:
            for i in range(1, self.part + 1):
                f = self.buf / f"p{i:02d}.csv"
                if not f.exists():
                    continue
                rows = [r.split(",") for r in f.read_text(encoding="utf-8", errors="ignore").splitlines() if r.count(",") >= 2]
                fresh = rows[self.csv_seen.get(i, 0) :]
                if fresh and i not in self.part_base:
                    try:
                        self.part_base[i] = 0.0 if float(fresh[0][1]) >= self.seg_clock - 5 else self.seg_clock
                    except (IndexError, ValueError):
                        self.part_base[i] = 0.0
                base = self.part_base.get(i, 0.0)
                for name, a, b in (r[:3] for r in fresh):
                    try:
                        start, end = base + float(a), base + float(b)
                    except ValueError:
                        continue
                    if end <= start:
                        continue
                    self.segments.append((self.buf / name, start, end))
                    self.seg_clock = max(self.seg_clock, end)
                self.listed.update(r[0] for r in rows if len(r) > 2)
                self.csv_seen[i] = len(rows)
            keep_from = self.seg_clock - self.settings["buffer_min"] * 60
            if self.reading:  # a render still copying these pieces: keep them until it is done
                keep_from = min(keep_from, min(self.reading.values()))
            while self.segments and self.segments[0][2] < keep_from:
                self.segments.pop(0)[0].unlink(missing_ok=True)
            if time.time() - self.swept > 60:
                self.swept = time.time()
                for p in self.buf.glob("p*.ts"):
                    if p.name not in self.listed and p.stat().st_mtime < time.time() - 300:
                        p.unlink(missing_ok=True)
