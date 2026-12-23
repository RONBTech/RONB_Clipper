"""Claude Code and Codex, run on this computer as the AI: no key, they use the plan their owner is signed in to.

Used for everything a saved AI key can do: finding clips, live judging, titles, captions (through ai.py) and the editor's
AI chat (editor_ai.py). Each question starts the program once, hands it the words and reads the answer. It gets no tools,
none of the person's own connections and an empty folder, so it can only answer."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import halt, media

WAIT = 420  # seconds one answer may take
DEFAULT = "default"  # "whatever the program itself is set to"
# Sonnet comes first: finding clips asks many questions, and it is quick and easy on the plan's limits.
MODELS = {
    "claude-code": [("sonnet", "Sonnet"), ("haiku", "Haiku"), ("opus", "Opus"), (DEFAULT, "The one Claude Code is set to")],
    "codex": [(DEFAULT, "The one Codex is set to")],
}
NAMES = {"claude-code": "Claude Code", "codex": "Codex"}


class ProgramError(RuntimeError):
    """Why the program gave no answer, in words for the person."""


# ---------------------------------------------------------------- where they are
def _places() -> list:
    """Folders a terminal knows and an app opened from a menu often does not."""
    home = Path.home()
    places = [home / ".local/bin", home / ".claude/local", Path("/usr/local/bin"), Path("/opt/homebrew/bin")]
    places += [home / ".npm-global/bin", home / ".bun/bin", *sorted((home / ".nvm/versions/node").glob("*/bin"), reverse=True)]
    if os.environ.get("APPDATA"):
        places.append(Path(os.environ["APPDATA"]) / "npm")
    return places


def _look(name: str) -> str:
    names = [name + ".exe", name + ".cmd"] if os.name == "nt" else [name]
    return shutil.which(name) or next((str(p / n) for p in _places() for n in names if (p / n).is_file()), "")


def _newest(places: list) -> str:
    """The newest of the copies other apps keep: (folder, where to look inside it) for each place."""
    copies = [f for folder, patterns in places if folder.is_dir() for x in patterns for f in folder.glob(x) if f.is_file()]
    return str(max(copies, key=lambda f: f.stat().st_mtime)) if copies else ""


def _extensions(inside: str) -> list:
    """The same, for the add-ons of VS Code and the editors made from it."""
    return [(Path.home() / editor / "extensions", [inside, inside + ".exe"]) for editor in (".vscode", ".cursor", ".windsurf")]


def find_claude() -> str:
    """The claude program. Someone who only has the Claude desktop app, or its add-on for VS Code, has no `claude` command
    at all: those keep their own copy in their own folder. On a Mac that copy is itself packed as an app."""
    found = _look("claude")
    if found:
        return found
    roots = [Path.home() / ".config/Claude/claude-code", Path.home() / "Library/Application Support/Claude/claude-code"]
    if os.environ.get("APPDATA"):
        roots.append(Path(os.environ["APPDATA"]) / "Claude/claude-code")
    names = ("claude", "claude.exe", "claude.app/Contents/MacOS/claude")
    apps = [(r, [f"{depth}/{n}" for depth in ("*", "*/*") for n in names]) for r in roots]
    return _newest(apps) or _newest(_extensions("anthropic.claude-code-*/resources/native-binary/claude"))


def find_codex() -> str:
    """The codex program, or the copy inside the Codex app or its add-on for VS Code."""
    apps = [(Path(root) / "Codex.app/Contents/Resources", ["codex"]) for root in ("/Applications", Path.home() / "Applications")]
    return _look("codex") or _newest(apps) or _newest(_extensions("openai.chatgpt-*/bin/*/codex"))


def find(which: str) -> str:
    return {"claude-code": find_claude, "codex": find_codex}[which]()


# ---------------------------------------------------------------- asking
def _env(program: str) -> dict:
    """An ordinary environment, without the app's own libraries or settings. The program's own folder is added to the
    places to look in: Codex is started by Node, which usually sits next to it."""
    hidden = ("LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH")
    env = {k: v for k, v in os.environ.items() if k not in hidden and not k.startswith("RONBCLIPS_")}
    env["PATH"] = os.pathsep.join(x for x in (env.get("PATH", ""), str(Path(program).parent)) if x)
    return env


def _sign_in(which: str, program: str) -> str:
    """The line that signs in, for a terminal. A copy kept by another app has no short name, so its whole path is given."""
    name = {"claude-code": "claude", "codex": "codex"}[which]
    start = name if shutil.which(name) else ("& " if os.name == "nt" else "") + f'"{program}"'
    return start + {"claude-code": " auth login", "codex": " login"}[which]


def _why(which: str, program: str, said: str) -> ProgramError:
    who = NAMES[which]
    said = re.sub(r"\s+", " ", said).strip()[-300:]
    low = said.lower()
    if any(x in low for x in ("/login", "log in", "not logged in", "sign in", "oauth", "401", "unauthorized", "invalid api key")):
        return ProgramError(
            f"{who} is not signed in on this computer. Run this once in a terminal, then try again: {_sign_in(which, program)}"
        )
    if "limit" in low:
        return ProgramError(f"{who} has reached the limit of your plan. It said: {said}")
    return ProgramError(f"{who} could not answer. Open it once and check that it works. It said: {said or 'nothing'}")


def _run(command: list, prompt: str, folder: str, who: str, timeout: float | None):
    try:
        return halt.run(
            command,
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout or WAIT,
            env=_env(command[0]),
            cwd=folder,
            creationflags=media.NO_WINDOW,
        )
    except subprocess.TimeoutExpired as error:
        raise ProgramError(f"{who} took too long to answer.") from error
    except OSError as error:
        raise ProgramError(f"{who} could not be started.") from error


def _result(text: str) -> dict:
    """The last "result" among the JSON Claude Code prints: one object, or one on each line."""
    found: dict = {}
    for line in (text or "").splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        for x in item if isinstance(item, list) else [item]:
            if isinstance(x, dict) and "result" in x and x.get("type", "result") == "result":
                found = x
    return found


def _ask_claude(program, model, prompt, system, image, timeout):
    command = [program, "-p", "--output-format", "stream-json" if image else "json", "--tools", "", "--strict-mcp-config"]
    command += ["--no-session-persistence", "--setting-sources", "", "--system-prompt", system]
    if image:
        command += ["--verbose", "--input-format", "stream-json"]
        picture = {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(image).decode()}
        content = [{"type": "image", "source": picture}, {"type": "text", "text": prompt}]
        prompt = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"
    if model:
        command += ["--model", model]
    with tempfile.TemporaryDirectory() as folder:
        done = _run(command, prompt, folder, NAMES["claude-code"], timeout)
    out = _result(done.stdout)
    if done.returncode or out.get("is_error") or not out:
        raise _why("claude-code", program, str(out.get("result") or done.stderr or done.stdout or ""))
    u = out.get("usage") or {}
    sent = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return str(out["result"] or ""), sent, int(u.get("output_tokens") or 0)


def _ask_codex(program, model, prompt, system, image, timeout):
    """Codex does not say in a dependable way how many tokens it took, so those are left at 0."""
    with tempfile.TemporaryDirectory() as folder:
        last = Path(folder) / "answer.txt"
        command = [program, "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--output-last-message", str(last)]
        if model:
            command += ["--model", model]
        if image:
            picture = Path(folder) / "picture.jpg"
            picture.write_bytes(image)
            command.append(f"--image={picture}")
        done = _run([*command, "-"], f"{system}\n\n{prompt}", folder, NAMES["codex"], timeout)
        if done.returncode:
            raise _why("codex", program, done.stderr or done.stdout or "")
        said = last.read_text(encoding="utf-8", errors="replace") if last.is_file() else done.stdout
    return said, 0, 0


def ask(which: str, model: str, prompt: str, system: str, image: bytes | None = None, timeout: float | None = None) -> tuple[str, int, int]:
    """One question: (the answer as text, tokens in, tokens out). Raises ProgramError with a reason a person can act on."""
    program = find(which)
    if not program:
        raise ProgramError(f"{NAMES[which]} wasn't found on this computer.")
    how = {"claude-code": _ask_claude, "codex": _ask_codex}[which]
    return how(program, "" if model == DEFAULT else model, prompt, system, image, timeout)
