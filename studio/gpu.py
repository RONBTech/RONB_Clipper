"""NVIDIA's libraries for the graphics card. A computer can have an NVIDIA card and still lack them, and then speech is
written down on the processor, several times slower. The welcome screen and Settings offer to fetch them: they come
from NVIDIA's own packages on PyPI, go into "gpu/nvidia" in the data folder, and are used as soon as they are there.

Nothing is fetched unless somebody presses the button. A download that was cut off, or that RONB Clips was closed in
the middle of, carries on from where it stopped."""

import os
import platform
import shutil
import sys
import threading
import zipfile
from pathlib import Path

import httpx

from . import auth, config, ctx, logs, speech, transcribe, whisper

_PYPI = "https://files.pythonhosted.org/packages/"
# (file, size, sha256, where it is). These are the exact files RONB Clips has been run with: they are program code, so
# nothing else is accepted.
PACKAGES = {
    "linux": (
        (
            "nvidia_cuda_runtime_cu12-12.9.79-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
            3493179,
            "25bba2dfb01d48a9b59ca474a1ac43c6ebf7011f1b0b8cc44f54eb6ac48a96c3",
            _PYPI + "bc/46/a92db19b8309581092a3add7e6fceb4c301a3fd233969856a8cbf042cd3c/",
        ),
        (
            "nvidia_cublas_cu12-12.9.3.13-py3-none-manylinux_2_27_x86_64.whl",
            581217458,
            "d7d51055f161b317c7105ddaae90e71eda059026074ffef93cf7cde2886bfe72",
            _PYPI + "7b/ea/9b6c36aef90766eebb4763aded157039e797ae9789c9c216e960d1d3cd47/",
        ),
        (
            "nvidia_cudnn_cu12-9.29.0.40-py3-none-manylinux_2_27_x86_64.whl",
            722408951,
            "d9b9184290e7f9997bcd7ccaef4e992f7f736e0717755bbd6002afac611e97aa",
            _PYPI + "b0/d4/61e0dbc4673928440c8be78293ae2eb8c485889d29e71b09cc3041934c59/",
        ),
    ),
    "win32": (
        (
            "nvidia_cuda_runtime_cu12-12.9.79-py3-none-win_amd64.whl",
            3591604,
            "8e018af8fa02363876860388bd10ccb89eb9ab8fb0aa749aaf58430a9f7c4891",
            _PYPI + "59/df/e7c3a360be4f7b93cee39271b792669baeb3846c58a4df6dfcf187a7ffab/",
        ),
        (
            "nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl",
            553162896,
            "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661",
            _PYPI + "20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/",
        ),
        (
            "nvidia_cudnn_cu12-9.29.0.40-py3-none-win_amd64.whl",
            698319054,
            "69e3b98a4307d9981cdb9503e252a9c7d1d760ded838b5728db98b714ba97088",
            _PYPI + "3e/fe/ed733d2337cdde5af83f6520778c90d5fe6bd5e5cbca16e368e8392ae5f8/",
        ),
    ),
}
_lock = threading.Lock()
_state = {"doing": False, "percent": 0, "error": ""}


def _folder() -> Path:
    return config.DATA_DIR / "gpu"


def _wanted() -> Path:
    """Left in place from the button press until the libraries are in, so a restart carries on."""
    return _folder() / "wanted"


def _packages() -> tuple:
    """The files for this computer, or none when NVIDIA has nothing for it (a Mac, or an ARM processor)."""
    if platform.machine().lower() not in ("x86_64", "amd64"):
        return ()
    return PACKAGES.get(sys.platform, ())


def has_card() -> bool:
    """Is there an NVIDIA card whose driver answers? This needs none of the libraries."""
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # noqa: BLE001 - no card, or its driver does not answer
        return False


def public() -> dict:
    """What the welcome screen and Settings show. "offer" is true only where the button would help."""
    card = bool(_packages()) and has_card()
    ready = card and whisper._card_usable()
    return {
        "offer": card and not ready,
        "ready": ready,
        "gb": round(sum(p[1] for p in _packages()) / 1e9, 1),
        **_state,
    }


def start():
    """Fetch and unpack in the background. Pressing twice does nothing more."""
    with _lock:
        if _state["doing"] or not public()["offer"]:
            return
        _state.update(doing=True, percent=0, error="")
    threading.Thread(target=_run, daemon=True).start()


def resume():
    """Called when RONB Clips starts: carry on with a download that was asked for and never finished."""
    if _wanted().is_file():
        start()


def _run():
    installed = False
    try:
        _install(_packages())
        logs.emit("gpu.ready", msg="The graphics card's libraries are in place.")
        installed = True
    except speech.Problem as e:
        _state["error"] = str(e)
    except Exception as e:  # noqa: BLE001
        _state["error"] = "The download was cut off. Press Try again to carry on from where it stopped."
        logs.emit("gpu.failed", "error", msg="The graphics card's libraries could not be downloaded.", error=str(e)[-300:])
    finally:
        _state["doing"] = False
        ctx.bump(auth.LOCAL_ID)
    if installed:
        _use_now()  # waits for a video that is being listened to right now, to finish first


def _install(packages: tuple):
    folder = _folder()
    got_dir, new = folder / "download", folder / "new"
    got_dir.mkdir(parents=True, exist_ok=True)
    _wanted().touch()
    shutil.rmtree(new, ignore_errors=True)  # a half unpacked one from before
    total = sum(p[1] for p in packages)
    here = sum(f.stat().st_size for f in got_dir.iterdir() if f.is_file())
    # the download, then about twice that again unpacked
    if shutil.disk_usage(folder).free < total * 3 - here + 1e9:
        raise speech.Problem(f"There isn't enough room on this drive. The graphics libraries need about {total * 3 / 1e9:.0f} GB.")
    done = 0
    with httpx.Client(timeout=httpx.Timeout(60, connect=20), follow_redirects=True) as web:
        for name, size, sha, where in packages:
            to = got_dir / name

            def got(have: int, before=done):
                _state["percent"] = min(95, int((before + have) * 95 / total))  # the last 5% is putting them in place

            if not (to.is_file() and to.stat().st_size == size):
                speech._get(web, where + name, to, size, sha, got)
            done += size
    for name, _, _, _ in packages:
        _unpack(got_dir / name, new)
    _put_in_place(new / "nvidia", folder / "nvidia")
    shutil.rmtree(new, ignore_errors=True)
    shutil.rmtree(got_dir, ignore_errors=True)
    _wanted().unlink(missing_ok=True)
    whisper._card_usable.cache_clear()  # look again: they are here now
    whisper._card_failed = False
    _state["percent"] = 100


def _unpack(wheel: Path, to: Path):
    """Only the libraries themselves: a package also holds headers and records that nothing here reads."""
    with zipfile.ZipFile(wheel) as z:
        for item in z.infolist():
            parts = item.filename.split("/")
            if item.is_dir() or parts[0] != "nvidia" or len(parts) < 4 or parts[2] not in ("lib", "bin") or ".." in parts:
                continue
            z.extract(item, to)


def _put_in_place(new: Path, old: Path):
    """Each library's folder is moved in whole, so the app never sees half of one."""
    old.mkdir(parents=True, exist_ok=True)
    for package in new.iterdir():
        shutil.rmtree(old / package.name, ignore_errors=True)
        os.replace(package, old / package.name)


def _use_now():
    """Let go of a speech model that was loaded for the processor. The next video then uses the card, with no restart."""
    if transcribe.PROVIDER == "cuda":
        transcribe._find_card_libraries()
    whisper.unload()
