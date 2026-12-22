"""Updating the desktop app from inside it: finding a newer release, reading what it brings, downloading it safely,
and handing it to the app. GitHub is replaced by a small server on this computer; nothing leaves it."""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

work = Path(tempfile.mkdtemp(prefix="pc-selfupdate-"))
(work / "apps").mkdir()
app_file = work / "apps" / "RONB-Clips-v1.0.1-Linux-x86_64.AppImage"
app_file.write_bytes(b"old")
os.environ["RONBCLIPS_DATA"] = str(work / "data")
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_PUBLIC_URL="http://127.0.0.1:8765",
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_WHISPER_DEVICE="cpu",
    RONBCLIPS_APP_VERSION="1.0.1",
    RONBCLIPS_UPDATE_DIR=str(work / "apps"),
    RONBCLIPS_APP_FILE=str(app_file),
)
sys.path.insert(0, ".")

from studio import db, selfupdate, server  # noqa: E402

fails = []


def check(name, got, expected=True):
    ok = expected(got) if callable(expected) else got == expected
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    if not ok:
        fails.append(name)


if not sys.platform.startswith("linux"):
    print("SKIP: the installer names tested here are the Linux ones")
    sys.exit(0)

db.init()

# ---- a pretend GitHub
NAME = "RONB-Clips-v1.0.2-Linux-x86_64.AppImage"
BODY = b"#!/bin/sh\necho new version\n" + b"x" * 3_000_000
CHANGELOG = """# Changelog

## 1.0.2 - 2026-12-20

Nicer updates.

### Changed

- The *update* panel [slides](https://example.com) in from the left.
- Another change.

## 1.0.1 - 2026-12-16

Old stuff.

- Not for 1.0.2.
"""
plan = {}


def reset():
    plan.clear()
    plan.update(
        api=(
            200,
            {
                "tag_name": "v1.0.2",
                "html_url": "https://github.com/x/y/releases/tag/v1.0.2",
                "prerelease": False,
                "draft": False,
                "assets": [
                    {
                        "name": NAME,
                        "size": len(BODY),
                        "digest": "sha256:" + hashlib.sha256(BODY).hexdigest(),
                        "browser_download_url": f"http://127.0.0.1:{PORT}/dl/{NAME}",
                    }
                ],
            },
        ),
        web_location="/RONBTech/RONB_Clipper/releases/tag/v1.0.2",
        download=BODY,
        download_status=200,
    )
    with selfupdate._lock:
        selfupdate._state.update(checked=0.0, release=None, phase="idle", percent=0, error="", version="")
    for f in (work / "apps").iterdir():
        if f != app_file:
            f.unlink()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body=b"", ctype="application/octet-stream", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass  # the downloader hung up on purpose

    def do_GET(self):
        p = self.path
        if p.endswith("/releases/latest") and p.startswith("/repos/"):
            code, data = plan["api"]
            return self.send(code, json.dumps(data).encode(), "application/json")
        if p.endswith("/releases/latest"):
            if plan["web_location"] is None:
                return self.send(404)
            return self.send(302, headers={"Location": plan["web_location"]})
        if p.endswith("/CHANGELOG.md"):
            return self.send(200, CHANGELOG.encode(), "text/plain")
        if p.startswith("/dl/") or "/releases/download/" in p:
            return self.send(plan["download_status"], plan["download"])
        self.send(404)


