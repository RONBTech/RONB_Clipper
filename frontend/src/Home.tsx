import {Badge} from "@astryxdesign/core/Badge";
import {Button} from "@astryxdesign/core/Button";
import {Card} from "@astryxdesign/core/Card";
import {EmptyState} from "@astryxdesign/core/EmptyState";
import {Heading} from "@astryxdesign/core/Heading";
import {HStack} from "@astryxdesign/core/HStack";
import {Table} from "@astryxdesign/core/Table";
import {Text} from "@astryxdesign/core/Text";
import {VStack} from "@astryxdesign/core/VStack";
import {useApp, send, api} from "./store";
import {Composer} from "./Composer";
import {BarChart} from "./Charts";
import {Ic} from "./Ic";
import {clock, fmtK} from "./api";

function Tile({icon, value, label}: {icon: string; value: React.ReactNode; label: React.ReactNode}) {
  return <Card padding={4}><VStack gap={2}><span className="tile-ic"><Ic n={icon} size={20} /></span><Text size="3xl" weight="bold" hasTabularNumbers>{value}</Text><Text color="secondary" size="sm">{label}</Text></VStack></Card>;
}

export function Home() {
  const app = useApp();
  const o = app.overview, ai = app.status.ai;
  const sum = (k: string) => o ? o.creators.reduce((a: number, r: any) => a + r[k], 0) : 0;
  const d14 = (k: string) => o ? (o.daily || []).reduce((a: number, d: any) => a + d[k], 0) : 0;
  const steps: [string, string, () => void][] = [];
  if (!app.creators.length) steps.push(["Add your first creator", "Give each streamer their own workspace, settings and folder.", app.openNewCreator]);
  if (!app.jobs.length) steps.push(["Make your first clips", "Paste a video link in the box above.", () => window.scrollTo(0, 0)]);
  if (!app.accounts.length) steps.push(["Connect a posting account", "YouTube, Instagram or TikTok, in one click.", () => app.go("settings", "apps")]);
  if (app.creators.length && !app.creators.some(c => c.auto_watch)) steps.push(["Turn on auto-record", "Record by itself whenever a creator goes live.", () => app.go("c:" + app.creators[0].id, "setup")]);
  const state = (r: any) => r.state === "recording" ? <Badge variant="error" label="Recording" /> : r.state === "waiting" ? <Badge variant="warning" label="Waiting for live" /> : <Badge variant="neutral" label="Idle" />;
  const pst = (p: any) => p.status === "posted" ? <Badge variant="success" label="Posted" /> : p.status === "failed" ? <Badge variant="error" label="Failed" /> : p.status === "posting" ? <Badge variant="warning" label="Posting now" /> : <Badge variant="warning" label={clock(p.due_at)} />;
  return (
    <VStack gap={6}>
      <section className="hero">
        <Heading level={2} type="display-2" weight="bold">What do you want to clip today?</Heading>
        <Text className="hero-sub" size="lg">Paste a link or drop in videos. You get captioned shorts back.</Text>
        <Composer hero />
      </section>
      {!o ? <Text color="secondary">Loading overview…</Text> : <>
        <div className="tiles">
          <Tile icon="radio" value={o.recording} label="Recording now" />
          <Tile icon="scissors" value={sum("clips_today")} label="Clips today" />
          <Tile icon="send" value={sum("posted_today")} label="Posted today" />
          <Tile icon={sum("failed") ? "warn" : "clock"} value={sum("queued")} label={<>Waiting to post{sum("failed") ? <> · <Text color="secondary" size="sm">{sum("failed")} failed</Text></> : null}</>} />
        </div>
        <div className="two-col">
          <Card padding={5}><VStack gap={3}>
            <HStack justify="between" wrap="wrap" gap={3}><VStack gap={0.5}><Heading level={3}>Activity</Heading><Text color="secondary" size="sm">Last 14 days</Text></VStack>
              <HStack gap={5}>{[["Clips made", d14("clips")], ["Posted", d14("posted")], ["Views", sum("views").toLocaleString()], ["Est. earnings", `$${sum("earnings").toFixed(2)}`]].map(([l, v]) => <VStack key={String(l)} gap={0}><Text weight="bold" size="lg" hasTabularNumbers>{v}</Text><Text color="secondary" size="sm">{l}</Text></VStack>)}</HStack></HStack>
            <BarChart daily={o.daily || []} />
          </VStack></Card>
          {ai && <Card padding={5}><VStack gap={3}>
            <Text color="secondary" size="sm">AI</Text>
            <Heading level={3} type="display-3">{ai.ready ? ai.provider || "Ready" : "Not set up"}</Heading>
            <Text color="secondary" size="sm">{ai.ready ? ai.model || "" : "Clips are picked by loudness until an AI key is added."}</Text>
            <HStack justify="between"><Text color="secondary">AI calls today</Text><Text weight="bold" hasTabularNumbers>{(ai.today_calls || 0).toLocaleString()}</Text></HStack>
            <HStack justify="between"><Text color="secondary">Tokens today</Text><Text weight="bold" hasTabularNumbers>{fmtK(ai.today_tokens)}</Text></HStack>
            <HStack gap={2}>{!ai.ready && <Button label="Add AI key" variant="primary" icon={<Ic n="plus" />} onClick={() => app.go("settings", "ai")} />}<Button label="View usage" icon={<Ic n="arrowr" />} onClick={() => app.go("usage")} /></HStack>
          </VStack></Card>}
        </div>
        {steps.length > 0 && <Card padding={5}><VStack gap={3}><VStack gap={0.5}><Heading level={3}>Next steps</Heading><Text color="secondary" size="sm">Finish setting up RONB Clips</Text></VStack>
          <div className="steps">{steps.map(([t, d, fn], i) => <button key={i} type="button" className="step" onClick={fn}><span className="n">{i + 1}</span><span><b>{t}</b><em>{d}</em></span><Ic n="arrowr" /></button>)}</div></VStack></Card>}
        <Card padding={5}><VStack gap={3}><VStack gap={0.5}><Heading level={3}>Creators</Heading><Text color="secondary" size="sm">Each creator's status and results</Text></VStack>
          {o.creators.length ? <Table data={o.creators} idKey="id" density="balanced" columns={[
            {key: "name", header: "Creator", renderCell: (r: any) => <a href={`/creators/${r.id}`} onClick={e => { e.preventDefault(); app.go("c:" + r.id); }}>{r.name}</a>},
            {key: "state", header: "Status", renderCell: state},
            {key: "autopost", header: "Auto-post", renderCell: (r: any) => <Badge variant={r.autopost ? "success" : "neutral"} label={r.autopost ? "On" : "Off"} />},
            {key: "clips_today", header: "Clips today", align: "end", renderCell: (r: any) => `${r.clips_today} / ${r.clips_total}`},
            {key: "posted_today", header: "Posted today", align: "end", renderCell: (r: any) => `${r.posted_today} / ${r.posted_total}`},
            {key: "queued", header: "Waiting", align: "end"}, {key: "failed", header: "Failed", align: "end"},
            {key: "views", header: "Views", align: "end", renderCell: (r: any) => r.views.toLocaleString()},
            {key: "earnings", header: "Est. $", align: "end", renderCell: (r: any) => r.earnings.toFixed(2)},
          ] as any} /> : <EmptyState title="No creators yet" description="Add one to give each streamer their own workspace." />}
        </VStack></Card>
        <Card padding={5}><VStack gap={3}>
          <HStack justify="between" align="center" wrap="wrap" gap={3}><VStack gap={0.5}><Heading level={3}>Post queue</Heading><Text color="secondary" size="sm">{o.paused ? "Paused. Recording and clipping carry on; nothing is posted." : "Queued clips go out at their scheduled time."}</Text></VStack>
            <Button label={o.paused ? "Resume posting" : "Pause all posting"} variant={o.paused ? "primary" : "secondary"} icon={<Ic n={o.paused ? "play" : "pause"} />} clickAction={async () => { await send("/api/settings", {paused: !o.paused}, "PUT"); app.loadOverview(); }} /></HStack>
          {o.posts.length ? <Table data={o.posts} idKey="id" columns={[
            {key: "status", header: "When", renderCell: pst},
            {key: "title", header: "Clip", renderCell: (p: any) => <>{p.url ? <a href={p.url} target="_blank" rel="noopener">{p.title}</a> : p.title}{p.error ? <Text color="secondary" size="sm" display="block">{p.error}</Text> : null}</>},
            {key: "creator_name", header: "Creator", renderCell: (p: any) => p.creator_name || "None"}, {key: "account_name", header: "Account"},
            {key: "views", header: "Views", align: "end", renderCell: (p: any) => p.views ?? "–"},
            {key: "id", header: "", align: "end", renderCell: (p: any) => p.status === "scheduled" ? <Button label="Cancel" size="sm" clickAction={async () => { await api(`/api/posts/${p.id}/cancel`, {method: "POST"}); app.loadOverview(); }} /> : p.status === "failed" ? <Button label="Retry" size="sm" clickAction={async () => { await api(`/api/posts/${p.id}/retry`, {method: "POST"}); app.loadOverview(); }} /> : null},
          ] as any} /> : <Text color="secondary">Nothing queued or posted yet.</Text>}
        </VStack></Card>
      </>}
    </VStack>
  );
}
