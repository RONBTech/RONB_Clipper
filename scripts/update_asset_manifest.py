"""Regenerate the frontend asset manifest (hashes of everything in web/assets and web/brand)."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
TEXT = {".css", ".html", ".js", ".svg"}


def shipped() -> list[Path]:
    return sorted(p for folder in ("assets", "brand") for p in WEB.joinpath(folder).iterdir() if p.is_file())


def digest(path: Path) -> str:
    content = path.read_bytes()
    if path.suffix.lower() in TEXT:
        content = content.replace(b"\r\n", b"\n")  # same hash on Windows, macOS and Linux
    return hashlib.sha256(content).hexdigest()


def main() -> None:
    entries = {p.relative_to(WEB).as_posix(): digest(p) for p in shipped()}
    (WEB / "asset-manifest.json").write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Updated hashes for {len(entries)} local assets.")


if __name__ == "__main__":
    main()
