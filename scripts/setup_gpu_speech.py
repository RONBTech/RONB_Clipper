"""Speech to text on an NVIDIA graphics card, for RONB Clips run from this folder (not the desktop app).

    python scripts/setup_gpu_speech.py          set it up (downloads about 2.5 GB, once)
    python scripts/setup_gpu_speech.py --off    go back to the processor

It installs the graphics card version of the speech library and NVIDIA's own libraries into the Python that runs it,
downloads a speech model suited to the card, checks that the card really does the work, and only then switches RONB
Clips over in .env. If anything goes wrong, RONB Clips is left as it was. Needs Linux or Windows on a 64-bit PC."""

import importlib.metadata
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
WHEELS = "https://k2-fsa.github.io/sherpa/onnx/cuda.html"  # the speech library's own page of graphics card versions
MODEL = "sherpa-onnx-nemo-parakeet_tdt_transducer_110m-en-36000"
NVIDIA = ["nvidia-cuda-runtime-cu12", "nvidia-cublas-cu12", "nvidia-cufft-cu12", "nvidia-cudnn-cu12>=9,<10"]
SETTINGS = {"RONBCLIPS_ASR_PROVIDER": "cuda", "RONBCLIPS_ASR_MODEL": MODEL}

CHECK = """
import numpy as np
from studio import transcribe
sound = (np.random.default_rng(0).normal(0, 0.05, 16000 * 5)).astype(np.float32)
transcribe.decode_pieces([sound])
"""


def new_env(text: str, settings: dict) -> str:
    """The .env text with these settings in it and any earlier lines for them removed. An empty value removes it."""
    keep = [line for line in text.splitlines() if line.split("=", 1)[0].strip() not in settings]
    return "\n".join(keep + [f"{k}={v}" for k, v in settings.items() if v]).strip("\n") + "\n"


def wanted_version(page: str, version: str, tag: str, system: str) -> str:
    """The newest graphics card build of exactly this version for this Python and computer, or "" if there is none."""
    found = re.findall(rf"sherpa_onnx-({re.escape(version)}(?:\+|%2B)cuda12\.cudnn9[^-\"]*)-{tag}-{tag}-[^\"]*{system}[^\"]*\.whl", page)
    return sorted({f.replace("%2B", "+") for f in found})[-1] if found else ""


def stop(text: str):
    print("\n" + text)
    raise SystemExit(1)


def pip(*args):
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *args], check=True)


def write_env(settings: dict):
    old = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.is_file() else ""
    ENV_FILE.write_text(new_env(old, settings), encoding="utf-8")


def version_here() -> str:
    return importlib.metadata.version("sherpa-onnx").split("+")[0]


def back_to_processor():
    """The ordinary speech library again. It comes in two parts, and the graphics card version replaced files of both."""
    here = version_here()
    for part in ("sherpa-onnx", "sherpa-onnx-core"):  # one after the other: removing the first takes files of the second
        if installed(part):
            pip("--force-reinstall", "--no-deps", f"{part}=={here}")


def installed(package: str) -> bool:
    try:
        importlib.metadata.version(package)
        return True
    except importlib.metadata.PackageNotFoundError:
        return False


def off():
    write_env(dict.fromkeys(SETTINGS, ""))
    if "+" in importlib.metadata.version("sherpa-onnx"):
        back_to_processor()
    print("Speech is back on the processor. Restart RONB Clips.")


def on():
    if sys.platform == "darwin" or platform.machine().lower() not in ("x86_64", "amd64"):
        stop("This needs an NVIDIA card in a 64-bit Windows or Linux PC. Speech stays on the processor here.")
    if not shutil.which("nvidia-smi") or subprocess.run(["nvidia-smi", "-L"], capture_output=True).returncode:
        stop("No NVIDIA graphics card (or its driver) was found, so speech stays on the processor.")
    tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
    with urllib.request.urlopen(WHEELS, timeout=60) as r:  # nosec B310 - a fixed https address
        page = r.read().decode("utf-8", "replace")
    here = version_here()
    build = wanted_version(page, here, tag, "win_amd64" if sys.platform == "win32" else "x86_64")
    if not build:
        stop(f"There is no graphics card version of the speech library {here} for Python {sys.version.split()[0]}.")
    print("Installing the graphics card version of the speech library (about 2 GB) ...", flush=True)
    pip("--no-deps", "--force-reinstall", "--find-links", WHEELS, f"sherpa-onnx=={build}")
    pip(*NVIDIA)
    env = dict(os.environ, **SETTINGS, PYTHONPATH=str(ROOT))
    print("Getting the speech model for the card (about 430 MB) ...", flush=True)
    subprocess.run([sys.executable, "-m", "studio.fetch_model"], cwd=ROOT, env=env, check=True)
    print("Checking that the card does the work ...", flush=True)
    got = subprocess.run([sys.executable, "-c", CHECK], cwd=ROOT, env=env, capture_output=True, text=True)
    said = got.stdout + got.stderr
    if got.returncode or "Fallback to cpu" in said:
        back_to_processor()
        stop("The graphics card could not be used, so speech stays on the processor. What it said:\n" + said[-1500:])
    write_env(SETTINGS)
    print("Done. Speech now runs on the graphics card. Restart RONB Clips.")


if __name__ == "__main__":
    off() if "--off" in sys.argv else on()
