"""A video can be deleted while it waits in line and while it is being made; a recording has to be stopped first. Runs against the code
directly with its own empty data folder (the worker is not started)."""

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ["RONBCLIPS_DATA"] = tempfile.mkdtemp(prefix="pc-waiting-")
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_PUBLIC_URL="http://127.0.0.1:8765",
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
)
sys.path.insert(0, ".")
from fastapi.testclient import TestClient  # noqa: E402

from studio import auth, ctx, db, jobs, server  # noqa: E402

db.init()
fails = []
BASE = "http://127.0.0.1:8765"
c = TestClient(server.app, base_url=BASE, follow_redirects=False)
owner = auth.local_user()


def check(name, got, expected):
    ok = expected(got) if callable(expected) else got == expected
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    if not ok:
        fails.append(name)


def video(status):
    j = jobs.create({"type": "file", "path": "", "name": "v.mp4"}, {}, enqueue=False)
    jobs._set(j, status=status)
    return j


with ctx.as_user(owner.id):
    waiting = video("queued")
    folder = Path(waiting["dir"])
    check("a waiting video has a folder", folder.exists(), True)
    r = c.delete("/api/jobs/" + waiting["id"])
    check("a waiting video can be removed", r.status_code, 200)
    check("it is gone from the list", jobs.get(waiting["id"]), None)
    check("its folder is gone", folder.exists(), False)

    running = video("running")
    r = c.delete("/api/jobs/" + running["id"])
    check("a video being made can be deleted", r.status_code, 200)
    check("it is gone from the list too", jobs.get(running["id"]), None)
    jobs.save(running)
    check("the work still ending does not bring its folder back", Path(running["dir"]).exists(), False)

    recording = video("live")
    r = c.delete("/api/jobs/" + recording["id"])
    check("a recording is refused", r.status_code, 409)
    check("and the reason is plain", "Stop the recording first" in r.text, True)
    check("it is still there", jobs.get(recording["id"]) is not None, True)

    done = video("done")
    r = c.delete("/api/jobs/" + done["id"])
    check("a finished video is still deleted as before", r.status_code, 200)

print("ALL PASSED" if not fails else f"{len(fails)} failed")
db.engine.dispose()
shutil.rmtree(os.environ["RONBCLIPS_DATA"], ignore_errors=True)
sys.exit(1 if fails else 0)