server_http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
PORT = server_http.server_address[1]
threading.Thread(target=server_http.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{PORT}"
selfupdate.API = selfupdate.WEB = selfupdate.RAW = base
real_trusted = selfupdate.trusted
selfupdate.trusted = lambda url: url.host == "127.0.0.1"
reset()


def until(fn, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.05)
    return False


# ---- where a download may come from
import httpx  # noqa: E402

for url, ok in (
    ("https://github.com/RONBTech/RONB_Clipper/releases/download/v1.0.2/a.AppImage", True),
    ("https://release-assets.githubusercontent.com/github-production-release-asset/1", True),
    ("http://github.com/x", False),
    ("https://github.com.evil.example/x", False),
    ("https://evilgithub.com/x", False),
    ("https://example.com/github.com", False),
):
    check(f"download source {url[:48]} is {'accepted' if ok else 'refused'}", real_trusted(httpx.URL(url)), ok)

# ---- versions and names
check("a newer version is newer", selfupdate.newer("v1.0.2", "1.0.1"))
check("the same version is not newer", selfupdate.newer("1.0.1", "v1.0.1"), False)
check("an older version is not newer", selfupdate.newer("1.0.0", "1.0.1"), False)
check("1.10.0 is newer than 1.9.0 (numbers, not letters)", selfupdate.newer("1.10.0", "1.9.0"))
check("nonsense is never newer", selfupdate.newer("latest", "1.0.1"), False)
check("the installer is named as the release names it", selfupdate.asset_name("v1.0.2"), NAME)
check("this setup can update itself", selfupdate.can_install())
# installed from the .deb: the .deb is fetched, and the system installs it (needs pkexec)
real_deb, real_app = selfupdate.DEB, selfupdate.APP_FILE
selfupdate.DEB, selfupdate.APP_FILE = True, ""
check("a .deb install is offered the .deb", selfupdate.asset_name("v1.0.2"), "RONB-Clips-v1.0.2-Linux-x86_64.deb")
with patch.object(selfupdate.shutil, "which", return_value="/usr/bin/pkexec"):
    check("...and can update itself when the system can ask for the password", selfupdate.can_install())
with patch.object(selfupdate.shutil, "which", return_value=None):
    check("...but not without the password window", selfupdate.can_install(), False)
selfupdate.DEB, selfupdate.APP_FILE = real_deb, real_app
real_file = selfupdate.APP_FILE
selfupdate.APP_FILE = ""
check("without the AppImage's own path it cannot", selfupdate.can_install(), False)
selfupdate.APP_FILE = str(work / "nothing.AppImage")
check("with an AppImage that is gone it cannot", selfupdate.can_install(), False)
selfupdate.APP_FILE = real_file
os.chmod(work / "apps", 0o500)
if os.geteuid() != 0:
    check("in a folder that cannot be written to it cannot", selfupdate.can_install(), False)
os.chmod(work / "apps", 0o700)
check("it is on", selfupdate.ON)

# ---- looking
check("nothing is offered before it has looked", selfupdate.public(), None)
rel = selfupdate.check(force=True)
check("a newer release is found", rel and rel["tag"], "v1.0.2")
pub = selfupdate.public()
check("the page is told the versions", (pub["version"], pub["current"]), ("1.0.2", "1.0.1"))
check("...what the release is about, from the changelog", pub["summary"], "Nicer updates.")
check(
    "...and its changes, without markdown, and none from other versions",
    pub["notes"],
    ["The update panel slides in from the left.", "Another change."],
)
check("...and that it is waiting, and can be installed by the app", (pub["phase"], pub["percent"], pub["can_install"]), ("idle", 0, True))
check("...with the release page to read more", "releases/tag/v1.0.2" in pub["url"])

reset()
plan["api"] = (200, {**plan["api"][1], "tag_name": "v1.0.1"})
check("the same version on GitHub offers nothing", (selfupdate.check(force=True), selfupdate.public()), (None, None))
plan["api"] = (200, {**plan["api"][1], "tag_name": "v1.0.0"})
check("an older one offers nothing", selfupdate.check(force=True), None)
plan["api"] = (200, {**plan["api"][1], "tag_name": "v1.0.2", "prerelease": True})
plan["web_location"] = "/RONBTech/RONB_Clipper/releases/tag/v1.0.1"
check("a test release (prerelease) is not offered", selfupdate.check(force=True), None)
plan["api"] = (200, {**plan["api"][1], "draft": True, "prerelease": False})
check("a draft is not offered", selfupdate.check(force=True), None)

reset()
plan["api"] = (403, {"message": "API rate limit exceeded"})
rel = selfupdate.check(force=True)
check("when GitHub's API says no, the release page is used instead", rel and rel["tag"], "v1.0.2")
check("...and the installer address is worked out", rel["assets"][NAME]["url"].endswith(f"/releases/download/v1.0.2/{NAME}"))
plan["web_location"] = None
plan["api"] = (500, {})
check("when both fail, what was known stays", selfupdate.check(force=True)["tag"], "v1.0.2")
selfupdate.API = selfupdate.WEB = "http://127.0.0.1:1"
check("with no network, what was known stays", selfupdate.check(force=True)["tag"], "v1.0.2")
selfupdate.API = selfupdate.WEB = base
reset()
check(
    "a look less than a minute ago is not repeated",
    (selfupdate.check(force=True) is not None, selfupdate.check() is not None),
    (True, True),
)

# ---- installing
reset()
try:
    selfupdate.start_install()
    said = ""
except selfupdate.Problem as e:
    said = str(e)
check("installing with nothing on offer says so", "no update" in said)

selfupdate.check(force=True)
(work / "apps" / "ronbclips-update-old.part").write_bytes(b"left behind")
selfupdate.start_install()
check("it starts downloading", selfupdate.public()["phase"] in ("downloading", "installing"))
selfupdate.start_install()  # pressed twice: still one download
check("the download finishes and waits for Restart now", until(lambda: selfupdate.public()["phase"] == "ready"))
check("nothing is put in place yet", (work / "apps" / "install.json").exists(), False)
pub = selfupdate.public()
check("...at 100 percent, no error", (pub["percent"], pub["error"]), (100, ""))
got = work / "apps" / ".ronbclips-update-1.0.2.AppImage"
check("the new version is saved next to the old one, as a hidden file", got.read_bytes(), BODY)
check("...made runnable, by its owner only", os.stat(got).st_mode & 0o777 == 0o700)
try:
    selfupdate.restart.__call__()
    restarted = True
except selfupdate.Problem:
    restarted = False
check("Restart now is accepted once it is ready", restarted)
check("...and the page now says it is installing", selfupdate.public()["phase"], "installing")
note = json.loads((work / "apps" / "install.json").read_text())
check("a note tells the app what to install", note, {"version": "1.0.2", "file": ".ronbclips-update-1.0.2.AppImage"})
check("the key file is private", os.stat(work / "apps" / "install.json").st_mode & 0o077, 0)
check("no half-finished file is left", [f.name for f in (work / "apps").glob("*.part")], [])
check("the old one is untouched until the app swaps it", app_file.read_bytes(), b"old")
selfupdate.start_install()
check("pressing it again while installing changes nothing", selfupdate.public()["phase"], "installing")

# the app could not put it in place
(work / "apps" / "install-error.json").write_text(json.dumps({"error": "No space left"}))
pub = selfupdate.public()
check("an error from the app is shown", (pub["phase"], pub["error"]), ("failed", "No space left"))
check("...and its note is cleared", (work / "apps" / "install-error.json").exists(), False)
selfupdate.start_install()
check("it can be tried again after a failure", until(lambda: selfupdate.public()["phase"] == "ready"))

# a download that is not what GitHub published
reset()
selfupdate.check(force=True)
plan["download"] = BODY[:-1] + b"y"
selfupdate.start_install()
check("a download that does not match its checksum is refused", until(lambda: selfupdate.public()["phase"] == "failed"))
pub = selfupdate.public()
check("...with words for the person", "does not match" in pub["error"])
check("...and nothing is left to install", sorted(f.name for f in (work / "apps").iterdir()), [app_file.name])

reset()
selfupdate.check(force=True)
plan["download"] = BODY[:1000]
selfupdate.start_install()
check("a download of the wrong size is refused", until(lambda: selfupdate.public()["phase"] == "failed"))
check("...and says so", "wrong size" in selfupdate.public()["error"])

reset()
selfupdate.check(force=True)
plan["download_status"] = 404
selfupdate.start_install()
check("an installer that is not there is refused", until(lambda: selfupdate.public()["phase"] == "failed"))

reset()
selfupdate.check(force=True)
selfupdate.trusted = lambda url: False
selfupdate.start_install()
check("a download from anywhere but GitHub is refused", until(lambda: selfupdate.public()["phase"] == "failed"))
check("...and nothing was kept", [f.name for f in (work / "apps").iterdir()], [app_file.name])
selfupdate.trusted = lambda url: url.host == "127.0.0.1"

reset()
# ---- a release that has no installer for this computer yet
reset()
plan["api"] = (200, {**plan["api"][1], "assets": []})
selfupdate.check(force=True)
try:
    selfupdate.start_install()
    said = ""
except selfupdate.Problem as e:
    said = str(e)
check("a release without this computer's installer says to wait", "not on the release yet" in said)

# ---- an app that cannot update itself is sent to the page
reset()
selfupdate.check(force=True)
selfupdate.APP_FILE = ""
pub = selfupdate.public()
check("the page is told it cannot", pub["can_install"], False)
try:
    selfupdate.start_install()
    said = ""
except selfupdate.Problem as e:
    said = str(e)
check("...and installing is refused with the way out", "release page" in said)
selfupdate.APP_FILE = real_file

# ---- leftovers are cleared when the app opens
(work / "apps" / ".ronbclips-update-1.0.0.AppImage").write_bytes(b"x")
(work / "apps" / "install.json").write_text("{}")
selfupdate._started = False
selfupdate.start()
check("an earlier update's files are cleared at start", sorted(f.name for f in (work / "apps").iterdir()), [app_file.name])

# ---- the routes
from fastapi.testclient import TestClient  # noqa: E402

c = TestClient(server.app, base_url="http://127.0.0.1:8765", follow_redirects=False)
H = {"Origin": "http://127.0.0.1:8765"}
reset()
check("no update, nothing in the status", c.get("/api/status", headers=H).json().get("app_update"), None)
selfupdate.check(force=True)
check("an update is in the status", c.get("/api/status", headers=H).json()["app_update"]["version"], "1.0.2")
check("...and at its own address", c.get("/api/update", headers=H).json()["current"], "1.0.1")
r = c.post("/api/update/install", headers=H)
check("pressing Install now starts it", (r.status_code, r.json()["phase"] in ("downloading", "installing")), (200, True))
check("...and it finishes, waiting for Restart now", until(lambda: c.get("/api/update", headers=H).json()["phase"] == "ready"))
r = c.post("/api/update/restart", headers=H)
check("pressing Restart now hands it to the app", (r.status_code, r.json()["phase"]), (200, "installing"))
r = c.post("/api/update/restart", headers=H)
check("pressing it again is a plain 400", r.status_code, 400)
reset()
r = c.post("/api/update/install", headers=H)
check("with nothing to install it is a plain 400", (r.status_code, "no update" in r.text), (400, True))

print("ALL PASSED" if not fails else f"{len(fails)} failed")
db.engine.dispose()
server_http.shutdown()
shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if fails else 0)
