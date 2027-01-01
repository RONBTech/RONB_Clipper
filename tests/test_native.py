"""The parts written in C: they build, and give exactly the picture the Python gives."""

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from studio import native, shapes  # noqa: E402

fails = []


def check(what, got, want=True):
    print("PASS" if got == want else "FAIL", "-", what, "" if got == want else f"(got {got!r})")
    if got != want:
        fails.append(what)


folder = Path(tempfile.mkdtemp(prefix="ronbclips-native-"))
built = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_native.py"), str(folder)], capture_output=True, text=True)
check("the C parts build", built.returncode, 0)
if built.returncode:
    sys.exit(built.stdout + built.stderr)
paint = native.load(folder / native.NAME)
check("and load", paint is not None)
check("a library that isn't there is left out", native.load(folder / "nothing.so"), None)
(folder / "broken.so").write_bytes(b"not a library")
check("so is a broken one", native.load(folder / "broken.so"), None)
native.VERSION += 1
check("so is one from another version", native.load(folder / native.NAME), None)
native.VERSION -= 1


def item(n: int, shape: str, **more) -> dict:
    """A shape that moves, turns, grows and fades, and is partly outside the picture at times."""
    keys = [{"t": 0, "x": -0.05, "y": 0.1 * n, "s": 0.2, "r": 0, "o": 0.3}, {"t": 2, "x": 1.05, "y": 0.7, "s": 0.9, "r": 200, "o": 1}]
    base = {"id": f"s{n}", "shape": shape, "start": 0, "len": 2, "x": 0.5, "y": 0.5, "w": 0.4, "ratio": 0.8, "keys": keys}
    return {**base, "fill": "#ff8000", "stroke": "#10fe7f", "line": 9, **more}


def both(things: list, at: float, width: int, height: int) -> tuple:
    out = []
    for native.paint in (None, paint):
        out.append(shapes.picture(things, at, width, height))
    return tuple(out)


kinds = [name for name in shapes.KINDS if name != "drawing"]
different, empty = [], 0
for n, name in enumerate(kinds):
    for extra in ({}, {"shadow": True, "fade": 1}, {"dash": "dashed", "fill": ""}, {"opacity": 0.01, "keys": []}):
        for at in (0.01, 0.9, 1.99):
            a, b = both([item(n % 7, name, **extra)], at, 270, 480)
            empty += not a.any()
            if not np.array_equal(a, b):
                different.append((name, extra, at))
check(f"all {len(kinds)} ready-made shapes look exactly the same", different, [])
check("and there was something to compare", empty < len(kinds))
pile = [item(n, kinds[n % len(kinds)], shadow=n % 2 == 0, fill=f"#{n * 30:02x}80{255 - n * 30:02x}") for n in range(7)]
for at in (0.2, 1.0, 1.7):
    a, b = both(pile, at, 1080, 1920)
    check(f"seven see-through shapes on top of each other, at {at} seconds", bool(a.any()) and np.array_equal(a, b))

films = []
for native.paint in (None, paint):
    shapes.film(pile, 0, 0.6, 270, 480, 30, folder / "film.mov", 4)
    command = ["ffmpeg", "-v", "error", "-i", str(folder / "film.mov"), "-f", "framemd5", "-"]
    films.append([x for x in subprocess.run(command, capture_output=True, text=True).stdout.splitlines() if x[:1] != "#"])
check("the film for an export has all its pictures", len(films[0]), 18)
check("and is the same, picture for picture", films[0] == films[1])

print("\nALL NATIVE CHECKS PASSED" if not fails else f"\nFAILED: {fails}")
sys.exit(1 if fails else 0)
