"""The built-in MCP server that Codex and Claude Code use: who may use it, what it offers, and that each tool does what
it says. Nothing outside this machine is contacted."""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["RONBCLIPS_DATA"] = tempfile.mkdtemp(prefix="pc-mcp-")
os.environ["CODEX_HOME"] = tempfile.mkdtemp(prefix="pc-codex-")
os.environ.update(
    DATABASE_URL=os.environ.get("RONBCLIPS_TEST_DATABASE_URL", ""),
    RONBCLIPS_ACCOUNTS="0",
    RONBCLIPS_PORT="8765",
    RONBCLIPS_PUBLIC_URL="http://127.0.0.1:8765",
)
sys.path.insert(0, ".")
from fastapi.testclient import TestClient  # noqa: E402

from studio import auth, config, ctx, db, jobs, mcp, server  # noqa: E402

db.init()
fails = []
BASE = "http://127.0.0.1:8765"
c = TestClient(server.app, base_url=BASE, follow_redirects=False, client=("127.0.0.1", 5000))


def check(name, got, want=True):
    ok = want(got) if callable(want) else got == want
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    ok or fails.append(name)


def ask(method, params=None, key=None, **extra):
    body = {"jsonrpc": "2.0", "id": 7, "method": method, **({"params": params} if params is not None else {})}
    return c.post("/mcp", json=body, headers={"Authorization": f"Bearer {key if key is not None else mcp.key()}", **extra})


def tool(name, **args):
    r = ask("tools/call", {"name": name, "arguments": args}).json()["result"]
    return json.loads(r["content"][0]["text"]), r["isError"]


# ---- who may use it
check("it is off until somebody turns it on", (ask("ping").status_code, c.get("/api/assistant").json()["on"]), (403, False))
check("a key is not made by asking", mcp.key(), "")
page = c.put("/api/assistant", json={"on": True}).json()
check("turning it on makes a key", (page["on"], len(page["key"]) > 30, page["address"]), (True, True, BASE + "/mcp"))
check("the key's file is private", oct((config.DATA_DIR / "assistants.json").stat().st_mode)[-3:] if os.name != "nt" else "600", "600")
check("no key is refused", c.post("/mcp", json={}).status_code, 401)
check("a wrong key is refused", ask("ping", key="x" * 40).status_code, 401)
check(
    "a strange key does not break it",
    c.post("/mcp", json={}, headers={"Authorization": "Bearer \u00e9".encode("latin-1")}).status_code,
    401,
)
check("the right key is let in", ask("ping").json(), {"jsonrpc": "2.0", "id": 7, "result": {}})
check("a website cannot use it, even with the key", ask("ping", Origin="https://evil.example").status_code, 403)
check("nor under a made-up name", ask("ping", Host="evil.example").status_code, 403)
config.DESKTOP_TOKEN = "desk"
check("in the desktop app its own key is enough", ask("ping").status_code, 200)
check("which opens nothing else", c.get("/api/jobs", headers={"Authorization": f"Bearer {mcp.key()}"}).status_code, 403)
check(
    "nor anything that only starts the same", c.get("/mcp/../api/jobs", headers={"Authorization": f"Bearer {mcp.key()}"}).status_code, 403
)
config.DESKTOP_TOKEN = ""

