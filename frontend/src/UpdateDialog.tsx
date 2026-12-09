import {Dialog, DialogHeader} from "@astryxdesign/core/Dialog";
import {Button} from "@astryxdesign/core/Button";
import {Text} from "@astryxdesign/core/Text";
import {Heading} from "@astryxdesign/core/Heading";
import {Code} from "@astryxdesign/core/Code";
import {HStack} from "@astryxdesign/core/HStack";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp} from "./store";
import {Ic} from "./Ic";

const AI_PROMPT = "Update this RONB Clips folder to the latest version from GitHub (git pull), keep my .env and data folder as they are, install any new requirements, and restart RONB Clips. Read AGENTS.md first: if this folder's path is long or inside a temporary or assistant workspace, ask me before moving it to a short folder like C:\\ronbclips, and never delete anything without asking.";

/* How to update: shown from the "new version" banner. */
export function UpdateDialog() {
  const app = useApp();
  const up = app.status.update;
  if (!app.updateOpen || !up) return null;
  const copy = async (t: string) => { await navigator.clipboard.writeText(t); app.say("Copied", "ok"); };
  const cmd = (label: string, text: string) => (
    <VStack gap={1}><Heading level={3}>{label}</Heading>
      <HStack gap={2} align="center"><Code>{text}</Code><Button label="Copy" size="sm" icon={<Ic n="copy" />} onClick={() => copy(text)} /></HStack></VStack>
  );
  const later = () => { try { localStorage.setItem("ronbclips_update_seen", up.latest); } catch { /* no storage */ } app.closeUpdate(); app.refreshStatus(); };
  return (
    <Dialog isOpen width={560} onOpenChange={o => { if (!o) app.closeUpdate(); }}>
      <DialogHeader title={up.restart ? "The new version is ready" : "A new version of RONB Clips is out"} onOpenChange={o => { if (!o) app.closeUpdate(); }} />
      <VStack gap={4} padding={4}>
        <Text color="secondary">
          {up.restart ? "The new files are already in the RONB Clips folder. Close RONB Clips and start it again to use them."
            : `You're on ${up.current}. ${up.behind ? `${up.behind} update${up.behind === 1 ? " has" : "s have"} been added since.` : "Newer changes have been added since."}`} Your settings, keys and clips stay as they are.
        </Text>
        {up.notes?.length ? <VStack gap={1}>{up.notes.map((n: any, i: number) => <Text key={i}>{n.title} <Text color="secondary" size="sm">{n.date}</Text></Text>)}</VStack> : null}
        {!up.restart && cmd("Ask your AI coding assistant (Claude, Cursor, Copilot...)", AI_PROMPT)}
        {!up.restart && cmd("Or run it yourself, in the RONB Clips folder", "git pull && pip install -r requirements.txt")}
        <Text color="secondary" size="sm">{up.restart ? "" : "Then stop RONB Clips and start it again. With Docker, run git pull && docker compose up -d --build instead. "}
          <a href={up.url} target="_blank" rel="noopener">See every change on GitHub</a></Text>
        <HStack gap={2} justify="end"><Button label="Remind me next version" variant="ghost" onClick={later} /><Button label="Got it" variant="primary" onClick={app.closeUpdate} /></HStack>
      </VStack>
    </Dialog>
  );
}
