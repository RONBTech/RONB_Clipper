"""The program inside the desktop app closes quietly when the app goes away, also while it is still starting. On Windows
an error at that moment is shown to the person in an "Unhandled exception" window.

The build also runs this on the packed program: python tests/test_desktop_entry.py desktop/build/server/ronbclips-server"""

import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROGRAM = [sys.executable, str(ROOT / "desktop" / "server_entry.py")]
if len(sys.argv) > 1:
    PROGRAM = [str(Path(sys.argv[1]).resolve()) + (".exe" if os.name == "nt" else "")]
fails = []


def check(name, got, expected=True):
    ok = expected(got) if callable(expected) else got == expected
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    if not ok:
        fails.append(name)


def start(data: Path, **how):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(
        os.environ,
        PYTHONPATH=str(ROOT),
        RONBCLIPS_DATA=str(data),
        RONBCLIPS_PORT=str(port),
        RONBCLIPS_PUBLIC_URL=f"http://127.0.0.1:{port}",
        RONBCLIPS_DESKTOP_TOKEN="test",
        RONBCLIPS_FETCH_MODEL="0",
        RONBCLIPS_UPDATE_CHECK="0",
        DATABASE_URL="",
    )
    p = subprocess.Popen(
        PROGRAM,
        env=env,
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        **how,
    )
    p.stdin.write("desktop\n")
    p.stdin.flush()
    return p, port


def app_goes_away(p):
    """What happens when the window is closed: the line to the server is cut. Returns (exit code, what it printed)."""
    p.stdin.close()
    try:
        code = p.wait(30)
    except subprocess.TimeoutExpired:
        p.kill()
        code = "still running"
    said = p.stdout.read()
    return code, said


def answers(port, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2) as r:
                return r.status == 200
        except OSError:
            time.sleep(0.1)
    return False


# What a library or a program such as ffmpeg meets while the line to the app is being watched. On Windows both used to
# get stuck there, so RONB Clips never finished loading.
INSIDE = """
import subprocess, sys, time
sys.path.insert(0, "desktop")
import server_entry
server_entry._close_with_the_app()
time.sleep(1)
r = subprocess.run([sys.executable, "-c", "import sys; print(len(sys.stdin.read()))"], stdout=subprocess.PIPE, timeout=20)
import numpy
print("child read", int(r.stdout), "numpy loads")
sys.stdout.flush()
time.sleep(30)
"""
if len(sys.argv) == 1:
    p = subprocess.Popen(
        [sys.executable, "-c", INSIDE], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    p.stdin.write("desktop\n")
    p.stdin.flush()
    ended = threading.Timer(60, p.kill)  # stuck: end it, so the test can say so
    ended.start()
    first = p.stdout.readline().strip()
    ended.cancel()
    check("programs and libraries are not held up by the line to the app", first, "child read 0 numpy loads")
    t0 = time.time()
    code, _ = app_goes_away(p)
    check("and the end of the app is still noticed at once", (code, time.time() - t0 < 5), (0, True))

data = Path(tempfile.mkdtemp(prefix="pc-entry-"))
try:
    for wait in (0.1, 0.3, 0.6, 1.0):
        p, _ = start(data)
        time.sleep(wait)
        code, said = app_goes_away(p)
        check(
            f"closed {wait:g} s into its start, it ends without an error",
            (code, "Traceback" in said or "KeyboardInterrupt" in said),
            (0, False),
        )
    if os.name != "nt":  # as when a script starts the app in the background
        p, _ = start(data, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_IGN))
        time.sleep(0.1)
        check("also when whoever started the app has the stop signal ignored", app_goes_away(p)[0], 0)
    p, port = start(data)
    check("it starts when the app stays open", answers(port))
    code, said = app_goes_away(p)
    check("closed while it runs, it still finishes its work first", (code, "server.stopped" in said, "Traceback" in said), (0, True, False))
finally:
    shutil.rmtree(data, ignore_errors=True)

print("ALL PASSED" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
