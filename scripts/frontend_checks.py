"""Frontend integrity gate: the built app in web/ is complete, untampered with and within its size budget.

The app is written in React under frontend/ and built into web/ (`cd frontend && npm run build`). The built files are
committed so people can run RONB Clips without Node.js."""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_asset_manifest import digest, shipped  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
MAX_BUNDLE_BYTES = 1_950_000  # shipped JS + CSS (the Astryx design system's styles are most of it; the editor about 30 KB)
fails = []


def check(ok, message):
    print(("PASS " if ok else "FAIL ") + message)
    if not ok:
        fails.append(message)
        print(f"::error title=frontend integrity::{message}", flush=True)


html = (WEB / "index.html").read_text(encoding="utf-8")
refs = re.findall(r"""(?:src|href)=["'](/(?:assets|brand)/[^"'#?]+)""", html)
check(any(r.endswith(".js") for r in refs) and any(r.endswith(".css") for r in refs), "index.html loads the built script and styles")
for ref in refs:
    target = (WEB / ref.lstrip("/")).resolve()
    check(target.is_file() and WEB.resolve() in target.parents, f"Local asset resolves: {ref}")

# Every file the built script pulls in later (split-out chunks, fonts) must be there too.
assets = WEB / "assets"
for js in assets.glob("*.js"):
    for ref in re.findall(r"""["']\./([\w.\-]+\.(?:js|css|woff2))["']""", js.read_text(encoding="utf-8")):
        check((assets / ref).is_file(), f"Built script reference resolves: {ref}")

manifest = json.loads((WEB / "asset-manifest.json").read_text(encoding="utf-8"))
files = {p.relative_to(WEB).as_posix(): p for p in shipped()}
check(sorted(manifest) == sorted(files), "Asset manifest lists every shipped local asset exactly once")
for name, expected in manifest.items():
    if name in files:
        actual = digest(files[name])
        check(
            actual == expected,
            f"Asset manifest hash matches: {name}" + ("" if actual == expected else f" (expected {expected}, found {actual})"),
        )
size = sum(p.stat().st_size for p in assets.iterdir() if p.suffix in {".js", ".css"})
check(size <= MAX_BUNDLE_BYTES, f"Local JS/CSS size {size:,} bytes <= {MAX_BUNDLE_BYTES:,} byte budget")
print("Summary: " + ("FAIL" if fails else "PASS"))
sys.exit(bool(fails))
