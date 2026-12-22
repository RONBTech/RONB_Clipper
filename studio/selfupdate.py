"""Updating the desktop app from inside it: finds a newer release on GitHub, downloads it, and hands it to the app.

Only the installed desktop app does this (it tells the server its own version). A copy run from the source code is
updated with git instead (see updates.py).

How it goes:
 1. Every half hour (and shortly after the app opens) this asks GitHub which release is the newest. If it is newer than
    the version running, the page shows an "Update available" panel with Later and Install now.
 2. Install now downloads the installer for this computer into the app's update folder and checks it is the file GitHub
    published (its size and its sha256). The panel then says the update is ready and asks to restart.
 3. Restart now leaves a small note, install.json, next to the download. The desktop app sees the note, puts the new
    version in place and starts it again: on Linux it replaces the AppImage file and opens it (installed from the .deb, the system installs the
    new .deb after asking for the password); on Windows it runs the
    installer, which restarts the app when it is done; on a Mac it copies the new app over the old one and opens it.
Nothing is downloaded until the owner presses Install now, and nothing is replaced until they press Restart now.

    RONBCLIPS_SELF_UPDATE=0   never look for new releases
    RONBCLIPS_UPDATE_REPO     where releases are looked up (default: the project's own repository)

The desktop app sets these for the server it starts: RONBCLIPS_APP_VERSION, RONBCLIPS_UPDATE_DIR and (Linux)
RONBCLIPS_APP_FILE, the AppImage that is running."""

import hashlib
import json
import os
import platform
import re
import shutil
import sys
import threading
import time
from pathlib import Path

import httpx

from . import config, logs, secretfile

REPO = (config.env("RONBCLIPS_UPDATE_REPO") or "RONBTech/RONB_Clipper").strip().strip("/")
VERSION = config.env("RONBCLIPS_APP_VERSION").strip().lstrip("v")
UPDATE_DIR = config.env("RONBCLIPS_UPDATE_DIR").strip()
APP_FILE = config.env("RONBCLIPS_APP_FILE").strip()
DEB = config.env("RONBCLIPS_APP_DEB").strip() == "1"  # Linux, installed from the .deb: replaced with the system's installer
ON = (
    config.env("RONBCLIPS_SELF_UPDATE", "1") != "0"
    and bool(re.fullmatch(r"\d+\.\d+\.\d+", VERSION))
    and bool(re.fullmatch(r"[\w.\-]+/[\w.\-]+", REPO))
)
# Where to look. Only the tests change these.
API = "https://api.github.com"
WEB = "https://github.com"
RAW = "https://raw.githubusercontent.com"
TRUSTED = ("github.com", "githubusercontent.com")  # a download may only come from here (after GitHub's redirects)
EVERY = 30 * 60
FIRST = 8  # seconds after the app opens
UA = {"User-Agent": "RONBTech-update-check"}
PREFIX = "ronbclips-update-"

_lock = threading.RLock()
_state = {"checked": 0.0, "release": None, "phase": "idle", "percent": 0, "error": "", "version": "", "file": ""}
_started = False


class Problem(ValueError):
    """Something the person can understand. The message says what to do."""


class Unknown(Exception):
    """GitHub did not answer in a way that says which release is the newest."""


# ---------------------------------------------------------------- versions
def parse(v: str):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def newer(a: str, b: str) -> bool:
    """Is version a newer than version b?"""
    pa, pb = parse(a), parse(b)
    return bool(pa and pb and pa > pb)


def asset_name(tag: str) -> str:
    """The installer this computer needs, as the release workflow names it. "" where the app cannot update itself."""
    if sys.platform.startswith("linux") and platform.machine() in ("x86_64", "AMD64"):
        return f"RONB-Clips-{tag}-Linux-x86_64." + ("deb" if DEB and not APP_FILE else "AppImage")
    if sys.platform == "win32":
        return f"RONB-Clips-{tag}-Windows-x64.exe"
    if sys.platform == "darwin" and platform.machine() == "arm64":
        return f"RONB-Clips-{tag}-macOS-arm64.dmg"
    return ""


def trusted(url: httpx.URL) -> bool:
    """May a download come from here? Only GitHub, over https (also after GitHub's own redirects)."""
    host = url.host or ""
    return url.scheme == "https" and any(host == t or host.endswith("." + t) for t in TRUSTED)


def can_install() -> bool:
    """Can the app put the new version in place by itself? Not when it was not started by the desktop app, when the
    file it runs from cannot be replaced (an AppImage, or a Mac app, in a folder this person may not write to)."""
    if not (ON and UPDATE_DIR and asset_name("v0.0.0")):
        return False
    folder = Path(UPDATE_DIR)
    if not (folder.is_dir() and os.access(folder, os.W_OK)):
        return False
    if sys.platform.startswith("linux"):
        if DEB and not APP_FILE:  # a .deb is installed by the system, which asks for the password (a small system window)
            return bool(shutil.which("pkexec"))
        return bool(APP_FILE) and Path(APP_FILE).is_file() and os.access(APP_FILE, os.W_OK)
    if sys.platform == "darwin":  # the app is replaced as a whole, so its folder (Applications) must be writable too
        app = Path(APP_FILE)
        return bool(APP_FILE) and app.is_dir() and os.access(app, os.W_OK) and os.access(app.parent, os.W_OK)
    return True


