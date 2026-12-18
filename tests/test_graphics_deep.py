"""The button that fetches NVIDIA's libraries for the graphics card. A small web server on this computer stands in
for PyPI, with small stand-in packages, so nothing is downloaded from the internet and no card is needed."""

import hashlib
import io
import os
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DATA = Path(tempfile.mkdtemp(prefix="ronbclips-graphics-"))
os.environ.update(
    RONBCLIPS_DATA=str(DATA),
    DATABASE_URL="",
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_PUBLIC_URL="http://127.0.0.1:8765",
    PYTHONIOENCODING="utf-8",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from studio import db, gpu, server, transcribe, whisper  # noqa: E402

db.init()
BASE = "http://127.0.0.1:8765"
c = TestClient(server.app, base_url=BASE)
fails = []


def check(name, got, want=True):
    ok = want(got) if callable(want) else got == want
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    ok or fails.append(name)


def package(files: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return out.getvalue()


WHEELS = {
    "one.whl": package(
        {
            "nvidia/cublas/lib/libcublas.so.12": "blas" * 50000,
            "nvidia/cublas/include/cublas.h": "header",
            "nvidia_cublas-1.dist-info/METADATA": "record",
            "nvidia/cublas/lib/../../../../escaped.txt": "no",
        }
    ),
    "two.whl": package({"nvidia/cudnn/lib/libcudnn.so.9": "dnn", "nvidia/cudnn/bin/cudnn64_9.dll": "dll"}),
}
asked: list = []  # (file, the Range it asked for)


class Stand(BaseHTTPRequestHandler):
    def do_GET(self):
        name = self.path.lstrip("/")
        body, start = WHEELS[name], 0
        wanted = self.headers.get("Range")
        asked.append((name, wanted))
        if wanted:
            start = int(wanted.split("=")[1].rstrip("-"))
        self.send_response(206 if wanted else 200)
        self.send_header("Content-Length", str(len(body) - start))
        self.end_headers()
        self.wfile.write(body[start:])

    def log_message(self, *args):
        pass


web = ThreadingHTTPServer(("127.0.0.1", 0), Stand)
threading.Thread(target=web.serve_forever, daemon=True).start()
where = f"http://127.0.0.1:{web.server_address[1]}/"


def listed(**wrong):
    return tuple((n, len(b), wrong.get(n[:3]) or hashlib.sha256(b).hexdigest(), where) for n, b in WHEELS.items())


libs = DATA / "gpu" / "nvidia"
card = [True]
gpu._packages = lambda: listed()
gpu.has_card = lambda: card[0]
# "usable" here is simply: both stand-in libraries are in the data folder
whisper._card_usable.cache_clear()
usable = lambda: (libs / "cublas" / "lib").is_dir() and (libs / "cudnn" / "lib").is_dir()  # noqa: E731
usable.cache_clear = lambda: None
whisper._card_usable = usable
unloaded = []
whisper.unload = lambda: unloaded.append(1)


def wait():
    for _ in range(200):
        state = c.get("/api/speech/graphics").json()
        if not state["doing"]:
            return state
        time.sleep(0.05)
    return state


def press():
    return c.post("/api/speech/graphics/download", headers={"Origin": BASE})


card[0] = False
state = c.get("/api/speech/graphics").json()
check("no NVIDIA card: nothing is offered", (state["offer"], state["ready"]), (False, False))
press()
check("and pressing does nothing", (wait()["percent"], asked), (0, []))
card[0] = True
check("a card without its libraries is offered the download", c.get("/api/speech/graphics").json()["offer"])

# a package that is not the expected one is refused
gpu._packages = lambda: listed(two="0" * 64)
press()
state = wait()
check("a wrong file: it says so", state["error"], lambda e: "cut off" in e)
check("a wrong file: nothing is installed", libs.exists(), False)
check("a wrong file: it is still wanted after a restart", (DATA / "gpu" / "wanted").is_file())

# half of the first one is here already, as after closing the app during the download
gpu._packages = lambda: listed()
(DATA / "gpu" / "download" / "one.whl").unlink()
half = len(WHEELS["one.whl"]) // 2
(DATA / "gpu" / "download" / "one.whl.part").write_bytes(WHEELS["one.whl"][:half])
asked.clear()
gpu.resume()
state = wait()
check("after a restart it carries on by itself", (state["error"], state["percent"]), ("", 100))
check("from where it stopped", asked[0], ("one.whl", f"bytes={half}-"))
check("the libraries are in the data folder", (libs / "cublas/lib/libcublas.so.12").read_text() == "blas" * 50000)
check("Windows's kind too", (libs / "cudnn/bin/cudnn64_9.dll").is_file())
check("headers and records are left out", sorted(p.name for p in (libs / "cublas").iterdir()), ["lib"])
check("nothing is written outside the folder", list(DATA.rglob("escaped.txt")), [])
check("the downloads are cleared away", sorted(p.name for p in (DATA / "gpu").iterdir()), ["nvidia"])
check("the app looks for libraries there", libs in transcribe.card_library_folders())
for _ in range(100):
    if unloaded:
        break
    time.sleep(0.02)
check("the speech model is let go, so the next video uses the card", unloaded, [1])
state = c.get("/api/speech/graphics").json()
check("now it is ready, and no longer offered", (state["offer"], state["ready"]), (False, True))
asked.clear()
press()
gpu.resume()
check("nothing is fetched twice", (wait()["doing"], asked), (False, []))

# The card is only taken when NVIDIA's libraries were installed for RONB Clips: it also draws the screen on most laptops
os.environ.pop("RONBCLIPS_WHISPER_DEVICE", None)
check("libraries installed for the app: the card is used", whisper.device(), "cuda")
os.environ["RONBCLIPS_WHISPER_DEVICE"] = "cpu"
check("the processor can still be forced", whisper.device(), "cpu")
os.environ.pop("RONBCLIPS_WHISPER_DEVICE")
real_folders = transcribe.card_library_folders
transcribe.card_library_folders = lambda: []
check("libraries only found elsewhere on the computer: not taken by itself", whisper.device(), "cpu")
os.environ["RONBCLIPS_WHISPER_DEVICE"] = "cuda"
check("but it can be asked for by hand", whisper.device(), "cuda")
os.environ.pop("RONBCLIPS_WHISPER_DEVICE")
transcribe.card_library_folders = real_folders

web.shutdown()
print("\nALL PASSED" if not fails else f"\nFAILED: {fails}")
sys.exit(1 if fails else 0)
