# PyInstaller recipe for the RONB Clips server inside the desktop app. Run from the repository folder:
#   pyinstaller desktop/server.spec --noconfirm --distpath desktop/build --workpath desktop/build/work
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas, binaries, hidden = [("web", "web"), ("studio/fonts", "studio/fonts")], [], []
for pkg in ("sherpa_onnx", "soundfile", "yt_dlp", "uvicorn", "pydantic", "multipart"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hidden += h
hidden += collect_submodules("studio") + collect_submodules("sqlalchemy.dialects") + ["psycopg", "psycopg_binary", "PIL._imaging"]

a = Analysis(["server_entry.py"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hidden, excludes=["tkinter", "pytest"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ronbclips-server", console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="server", upx=False)
