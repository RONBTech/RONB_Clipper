"""The fair queue behind the video pipeline: who is worked on next.

Kept apart from jobs.py because it knows nothing about videos: it holds opaque items for people, in turns, and
the pipeline decides what an item means."""

import collections
import threading
import time

from . import config, load


class FairQueue:
    """Whose video is next. Each person has their own line and the lines take turns, so someone who adds ten
    videos does not make everyone else wait behind all ten. Small tasks (re-making one clip) go first."""

    def __init__(self):
        self.cv = threading.Condition()
        self.quick = collections.deque()
        self.lines = {}  # user -> their waiting videos, oldest first
        self.turn = collections.deque()  # users with something waiting, in the order they will be served
        self.epoch = 0  # goes up whenever the line moves
        self._pos = (0.0, {})
        self.running = 0  # videos being worked on right now
        self.last_start = 0.0
        self.held = False  # videos are waiting only because the machine is near full
        self._closed = False  # set on shutdown: no new work is accepted
        self.draining = False  # during shutdown, workers take what is already queued before leaving
        self.deadline: float | None = None

    def close(self, drain: bool = False, deadline: float | None = None):
        """Wake everyone waiting for work. With drain=True they take queued items first, then leave."""
        with self.cv:
            self._closed = True
            self.draining = drain
            self.deadline = deadline
            self.cv.notify_all()

    def reopen(self):
        """Allow work again after a stop (used when the app is started again in the same process)."""
        with self.cv:
            self._closed = False
            self.draining = False
            self.deadline = None

    def pending(self) -> int:
        """How many items are still waiting on this queue."""
        with self.cv:
            return len(self.quick) + sum(len(line) for line in self.lines.values())

    def closed(self) -> bool:
        with self.cv:
            return self._closed

    def _room(self) -> bool:
        """May one more video start? One always may. More only while the machine has room, and a few seconds
        after the last one started, so its weight is already showing in the measurements."""
        if self.running == 0:
            return True
        return self.running < config.JOB_WORKERS and time.time() - self.last_start > 6 and not load.busy()

    def done(self):
        with self.cv:
            self.running = max(0, self.running - 1)
            self.cv.notify_all()

    def put(self, item, user=None):
        with self.cv:
            if self._closed:
                return False  # the app is closing; new work must not be added to a draining queue
            if user is None:
                self.quick.append(item)
            else:
                if user not in self.lines:
                    self.lines[user] = collections.deque()
                    self.turn.append(user)
                self.lines[user].append(item)
            self.epoch += 1
            self.cv.notify()
            return True

    def get(self, quick_only=False):
        with self.cv:
            while True:
                time_left = None
                if self._closed:
                    time_left = None if self.deadline is None else self.deadline - time.monotonic()
                    if not self.draining or (time_left is not None and time_left <= 0):
                        return ("stop", None, None)
                    if self.quick:
                        self.epoch += 1
                        return self.quick.popleft()
                    if quick_only or not self.turn:
                        return ("stop", None, None)
                    # A normal worker keeps taking videos from the line while there is time left.
                if self.quick:
                    self.epoch += 1
                    return self.quick.popleft()
                if not quick_only and self.turn:
                    if self._room() or self.draining:
                        break
                    if not self.held:
                        self.held = True
                        self.epoch += 1
                elif self.held:
                    self.held = False
                    self.epoch += 1
                self.cv.wait(1.0 if time_left is None else max(0.05, min(1.0, time_left)))
            self.epoch += 1
            self.held = False
            self.running += 1
            self.last_start = time.time()
            user = self.turn.popleft()
            item = self.lines[user].popleft()
            if self.lines[user]:
                self.turn.append(user)
            else:
                del self.lines[user]
            return item

    def ahead(self) -> dict:
        """job id -> how many videos will start before it. Worked out at most once a second."""
        with self.cv:
            if time.time() - self._pos[0] < 1:
                return self._pos[1]
            out, lines, order, n = {}, {u: list(q) for u, q in self.lines.items()}, list(self.turn), 0
            depth = 0
            while order:
                nxt = []
                for u in order:
                    if depth < len(lines[u]):
                        out[lines[u][depth][1]] = n
                        n += 1
                        if depth + 1 < len(lines[u]):
                            nxt.append(u)
                order, depth = nxt, depth + 1
            self._pos = (time.time(), out)
            return out
