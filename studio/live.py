"""Live sessions: record a stream into a rolling buffer, transcribe as it goes, let the AI pick clips."""

import json
import re
import threading
import time
import traceback

import numpy as np

from . import alerts, auth, brain, config, creators, ctx, jobs, load, logs, media, transcribe
from .livebase import (  # noqa: F401  (read from here by others)
    CHAT_KEEP,
    CHECK_EVERY,
    PAD,
    QUIET_MAX,
    SEG_SEC,
    SR,
    WINDOW,
    NotLive,
    media_safe,
)
from .livechat import _NICK, _trim_names  # noqa: F401
from .livejudge import Judge
from .liverender import _clip_span  # noqa: F401
from .models import Job

SESSIONS: dict = {}
_SESSIONS_LOCK = threading.RLock()  # recording threads add and remove sessions while pages read them
_STARTING = set()  # creators whose recording is being set up right now, so a double-click cannot make two


def normalize(url: str) -> str:
    url = url.strip()
    if not re.match(r"^https?://", url):
        url = "https://" + url
    m = re.match(r"^(https?://(?:www\.)?youtube\.com/(?:@[^/?#]+|channel/[^/?#]+|c/[^/?#]+))/?(?:[?#].*)?$", url)
    return m.group(1) + "/live" if m else url


class _Quiet:
    def debug(self, m):
        pass

    def info(self, m):
        pass

    def warning(self, m):
        pass

    def error(self, m):
        pass


def resolve(url: str) -> dict:
    """Ask yt-dlp for the stream's playable address. Raises NotLive if the channel is offline."""
    import yt_dlp

    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "logger": _Quiet(), "format": "b[height<=720]/bv*[height<=720]+ba/b"}
    if media.is_youtube(url) and media.youtube_paused():
        raise NotLive(media.YT_BLOCKED)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:  # noqa: BLE001
        if media.note_refusal(url, e):
            raise NotLive(media.YT_BLOCKED) from e
        raise NotLive(str(e)[-200:]) from e
    if not info or not info.get("is_live"):
        raise NotLive("This channel is not live right now.")
    fmts = info.get("requested_formats") or [info]
    title = info.get("title") or ""
    if "(live)" in title and info.get("description"):  # Twitch puts the real stream title here
        title = str(info["description"]).splitlines()[0][:120]
    return {"urls": [f["url"] for f in fmts], "title": title, "uploader": info.get("uploader") or info.get("channel") or ""}


def active():
    with _SESSIONS_LOCK:
        return [s for s in list(SESSIONS.values()) if not s.finished and not s.user_stopped]


def active_mine():
    u = ctx.uid()
    return [s for s in active() if s.job["user"] == u]


def active_for(cid):
    return next((s for s in active_mine() if s.job["creator"] == cid), None)


def mine(jid):
    """The signed-in user's recording with this id, or None."""
    with _SESSIONS_LOCK:
        s = SESSIONS.get(jid)
    return s if s and s.job["user"] == ctx.uid() else None


