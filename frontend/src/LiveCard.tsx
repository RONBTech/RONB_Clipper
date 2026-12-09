import {Badge} from "@astryxdesign/core/Badge";
import {Button} from "@astryxdesign/core/Button";
import {Card} from "@astryxdesign/core/Card";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {Selector} from "@astryxdesign/core/Selector";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp, send} from "./store";
import {Ic} from "./Ic";
import {useActions} from "./actions";
import {ClipGrid} from "./Jobs";
import {fmt} from "./api";

const EVERY = [[1, "1 minute"], [2, "2 minutes"], [3, "3 minutes"], [5, "5 minutes"], [10, "10 minutes"]];

function Spark({vals, lo, hi}: {vals: number[]; lo: number; hi: number}) {
  return <div className="spark">{vals.map((v, i) => <i key={i} style={{height: `${Math.max(4, Math.min(100, (v - lo) / (hi - lo) * 100))}%`}} />)}</div>;
}
const Stat = ({v, l}: {v: React.ReactNode; l: string}) => <VStack gap={0}><Text size="xl" weight="semibold" hasTabularNumbers>{v}</Text><Text color="secondary" size="sm">{l}</Text></VStack>;

/* A recording that is running right now: numbers, loudness, what the AI decided, and the clips made so far. */
export function LiveCard({j}: {j: any}) {
  const app = useApp(), act = useActions();
  const L = j.live || {elapsed: 0, lines: [], level: [], chat: null, checks: 0, buffer_sec: 0, pending_clips: 0};
  const every = L.every_min ?? 3;
  const setEvery = async (v: string | null) => {
    if (!j.creator) return app.say("This recording isn't filed under a creator.", "bad");
    try { await send(`/api/creators/${j.creator}`, {name: app.creators.find(c => c.id === j.creator)?.name, ai_every_min: Number(v)}, "PUT"); app.say(`AI checks every ${v} min`, "ok"); app.tick(); } catch (e: any) { app.say(e.message, "bad"); }
  };
  return (
    <VStack gap={4}>
      <Card padding={5}>
        <VStack gap={4}>
          <HStack justify="between" align="start" wrap="wrap" gap={3}>
            <VStack gap={1}><Badge variant="error" label="Live" /><Heading level={3} maxLines={2}>{j.title || j.source.name}</Heading><Text color="secondary" size="sm">{j.uploader}{j.uploader ? " · " : ""}{j.stage}</Text></VStack>
            <HStack gap={2}>
              <Button label="Clip last 30s" variant="primary" icon={<Ic n="scissors" />} clickAction={async () => { await send(`/api/live/${j.id}/clip`, {seconds: 30}); app.say("Clipping the last 30 seconds…", "ok"); }} />
              <Button label="Last 60s" clickAction={async () => { await send(`/api/live/${j.id}/clip`, {seconds: 60}); app.say("Clipping the last 60 seconds…", "ok"); }} />
              <Button label="Stop" variant="destructive" icon={<Ic n="stop" />} onClick={() => act.stopLive(j.id)} />
            </HStack>
          </HStack>
          <HStack gap={8} wrap="wrap" align="end">
            <Stat v={fmt(L.elapsed)} l="Recorded" />
            <Stat v={`${Math.round(L.buffer_sec / 60)} min`} l="Kept in buffer" />
            <VStack gap={0}>
              <Selector label="AI checks every" variant="ghost" value={String(every)} options={EVERY.map(([k, l]) => ({value: String(k), label: String(l)}))} onChange={setEvery} width={150} />
              <Text color="secondary" size="sm">{L.every_min === 0 ? (L.auto?.warming ? "AI checks: learning the stream" : L.auto?.waiting ? "AI checks: jump spotted, checking soon" : `AI checks on jumps · ${L.auto?.spikes || 0} so far`) : "AI checks every"}</Text>
            </VStack>
            <Stat v={L.checks} l={`AI calls${L.skipped ? ` · ${L.skipped} skipped` : ""}${L.rejected ? ` · ${L.rejected} turned down` : ""}`} />
            <Stat v={j.clips.length} l="Clips so far" />
            {L.pending_clips ? <Stat v={L.pending_clips} l="Hand clip being prepared" /> : null}
          </HStack>
          <div className="meters">
            <Card variant="muted" padding={3}><VStack gap={2}><Text size="sm" weight="semibold">Loudness, last minute</Text><Spark vals={L.level} lo={-55} hi={-8} /></VStack></Card>
            {L.chat && <Card variant="muted" padding={3}><VStack gap={2}><Text size="sm" weight="semibold">Chat messages per second</Text><Spark vals={L.chat} lo={0} hi={Math.max(4, ...L.chat)} /></VStack></Card>}
            <Card variant="muted" padding={3}><VStack gap={1}><Text size="sm" weight="semibold">Latest AI decisions</Text>
              {(L.verdicts || []).length ? L.verdicts.slice(0, 4).map((v: any, i: number) => <Text key={i} size="sm">{fmt(v.t)} · {v.transcript != null ? "words " + v.transcript : ""}{v.reaction != null ? " · reaction " + v.reaction : ""} · <Text color="secondary" size="sm">{v.result}</Text></Text>) : <Text color="secondary" size="sm">First check soon…</Text>}</VStack></Card>
            <Card variant="muted" padding={3}><VStack gap={1}><Text size="sm" weight="semibold">What was just said</Text>
              {L.lines.length ? L.lines.slice(-4).map((t: string, i: number) => <Text key={i} size="sm" color={i === L.lines.length - 1 ? "primary" : "secondary"}>{t}</Text>) : <Text color="secondary" size="sm">Listening…</Text>}</VStack></Card>
          </div>
          {j.error && <Text color="secondary">{j.error}</Text>}
        </VStack>
      </Card>
      {j.clips.length > 0 && <ClipGrid j={j} clips={[...j.clips].reverse()} />}
    </VStack>
  );
}
