"""How busy the server really is, measured every second: processor, memory and disk.

Nothing here counts people. New heavy work (another video, another recording) starts only while the machine has
room, waits in line for a moment when it is nearly full, and is let through the second it frees up again. That is
what keeps a rush from slowing everyone down or crashing the server."""

import contextlib
import ctypes
import math
import os
import shutil
import sys
import threading
import time

from . import config, halt

BUSY_CPU = float(config.env("RONBCLIPS_BUSY_CPU", "82"))  # percent: above this, no extra videos are started
MIN_FREE_RAM_GB = float(config.env("RONBCLIPS_MIN_FREE_RAM_GB", "1.5"))
LOW_MEMORY = config.env("RONBCLIPS_LOW_MEMORY", "auto").strip().lower()  # "1" or "0" decides by hand
SMALL_COMPUTER_GB = 12.0  # a computer with less memory than this does its heavy work one thing at a time
ROOMY_GB = 4.0  # and so does a bigger one while less than this is free
MIN_FREE_DISK_GB = float(config.env("RONBCLIPS_MIN_FREE_DISK_GB", "3"))

_state = {"cpu": 0.0, "ram_free": 99.0, "disk_free": 99.0, "at": 0.0}
_force = None  # tests only: pretend the server is busy (True) or free (False)
_started = False
_lock = threading.Lock()


def _cpu_times():
    """(busy, total) processor time so far, in any unit."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
        n = lambda f: (f.dwHighDateTime << 32) | f.dwLowDateTime  # noqa: E731
        total = n(kernel) + n(user)  # kernel time includes idle time
        return total - n(idle), total
    with open("/proc/stat", encoding="ascii") as f:
        v = [int(x) for x in f.readline().split()[1:9]]
    return sum(v) - v[3] - v[4], sum(v)  # everything except idle and waiting on disk


def _memory_gb() -> tuple[float, float]:
    """(all of it, what is free). 99 for what cannot be measured here (a Mac does not say what is free)."""
    if os.name == "nt":

        class M(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("total", "avail", "tpf", "apf", "tv", "av", "aev")
            ]

        m = M()
        m.dwLength = ctypes.sizeof(M)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.total / 1e9, m.avail / 1e9
    try:
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    except (AttributeError, OSError, ValueError):
        total = 99.0
    if os.path.exists("/proc/meminfo"):
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return total, int(line.split()[1]) / 1e6
    return total, 99.0


def _ram_free_gb() -> float:
    return _memory_gb()[1]


# ---------------------------------------------------------------- computers with little memory
def low_memory() -> bool:
    """Should heavy things take turns here? Always on a small computer, and on any other while its memory is nearly used
    up. Taking turns is a little slower, and far better than the whole app being closed by the system."""
    if LOW_MEMORY in ("0", "1"):
        return LOW_MEMORY == "1"
    try:
        total, free = _memory_gb()
    except Exception:  # noqa: BLE001 - not measurable: as before
        return False
    return total < SMALL_COMPUTER_GB or free < ROOMY_GB


def wait_for_room(gb: float, seconds: float) -> bool:
    """Wait until this much memory is free, for at most this long. False when it is still not there."""
    until = time.monotonic() + seconds
    while True:
        try:
            if _memory_gb()[1] >= gb:
                return True
        except Exception:  # noqa: BLE001 - not measurable: nothing to wait for
            return True
        if time.monotonic() >= until:
            return False
        halt.check()
        time.sleep(0.5)


_turns = threading.Condition()
_busy_with: dict = {}  # what is being worked on right now -> when its turn runs out
_in_line: set = set()  # the clips waiting for a turn


@contextlib.contextmanager
def turn(who, longest: float = math.inf, after_clips=False):
    """Held while one clip is made, or one part of a video is written down. With enough memory it is free for everyone;
    with little, one at a time. After `longest` seconds others no longer wait for it, so one that hangs does not hold up
    the rest. With after_clips=True, the clips that are waiting go first."""

    def taken():
        now = time.monotonic()
        return any(ends > now for ends in _busy_with.values()) or (after_clips and bool(_in_line))

    with _turns:
        if not after_clips:
            _in_line.add(who)
        try:
            while taken() and low_memory():
                halt.check()
                _turns.wait(0.5)
            _busy_with[who] = time.monotonic() + longest
        finally:
            _in_line.discard(who)
            _turns.notify_all()
    try:
        yield
    finally:
        with _turns:
            _busy_with.pop(who, None)
            _turns.notify_all()


def big_blocks_apart():
    """Linux only: ask for big pieces of memory one by one, so each goes back to the computer the moment it is no longer
    used. Otherwise the space of a speech model (gigabytes) stays with the app long after the model is gone."""
    if sys.platform.startswith("linux"):
        with contextlib.suppress(OSError, AttributeError):
            ctypes.CDLL(None).mallopt(-3, 1 << 20)  # M_MMAP_THRESHOLD: 1 MB and larger


def give_back():
    """Linux only: hand unused memory back to the computer now."""
    if sys.platform.startswith("linux"):
        with contextlib.suppress(OSError, AttributeError):
            ctypes.CDLL(None).malloc_trim(0)


def _watch():
    try:
        last = _cpu_times()
    except Exception:  # noqa: BLE001 - a system whose processor we cannot measure (a Mac): leave that out, keep the rest
        last = None
    while True:
        time.sleep(1)
        if last is not None:
            try:
                now = _cpu_times()
                used, total = now[0] - last[0], now[1] - last[1]
                last = now
                if total > 0:
                    # smoothed over a few seconds, so one short spike neither holds people up nor lets too much in
                    _state["cpu"] = 0.55 * _state["cpu"] + 0.45 * (100.0 * used / total)
            except Exception:  # noqa: BLE001
                pass
        try:
            _state["ram_free"] = _ram_free_gb()
        except Exception:  # noqa: BLE001
            pass
        try:
            if time.time() - _state["at"] > 15:
                _state["disk_free"] = shutil.disk_usage(config.DATA_DIR).free / 1e9
                _state["at"] = time.time()
        except Exception:  # noqa: BLE001
            pass


def start():
    global _started
    with _lock:
        if not _started:
            _started = True
            threading.Thread(target=_watch, daemon=True, name="load").start()


def busy() -> bool:
    """True while the machine is close to full: nothing extra should start right now."""
    if _force is not None:
        return _force
    start()
    return _state["cpu"] >= BUSY_CPU or _state["ram_free"] < MIN_FREE_RAM_GB


def disk_full() -> bool:
    start()
    return _state["disk_free"] < MIN_FREE_DISK_GB


def state() -> dict:
    start()
    return {
        "cpu": round(_state["cpu"]),
        "ram_free_gb": round(_state["ram_free"], 1),
        "disk_free_gb": round(_state["disk_free"], 1),
        "busy": busy(),
        "busy_cpu": BUSY_CPU,
    }