class Session(Judge):
    def _ask_ai(self, window=None, why=None, anchor=None):
        """Ask the AI on its own thread, so a slow answer never stops the recording.

        While the AI thinks, the speech keeps being written and a "clip that" still works. One check
        runs at a time; if the running one is stuck far past its own timeout, a new one is let through.
        Returns False when the moment was not taken, so the caller can keep it for the next pass.
        """
        now = time.time()
        if self.ai_busy and now - self.ai_busy < config.LIVE_AI_TIMEOUT + 60:
            return False
        stamp = now
        self.ai_busy, self.ai_stamp = stamp, stamp

        def work():
            try:
                self._ai_check(window, why, anchor)
            except Exception as e:  # noqa: BLE001
                self.job["ai"]["last_error"] = str(e)[-200:]
            finally:
                with self.lock:
                    if self.ai_stamp == stamp:  # only the check that owns the flag may clear it
                        self.ai_busy = 0.0

        threading.Thread(target=ctx.bind(work), daemon=True, name="ai_check").start()
        return True

    # ---------------------------------------------------------------- the game this stream is
    # ---------------------------------------------------------------- recording
    def start(self):
        with _SESSIONS_LOCK:
            SESSIONS[self.job["id"]] = self
        threading.Thread(target=ctx.bind(self._ingest), daemon=True).start()
        threading.Thread(target=ctx.bind(self._analyze), daemon=True).start()
        m = re.match(r"^https?://(?:www\.)?twitch\.tv/([A-Za-z0-9_]+)", self.job["source"]["url"])
        if m:
            threading.Thread(target=ctx.bind(self._chat), args=(m.group(1).lower(),), daemon=True).start()

    def stop(self, note="Stopped by you"):
        """Instant for the user: the card and the creator show as stopped straight away. Clips already being made
        still finish in the background, but nothing new is transcribed or sent to the AI."""
        self.end_note = note
        self.user_stopped = True
        self.stop_flag.set()
        with self.lock:
            self.job.update(status="done", stage=note)
        jobs.save(self.job)
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    # ---------------------------------------------------------------- chat (Twitch only)
    # ---------------------------------------------------------------- analysis
    def _transcribe_step(self):
        with self.lock:
            n = len(self.pending) // 2
            hurry = self.ended or bool(self.manual)
            if n < (SR if hurry else SR * 7):  # about every 7 s, so "what was just said" really is live
                return False
            audio = np.frombuffer(bytes(self.pending[: n * 2]), dtype=np.int16)
            base = self.pending_base
        cut = n
        if not hurry or n > SR * 24:
            # cut at the quietest moment between 4 and 6.5 s, so no word is split; the rest waits for the next pass
            _, cut = next(transcribe._chunks(audio, 4.0, 6.5))
        words = transcribe.transcribe(audio[:cut])
        off = base / SR
        for w in words:
            w["s"], w["e"] = round(w["s"] + off, 2), round(w["e"] + off, 2)
        with self.lock:
            del self.pending[: cut * 2]
            self.pending_base += cut
            self.words += words
            self.t_done = self.pending_base / SR
        self._triggers(words)
        self._save_words()
        return True

    def _save_words(self):
        """Write the transcript where a restart can find it, at most every few seconds, and never half-written:
        a crash in the middle must not leave JSON that cannot be read back."""
        now = time.time()
        if now - self.words_saved < 5:
            return False
        with self.lock:
            text = json.dumps(self.words)
        tmp = self.dir / "words.tmp"
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(self.dir / "words.json")
        self.words_saved = now
        return True

    def clip_last(self, seconds):
        end = min(self.samples / SR, self.seg_clock)
        if end < 5:
            raise ValueError("Nothing has been recorded yet.")
        self.manual.append({"start": max(0.0, end - seconds), "end": end})

    def _publish(self):
        elapsed = self.samples / SR
        lines = brain.make_lines([w for w in self.words if w["s"] >= self.t_done - 45])[-5:]
        with self.lock:
            sec = int(elapsed)
            self.job.update(
                duration=elapsed,
                live={
                    "elapsed": round(elapsed),
                    "buffer_sec": round(self.segments[-1][2] - self.segments[0][1]) if self.segments else 0,
                    "lines": [l["text"] for l in lines],
                    "level": [round(x) for x in self.db[-60:]],
                    "chat": [self.chat.get(t, 0) for t in range(max(0, sec - 60), sec)] if self.chat_on or self.chat_total else None,
                    "checks": self.checks,
                    "skipped": self.skipped,
                    "tokens": self.tokens,
                    "words": len(self.words),
                    "rejected": self.rejected,
                    "verdicts": list(reversed(self.verdicts)),
                    "every_min": int(self.settings.get("ai_every_min", 3)) or 3,
                    "auto": None,
                    "pending_clips": len(self.manual),
                },
            )
        # The page reads the job from memory; the file is for a restart. Writing it (and waking every open tab)
        # several times a second gains nothing, so it is written every few seconds.
        if time.time() - self.saved_job_at >= 5:
            self.saved_job_at = time.time()
            jobs.save(self.job)

    def _analyze(self):
        cid = self.job["creator"]
        started = False
        while True:
            busy = False
            try:
                if not self.user_stopped and not self.ended:  # a recording cannot run for ever
                    if time.time() - self.started_at > config.MAX_LIVE_HOURS * 3600:
                        self.stop(f"Stopped after {config.MAX_LIVE_HOURS:g} hours, the longest one recording can run")
                    elif load.disk_full():
                        self.stop("Stopped: the disk is nearly full, so the recording was ended before it filled it")
                self._scan_segments()
                busy = self._transcribe_step()
                if not started and self.samples:
                    started = True
                    self.job.update(status="live", stage="Recording")
                    creators.log(cid, f"Recording started: {self.job['title']}")
                self._manual_step()
                # Three ways the AI is asked: on the creator's schedule (every N minutes), and always, when the
                # stream suddenly gets louder or chat busier, or when someone says "clip".
                every = int(self.settings.get("ai_every_min", 3)) or 3
                self._watch_spikes()
                sp, said = self.spike, self.said
                if self.user_stopped:
                    pass
                elif said and (self.t_done >= said["t"] + self.SAID_AFTER or (self.ended and not busy)):
                    if self._ask_ai((said["t"] - self.SAID_BEFORE, said["t"] + self.SAID_AFTER), said["why"], anchor=said["t"]):
                        self.said = None  # only once a check has actually taken it
                elif sp and (self.t_done >= sp["t"] + self.AUTO_AFTER or (self.ended and not busy)):
                    if self._ask_ai((sp["t"] - self.AUTO_BEFORE, sp["t"] + self.AUTO_AFTER), "Jump: " + sp["why"], anchor=sp["t"]):
                        self.spike = None
                elif self.t_done - self.last_check >= every * 60 or (self.ended and not busy and self.t_done > self.last_check):
                    self._ask_ai()
                self._publish()
            except Exception as e:  # noqa: BLE001
                self.job["ai"]["last_error"] = str(e)[-200:]
            # Leaving here must not happen while an AI check is still running: it may still be adding a
            # clip, and cleanup() deletes the buffer that clip is cut from. That is true after a stop as
            # well as at the end of a stream, so both wait for it. Stopping is still instant on the page:
            # stop() has already written the status.
            if (self.user_stopped and not self.manual and not self.ai_busy) or (
                self.ended and not busy and not self.ai_busy and len(self.pending) < SR * 2 and not self.manual
            ):
                break
            if not busy:
                time.sleep(2)
        failed = bool(self.job.get("error")) and not started
        self.job.update(status="error" if failed else "done", stage="Could not record" if failed else self.end_note)
        self.words_saved = 0.0  # the last words, even if the timer is not up yet
        try:
            self._save_words()
        except OSError:
            pass
        jobs.save(self.job)
        creators.log(
            cid,
            f"Recording finished ({self.end_note.lower()}): {len(self.job['clips'])} clips, {round(self.samples / SR / 60)} min"
            if not failed
            else f"Recording failed: {self.job['error']}",
        )

        if failed:
            alerts.notify(f"recording failed for {self.job['source']['name']}: {self.job['error']}")
        else:
            alerts.notify(
                f"recording finished for {self.job['source']['name']}: {len(self.job['clips'])} clips, {round(self.samples / SR / 60)} min."
            )

        def cleanup():  # runs after any queued renders, then frees the buffer
            for f in self.buf.glob("*"):
                f.unlink(missing_ok=True)
            self.finished = True
            with _SESSIONS_LOCK:
                SESSIONS.pop(self.job["id"], None)

        jobs.submit_live(cleanup)