# ---------------------------------------------------------------- looking
def _get(url: str, **kw) -> httpx.Response:
    return httpx.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=20, follow_redirects=False, **kw)


def _release_from_api():
    r = _get(f"{API}/repos/{REPO}/releases/latest", headers={"Accept": "application/vnd.github+json"})
    if r.status_code != 200:
        raise Unknown
    d = r.json()
    if d.get("draft") or d.get("prerelease"):
        return None
    tag = str(d.get("tag_name") or "")
    if not parse(tag):
        return None
    assets = {}
    for a in d.get("assets") or []:
        digest = str(a.get("digest") or "")
        assets[str(a.get("name") or "")] = {
            "url": str(a.get("browser_download_url") or ""),
            "size": int(a.get("size") or 0),
            "sha256": digest[7:].lower() if digest.startswith("sha256:") else "",
        }
    return {"tag": tag, "page": str(d.get("html_url") or f"{WEB}/{REPO}/releases/tag/{tag}"), "assets": assets}


def _release_from_web():
    """Without the API (its hourly allowance is used up, say): the page "latest release" redirects to the newest tag."""
    r = _get(f"{WEB}/{REPO}/releases/latest")
    m = re.search(r"/releases/tag/(v\d+\.\d+\.\d+)$", r.headers.get("location", ""))
    if r.status_code not in (301, 302, 303, 307, 308) or not m:
        raise Unknown
    tag = m.group(1)
    name = asset_name(tag)
    url = f"{WEB}/{REPO}/releases/download/{tag}/{name}" if name else ""
    return {"tag": tag, "page": f"{WEB}/{REPO}/releases/tag/{tag}", "assets": {name: {"url": url, "size": 0, "sha256": ""}} if name else {}}


def _words(text: str) -> str:
    """A line of the changelog without its markdown, short enough for a small panel."""
    text = re.sub(r"[*_`]", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)).strip()
    return text if len(text) <= 150 else text[:147].rstrip() + "..."


