"""The desktop app's guard: with a secret set, only a window that holds it can use the server."""

import os
import shutil
import sys
import tempfile

os.environ["RONBCLIPS_DATA"] = tempfile.mkdtemp(prefix="pc-desktop-")
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_PUBLIC_URL="http://127.0.0.1:8765",
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_DESKTOP_TOKEN="secret-for-the-test",
)
sys.path.insert(0, ".")
from fastapi.testclient import TestClient  # noqa: E402

from studio import server  # noqa: E402

fails = []


def check(name, got, want):
    ok = got == want
    print(("  PASS " if ok else "  FAIL ") + name + ("" if ok else f"   got {got!r}, wanted {want!r}"))
    if not ok:
        fails.append(name)


with TestClient(server.app, base_url="http://127.0.0.1:8765") as c:
    check("health answers without the secret", c.get("/healthz").status_code, 200)
    check("the page is refused without the secret", c.get("/").status_code, 403)
    check("the API is refused without the secret", c.get("/api/status").status_code, 403)
    check("a wrong secret is refused", c.get("/api/status", cookies={"ronb_desktop": "nope"}).status_code, 403)
    check("the right secret is let in", c.get("/api/status", cookies={"ronb_desktop": "secret-for-the-test"}).status_code, 200)
    check("the page opens with the secret", c.get("/", cookies={"ronb_desktop": "secret-for-the-test"}).status_code, 200)
    check(
        "setup progress is available to the app",
        c.get("/api/setup", cookies={"ronb_desktop": "secret-for-the-test"}).json().keys() >= {"ready", "percent"},
        True,
    )
    check(
        "the window's secret opens the first page", c.get("/desktop/open?key=secret-for-the-test", follow_redirects=False).status_code, 303
    )
    check("the window is then let in by its cookie", c.get("/api/status").status_code, 200)
    c.cookies.clear()
    check("a wrong secret does not open it", c.get("/desktop/open?key=nope").status_code, 403)
    check("odd characters in a secret are refused, not an error", c.get("/desktop/open?key=%C3%A9").status_code, 403)
    check("a sign-in return is let through", c.get("/oauth/youtube/callback", follow_redirects=False).status_code != 403, True)

shutil.rmtree(os.environ["RONBCLIPS_DATA"], ignore_errors=True)
print("Summary: " + ("FAIL" if fails else "PASS"))
sys.exit(bool(fails))