# ---- the language
hello = ask("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "codex-mcp-client"}}).json()["result"]
check("it says hello in the version asked for", (hello["protocolVersion"], hello["serverInfo"]["name"]), ("2025-06-18", "ronb-clips"))
check(
    "and in its own newest for one it does not know",
    ask("initialize", {"protocolVersion": "1999"}).json()["result"]["protocolVersion"],
    mcp.VERSIONS[0],
)
check("the settings page shows who used it", c.get("/api/assistant").json()["seen"], lambda n: n in ("codex-mcp-client", "An assistant"))
check(
    "a notice gets no answer",
    c.post(
        "/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers={"Authorization": f"Bearer {mcp.key()}"}
    ).status_code,
    202,
)
check("no stream is offered", c.get("/mcp").status_code, 405)
check("junk is explained", c.post("/mcp", content=b"{", headers={"Authorization": f"Bearer {mcp.key()}"}).status_code, 400)
check("a method it does not have is explained", ask("resources/list").json()["error"]["code"], -32601)
check("a tool it does not have is explained", ask("tools/call", {"name": "delete_everything"}).json()["error"]["code"], -32602)
many = c.post("/mcp", json=[{"jsonrpc": "2.0", "id": 1, "method": "ping"}, 5], headers={"Authorization": f"Bearer {mcp.key()}"}).json()
check("several at once are answered one by one", [m.get("id") for m in many], [1, None])
tools = ask("tools/list").json()["result"]["tools"]
check("every tool says what it does and takes", all(t["description"] and t["inputSchema"]["type"] == "object" for t in tools))
check(
    "none of them posts, deletes or reads settings",
    [t["name"] for t in tools if any(x in t["name"] for x in ("post", "delete", "remove", "key", "setting", "account"))],
    [],
)

# ---- the tools
check(
    "what it can do", tool("app_status"), lambda r: not r[1] and r[0]["languages"][1]["id"] == "ne" and "bounce" in r[0]["caption_styles"]
)
check("no videos yet", tool("list_videos"), ({"videos": []}, False))
check("neither a link nor a file", tool("add_video"), lambda r: r[1] and "either" in r[0]["error"])
check("a site that is not allowed", tool("add_video", link="https://evil.example/v"), lambda r: r[1] and "YouTube" in r[0]["error"])
check("a file that is not a video", tool("add_video", file=os.path.abspath(__file__)), lambda r: r[1] and "video file" in r[0]["error"])
check("a path that is not whole", tool("add_video", file="talk.mp4"), lambda r: r[1] and "full path" in r[0]["error"])
check("something it does not take", tool("list_videos", secret=1), lambda r: r[1] and "secret" in r[0]["error"])
check("a video that is not there", tool("get_video", video_id="nope"), lambda r: r[1])
check("one outside the app's own list", tool("get_video", video_id="../../etc/passwd"), lambda r: r[1])

mcp.common.job_slots = lambda: None  # ffmpeg is not needed here
video = Path(tempfile.mkdtemp()) / "talk.mp4"
video.write_bytes(b"not really")
got, wrong = tool("add_video", file=str(video), language="ne")
check("a video file is added, in its language", (wrong, got.get("status"), got.get("language")), (False, "queued", "ne"))
check(
    "a language that is not set up is explained",
    tool("add_video", file=str(video), language="hi"),
    lambda r: r[1] and "set up" in r[0]["error"],
)
vid = got["video_id"]
with ctx.as_user(auth.local_user().id):
    job = jobs.get(vid)
assert job is not None
check("the person's own file is left where it was", (video.is_file(), Path(job["source"]["path"]) != video), (True, True))
check("the assistant chooses the clips", job["options"]["pick"], "me")
check("the transcript is not ready yet", tool("read_transcript", video_id=vid), lambda r: r[1] and "isn't ready" in r[0]["error"])
check("so there are no clips to make yet", tool("make_clips", video_id=vid, clips=[{"start": 1, "end": 9}]), lambda r: r[1])
job.update(status="done", duration=60.0, title="Talk", uploader="", lang="ne", width=1280, height=720)
jobs.write_words(job, [{"w": f"शब्द{i}", "s": i, "e": i + 0.8} for i in range(60)])
lines, wrong = tool("read_transcript", video_id=vid, from_seconds=10, to_seconds=20)
check("the transcript has times", (wrong, lines["lines"][0][:6]), (False, "[10.0-"))
check(
    "only the part asked for", "शब्द9 " in json.dumps(lines, ensure_ascii=False) or "शब्द20" in json.dumps(lines, ensure_ascii=False), False
)
made, wrong = tool("make_clips", video_id=vid, clips=[{"start": 5, "end": 25, "title": "One"}, {"start": 1, "end": 2}, "x"])
check("good clips are made and bad ones explained", (wrong, made["being_made"], len(made["problems"])), (False, ["clip01"], 2))
check(
    "a clip being made cannot be changed yet",
    tool("edit_clip", video_id=vid, clip_id="clip01", start=6),
    lambda r: r[1] and "still being made" in r[0]["error"],
)
clip = job["clips"][0]
clip.update(status="done", file="clip01.mp4")
check(
    "a finished clip says where its file is",
    tool("get_video", video_id=vid),
    lambda r: r[0]["clips"][0]["file"].endswith("clip01.mp4") and not r[0]["still_working"],
)
check(
    "its title changes without making it again",
    tool("edit_clip", video_id=vid, clip_id="clip01", title="Two"),
    lambda r: (r[0]["title"], r[0]["status"]) == ("Two", "done"),
)
caps, _ = tool("read_captions", video_id=vid, clip_id="clip01")
check("captions are read in Roman letters", caps["lines"][0]["text"], lambda t: t.isascii())
check(
    "captions are corrected",
    tool("set_captions", video_id=vid, clip_id="clip01", lines=[{"start": 5, "end": 8, "text": "Ramro"}]),
    lambda r: r[0]["status"] == "queued",
)
clip["status"] = "done"
check("captions with no times are explained", tool("set_captions", video_id=vid, clip_id="clip01", lines=[{"text": "x"}]), lambda r: r[1])
check("a clip that is not there", tool("read_captions", video_id=vid, clip_id="clip09"), lambda r: r[1])

# ---- connecting Codex
toml = Path(os.environ["CODEX_HOME"]) / "config.toml"
toml.write_text(
    'model = "x"\n\n[mcp_servers.ronb-clips]\nurl = "old"\n\n[mcp_servers.ronb-clips.env]\nA = "1"\n\n[mcp_servers.other]\nurl = "keep"\n'
)
check("Codex is connected", c.post("/api/assistant/connect/codex", json={}).status_code, 200)
import tomllib  # noqa: E402

wrote = tomllib.loads(toml.read_text())
check("its other settings stay", (wrote["model"], wrote["mcp_servers"]["other"]["url"]), ("x", "keep"))
check("the old entry is replaced", wrote["mcp_servers"]["ronb-clips"]["http_headers"], {"Authorization": f"Bearer {mcp.key()}"})
check("and the file as it was is kept beside it", (toml.parent / "config.toml.before-ronb-clips").is_file())
c.post("/api/assistant/connect/codex", json={})
check("connecting twice leaves one entry", toml.read_text().count("[mcp_servers.ronb-clips]"), 1)

# which ones are connected, and turning each off again
state = c.get("/api/assistant").json()
check("Codex shows as connected, Claude Code does not yet", (state["codex_on"], state["claude_on"]), (True, False))
claude_dir = Path(tempfile.mkdtemp(prefix="pc-claude-"))
os.environ["CLAUDE_CONFIG_DIR"] = str(claude_dir)
(claude_dir / ".claude.json").write_text(
    json.dumps({"mcpServers": {"ronb-clips": {"type": "http", "headers": {"Authorization": f"Bearer {mcp.key()}"}}}})
)
check("Claude Code shows as connected with the current key", c.get("/api/assistant").json()["claude_on"], True)
(claude_dir / ".claude.json").write_text(
    json.dumps({"mcpServers": {"ronb-clips": {"type": "http", "headers": {"Authorization": "Bearer an-older-key"}}}})
)
check("an entry with an older key does not count", c.get("/api/assistant").json()["claude_on"], False)
(claude_dir / ".claude.json").write_text(
    json.dumps({"mcpServers": {"ronb-clips": {"type": "http", "headers": {"Authorization": f"Bearer {mcp.key()}"}}}})
)
fake = claude_dir / "claude"
fake.write_text(f'#!/bin/sh\necho \'{{"mcpServers": {{}}}}\' > "{claude_dir}/.claude.json"\n')
fake.chmod(0o755)
mcp._find_claude = lambda: str(fake)
check("Claude Code can be turned off", c.delete("/api/assistant/connect/claude").status_code, 200)
check("...and then shows as not connected", c.get("/api/assistant").json()["claude_on"], False)
check("Codex can be turned off", c.delete("/api/assistant/connect/codex").status_code, 200)
after = tomllib.loads(toml.read_text())
check(
    "...its own entry goes, the rest stays",
    ("ronb-clips" in after["mcp_servers"], after["mcp_servers"]["other"]["url"], after["model"]),
    (False, "keep", "x"),
)
check("...and it shows as not connected", c.get("/api/assistant").json()["codex_on"], False)
check("an unknown assistant is a 404", c.delete("/api/assistant/connect/other").status_code, 404)
c.post("/api/assistant/connect/codex", json={})
mcp._find_claude = lambda: ""
check("turning off a missing Claude Code is explained", c.delete("/api/assistant/connect/claude").status_code, 400)
mcp._find_claude = lambda: ""
check("a missing Claude Code is explained", c.post("/api/assistant/connect/claude", json={}).status_code, 400)

old = mcp.key()
c.put("/api/assistant", json={"on": False})
check("turning it off shuts it", (ask("ping", key=old).status_code, mcp.key()), (403, ""))
c.put("/api/assistant", json={"on": True})
check("turning it on again makes a new key", (mcp.key() != old, ask("ping", key=old).status_code), (True, 401))

print("\n" + ("ALL PASSED" if not fails else f"{len(fails)} failed"))
sys.exit(1 if fails else 0)