def _changelog(tag: str) -> tuple[str, list]:
    """(a short summary, a few bullet points) for this version, from CHANGELOG.md in the release. ("", []) if none."""
    try:
        r = _get(f"{RAW}/{REPO}/{tag}/CHANGELOG.md")
        if r.status_code != 200:
            return "", []
        text = r.text[:200_000]
    except httpx.HTTPError:
        return "", []
    m = re.search(rf"^## {re.escape(tag.lstrip('v'))}\b.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        return "", []
    summary, bullets = "", []
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(("- ", "* ")):
            bullets.append(_words(line[2:]))
        elif not summary and not bullets:
            summary = _words(line)
    return summary, bullets[:5]


def check(force: bool = False):
    """Look once. The release found, if it is newer than this version; None when this is the newest (or it cannot
    be told right now)."""
    if not ON:
        return None
    with _lock:
        now = time.time()
        if not force and now - _state["checked"] < 60:
            return _state["release"]
        _state["checked"] = now
        if _state["phase"] in ("downloading", "installing"):
            return _state["release"]
    try:
        try:
            found = _release_from_api()
        except Unknown:
            found = _release_from_web()
    except (httpx.HTTPError, ValueError, Unknown):
        return _state["release"]  # offline, or GitHub is having a moment: what was known stays
    with _lock:
        if not found or not newer(found["tag"], VERSION):
            _state.update(release=None, version="")
            return None
        if _state["version"] != found["tag"]:  # a version not seen before: read what it brought, once
            summary, notes = _changelog(found["tag"])
            _state.update(version=found["tag"], phase="idle", percent=0, error="")
            found["summary"], found["notes"] = summary, notes
        else:
            old = _state["release"] or {}
            found["summary"], found["notes"] = old.get("summary", ""), old.get("notes", [])
        _state["release"] = found
        return found


# ---------------------------------------------------------------- what the page shows
def public():
    """For the page: the update on offer, or None. Never waits on GitHub."""
    if not ON:
        return None
    with _lock:
        rel = _state["release"]
        if not rel:
            return None
        _pick_up_error()
        return {
            "version": rel["tag"].lstrip("v"),
            "current": VERSION,
            "summary": rel.get("summary", ""),
            "notes": rel.get("notes", []),
            "url": rel["page"],
            "phase": _state["phase"],  # idle, downloading, ready (waiting for Restart now), installing or failed
            "percent": _state["percent"],
            "error": _state["error"],
            "can_install": can_install(),
            "password": DEB and not APP_FILE,  # the restart step asks for the computer's password
        }


def _pick_up_error():
    """The app writes install-error.json when it could not put the new version in place."""
    if _state["phase"] != "installing" or not UPDATE_DIR:
        return
    f = Path(UPDATE_DIR) / "install-error.json"
    try:
        text = json.loads(f.read_text(encoding="utf-8")).get("error") or "The update could not be installed."
    except (OSError, ValueError, AttributeError):
        return
    f.unlink(missing_ok=True)
    _state.update(phase="failed", error=str(text)[:300])


# ---------------------------------------------------------------- installing
def _clean(keep: str = ""):
    """Remove half-finished downloads and installers from earlier tries."""
    folder = Path(UPDATE_DIR)
    for f in (
        list(folder.glob(PREFIX + "*")) + list(folder.glob("." + PREFIX + "*")) + [folder / "install.json", folder / "install-error.json"]
    ):
        if f.name != keep:
            try:
                f.unlink()
            except OSError:
                pass


def start_install():
    """Download and install the new version, in the background. Progress shows in public()."""
    with _lock:
        rel = _state["release"]
        if not rel:
            raise Problem("There is no update to install.")
        if _state["phase"] in ("downloading", "installing"):
            return
        if not can_install():
            raise Problem("RONB Clips cannot update itself here. Download the new version from the release page instead.")
        name = asset_name(rel["tag"])
        asset = rel["assets"].get(name)
        if not asset or not asset["url"]:
            raise Problem("The installer for this computer is not on the release yet. Try again in a few minutes.")
        _state.update(phase="downloading", percent=0, error="")
    threading.Thread(target=_download, args=(rel["tag"], name, asset), daemon=True).start()


def restart():
    """The owner pressed Restart now: tell the desktop app to put the downloaded version in place and start again."""
    with _lock:
        if _state["phase"] != "ready" or not _state.get("file"):
            raise Problem("There is no downloaded update waiting. Press Install now first.")
        folder, final = Path(UPDATE_DIR), _state["file"]
        if not (folder / final).is_file():
            _state.update(phase="failed", error="The downloaded update is missing. Try again.")
            raise Problem("The downloaded update is missing. Try again.")
        version = str(_state["version"]).lstrip("v")
        secretfile.write_private(folder / "install.json", json.dumps({"version": version, "file": final}).encode("utf-8"))
        _state.update(phase="installing")


def _fail(text: str):
    with _lock:
        _state.update(phase="failed", error=text)
    logs.emit("selfupdate.failed", "warning", msg=text)


def _download(tag: str, name: str, asset: dict):
    folder = Path(UPDATE_DIR)
    dot = "." if sys.platform.startswith("linux") else ""
    final = f"{dot}{PREFIX}{tag.lstrip('v')}{Path(name).suffix}"
    part = folder / (final + ".part")
    try:
        _clean()
        free = shutil.disk_usage(folder).free
        if asset["size"] and free < asset["size"] * 1.2:
            return _fail(f"There is not enough free space for the update ({asset['size'] // 1_000_000} MB needed).")
        digest = hashlib.sha256()
        got = 0
        with httpx.stream("GET", asset["url"], headers=UA, timeout=httpx.Timeout(60, connect=20), follow_redirects=True) as r:
            if r.status_code != 200 or not trusted(r.url):
                return _fail("The download was not accepted. Try again later, or download the update from the release page.")
            total = int(r.headers.get("content-length") or asset["size"] or 0)
            with open(part, "wb") as out:
                for chunk in r.iter_bytes(1 << 20):
                    out.write(chunk)
                    digest.update(chunk)
                    got += len(chunk)
                    if total:
                        with _lock:
                            _state["percent"] = min(99, int(got * 100 / total))
        if asset["size"] and got != asset["size"]:
            return _fail("The download came out the wrong size. Try again.")
        if asset["sha256"] and digest.hexdigest() != asset["sha256"]:
            return _fail("The download does not match what GitHub published, so it was thrown away. Try again.")
        if sys.platform.startswith("linux"):
            os.chmod(part, 0o700)  # the owner may run it; the app opens it
        os.replace(part, folder / final)
        with _lock:
            _state.update(phase="ready", percent=100, file=final)
    except (OSError, httpx.HTTPError) as e:
        _fail("The update could not be downloaded. Check the internet connection and try again.")
        logs.emit("selfupdate.error", "warning", msg=type(e).__name__)
    finally:
        part.unlink(missing_ok=True)


# ---------------------------------------------------------------- in the background
def start():
    """Look for a newer release now and then, for as long as RONB Clips runs."""
    global _started
    if not ON or _started:
        return
    _started = True
    if UPDATE_DIR and Path(UPDATE_DIR).is_dir():
        _clean()  # what an earlier update left behind (this version is already the one it installed)

    def loop():
        time.sleep(FIRST)
        while True:
            try:
                check(force=True)
            except Exception:  # noqa: BLE001 - never stop looking
                pass
            time.sleep(EVERY)

    threading.Thread(target=loop, daemon=True).start()
