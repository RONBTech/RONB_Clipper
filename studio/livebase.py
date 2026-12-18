"""What every part of a live recording shares: the settings that size it, the state it keeps, and the one
error a stream that is not live raises.

A recording is one `Session` (in live.py). Its work is split by subject into small classes that each add to the
one before: state (here), chat (livechat.py), recording (liverecord.py), making clips (liverender.py) and
judging moments (livejudge.py). Each only adds methods, so a Session is still one object with one set of state."""

import collections
import threading
import time
from pathlib import Path

from . import games

SEG_SEC = 6  # length of each buffer piece
PAD = 8  # seconds kept either side of a clip so it can be re-trimmed later
CHECK_EVERY = 180  # look at the stream every 3 minutes...
QUIET_MAX = 600  # ...but only ask the AI when something happened, or at most every 10 minutes when calm
WINDOW = 240  # seconds of transcript shown to the AI per check
CHAT_KEEP = 600  # seconds of chat names kept: only the last few minutes are ever read
SR = 16000


class NotLive(Exception):
    pass


def media_safe(e) -> str:
    from . import safe

    return safe.friendly(e, 300)


class SessionState:
    def __init__(self, job, settings):
        self.job, self.settings = job, settings
        self.dir = Path(job["dir"])
        self.buf = self.dir / "buffer"
        self.buf.mkdir(exist_ok=True)
        (self.dir / "clips").mkdir(exist_ok=True)
        self.lock = threading.RLock()
        self.stop_flag = threading.Event()
        self.ended = False  # recording has stopped (stream over, stopped, or failed)
        self.finished = False  # everything is wrapped up
        self.end_note = "Stream ended"
        self.user_stopped = False  # Stop pressed: wrap up at once, no last AI check
        self.proc = None
        self.pending = bytearray()  # audio received but not yet transcribed
        self.clock_fix = 0.0  # how far the video-piece clock is behind the audio clock, last measured
        self.pending_base = 0  # sample index where `pending` starts
        self.samples = 0  # total audio samples received
        self.db = []  # loudness per second
        self.words = []
        self.t_done = 0.0  # transcript is complete up to this second
        self.segments = []  # (path, start, end) on the session clock
        self.seg_clock = 0.0
        self.csv_seen = {}
        self.part_base = {}
        self.listed = set()
        self.swept = 0.0
        self.part = 0
        self.chat = collections.Counter()  # second -> messages
        self.chat_users = {}  # second -> the people who talked, when it can be told
        self.chat_kept = 0  # the second this was last pruned at
        self.chat_total = 0
        self.chat_on = False
        self.last_check = 0.0
        self.words_at_check = 0
        self.checks = 0
        self.rejected = 0
        self.verdicts = []
        self.last_trigger = -999.0
        self.started_at = time.time()
        self.skipped = 0
        self.last_ai = 0.0
        self.tokens = 0
        self.manual = []
        self.n = 0
        self.spike = None  # a jump in loudness or chat waiting for its transcript
        self.said = None  # someone said "clip": that moment, waiting for its transcript
        self.last_said = -999.0
        self.last_spike = -999.0  # when the last jump was sent to the AI (stream seconds)
        self.base = {}  # running averages the jumps are measured against, shown on the card
        self.spikes = 0
        self.game = ""  # which game this stream is, when it can be told
        self.facecam_box = None  # where the webcam is, found once the first clip is made
        self.facecam_checked = False  # the look is made once, even when it finds nothing
        self.ai_busy = 0.0  # when the AI check now running was started, 0 when none is
        self.ai_stamp = 0.0  # which check owns ai_busy, so a slow one cannot clear a newer one's flag
        self.reading = {}  # clip id -> the earliest second a render in flight still needs from the buffer
        self.words_saved = 0.0  # when words.json was last written
        self.saved_job_at = 0.0  # when the job was last written by the page feed

    def _game(self):
        """The game, from what the creator set or from what the stream's title says.

        The stream title is the best place to look: on launch night it says the game."""
        if self.game:
            return self.game
        found = games.detect(
            self.settings.get("game"), self.job.get("title"), self.job.get("uploader"), self.job.get("source", {}).get("name")
        )
        self.game = found[0] or ""
        if self.game:
            try:
                self.job["game"] = self.game
            except Exception:  # noqa: BLE001
                pass
        return self.game
