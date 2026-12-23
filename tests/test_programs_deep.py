"""Claude Code and Codex as the AI that finds clips: used without a key once connected, chosen under Settings, and explained
when they cannot answer. The programs are stand-ins; nothing is sent anywhere."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DATA = Path(tempfile.mkdtemp(prefix="ronbclips-programs-"))
HOME = Path(tempfile.mkdtemp(prefix="ronbclips-programs-home-"))
os.environ["RONBCLIPS_DATA"] = str(DATA)
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_FETCH_MODEL="0",
    RONBCLIPS_UPDATE_CHECK="0",
    RONBCLIPS_AI_PROVIDER="gemini",
    RONBCLIPS_AI_MODELS="",
    RONBCLIPS_AI_KEY="",
    RONBCLIPS_AI_KEY_FILE="",
    RONBCLIPS_AI_BASE_URL="",
    RONBCLIPS_PUBLIC_URL="http://127.0.0.1:8765",
    CLAUDE_CONFIG_DIR=str(HOME),
    CODEX_HOME=str(HOME),
    PYTHONIOENCODING="utf-8",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from studio import ai, auth, brain, config, ctx, db, editor_ai, mcp, programs, server, usage  # noqa: E402

db.init()
fails = []


def check(name, got, want=True):
    print(("PASS " if got == want else "FAIL ") + name + ("" if got == want else f"  (got {got!r}, wanted {want!r})"))
    if got != want:
        fails.append(name)


c = TestClient(server.app, base_url="http://127.0.0.1:8765", headers={"origin": "http://127.0.0.1:8765"})

# ---- where the programs are: a copy kept by another app counts too
home = Path(tempfile.mkdtemp(prefix="ronbclips-programs-places-"))
real_home, real_which = programs.Path.home, programs.shutil.which
programs.Path.home, programs.shutil.which = (lambda: home), (lambda name: None)
real_places, programs._places = programs._places, lambda: [home / ".local/bin"]


def put(where, at):
    f = home / where
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("")
    os.utime(f, (at, at))
    return str(f)


check("with no copy anywhere, nothing is found", (programs.find_claude(), programs.find("codex") in ("", "/Applications/Codex.app/Contents/Resources/codex")), ("", True))  # fmt: skip
addon = put(".vscode/extensions/anthropic.claude-code-2.1.314-x/resources/native-binary/claude", 50)
check("the add-on of VS Code has one", programs.find_claude(), addon)
put("Library/Application Support/Claude/claude-code/2.1.165/claude.app/Contents/MacOS/claude", 100)
newer = put("Library/Application Support/Claude/claude-code/2.1.295/9d64/claude.app/Contents/MacOS/claude", 200)
check("the Claude app on a Mac has one, and the newest counts", programs.find_claude(), newer)
newest = put(".config/Claude/claude-code/2.1.355/e0e4/claude", 300)
check("the Claude app on Linux has one", programs.find_claude(), newest)
command_itself = put(".local/bin/" + ("claude.exe" if os.name == "nt" else "claude"), 1)
check("an ordinary install comes first", programs.find_claude(), command_itself)
put(".vscode/extensions/openai.chatgpt-26.1021.1-x/bin/macos-aarch64/codex", 100)
codex_newer = put(".cursor/extensions/openai.chatgpt-26.1111.2-x/bin/macos-aarch64/codex", 200)
if not Path("/Applications/Codex.app").exists():
    check("Codex's add-on has one too", programs.find_codex(), codex_newer)
programs.Path.home, programs.shutil.which, programs._places = real_home, real_which, real_places

here = {"claude": "/x/claude", "codex": "/x/codex"}
programs.find_claude, programs.find_codex = (lambda: here["claude"]), (lambda: here["codex"])

# ---- a stand-in for running the program
MOMENT = {
    "start": 20,
    "end": 45,
    "score": 88,
    "hook": "NO WAY",
    "title": "It happened",
    "description": "d",
    "hashtags": ["a"],
    "reason": "r",
}
ran = []
reply = {"code": 0, "out": {"type": "result", "result": json.dumps({"items": [MOMENT]}), "usage": {"input_tokens": 2, "cache_creation_input_tokens": 900, "output_tokens": 40}}, "err": ""}  # fmt: skip


def fake_run(command, **kw):
    ran.append((command, kw))
    if "--output-last-message" in command and not reply["code"]:
        Path(command[command.index("--output-last-message") + 1]).write_text(json.dumps({"items": [MOMENT]}), encoding="utf-8")
    return subprocess.CompletedProcess(command, reply["code"], json.dumps(reply["out"]), reply["err"])


real_run = subprocess.run
programs.subprocess.run = fake_run

words = [{"s": i * 0.5, "e": i * 0.5 + 0.4, "w": f"word{i}" + ("." if i % 8 == 7 else "")} for i in range(240)]


def clips(trouble=None):
    return brain.find_clips(words, np.zeros(120, np.float32), 120.0, title="t", log=(trouble if trouble is not None else []).append)


# ---- nothing connected, no key: as before
check("with no key and nothing connected there is no AI", (config.ai_ready(), c.get("/api/ai").json()["active"]), (False, ""))
check("...but the page offers what is on this computer", [p["id"] for p in c.get("/api/ai").json()["programs"]], ["claude-code", "codex"])
check(
    "...and does not mix them up with the services that need a key",
    {"claude-code", "codex"} & {p["id"] for p in ai.public()["providers"]},
    set(),
)

# ---- connected under Settings, no key: it picks the clips
c.put("/api/assistant", json={"on": True})
(HOME / ".claude.json").write_text(json.dumps({"mcpServers": {"ronb-clips": {"headers": {"Authorization": f"Bearer {mcp.key()}"}}}}))
ai.look_again()
info = c.get("/api/ai").json()
check(
    "a connected Claude Code is the AI when there is no key",
    (info["ready"], info["active"], info["label"]),
    (True, "claude-code", "Claude Code"),
)
found, how = clips()
check("clips made in the app are found by it", ([x["title"] for x in found], how["model"]), (["It happened"], "sonnet"))
command, kw = ran[-1]
check(
    "it is asked without tools or the person's connections",
    (command[command.index("--tools") + 1], "--strict-mcp-config" in command),
    ("", True),
)
check("the words go in quietly, not on the command line", ("word10" in kw["input"], any("word10" in x for x in command)), (True, False))
check("the tokens are counted", ai.call("sonnet", "p", brain.SCHEMA)[1:], (902, 40))
check("...and shown under AI usage", c.get("/api/usage").json()["provider"], "Claude Code")
check("the settings page can test it", ai.test()["ok"])
check("the editor's chat does not list it twice", [p["id"] for p in editor_ai.options()["providers"]], ["claude", "codex"])

# ---- pictures
reply["out"]["result"] = "EVENT 8"
check("it can look at pictures", brain.look_at_clip(b"jpeg")[0], 8)
sent = json.loads(ran[-1][1]["input"])["message"]["content"]
check("...the picture comes first, then the question", [x["type"] for x in sent], ["image", "text"])

# ---- live streams wait a little longer, but not for ever
ai.see("p", b"jpeg", 45)
check("a live check gives it time to start", ran[-1][1]["timeout"], 75)

# ---- when it cannot answer
reply.update(code=1, out={"type": "result", "is_error": True, "result": "Invalid API key · Please run /login"})
trouble: list = []
with ctx.as_user(auth.local_user().id):
    found, how = clips(trouble)
check("signed out: the clips are picked by loudness", how["model"], None)
check("...and the reason is said in plain words", "not signed in" in trouble[0])
usage.forget_all()  # the pages look again every ten seconds
check("...on every page too", "not signed in" in c.get("/api/usage").json()["problem"])
check("...with the line that signs in", trouble[0].endswith("claude auth login") or trouble[0].endswith('"/x/claude" auth login'))
reply["out"]["result"] = "You've hit your limit · resets 3pm"
check("a used-up plan is said as it is", "resets 3pm" in str(programs._why("claude-code", "/x/claude", reply["out"]["result"])))


def slow(command, **kw):
    raise subprocess.TimeoutExpired(command, 1)


programs.subprocess.run = slow
try:
    ai.call("sonnet", "p", brain.SCHEMA)
    check("a slow answer is given up on", False)
except programs.ProgramError as error:
    check("a slow answer is given up on", "too long" in str(error))
programs.subprocess.run = fake_run
reply.update(code=0, out={"type": "result", "result": json.dumps({"items": [MOMENT]})})
with ctx.as_user(auth.local_user().id):
    clips()
    check("the notice goes when it answers again", ai.problem_text(), "")

# ---- choosing
check("a model can be chosen", c.post("/api/ai/use", json={"id": "claude-code", "model": "opus"}).json()["models"], ["opus"])
clips()
check("...and is asked", ran[-1][0][ran[-1][0].index("--model") + 1], "opus")
check("...a wrong name is refused", c.post("/api/ai/use", json={"id": "claude-code", "model": "a b;c"}).status_code, 404)
check("Codex can be chosen", c.post("/api/ai/use", json={"id": "codex"}).json()["label"], "Codex")
found, how = clips()
check("...and finds the clips", ([x["title"] for x in found], ran[-1][0][:2]), (["It happened"], ["/x/codex", "exec"]))
brain.look_at_clip(b"jpeg")
check("...and is handed pictures as a file", any(x.startswith("--image=") for x in ran[-1][0]))
info = c.put("/api/ai", json={"provider": "openai", "models": "m-1", "key": "sk-secret-secret-1", "id": "new"}).json()
check("a key that is added is used from then on", (info["label"], len(info["saved"])), ("OpenAI", 1))
check("a saved key wins over a connected program", ai.provider(), "openai")
check("switching back keeps the key", len(c.post("/api/ai/use", json={"id": "claude-code"}).json()["saved"]), 1)
check("...and the model chosen before", ai.models(), ["opus"])
check("they cannot be saved as a key", c.put("/api/ai", json={"provider": "codex", "models": "x"}).status_code, 400)

# ---- stopping
key_id = next(e["id"] for e in ai.saved() if e["provider"] == "openai")
c.delete(f"/api/ai/{key_id}")
c.delete("/api/ai/codex")
info = c.delete("/api/ai/claude-code").json()
check("it can be told to stop, and stays stopped while connected", (info["ready"], ai.current()["provider"]), (False, "gemini"))
c.post("/api/ai/use", json={"id": "claude-code"})
here["claude"] = ""
check("a program that was removed is no longer ready", ai.ready(), False)
check("...and cannot be chosen", c.post("/api/ai/use", json={"id": "claude-code"}).status_code, 404)
(DATA / "ai.json").unlink()
c.put("/api/assistant", json={"on": False})
check("turning assistants off ends it", ai.ready(), False)

programs.subprocess.run = real_run
print("\n" + ("ALL PASSED" if not fails else f"{len(fails)} failed"))
sys.exit(1 if fails else 0)
