/* Settings, Assistants: connect Codex or Claude Code, so clips can be asked for there and get made here. */
import {useEffect, useState} from "react";
import {Badge} from "@astryxdesign/core/Badge";
import {Button} from "@astryxdesign/core/Button";
import {Card} from "@astryxdesign/core/Card";
import {Heading} from "@astryxdesign/core/Heading";
import {Switch} from "@astryxdesign/core/Switch";
import {HStack} from "@astryxdesign/core/HStack";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp, send, api} from "./store";
import {ago} from "./api";
import {Command} from "./Command";

const NAMES: Record<string, string> = {"claude-code": "Claude Code", "codex-mcp-client": "Codex"};
const ASK = [
  "Use RONB Clips to make 5 clips from this video: (paste a link)",
  "Add my video podcast.mp4 from the Videos folder to RONB Clips. It's in Nepali. Find the funniest parts.",
  "Make the second clip 10 seconds shorter and give it a better title.",
];

export function AssistantsTab() {
  const app = useApp();
  const [a, setA] = useState<any>(null);
  const load = () => api("/api/assistant").then(setA).catch(e => app.say(e.message, "bad"));
  useEffect(() => { load(); const t = setInterval(() => api("/api/assistant").then(setA).catch(() => {}), 10000); return () => clearInterval(t); /* eslint-disable-next-line */ }, []);
  if (!a) return <Text color="secondary">Loading…</Text>;
  const turn = async (on: boolean) => { try { setA(await send("/api/assistant", {on}, "PUT")); } catch (e: any) { app.say(e.message, "bad"); } };
  /* One switch per assistant: on connects it (the same as the command below), off removes RONB Clips from it. */
  const flip = async (which: string, name: string, on: boolean) => {
    try {
      if (on) { await send(`/api/assistant/connect/${which}`); app.say(`${name} is connected. Open it again to start.`, "ok"); }
      else { await send(`/api/assistant/connect/${which}`, undefined, "DELETE"); app.say(`${name} is disconnected.`, "ok"); }
    } catch (e: any) { app.say(e.message, "bad"); }
    await load();
  };
  const row = (which: string, name: string, connected: boolean, found: boolean, seen: string) => (
    <HStack key={which} gap={3} align="center" justify="between" wrap="wrap">
      <VStack gap={1}>
        <HStack gap={2} align="center"><Heading level={3}>{name}</Heading>{connected ? <Badge variant="success" label="Connected" /> : <Badge variant="neutral" label="Not connected" />}</HStack>
        <Text color="secondary" size="sm">{seen || (connected ? "Ready. Open it again if it was already running." : found ? "Not connected yet. Turn the switch on." : `${name} wasn't found on this computer. Connect it by hand below.`)}</Text>
      </VStack>
      <Switch label={`${name} connection`} isLabelHidden value={connected} isDisabled={!connected && !found} disabledMessage={`${name} wasn't found on this computer.`} changeAction={v => flip(which, name, v)} />
    </HStack>
  );
  const used = (who: string) => a.seen === who && a.seen_at > 0 ? `Used ${ago(a.seen_at)}.` : "";
  const hide = (t: string) => t.replace(a.key, "••••••••");
  return (
    <VStack gap={4}>
      <Card padding={5}><VStack gap={4}>
        <VStack gap={1}><Heading level={2}>Codex and Claude Code</Heading><Text color="secondary">Ask Codex or Claude Code for clips in your own words. They read what is said, choose the moments and write the titles. The clips get made here. You don't need an AI key: they use the plan you already have with them. If you have no AI key, the clips you make inside RONB Clips are picked by them too. <a className="inline-link" href="/settings/ai" onClick={e => { e.preventDefault(); app.go("settings", "ai"); }}>Choose which AI</a>.</Text></VStack>
        <HStack gap={3} align="center" wrap="wrap">
          {a.on ? <Badge variant="success" label="On" /> : <Badge variant="neutral" label="Off" />}
          {a.on && a.seen_at > 0 && <Text color="secondary" size="sm">{NAMES[a.seen] || a.seen} used it {ago(a.seen_at)}</Text>}
          {a.on ? <Button label="Turn off" size="sm" variant="ghost" clickAction={async () => { if (await app.confirm("Turn assistants off?", "Codex and Claude Code can't use RONB Clips any more. If you turn it on again, connect them again.", "Turn off", true)) await turn(false); }} />
            : <Button label="Turn on" variant="primary" clickAction={() => turn(true)} />}
        </HStack>
        <Text color="secondary" size="sm">They can add videos, read what is said in them, and make or change clips. They can't post or delete anything, or see your keys and accounts. What is said in a video you ask about is sent to OpenAI or Anthropic, like anything else you show them.</Text>
      </VStack></Card>
      {a.on && <>
        <Card padding={5}><VStack gap={4}>
          <Heading level={2}>Connected assistants</Heading>
          {row("claude", "Claude Code", a.claude_on, a.has_claude, used("claude-code"))}
          {row("codex", "Codex", a.codex_on, a.has_codex, used("codex-mcp-client"))}
        </VStack></Card>
        <Card padding={5}><VStack gap={3}>
          <Heading level={3}>Connect Claude Code by hand</Heading>
          <Text color="secondary" size="sm">Run this once in a terminal. If it says "claude: command not found", turn the Claude Code switch above on (it finds the copy inside the Claude app), or install Claude Code first from claude.com/claude-code.</Text>
          <Command text={a.claude} shown={hide(a.claude)} />
        </VStack></Card>
        <Card padding={5}><VStack gap={3}>
          <Heading level={3}>Connect Codex by hand</Heading>
          <Text color="secondary" size="sm">Paste this at the end of the file {a.codex_file}</Text>
          <Command text={a.codex} shown={hide(a.codex)} />
        </VStack></Card>
        <Card padding={5}><VStack gap={3}>
          <Heading level={3}>Ask for clips</Heading>
          <Text color="secondary">Keep RONB Clips open, start Claude Code or Codex, and ask for something like:</Text>
          <VStack gap={2}>{ASK.map(x => <Command key={x} text={x} />)}</VStack>
        </VStack></Card>
      </>}
    </VStack>
  );
}
