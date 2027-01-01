"""Build the parts of RONB Clips written in C (studio/native). Needs a C compiler: gcc, clang or cc.

    python scripts/build_native.py             # into studio/native, where the app looks for it
    python scripts/build_native.py <folder>    # somewhere else

The desktop build runs this by itself. Running from the source code works without it, only slower. Set CC to choose the
compiler."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "paint" + {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")  # as in studio/native/__init__.py
# Tried in a program of its own: Windows does not let a library be replaced while this one still has it open.
TRY = "import sys, pathlib; from studio import native; sys.exit(native.load(pathlib.Path(sys.argv[1])) is None)"


def build(folder: Path) -> Path:
    compiler = os.environ.get("CC") or next((x for x in ("gcc", "clang", "cc") if shutil.which(x)), None)
    if not compiler:
        raise SystemExit("No C compiler was found (gcc, clang or cc).")
    target = folder / NAME
    # Another name first: writing over a library that a running RONB Clips has open would crash it.
    fresh = folder / f"new-{os.getpid()}-{NAME}"
    # No tricks that depend on the processor of the computer it is built on, and none that round differently: it has to
    # run on everybody's computer and give the same picture as the Python.
    command = [compiler, "-O3", "-std=c11", "-Wall", "-Wextra", "-Werror", "-ffp-contract=off", "-fvisibility=hidden", "-shared"]
    command += ["-static"] if sys.platform == "win32" else ["-fPIC"]
    if sys.platform == "darwin":  # without this it would be made for the macOS of this very Mac, and no older one
        command += ["-mmacosx-version-min=11.0"]
    try:
        subprocess.run([*command, "-o", str(fresh), str(ROOT / "studio" / "native" / "paint.c")], check=True)
        if subprocess.run([sys.executable, "-c", TRY, str(fresh.resolve())], cwd=ROOT).returncode:
            raise SystemExit("The C parts were built, but this Python can't load them.")
        os.replace(fresh, target)
    finally:
        fresh.unlink(missing_ok=True)
    return target


if __name__ == "__main__":
    print("Built", build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "studio" / "native"))