def _pieces_on_disk(s):
    s.part = len(list(s.buf.glob("p*.csv")))
    s.seg_clock = 0.0
    s.csv_seen = {}
    s.part_base = {}
    s.listed = set()
    with s.lock:
        for i in range(1, s.part + 1):
            f = s.buf / f"p{i:02d}.csv"
            if not f.exists():
                continue
            rows = [r.split(",") for r in f.read_text(encoding="utf-8", errors="ignore").splitlines() if r.count(",") >= 2]
            base = 0.0
            if i > 1 and rows:
                try:
                    if float(rows[0][1]) < s.seg_clock - 5:
                        base = s.seg_clock
                except ValueError:
                    pass
            for name, a, b in (r[:3] for r in rows):
                try:
                    start, end = base + float(a), base + float(b)
                except ValueError:
                    continue
                if end <= start:
                    continue
                s.segments.append((s.buf / name, start, end))
                s.listed.add(name)
                s.seg_clock = max(s.seg_clock, end)
            s.csv_seen[i] = len(rows)


def recover(job):
    """After a restart: finish the clips of an interrupted recording from the stream pieces still on disk."""
    c = creators.get(job["creator"]) or dict(creators.DEFAULTS)
    s = Session(job, c)
    s.ended, s.end_note = True, "Recording stopped when the studio closed"
    _pieces_on_disk(s)
    try:
        s.words = json.loads((s.dir / "words.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        s.words = []
    s.n = jobs.last_number(job)
    todo = [k for k in job["clips"] if k.get("status") == "queued"]
    for k in todo:
        jobs.submit_live(lambda k=k: s._render(k))

    def cleanup():
        for f in s.buf.glob("*"):
            f.unlink(missing_ok=True)
        job.pop("recover", None)
        jobs.save(job)
        creators.log(job["creator"], f"Finished {len(todo)} clip(s) from a recording interrupted by a restart")

    jobs.submit_live(cleanup)


def start_session(creator: dict, url=None) -> Job:
    url = normalize(url or creator.get("channel") or "")
    if not re.match(r"^https?://[^/]+\.[^/]+/", url + "/"):
        raise ValueError("Add this creator's channel link first.")
    with _SESSIONS_LOCK:
        if creator["id"] in _STARTING or active_for(creator["id"]):
            raise ValueError("This creator is already being recorded.")
        _STARTING.add(creator["id"])
    try:
        if not media.site_allowed(url):
            raise ValueError("Channel links must be from YouTube, Twitch or Kick.")
        if media.is_youtube(url) and media.youtube_paused():
            raise ValueError(
                media.YT_BLOCKED.replace("download videos", "record YouTube streams").replace(
                    "Upload the video file instead, or use a Twitch or Kick link. YouTube links",
                    "Twitch and Kick streams still work. YouTube",
                )
            )
        if len(active_mine()) >= config.MAX_LIVE_PER_USER:
            raise ValueError(f"You're already recording {len(active_mine())} streams, the most this server allows at once. Stop one first.")
        if len(active()) >= config.MAX_LIVE_TOTAL or (active() and load.busy()):
            raise ValueError("RONB Clips is recording as many streams as it can right now. Try again in a little while.")
        from . import tools

        if tools.missing():
            raise ValueError(tools.HELP)
        job = jobs.create(
            {"type": "live", "url": url, "name": f"{creator['name']} live"}, {}, enqueue=False, creator=creator["id"], kind="live"
        )
        job.update(status="live", stage="Connecting to the stream")
        jobs.save(job)
        Session(job, creator).start()
        return job
    finally:
        with _SESSIONS_LOCK:
            _STARTING.discard(creator["id"])


def _watch_user(uid):
    """Start recording any of this user's auto-record creators who have gone live."""

    with ctx.as_user(uid, request_id=logs.background_id("live", f"watch-{uid}")):
        try:
            todo = [c for c in creators.all_creators() if c["auto_watch"] and c["channel"]]
            if not todo:
                return
        except Exception:  # noqa: BLE001
            return
        for c in todo:
            _watch_one(c)


def check_now(cid):
    """Auto-record was just turned on: look now, on a thread, instead of waiting for the next round."""
    uid = ctx.uid()

    def run():
        from . import profiles

        with ctx.as_user(uid, request_id=logs.background_id("live", cid)):
            c = creators.get(cid)
            if not c or not c["auto_watch"] or not c["channel"]:
                return
            for url in c.get("channels", {}).values():
                profiles._live.pop(url.rstrip("/").lower(), None)  # a fresh answer, not one from two minutes ago
            _watch_one(c)
            profiles.refresh(cid, force=True)

    threading.Thread(target=run, daemon=True).start()


def _watch_one(c):
    """Start recording this auto-record creator if they are live on any of their channels."""
    from . import profiles

    try:
        if (
            active_for(c["id"])
            or len(active_mine()) >= config.MAX_LIVE_PER_USER
            or len(active()) >= config.MAX_LIVE_TOTAL
            or (active() and load.busy())
        ):
            return
        # the chosen channel first, then their other platforms
        urls = [c["channel"]] + [u for u in c.get("channels", {}).values() if u != c["channel"]]
        for url in urls:
            # one shared "are they live?" answer per channel, however many people follow it
            if not profiles.live_shared(profiles.platform_of(url), url).get("live"):
                continue
            if media.is_youtube(url):
                # check YouTube will hand over the stream before making a recording that could only fail
                if media.youtube_paused():
                    continue
                try:
                    resolve(normalize(url))
                except NotLive:
                    continue
            start_session(c, url)
            where = creators.platform_key(url).title()
            creators.log(c["id"], f"Went live on {where}: recording started automatically")
            alerts.notify(f"{c['name']} went live on {where}, recording started.")
            break
    except NotLive:
        pass
    except Exception as e:  # noqa: BLE001
        creators.log(c["id"], f"Auto-record check failed: {str(e)[-150:]}")


def watch_loop():
    """Every two minutes, start recording any creator set to auto-record who has gone live. Covers every user,
    several at a time, so the round stays short however many accounts there are."""
    from concurrent.futures import ThreadPoolExecutor

    time.sleep(20)
    pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="watch")
    while True:
        t0 = time.time()
        try:
            list(pool.map(_watch_user, auth.user_ids()))
        except Exception:  # noqa: BLE001 - one bad round must not stop the watcher, but say so
            logs.emit("worker.error", "error", msg="Checking for live creators failed.", error=traceback.format_exc()[-1000:])
        time.sleep(max(15, 120 - (time.time() - t0)))


def _resume_recordings(paused):
    """Recordings that were running when the server stopped: start recording the same channel again, if the
    stream is still on. Tried for a few minutes, since the server may come back a little before the network."""
    time.sleep(10)
    for _ in range(6):
        left = []
        for uid, cid, url in paused:
            with ctx.as_user(uid, request_id=logs.background_id("live", cid)):
                try:
                    c = creators.get(cid)
                    if not c or active_for(cid):
                        continue
                    resolve(normalize(url))  # raises NotLive if the stream has ended: no empty recording is made
                    start_session(c, url)
                    creators.log(cid, "Recording picked up again after a server update")
                except NotLive:
                    continue  # the stream ended while the server was away
                except Exception:  # noqa: BLE001 - try again shortly
                    left.append((uid, cid, url))
        if not left:
            return
        paused = left
        time.sleep(30)


def start():
    paused = []
    for j in jobs.all_jobs():
        if j.get("recover"):
            with ctx.as_user(j["user"], request_id=logs.background_id("live", j["id"])):
                try:
                    recover(j)
                except Exception:  # noqa: BLE001 - one broken folder must not stop every other recording
                    logs.emit("worker.error", "error", msg="A recording could not be recovered.", error=traceback.format_exc()[-1000:])
        if j.get("was_live") and j.get("creator"):
            paused.append((j["user"], j["creator"], j["source"]["url"]))
            j.pop("was_live", None)
            jobs.save(j)
    if paused:
        threading.Thread(target=_resume_recordings, args=(paused,), daemon=True).start()
    threading.Thread(target=watch_loop, daemon=True).start()


def stop_all(note: str = "Stopped while RONB Clips was closing"):
    """Stop every active live recording and leave clips on disk for recovery."""
    for session in list(SESSIONS.values()):
        if not session.finished:
            try:
                session.stop(note)
            except Exception:  # noqa: BLE001 - keep stopping the others
                logs.emit("worker.error", "error", msg="A recording did not stop cleanly.", error=traceback.format_exc()[-1000:])
