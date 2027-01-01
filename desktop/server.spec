# PyInstaller recipe for the RONB Clips server inside the desktop app. Run from the repository folder:
#   pyinstaller desktop/server.spec --noconfirm --distpath desktop/build --workpath desktop/build/work
import os
import subprocess
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))  # the repository folder (this file sits in desktop/)

datas, binaries, hidden = [(os.path.join(ROOT, "web"), "web"), (os.path.join(ROOT, "studio", "fonts"), "studio/fonts")], [], []
datas += [(os.path.join(ROOT, "studio", "shapes.json"), "studio")]  # the ready-made shapes of the editor
datas += [(os.path.join(ROOT, "studio", "faces"), "studio/faces")]  # the face finder used to follow the speaker
subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "build_native.py")], check=True)  # the parts written in C
NATIVE = {"win32": "paint.dll", "darwin": "paint.dylib"}.get(sys.platform, "paint.so")
binaries += [(os.path.join(ROOT, "studio", "native", NATIVE), "studio/native")]
for pkg in ("sherpa_onnx", "ctranslate2", "cv2", "soundfile", "yt_dlp", "yt_dlp_ejs", "uvicorn", "pydantic", "multipart", "certifi"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hidden += h
hidden += collect_submodules("studio") + collect_submodules("sqlalchemy.dialects") + ["psycopg", "psycopg_binary", "PIL._imaging"]

a = Analysis([os.path.join(SPECPATH, "server_entry.py")], pathex=[ROOT], binaries=binaries, datas=datas, hiddenimports=hidden, excludes=["tkinter", "pytest"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ronbclips-server", console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="server", upx=False)
